# Фаза 2 — EVA-Core

Цель: работающий центральный компонент с управлением устройствами, API и хранением состояния.

## Статус: 🟡 частично

## Что сделано

- HTTP-сервер на aiohttp.
- Эндпоинты регистрации и узлов:
  - `POST /api/v1/nodes/registration-requests`
  - `GET  /api/v1/nodes/registration-requests/{request_id}`
  - `POST /api/v1/nodes/registration-requests/{request_id}/approve`
  - `POST /api/v1/nodes/registration-requests/{request_id}/reject`
  - `GET  /api/v1/nodes/{node_id}`
  - `PUT  /api/v1/nodes/{node_id}/capabilities`
  - `POST /api/v1/nodes/{node_id}/telemetry`
- Валидация всех входящих данных по JSON Schema-контрактам.
- In-memory хранилище кластера (`src/eva/storage.py`).
- **Подтверждение регистрации администратором**: approve выдаёт `node_id`, reject фиксирует причину; повторное решение → 409.
- **Аутентификация агентов**: bearer-токен выдаётся при одобрении и возвращается в ответе регистрации; `capabilities` и `telemetry` требуют `Authorization` (401/403).
- **WebSocket-канал** `/ws/v1`: handshake с `credentials`, `accepted`/`rejected`, heartbeat `ping`/`pong`.
- **Команды узла**: `POST /nodes/{id}/commands` → `command.dispatch` по WS, ожидание `result`/`failed` (502/503/504).
- Узел создаётся при первом отчёте capabilities после одобрения.
- Swagger UI на `/swagger` (OpenAPI 3.0).

Детали: [`EVA-Core/README.md`](../../EVA-Core/README.md).

## Открытые задачи

| Задача | Приоритет | Статус |
|---|---|---|
| Постоянное хранилище (вместо in-memory) | P2 | ⬜ |
| Резервный Core + защита от split-brain | P3 | ⬜ |

## Проверка

```bash
# в EVA-Core
.venv/Scripts/python -m unittest discover -s tests -v
```