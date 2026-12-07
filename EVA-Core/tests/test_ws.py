"""Тесты WebSocket-канала EVA-Core."""

import asyncio
import unittest

from aiohttp.test_utils import TestClient, TestServer

from eva.app import REGISTRY_KEY, create_app
from eva.config import Config

AGENT_ID = "550e8400-e29b-41d4-a716-446655440001"
NODE_ID = "550e8400-e29b-41d4-a716-4466554400aa"
TOKEN = "ws-token-0123456789"
NOW = "2026-12-01T10:00:00Z"
EVENT_ID = "550e8400-e29b-41d4-a716-4466554401aa"

SEED_NODE = {
    "contract_version": "1.0.0",
    "node_id": NODE_ID,
    "agent_id": AGENT_ID,
    "node_name": "ws-node",
    "status": "online",
    "registered_at": NOW,
}


def command_request(name="ping", timeout_seconds=5):
    return {
        "contract_version": "1.0.0",
        "command_name": name,
        "parameters": {},
        "timeout_seconds": timeout_seconds,
    }


def envelope(message_type, payload, message_id=None):
    return {
        "message_id": message_id or "550e8400-e29b-41d4-a716-446655440100",
        "message_type": message_type,
        "protocol_version": "1.0.0",
        "correlation_id": None,
        "occurred_at": NOW,
        "payload": payload,
    }


def hello(token=TOKEN, agent_id=AGENT_ID, schema="bearer_token"):
    credentials = {
        "contract_version": "1.0.0",
        "agent_id": agent_id,
        "issued_at": NOW,
        "schema": schema,
    }
    if schema == "bearer_token":
        credentials["bearer_token"] = token
    return envelope(
        "connection.hello",
        {
            "agent_version": "0.1.0",
            "last_acknowledged_sequence": 0,
            "credentials": credentials,
        },
    )


async def receive_type(ws, expected, max_messages=30):
    """Читает сообщения до ожидаемого типа."""
    for _ in range(max_messages):
        message = await ws.receive_json(timeout=2)
        if message.get("message_type") == expected:
            return message
    raise AssertionError(f"Did not receive {expected}")


def event_envelope(event_id=EVENT_ID):
    return {
        "contract_version": "1.0.0",
        "event_id": event_id,
        "event_type": "node.status.updated",
        "event_version": "1.0.0",
        "source": {"component": "agent", "component_id": AGENT_ID},
        "occurred_at": NOW,
        "sequence_number": 1,
        "payload": {"status": "online"},
    }


def publish(event=None):
    return envelope("event.publish", {"event": event or event_envelope()})


def replay(after=0):
    return envelope("event.replay", {"after_sequence_number": after})


