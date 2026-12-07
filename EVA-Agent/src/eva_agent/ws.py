"""WebSocket-клиент EVA-Agent."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import aiohttp

from eva_agent.config import AgentConfig

PROTOCOL_VERSION = "1.0.0"


def ws_url(config: AgentConfig) -> str:
    """Преобразует HTTP-адрес Core в WebSocket-адрес /ws/v1."""
    base = config.core_url.rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base[len("https://"):]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://"):]
    return f"{base}/ws/v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _envelope(
    message_type: str,
    payload: dict,
    message_id: str | None = None,
) -> dict:
    return {
        "message_id": message_id or str(uuid.uuid4()),
        "message_type": message_type,
        "protocol_version": PROTOCOL_VERSION,
        "correlation_id": None,
        "occurred_at": _now(),
        "payload": payload,
    }


def _hello(config: AgentConfig) -> dict:
    return _envelope(
        "connection.hello",
        {
            "agent_version": config.agent_version,
            "last_acknowledged_sequence": 0,
            "credentials": {
                "contract_version": "1.0.0",
                "agent_id": config.agent_id,
                "issued_at": _now(),
                "schema": "bearer_token",
                "bearer_token": config.token,
            },
        },
    )


async def handshake(
    config: AgentConfig,
    ws: aiohttp.ClientWebSocketResponse,
) -> dict:
    """Отправляет hello и ждёт accepted/rejected; возвращает сообщение."""
    await ws.send_json(_hello(config))
    while True:
        message = await ws.receive()
        if message.type == aiohttp.WSMsgType.TEXT:
            data = json.loads(message.data)
            if data.get("message_type") in (
                "connection.accepted",
                "connection.rejected",
            ):
                return data
        elif message.type in (
            aiohttp.WSMsgType.CLOSED,
            aiohttp.WSMsgType.ERROR,
        ):
            raise RuntimeError("WebSocket closed during handshake")


async def run_ws(
    config: AgentConfig,
    session: aiohttp.ClientSession,
) -> bool:
    """Держит WS-соединение: handshake и ответы на heartbeat."""
    try:
        async with session.ws_connect(ws_url(config)) as ws:
            response = await handshake(config, ws)
            payload = response.get("payload") or {}

            if response.get("message_type") != "connection.accepted":
                print(
                    "EVA-Agent: WebSocket отклонён — "
                    f"{payload.get('code')}: {payload.get('reason')}."
                )
                return False

            print(
                "EVA-Agent: WebSocket подключён "
                f"(node_id {payload.get('node_id')})."
            )

            state = {"sequence": 0}
            await ws.send_json(
                _envelope(
                    "event.replay",
                    {"after_sequence_number": state["sequence"]},
                )
            )

            async for message in ws:
                if message.type == aiohttp.WSMsgType.TEXT:
                    await _handle_message(ws, message.data, state)
                elif message.type in (
                    aiohttp.WSMsgType.CLOSED,
                    aiohttp.WSMsgType.ERROR,
                ):
                    break
    except Exception as error:
        print(f"EVA-Agent: WebSocket недоступен — {error}.")
        return False
    return True


async def _handle_message(
    ws: aiohttp.ClientWebSocketResponse,
    raw: str,
    state: dict,
) -> None:
    """Обрабатывает входящие сообщения после handshake."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return

    message_type = data.get("message_type")
    if message_type == "heartbeat.ping":
        await ws.send_json(
            _envelope(
                "heartbeat.pong",
                {
                    "ping_message_id": data.get("message_id"),
                    "responded_at": _now(),
                },
            )
        )
    elif message_type == "event.publish":
        event = (data.get("payload") or {}).get("event") or {}
        event_id = event.get("event_id")
        sequence = event.get("sequence_number")
        if isinstance(event_id, str) and isinstance(sequence, int):
            state["sequence"] = max(state["sequence"], sequence)
            await ws.send_json(
                _envelope(
                    "event.ack",
                    {
                        "event_id": event_id,
                        "sequence_number": sequence,
                    },
                )
            )
    elif message_type == "connection.close":
        await ws.close()