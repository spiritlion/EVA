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
2. После одобрения узла администратором задайте `EVA_NODE_ID` и перезапустите агент.
3. При наличии `node_id` агент отправляет capabilities, затем — телеметрию (циклически).

Настройки через переменные окружения:

| Переменная | Значение по умолчанию | Описание |
|---|---|---|
| `EVA_CORE_URL` | `http://127.0.0.1:8080` | Адрес EVA-Core |
| `EVA_AGENT_ID` | (пусто → по hostname) | Идентификатор агента (UUID) |
| `EVA_NODE_ID` | (пусто) | `node_id` узла после одобрения |
| `EVA_PLATFORM` | `windows` | Платформа устройства |
| `EVA_AGENT_VERSION` | `0.1.0` | Версия агента |
| `EVA_TELEMETRY_INTERVAL` | `10` | Интервал отправки телеметрии, сек |
| `EVA_TELEMETRY_ONCE` | `false` | Отправить одну телеметрию и выйти |

## Тесты

```bash
.venv/Scripts/python -m unittest discover -s tests -v
```

## Статус разработки

Реализованы: каркас, регистрация, сбор и отправка capabilities, периодическая телеметрия. Ожидает реализации: подтверждение регистрации (Core), авторизация, WebSocket-соединение, приём команд, heartbeat, авто-переподключение.