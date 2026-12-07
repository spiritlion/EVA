"""WebSocket-канал EVA-Core (v1).

Реализует соединение по контракту: hello с обязательными credentials,
accepted/rejected, heartbeat (ping/pong) и шину событий
(event.publish / event.ack / event.replay).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections import deque
from datetime import datetime, timezone

from aiohttp import WSMsgType, web

from eva.app import CONFIG_KEY, REGISTRY_KEY

PROTOCOL_VERSION = "1.0.0"
HELLO_TIMEOUT = 10.0
MAX_STORED_EVENTS = 1000


class EventBus:
    """In-memory шина событий: общая последовательность, журнал и подписчики."""

    def __init__(self, max_events: int = MAX_STORED_EVENTS) -> None:
        self._events: deque[dict] = deque(maxlen=max_events)
        self._sequence = 0
        self._clients: dict[str, web.WebSocketResponse] = {}
        self._client_nodes: dict[str, str] = {}
        self._nodes: dict[str, web.WebSocketResponse] = {}
        self._lock = asyncio.Lock()

    def register(
        self,
        client_id: str,
        ws: web.WebSocketResponse,
        node_id: str | None = None,
    ) -> None:
        self._clients[client_id] = ws
        if node_id:
            self._client_nodes[client_id] = node_id
            self._nodes[node_id] = ws

    def unregister(self, client_id: str) -> None:
        ws = self._clients.pop(client_id, None)
        node_id = self._client_nodes.pop(client_id, None)
        if node_id and self._nodes.get(node_id) is ws:
            self._nodes.pop(node_id, None)

    def node_ws(self, node_id: str) -> web.WebSocketResponse | None:
        """Возвращает активное соединение узла или None."""
        return self._nodes.get(node_id)

    async def publish(
        self,
        event: dict,
        exclude: str | None = None,
    ) -> dict:
        """Присваивает событию общий sequence_number и рассылает подписчикам."""
        async with self._lock:
            self._sequence += 1
            stored = dict(event)
            stored["sequence_number"] = self._sequence
            self._events.append(stored)
            targets = [
                ws
                for client_id, ws in self._clients.items()
                if client_id != exclude
            ]

        for ws in targets:
            await _safe_send(ws, "event.publish", {"event": stored})
        return stored

    def replay_after(self, after_sequence: int) -> list[dict]:
        """Возвращает события с sequence_number больше указанного."""
        return [
            event
            for event in self._events
            if event["sequence_number"] > after_sequence
        ]


EVENT_BUS_KEY: web.AppKey[EventBus] = web.AppKey("eva.events", EventBus)


class CommandBroker:
    """Ожидание ответов агента на command.dispatch."""

    def __init__(self) -> None:
        self._pending: dict[str, asyncio.Future] = {}

    def create(self, command_id: str) -> asyncio.Future:
        future = asyncio.get_running_loop().create_future()
        self._pending[command_id] = future
        return future

    def resolve(
        self,
        command_id: str,
        kind: str,
        payload: dict,
    ) -> None:
        future = self._pending.pop(command_id, None)
        if future is not None and not future.done():
            future.set_result((kind, payload))

    def cancel(self, command_id: str) -> None:
        future = self._pending.pop(command_id, None)
        if future is not None and not future.done():
            future.cancel()


COMMAND_BROKER_KEY: web.AppKey[CommandBroker] = web.AppKey(
    "eva.commands", CommandBroker
)


def add_ws_routes(app: web.Application) -> None:
    """Регистрирует WebSocket-маршрут /ws/v1, шину событий и брокер команд."""
    app[EVENT_BUS_KEY] = EventBus()
    app[COMMAND_BROKER_KEY] = CommandBroker()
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


async def send_message(
    ws: web.WebSocketResponse,
    message_type: str,
    payload: dict,
) -> bool:
    """Отправляет сообщение по контракту (обёртка над _safe_send)."""
    return await _safe_send(ws, message_type, payload)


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

    bus = request.app[EVENT_BUS_KEY]
    broker = request.app[COMMAND_BROKER_KEY]
    client_id = uuid.uuid4().hex
    bus.register(client_id, ws, owner["node_id"])

    ping_task = asyncio.create_task(_ping_loop(ws, interval))
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                await _handle_text(ws, msg.data, bus, broker, client_id)
            elif msg.type == WSMsgType.ERROR:
                break
    finally:
        bus.unregister(client_id)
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
    bus: EventBus,
    broker: CommandBroker,
    client_id: str,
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
    elif message_type == "event.publish":
        event = (data.get("payload") or {}).get("event")
        if not isinstance(event, dict) or not event.get("event_id"):
            return
        stored = await bus.publish(event, exclude=client_id)
        await _safe_send(
            ws,
            "event.ack",
            {
                "event_id": stored["event_id"],
                "sequence_number": stored["sequence_number"],
            },
        )
    elif message_type == "event.replay":
        payload = data.get("payload") or {}
        after = payload.get("after_sequence_number", 0)
        if not isinstance(after, int) or after < 0:
            after = 0
        for event in bus.replay_after(after):
            await _safe_send(ws, "event.publish", {"event": event})
    elif message_type in ("command.result", "command.failed"):
        payload = data.get("payload") or {}
        command_id = payload.get("command_id")
        if isinstance(command_id, str):
            broker.resolve(command_id, message_type, payload)
    elif message_type == "connection.close":
        await ws.close()