"""WebSocket-клиент EVA-Agent."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone

import aiohttp

from eva_agent.config import AgentConfig
from eva_agent.metrics import collect_telemetry

PROTOCOL_VERSION = "1.0.0"
ALLOWED_COMMANDS = ("ping", "get_telemetry")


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
    state: dict | None = None,
) -> bool:
    """Держит WS-соединение: handshake, heartbeat и события.

    state переживает переподключения и хранит последний подтверждённый
    sequence_number, чтобы запросить только пропущенные события.
    """
    if state is None:
        state = {"sequence": 0}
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

            await ws.send_json(
                _envelope(
                    "event.replay",
                    {"after_sequence_number": state["sequence"]},
                )
            )

            async for message in ws:
                if message.type == aiohttp.WSMsgType.TEXT:
                    await _handle_message(ws, message.data, state, config)
                elif message.type in (
                    aiohttp.WSMsgType.CLOSED,
                    aiohttp.WSMsgType.ERROR,
                ):
                    break
    except Exception as error:
        print(f"EVA-Agent: WebSocket недоступен — {error}.")
        return False
    return True


def _next_delay(current: float, maximum: float) -> float:
    """Следующая задержка переподключения (экспоненциальный backoff)."""
    return min(maximum, max(0.0, current) * 2)


async def run_ws_forever(
    config: AgentConfig,
    session: aiohttp.ClientSession,
) -> None:
    """Держит WS-соединение, переподключаясь с нарастающей задержкой."""
    state = {"sequence": 0}
    delay = max(0.05, config.ws_reconnect_min)

    while True:
        connected = await run_ws(config, session, state)
        if not config.ws_reconnect:
            return
        if connected:
            delay = max(0.05, config.ws_reconnect_min)

        print(f"EVA-Agent: переподключение через {delay:.1f} с.")
        await asyncio.sleep(delay)
        delay = _next_delay(delay, config.ws_reconnect_max)


async def _handle_message(
    ws: aiohttp.ClientWebSocketResponse,
    raw: str,
    state: dict,
    config: AgentConfig,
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
    elif message_type == "command.dispatch":
        await _handle_command(
            ws, data.get("payload") or {}, state, config
        )
    elif message_type == "connection.close":
        await ws.close()


def _execute_command(
    name: str,
    parameters: dict,
    config: AgentConfig,
    state: dict,
) -> tuple[dict | None, dict | None]:
    """Выполняет команду из белого списка.

    Возвращает (result, None) либо (None, error в формате error.schema).
    """
    if name == "ping":
        return {"message": "pong"}, None

    if name == "get_telemetry":
        state["telemetry_sequence"] = (
            state.get("telemetry_sequence", 0) + 1
        )
        return (
            collect_telemetry(
                config.agent_id, state["telemetry_sequence"]
            ),
            None,
        )

    return None, {
        "contract_version": "1.0.0",
        "code": "UNSUPPORTED_COMMAND",
        "message": f"Command '{name}' is not allowed.",
        "retryable": False,
        "occurred_at": _now(),
    }


async def _handle_command(
    ws: aiohttp.ClientWebSocketResponse,
    payload: dict,
    state: dict,
    config: AgentConfig,
) -> None:
    """Обрабатывает command.dispatch: accepted → result/failed."""
    command_id = payload.get("command_id")
    if not isinstance(command_id, str):
        return

    await ws.send_json(
        _envelope(
            "command.accepted",
            {"command_id": command_id, "accepted_at": _now()},
        )
    )

    result, error = _execute_command(
        str(payload.get("command_name", "")),
        payload.get("parameters") or {},
        config,
        state,
    )

    if error is not None:
        await ws.send_json(
            _envelope(
                "command.failed",
                {"command_id": command_id, "error": error},
            )
        )
        return

    await ws.send_json(
        _envelope(
            "command.result",
            {
                "command_id": command_id,
                "completed_at": _now(),
                "result": result,
            },
        )
    )