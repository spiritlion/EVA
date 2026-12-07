# Фаза 3 — EVA-Agent

Цель: работающий представитель устройства — подключение к Core, авторизация, телеметрия, приём команд.

## Статус: 🟡 частично (P1 сделано)

## Что сделано

- Пакет `eva_agent` (config, client, main, metrics).
- Формирование запроса регистрации по контракту.
- Отправка регистрации на Core (`POST /api/v1/nodes/registration-requests`).
- Связка Core↔Agent проверена локально (POST → 202, GET → 200).
- **Сбор реальной телеметрии** (CPU, память, диски) через `psutil` — `metrics.py`.
- **Отправка capabilities** на Core (`PUT .../capabilities`).
- **Периодическая отправка telemetry** (`POST .../telemetry`) с `sequence_number`.
- **WebSocket-соединение и аутентификация**: handshake с bearer-токеном, приём `accepted`/`rejected`.
- **Циклический heartbeat**: ответы `heartbeat.pong` на `heartbeat.ping` Core.
- **События**: приём `event.publish`, подтверждение `event.ack`, запрос пропущенных через `event.replay`.
- **Авто-переподключение** с экспоненциальным backoff; `event.replay` от последнего подтверждённого номера.
- Тесты валидации метрик по контрактам (8/8) и E2E-проверка агент → Core.

Детали: [`EVA-Agent/README.md`](../../EVA-Agent/README.md).

## Открытые задачи

| Задача | Приоритет | Статус |
|---|---|---|
| Приём и выполнение команд | P2 | ⬜ |

## Проверка

```bash
# в EVA-Agent
.venv/Scripts/python -m eva_agent.main
```