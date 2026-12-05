"""Точка входа приложения EVA-Agent."""

from __future__ import annotations

import asyncio
import dataclasses
import socket
import uuid

import aiohttp

from eva_agent.client import register, submit_capabilities, submit_telemetry
from eva_agent.config import AgentConfig
from eva_agent.metrics import collect_capabilities, collect_telemetry

OK_STATUSES = (200, 201, 204)


def _resolve_agent_id(config: AgentConfig) -> str:
    """Стабильный agent_id: из конфига или детерминированно по hostname."""
    if config.agent_id:
        return config.agent_id
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, socket.gethostname()))


async def _run() -> int:
    config = AgentConfig()
    agent_id = _resolve_agent_id(config)
    config = dataclasses.replace(config, agent_id=agent_id)

    async with aiohttp.ClientSession() as session:
        node_id = config.node_id

        if not node_id:
            response = await register(config, session)
            status = response.get("_http_status")
            node_id = response.get("node_id") or ""
            print(
                f"EVA-Agent: регистрация — HTTP {status}, "
                f"статус: {response.get('status')}."
            )
            if not node_id:
                print("EVA-Agent: узел ожидает подтверждения администратором.")
                print(
                    "EVA-Agent: после одобрения задайте EVA_NODE_ID "
                    "и перезапустите агент."
                )
                return 0

        print(f"EVA-Agent: узел {node_id}.")

        capabilities = collect_capabilities(agent_id)
        result = await submit_capabilities(config, session, node_id, capabilities)
        if result["_http_status"] not in OK_STATUSES:
            print(f"EVA-Agent: не удалось отправить capabilities — {result}")
            return 1
        print("EVA-Agent: capabilities отправлены.")

        sequence = 1
        while True:
            telemetry = collect_telemetry(agent_id, sequence)
            result = await submit_telemetry(config, session, node_id, telemetry)
            if result["_http_status"] not in OK_STATUSES:
                print(
                    f"EVA-Agent: не удалось отправить telemetry "
                    f"#{sequence} — {result}"
                )
                return 1
            print(
                f"EVA-Agent: telemetry #{sequence} отправлена "
                f"(CPU {telemetry['cpu']['usage_percent']}%)."
            )
            if config.telemetry_once:
                break
            await asyncio.sleep(config.telemetry_interval)
            sequence += 1

    return 0


def main() -> None:
    """Запускает EVA-Agent."""
    raise SystemExit(asyncio.run(_run()))


if __name__ == "__main__":
    main()