"""Интеграционные тесты: EVA-Agent → EVA-Core.

Поднимают реальный HTTP-сервер Core в процессе и отправляют данные
клиентом агента — проверка связки по контрактам, включая аутентификацию.
"""

from __future__ import annotations

import dataclasses
import unittest

import aiohttp
from aiohttp import web

from eva.app import REGISTRY_KEY, create_app
from eva.config import Config
from eva_agent.client import (
    register,
    registration_status,
    submit_capabilities,
    submit_telemetry,
)
from eva_agent.config import AgentConfig
from eva_agent.metrics import collect_capabilities, collect_telemetry
from eva_agent.ws import handshake, ws_url

AGENT_ID = "550e8400-e29b-41d4-a716-446655440001"
NODE_ID = "550e8400-e29b-41d4-a716-4466554400aa"
NODE_TOKEN = "integration-token-0123456789"
UNKNOWN_NODE = "00000000-0000-0000-0000-000000000000"

SEED_NODE = {
    "contract_version": "1.0.0",
    "node_id": NODE_ID,
    "agent_id": AGENT_ID,
    "node_name": "integration-node",
    "status": "online",
    "registered_at": "2026-12-01T10:00:00Z",
    "capabilities": {
        "contract_version": "1.0.0",
        "agent_id": AGENT_ID,
        "collected_at": "2026-12-01T10:00:00Z",
        "platform": {"os": "Test", "architecture": "test"},
        "cpu": {"logical_cores": 1},
        "memory": {"total_bytes": 1},
    },
}


class AgentCoreIntegrationTest(unittest.IsolatedAsyncioTestCase):
    """Связка агент → Core на реальном HTTP."""

    async def asyncSetUp(self) -> None:
        self.app = create_app(Config())
        registry = self.app[REGISTRY_KEY]
        registry.put_node(dict(SEED_NODE))
        registry.register_token(NODE_TOKEN, AGENT_ID, NODE_ID)

        self.runner = web.AppRunner(self.app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await self.site.start()
        port = self.site._server.sockets[0].getsockname()[1]

        self.config = AgentConfig(
            core_url=f"http://127.0.0.1:{port}",
            agent_id=AGENT_ID,
            node_id=NODE_ID,
            token=NODE_TOKEN,
        )
        self.session = aiohttp.ClientSession()

    async def asyncTearDown(self) -> None:
        await self.session.close()
        await self.runner.cleanup()

    async def test_capabilities_and_telemetry_roundtrip(self) -> None:
        capabilities = collect_capabilities(AGENT_ID)
        caps_result = await submit_capabilities(
            self.config, self.session, NODE_ID, capabilities
        )
        self.assertEqual(caps_result["_http_status"], 204)

        telemetry = collect_telemetry(AGENT_ID, 1)
        tel_result = await submit_telemetry(
            self.config, self.session, NODE_ID, telemetry
        )
        self.assertEqual(tel_result["_http_status"], 204)

        node = self.app[REGISTRY_KEY].get_node(NODE_ID)
        self.assertEqual(
            node["capabilities"]["cpu"]["logical_cores"],
            capabilities["cpu"]["logical_cores"],
        )
        self.assertEqual(node["telemetry"]["sequence_number"], 1)
        self.assertIsNotNone(node.get("last_seen_at"))

    async def test_telemetry_without_token_returns_401(self) -> None:
        no_token = dataclasses.replace(self.config, token="")
        telemetry = collect_telemetry(AGENT_ID, 1)
        result = await submit_telemetry(
            no_token, self.session, NODE_ID, telemetry
        )
        self.assertEqual(result["_http_status"], 401)

    async def test_telemetry_foreign_node_returns_403(self) -> None:
        telemetry = collect_telemetry(AGENT_ID, 1)
        result = await submit_telemetry(
            self.config, self.session, UNKNOWN_NODE, telemetry
        )
        self.assertEqual(result["_http_status"], 403)

    async def test_registration_returns_pending_approval(self) -> None:
        result = await register(self.config, self.session)
        self.assertEqual(result["_http_status"], 202)
        self.assertEqual(result["status"], "pending_approval")

    async def test_websocket_handshake_accepted(self) -> None:
        async with self.session.ws_connect(ws_url(self.config)) as ws:
            response = await handshake(self.config, ws)
            self.assertEqual(
                response["message_type"], "connection.accepted"
            )
            self.assertEqual(response["payload"]["node_id"], NODE_ID)

    async def test_websocket_invalid_token_rejected(self) -> None:
        bad = dataclasses.replace(
            self.config, token="wrong-token-123456789"
        )
        async with self.session.ws_connect(ws_url(bad)) as ws:
            response = await handshake(bad, ws)
            self.assertEqual(
                response["message_type"], "connection.rejected"
            )
            self.assertEqual(response["payload"]["code"], "AUTH_INVALID")

    async def test_approval_flow_grants_node_and_token(self) -> None:
        registration = await register(self.config, self.session)
        self.assertEqual(registration["_http_status"], 202)
        request_id = registration["request_id"]

        approve_url = (
            f"{self.config.core_url}/api/v1/nodes/registration-requests/"
            f"{request_id}/approve"
        )
        async with self.session.post(approve_url) as resp:
            self.assertEqual(resp.status, 200)

        state = await registration_status(
            self.config, self.session, request_id
        )
        self.assertEqual(state["status"], "approved")
        node_id = state["node_id"]
        token = state.get("bearer_token")
        self.assertTrue(token)

        approved_config = dataclasses.replace(
            self.config, node_id=node_id, token=token
        )
        capabilities = collect_capabilities(AGENT_ID)
        result = await submit_capabilities(
            approved_config, self.session, node_id, capabilities
        )
        self.assertEqual(result["_http_status"], 204)

        node = self.app[REGISTRY_KEY].get_node(node_id)
        self.assertEqual(node["agent_id"], AGENT_ID)


if __name__ == "__main__":
    unittest.main()