class WebSocketTest(unittest.IsolatedAsyncioTestCase):
    """Проверка /ws/v1: handshake, auth, heartbeat."""

    async def asyncSetUp(self) -> None:
        app = create_app(Config(heartbeat_interval=0.05))
        app[REGISTRY_KEY].put_node(dict(SEED_NODE))
        app[REGISTRY_KEY].register_token(TOKEN, AGENT_ID, NODE_ID)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def test_hello_accepted(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            message = await receive_type(ws, "connection.accepted")
            self.assertEqual(message["payload"]["node_id"], NODE_ID)
            self.assertGreaterEqual(
                message["payload"]["heartbeat_interval_seconds"], 5
            )

    async def test_invalid_token_rejected(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello(token="wrong-token-123456789"))
            message = await receive_type(ws, "connection.rejected")
            self.assertEqual(message["payload"]["code"], "AUTH_INVALID")

    async def test_unsupported_scheme_rejected(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello(schema="auth_request"))
            message = await receive_type(ws, "connection.rejected")
            self.assertEqual(message["payload"]["code"], "UNSUPPORTED_AUTH")

    async def test_expected_hello(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(envelope("heartbeat.ping", {"sent_at": NOW}))
            message = await receive_type(ws, "connection.rejected")
            self.assertEqual(message["payload"]["code"], "EXPECTED_HELLO")

    async def test_core_sends_ping(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            await receive_type(ws, "connection.accepted")
            ping = await receive_type(ws, "heartbeat.ping")
            self.assertIn("sent_at", ping["payload"])

    async def test_agent_ping_gets_pong(self) -> None:
        ping_id = "550e8400-e29b-41d4-a716-4466554401ff"
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            await receive_type(ws, "connection.accepted")
            await ws.send_json(
                envelope(
                    "heartbeat.ping",
                    {"sent_at": NOW},
                    message_id=ping_id,
                )
            )
            pong = await receive_type(ws, "heartbeat.pong")
            self.assertEqual(pong["payload"]["ping_message_id"], ping_id)

    async def test_event_publish_gets_ack(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            await receive_type(ws, "connection.accepted")

            await ws.send_json(publish())
            ack = await receive_type(ws, "event.ack")
            self.assertEqual(ack["payload"]["event_id"], EVENT_ID)
            self.assertEqual(ack["payload"]["sequence_number"], 1)

    async def test_event_replay_returns_stored(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            await receive_type(ws, "connection.accepted")

            await ws.send_json(publish())
            await receive_type(ws, "event.ack")

            await ws.send_json(replay(0))
            published = await receive_type(ws, "event.publish")
            event = published["payload"]["event"]
            self.assertEqual(event["event_id"], EVENT_ID)
            self.assertEqual(event["sequence_number"], 1)

    async def test_event_broadcast_to_other_client(self) -> None:
        async with (
            self.client.ws_connect("/ws/v1") as sender,
            self.client.ws_connect("/ws/v1") as receiver,
        ):
            await sender.send_json(hello())
            await receive_type(sender, "connection.accepted")
            await receiver.send_json(hello())
            await receive_type(receiver, "connection.accepted")

            await sender.send_json(publish())
            await receive_type(sender, "event.ack")

            received = await receive_type(receiver, "event.publish")
            self.assertEqual(
                received["payload"]["event"]["event_id"], EVENT_ID
            )

    async def test_command_roundtrip(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            await receive_type(ws, "connection.accepted")

            http_task = asyncio.create_task(
                self.client.post(
                    f"/api/v1/nodes/{NODE_ID}/commands",
                    json=command_request(),
                )
            )
            dispatch = await receive_type(ws, "command.dispatch")
            command_id = dispatch["payload"]["command_id"]
            self.assertEqual(dispatch["payload"]["command_name"], "ping")

            await ws.send_json(
                envelope(
                    "command.result",
                    {
                        "command_id": command_id,
                        "completed_at": NOW,
                        "result": {"message": "pong"},
                    },
                )
            )
            response = await http_task
            self.assertEqual(response.status, 200)
            body = await response.json()
            self.assertEqual(body["command_id"], command_id)
            self.assertEqual(body["result"]["message"], "pong")

    async def test_command_node_not_connected(self) -> None:
        response = await self.client.post(
            f"/api/v1/nodes/{NODE_ID}/commands",
            json=command_request(),
        )
        self.assertEqual(response.status, 503)
        self.assertEqual((await response.json())["code"], "UNAVAILABLE")

    async def test_command_unknown_node(self) -> None:
        response = await self.client.post(
            "/api/v1/nodes/00000000-0000-0000-0000-000000000000/commands",
            json=command_request(),
        )
        self.assertEqual(response.status, 404)

    async def test_command_failed(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            await receive_type(ws, "connection.accepted")

            http_task = asyncio.create_task(
                self.client.post(
                    f"/api/v1/nodes/{NODE_ID}/commands",
                    json=command_request("unknown"),
                )
            )
            dispatch = await receive_type(ws, "command.dispatch")
            command_id = dispatch["payload"]["command_id"]

            await ws.send_json(
                envelope(
                    "command.failed",
                    {
                        "command_id": command_id,
                        "error": {
                            "contract_version": "1.0.0",
                            "code": "UNSUPPORTED_COMMAND",
                            "message": "not allowed",
                            "retryable": False,
                            "occurred_at": NOW,
                        },
                    },
                )
            )
            response = await http_task
            self.assertEqual(response.status, 502)
            self.assertEqual(
                (await response.json())["code"], "COMMAND_FAILED"
            )

    async def test_command_timeout(self) -> None:
        async with self.client.ws_connect("/ws/v1") as ws:
            await ws.send_json(hello())
            await receive_type(ws, "connection.accepted")

            response = await self.client.post(
                f"/api/v1/nodes/{NODE_ID}/commands",
                json=command_request(timeout_seconds=1),
            )
            self.assertEqual(response.status, 504)


if __name__ == "__main__":
    unittest.main()