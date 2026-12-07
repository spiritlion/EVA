# EVA-Agent

Программный представитель устройства в распределённой системе EVA.

EVA-Agent устанавливается на каждое подключаемое устройство и выступает посредником между EVA-Core и аппаратными возможностями устройства. Core не знает внутренних особенностей железа — он общается с ним через единый интерфейс агента.

## Возможности (реализовано)

- **Формирование запроса регистрации** по контракту `registration/request`.
- **Отправка регистрации на Core** (`POST /api/v1/nodes/registration-requests`).
- **Сбор возможностей устройства** (static inventory): платформа, CPU, память, диски — `metrics.py`.
- **Отправка capabilities** (`PUT /api/v1/nodes/{node_id}/capabilities`).
- **Сбор телеметрии**: загрузка CPU, температура (если ОС отдаёт), память, свободное место на дисках.
- **Периодическая отправка телеметрии** (`POST /api/v1/nodes/{node_id}/telemetry`) с растущим `sequence_number`.
- **WebSocket-соединение** с Core (`/ws/v1`): handshake с токеном, ответы на heartbeat, приём событий с `event.ack` и запрос пропущенных через `event.replay`.
- **Выполнение команд** из белого списка (`ping`, `get_telemetry`) с отчётом `command.accepted`/`result`/`failed`.

## Структура

```
EVA-Agent/
├── pyproject.toml
├── src/eva_agent/
│   ├── main.py     # точка входа: регистрация и цикл телеметрии
│   ├── config.py   # настройки (адрес Core, идентификация, интервалы)
│   ├── client.py   # HTTP-клиент Core (регистрация, capabilities, telemetry)
│   └── metrics.py  # сбор capabilities и telemetry (psutil)
└── tests/test_metrics.py  # валидация метрик по контрактам
```

## Требования

- Python 3.13+
- Зависимости: `aiohttp`, `psutil`; для тестов — `jsonschema`.

## Установка

```bash
# в каталоге EVA-Agent
python -m venv .venv
.venv/Scripts/pip install -e ".[test]"
```

## Запуск

```bash
.venv/Scripts/python -m eva_agent.main
```

Поток работы:

1. Если `EVA_NODE_ID` не задан — агент отправляет запрос регистрации; Core отвечает `pending_approval` без `node_id`.
2. При `EVA_WAIT_FOR_APPROVAL=true` (по умолчанию) агент опрашивает статус до одобрения или отклонения.
3. После одобрения администратором агент автоматически получает `node_id` и bearer-токен.
4. Затем отправляет capabilities и телеметрию с заголовком `Authorization` (циклически).

`EVA_NODE_ID` можно задать заранее, чтобы пропустить регистрацию.

Настройки через переменные окружения:

| Переменная | Значение по умолчанию | Описание |
|---|---|---|
| `EVA_CORE_URL` | `http://127.0.0.1:8080` | Адрес EVA-Core |
| `EVA_AGENT_ID` | (пусто → по hostname) | Идентификатор агента (UUID) |
| `EVA_NODE_ID` | (пусто) | `node_id` узла после одобрения |
| `EVA_AGENT_TOKEN` | (пусто) | Bearer-токен (выдаётся при одобрении; можно задать заранее) |
| `EVA_PLATFORM` | `windows` | Платформа устройства |
| `EVA_AGENT_VERSION` | `0.1.0` | Версия агента |
| `EVA_TELEMETRY_INTERVAL` | `10` | Интервал отправки телеметрии, сек |
| `EVA_TELEMETRY_ONCE` | `false` | Отправить одну телеметрию и выйти |
| `EVA_WAIT_FOR_APPROVAL` | `true` | Ждать подтверждения регистрации |
| `EVA_REGISTRATION_POLL_INTERVAL` | `5` | Интервал опроса статуса регистрации, сек |
| `EVA_WS_RECONNECT` | `true` | Автоматически переподключать WebSocket |
| `EVA_WS_RECONNECT_MIN` | `1` | Минимальная задержка переподключения, сек |
| `EVA_WS_RECONNECT_MAX` | `60` | Максимальная задержка переподключения, сек |

## Тесты

```bash
.venv/Scripts/python -m unittest discover -s tests -v
```

## Статус разработки

Реализованы: каркас, регистрация с ожиданием одобрения, получение токена, сбор и отправка capabilities, периодическая телеметрия, WebSocket-соединение, heartbeat, события, авто-переподключение и выполнение команд из белого списка.