"""Тесты WebSocket-клиента агента: backoff и переподключение."""

from __future__ import annotations

import asyncio
import unittest

import aiohttp

from eva_agent.config import AgentConfig
from eva_agent.ws import _next_delay, run_ws, run_ws_forever

AGENT_ID = "550e8400-e29b-41d4-a716-446655440001"
TOKEN = "test-token-0123456789"


def unavailable_config(**overrides) -> AgentConfig:
    return AgentConfig(
        core_url="http://127.0.0.1:1",
        agent_id=AGENT_ID,
        token=TOKEN,
        **overrides,
    )


class BackoffTest(unittest.TestCase):
    """Проверка экспоненциальной задержки."""

    def test_doubles(self) -> None:
        self.assertEqual(_next_delay(1, 60), 2)
        self.assertEqual(_next_delay(16, 60), 32)

    def test_caps_at_max(self) -> None:
        self.assertEqual(_next_delay(40, 60), 60)
        self.assertEqual(_next_delay(60, 60), 60)

    def test_zero(self) -> None:
        self.assertEqual(_next_delay(0, 60), 0)


class RunWsTest(unittest.IsolatedAsyncioTestCase):
    """Проверка поведения при недоступном Core."""

    async def test_unavailable_core_returns_false(self) -> None:
        async with aiohttp.ClientSession() as session:
            result = await run_ws(unavailable_config(), session)
        self.assertFalse(result)

    async def test_forever_retries_until_cancelled(self) -> None:
        config = unavailable_config(
            ws_reconnect=True,
            ws_reconnect_min=0.05,
            ws_reconnect_max=0.05,
        )
        async with aiohttp.ClientSession() as session:
            task = asyncio.create_task(run_ws_forever(config, session))
            await asyncio.sleep(0.3)
            self.assertFalse(task.done())
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

    async def test_forever_exits_when_reconnect_disabled(self) -> None:
        async with aiohttp.ClientSession() as session:
            await asyncio.wait_for(
                run_ws_forever(
                    unavailable_config(
                        ws_reconnect=False,
                        ws_reconnect_min=0.05,
                    ),
                    session,
                ),
                timeout=5,
            )


if __name__ == "__main__":
    unittest.main()