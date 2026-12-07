"""Точка входа приложения EVA-Agent."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import socket
import uuid

import aiohttp

from eva_agent.client import (
    register,
    registration_status,
    submit_capabilities,
    submit_telemetry,
)
from eva_agent.config import AgentConfig
from eva_agent.metrics import collect_capabilities, collect_telemetry
from eva_agent.ws import run_ws_forever

OK_STATUSES = (200, 201, 204)


def _resolve_agent_id(config: AgentConfig) -> str:
    """Стабильный agent_id: из конфига или детерминированно по hostname."""
    if config.agent_id:
        return config.agent_id
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, socket.gethostname()))


async def _await_approval(
    config: AgentConfig,
    session: aiohttp.ClientSession,
    request_id: str,
) -> tuple[str, str] | None:
    """Опрашивает Core до одобрения; возвращает (node_id, token) или None."""
    print("EVA-Agent: ожидание подтверждения администратором...")
    while True:
        await asyncio.sleep(config.registration_poll_interval)
        state = await registration_status(config, session, request_id)
        status = state.get("status")

        if status == "approved" and state.get("node_id"):
            node_id = state["node_id"]
            token = state.get("bearer_token", "")
            print(f"EVA-Agent: узел одобрен — {node_id}.")
            return node_id, token
        if status == "rejected":
            print(
                "EVA-Agent: регистрация отклонена — "
                f"{state.get('reason')}."
            )
            return None


async def _run() -> int:
    config = AgentConfig()
    agent_id = _resolve_agent_id(config)
    config = dataclasses.replace(config, agent_id=agent_id)

    async with aiohttp.ClientSession() as session:
        node_id = config.node_id

        if not node_id:
            response = await register(config, session)
            http_status = response.get("_http_status")
            node_id = response.get("node_id") or ""
            print(
                f"EVA-Agent: регистрация — HTTP {http_status}, "
                f"статус: {response.get('status')}."
            )

            if not node_id:
                if response.get("status") == "rejected":
                    print(
                        "EVA-Agent: регистрация отклонена — "
                        f"{response.get('reason')}."
                    )
                    return 1

                request_id = response.get("request_id")
                if request_id:
                    print(f"EVA-Agent: request_id — {request_id}")
                    print(
                        "EVA-Agent: одобрите узел на Core: "
                        "POST /api/v1/nodes/registration-requests/"
                        f"{request_id}/approve"
                    )

                if not config.wait_for_approval:
                    print(
                        "EVA-Agent: узел ожидает подтверждения "
                        "администратором."
                    )
                    print(
                        "EVA-Agent: после одобрения задайте EVA_NODE_ID "
                        "и EVA_AGENT_TOKEN и перезапустите агент."
                    )
                    return 0

                if not request_id:
                    print("EVA-Agent: Core не вернул request_id.")
                    return 1

                approved = await _await_approval(
                    config, session, request_id
                )
                if approved is None:
                    return 1
                node_id, issued_token = approved
                if issued_token:
                    config = dataclasses.replace(
                        config, token=issued_token
                    )

        if not config.token:
            print(
                "EVA-Agent: нет токена доступа. Задайте EVA_AGENT_TOKEN "
                "или дождитесь одобрения узла."
            )
            return 1

        print(f"EVA-Agent: узел {node_id}.")

        capabilities = collect_capabilities(agent_id)
        result = await submit_capabilities(
            config, session, node_id, capabilities
        )
        if result["_http_status"] not in OK_STATUSES:
            print(f"EVA-Agent: не удалось отправить capabilities — {result}")
            return 1
        print("EVA-Agent: capabilities отправлены.")

        ws_task = asyncio.create_task(run_ws_forever(config, session))
        try:
            sequence = 1
            while True:
                telemetry = collect_telemetry(agent_id, sequence)
                result = await submit_telemetry(
                    config, session, node_id, telemetry
                )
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
        finally:
            ws_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ws_task

    return 0


def main() -> None:
    """Запускает EVA-Agent."""
    raise SystemExit(asyncio.run(_run()))


if __name__ == "__main__":
    main()