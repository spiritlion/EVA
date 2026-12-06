"""Хранилище состояния кластера в памяти EVA-Core."""

from __future__ import annotations

from collections.abc import Iterator
from threading import Lock


class Registry:
    """In-memory хранилище состояния кластера.

    Хранит регистрационные запросы, одобренные узлы и их состояние.
    Потокобезопасно (Lock). Данные живут только в памяти — при
    перезапуске Core состояние сбрасывается. Объём небольшой, подходит
    для стартовой версии без внешней БД.
    """

    def __init__(self) -> None:
        self._requests: dict[str, dict] = {}
        self._request_payloads: dict[str, dict] = {}
        self._approved: dict[str, dict] = {}
        self._tokens: dict[str, dict] = {}
        self._nodes: dict[str, dict] = {}
        self._lock = Lock()

    def put_request(
        self,
        request_id: str,
        response: dict,
        payload: dict | None = None,
    ) -> None:
        """Сохраняет ответ регистрации (и, если передан, исходный запрос)."""
        with self._lock:
            self._requests[request_id] = response
            if payload is not None:
                self._request_payloads[request_id] = payload

    def get_request(self, request_id: str) -> dict | None:
        """Возвращает сохранённый ответ регистрации или None."""
        with self._lock:
            return self._requests.get(request_id)

    def get_request_payload(self, request_id: str) -> dict | None:
        """Возвращает исходный запрос регистрации или None."""
        with self._lock:
            return self._request_payloads.get(request_id)

    def iter_requests(self) -> Iterator[dict]:
        """Перечисляет все сохранённые ответы регистрации."""
        with self._lock:
            return iter(list(self._requests.values()))

    def mark_approved(
        self,
        node_id: str,
        agent_id: str,
        node_name: str,
    ) -> None:
        """Запоминает одобренный узел до прихода его capabilities."""
        with self._lock:
            self._approved[node_id] = {
                "agent_id": agent_id,
                "node_name": node_name,
            }

    def get_approved(self, node_id: str) -> dict | None:
        """Возвращает данные одобренного узла или None."""
        with self._lock:
            return self._approved.get(node_id)

    def register_token(
        self,
        token: str,
        agent_id: str,
        node_id: str,
    ) -> None:
        """Привязывает bearer-токен к агенту и узлу."""
        with self._lock:
            self._tokens[token] = {
                "agent_id": agent_id,
                "node_id": node_id,
            }

    def get_token_owner(self, token: str) -> dict | None:
        """Возвращает владельца токена (agent_id, node_id) или None."""
        with self._lock:
            return self._tokens.get(token)

    def put_node(self, node: dict) -> None:
        """Сохраняет или обновляет информацию об узле по node_id."""
        with self._lock:
            self._nodes[node["node_id"]] = node

    def get_node(self, node_id: str) -> dict | None:
        """Возвращает информацию об узле или None."""
        with self._lock:
            return self._nodes.get(node_id)

    def iter_nodes(self) -> Iterator[dict]:
        """Перечисляет все зарегистрированные узлы."""
        with self._lock:
            return iter(list(self._nodes.values()))