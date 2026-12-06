"""HTTP-клиент EVA-Agent для взаимодействия с EVA-Core."""

from __future__ import annotations

import socket
import uuid
from datetime import datetime, timezone

import aiohttp

from eva_agent.config import AgentConfig

CONTRACT_VERSION = "1.0.0"


def build_registration_request(config: AgentConfig) -> dict:
    """Формирует запрос регистрации по контракту registration/request."""
    return {
        "contract_version": CONTRACT_VERSION,
        "request_id": str(uuid.uuid4()),
        "agent_id": config.agent_id or str(uuid.uuid4()),
        "node_name": socket.gethostname(),
        "platform": config.platform,
        "agent_version": config.agent_version,
        "requested_at": _now(),
    }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _api_url(config: AgentConfig, path: str) -> str:
    return f"{config.core_url.rstrip('/')}/api/v1{path}"


async def _send(
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    payload: dict,
    token: str | None = None,
) -> dict:
    """Отправляет запрос и возвращает тело вместе с HTTP-статусом."""
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with session.request(
        method, url, json=payload, headers=headers
    ) as resp:
        if resp.status == 204:
            return {"_http_status": resp.status}
        try:
            body = await resp.json()
        except Exception:
            body = {}
        body["_http_status"] = resp.status
        return body


async def register(config: AgentConfig, session: aiohttp.ClientSession) -> dict:
    """Отправляет запрос регистрации и возвращает ответ Core."""
    payload = build_registration_request(config)
    return await _send(
        session,
        "POST",
        _api_url(config, "/nodes/registration-requests"),
        payload,
    )


async def registration_status(
    config: AgentConfig,
    session: aiohttp.ClientSession,
    request_id: str,
) -> dict:
    """Запрашивает статус регистрации по request_id."""
    url = _api_url(config, f"/nodes/registration-requests/{request_id}")
    async with session.get(url) as resp:
        if resp.status == 404:
            return {"_http_status": resp.status}
        body = await resp.json()
        body["_http_status"] = resp.status
        return body


async def submit_capabilities(
    config: AgentConfig,
    session: aiohttp.ClientSession,
    node_id: str,
    capabilities: dict,
) -> dict:
    """Отправляет capabilities узла (PUT /nodes/{id}/capabilities)."""
    return await _send(
        session,
        "PUT",
        _api_url(config, f"/nodes/{node_id}/capabilities"),
        capabilities,
        config.token,
    )


async def submit_telemetry(
    config: AgentConfig,
    session: aiohttp.ClientSession,
    node_id: str,
    telemetry: dict,
) -> dict:
    """Отправляет телеметрию узла (POST /nodes/{id}/telemetry)."""
    return await _send(
        session,
        "POST",
        _api_url(config, f"/nodes/{node_id}/telemetry"),
        telemetry,
        config.token,
    )