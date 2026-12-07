"""WebSocket-канал EVA-Core (v1).

Реализует соединение по контракту: hello с обязательными credentials,
accepted/rejected и heartbeat (ping/pong).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from datetime import datetime, timezone

from aiohttp import WSMsgType, web

from eva.app import CONFIG_KEY, REGISTRY_KEY

PROTOCOL_VERSION = "1.0.0"
HELLO_TIMEOUT = 10.0


def add_ws_routes(app: web.Application) -> None:
    """Регистрирует WebSocket-маршрут /ws/v1."""
    app.router.add_get("/ws/v1", handle_ws)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _envelope(message_type: str, payload: dict) -> dict:
    return {
        "message_id": str(uuid.uuid4()),
        "message_type": message_type,
        "protocol_version": PROTOCOL_VERSION,
        "correlation_id": None,
        "occurred_at": _now(),
        "payload": payload,
    }


async def _safe_send(
    ws: web.WebSocketResponse,
    message_type: str,
    payload: dict,
) -> bool:
    if ws.closed:
        return False
    try:
        await ws.send_json(_envelope(message_type, payload))
        return True
    except (ConnectionResetError, RuntimeError):
        return False


async def _reject(
    ws: web.WebSocketResponse,
    code: str,
    reason: str,
) -> None:
    await _safe_send(
        ws, "connection.rejected", {"code": code, "reason": reason}
    )
    await ws.close()


async def _receive_hello(
    ws: web.WebSocketResponse,
) -> dict | None:
    """Ждёт connection.hello; при ошибке отклоняет соединение и возвращает None."""
    try:
        msg = await ws.receive(timeout=HELLO_TIMEOUT)
    except asyncio.TimeoutError:
        await _reject(ws, "HELLO_TIMEOUT", "No connection.hello received.")
        return None

    if msg.type != WSMsgType.TEXT:
        await _reject(ws, "EXPECTED_HELLO", "Expected connection.hello.")
        return None

    try:
        data = json.loads(msg.data)
    except json.JSONDecodeError:
        await _reject(ws, "INVALID_JSON", "Hello is not valid JSON.")
        return None

    if data.get("message_type") != "connection.hello":
        await _reject(ws, "EXPECTED_HELLO", "Expected connection.hello.")
        return None

    return data


async def handle_ws(request: web.Request) -> web.WebSocketResponse:
    """Обрабатывает WebSocket-соединение агента."""
    ws = web.WebSocketResponse(heartbeat=None)
    await ws.prepare(request)

    hello = await _receive_hello(ws)
    if hello is None:
        return ws

    payload = hello.get("payload") or {}
    credentials = payload.get("credentials") or {}

    if credentials.get("schema") != "bearer_token":
        await _reject(
            ws, "UNSUPPORTED_AUTH", "Only bearer_token is supported."
        )
        return ws

    registry = request.app[REGISTRY_KEY]
    owner = registry.get_token_owner(credentials.get("bearer_token", ""))
    if owner is None or credentials.get("agent_id") != owner["agent_id"]:
        await _reject(ws, "AUTH_INVALID", "Invalid credentials.")
        return ws

    interval = max(0.05, request.app[CONFIG_KEY].heartbeat_interval)
    await _safe_send(
        ws,
        "connection.accepted",
        {
            "node_id": owner["node_id"],
            "heartbeat_interval_seconds": max(5, int(interval)),
        },
    )

    ping_task = asyncio.create_task(_ping_loop(ws, interval))
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                await _handle_text(ws, msg.data)
            elif msg.type == WSMsgType.ERROR:
                break
    finally:
        ping_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await ping_task

    return ws


async def _ping_loop(
    ws: web.WebSocketResponse,
    interval: float,
) -> None:
    """Периодически шлёт heartbeat.ping до закрытия соединения."""
    while not ws.closed:
        await asyncio.sleep(interval)
        if ws.closed:
            return
        if not await _safe_send(ws, "heartbeat.ping", {"sent_at": _now()}):
            return


async def _handle_text(
    ws: web.WebSocketResponse,
    raw: str,
) -> None:
    """Обрабатывает входящее сообщение после handshake."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return

    message_type = data.get("message_type")
    if message_type == "heartbeat.ping":
        await _safe_send(
            ws,
            "heartbeat.pong",
            {
                "ping_message_id": data.get("message_id"),
                "responded_at": _now(),
            },
        )
    elif message_type == "connection.close":
        await ws.close()