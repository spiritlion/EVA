"""Тесты обработки команд агентом (белый список)."""

from __future__ import annotations

import json
import unittest

from eva_agent.config import AgentConfig
from eva_agent.ws import _handle_message

AGENT_ID = "550e8400-e29b-41d4-a716-446655440001"
COMMAND_ID = "550e8400-e29b-41d4-a716-4466554400cc"
NOW = "2026-12-01T10:00:00Z"


class FakeWS:
    """Минимальная заглушка WebSocket для проверки отправленных сообщений."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.closed = False

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)

    async def close(self) -> None:
        self.closed = True


def message(message_type: str, payload: dict) -> str:
    return json.dumps(
        {
            "message_id": "550e8400-e29b-41d4-a716-446655440001",
            "message_type": message_type,
            "protocol_version": "1.0.0",
            "correlation_id": None,
            "occurred_at": NOW,
            "payload": payload,
        }
    )


def dispatch(name: str) -> str:
    return message(
        "command.dispatch",
        {
            "command_id": COMMAND_ID,
            "command_name": name,
            "parameters": {},
            "timeout_seconds": 5,
        },
    )


class CommandTest(unittest.IsolatedAsyncioTestCase):
    """Проверка белого списка команд."""

    def setUp(self) -> None:
        self.config = AgentConfig(
            agent_id=AGENT_ID,
            token="test-token-0123456789",
        )
        self.state: dict = {}

    async def test_ping(self) -> None:
        ws = FakeWS()
        await _handle_message(
            ws, dispatch("ping"), self.state, self.config
        )
        types = [m["message_type"] for m in ws.sent]
        self.assertEqual(types, ["command.accepted", "command.result"])
        self.assertEqual(
            ws.sent[-1]["payload"]["result"]["message"], "pong"
        )
        self.assertEqual(ws.sent[-1]["payload"]["command_id"], COMMAND_ID)

    async def test_get_telemetry(self) -> None:
        ws = FakeWS()
        await _handle_message(
            ws, dispatch("get_telemetry"), self.state, self.config
        )
        result = ws.sent[-1]["payload"]["result"]
        self.assertIn("cpu", result)
        self.assertIn("memory", result)
        self.assertEqual(result["sequence_number"], 1)

    async def test_unknown_command_is_rejected(self) -> None:
        ws = FakeWS()
        await _handle_message(
            ws, dispatch("rm_rf"), self.state, self.config
        )
        types = [m["message_type"] for m in ws.sent]
        self.assertEqual(types, ["command.accepted", "command.failed"])
        error = ws.sent[-1]["payload"]["error"]
        self.assertEqual(error["code"], "UNSUPPORTED_COMMAND")
        self.assertFalse(error["retryable"])

    async def test_missing_command_id_is_ignored(self) -> None:
        ws = FakeWS()
        await _handle_message(
            ws,
            message("command.dispatch", {"command_name": "ping"}),
            self.state,
            self.config,
        )
        self.assertEqual(ws.sent, [])


if __name__ == "__main__":
    unittest.main()