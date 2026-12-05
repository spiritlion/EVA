# EVA-Contracts

Общий протокол взаимодействия между компонентами EVA: единый «язык», на котором общаются EVA-Core и EVA-Agent.

Здесь описаны форматы сообщений, схемы валидации, версионирование и спецификации транспортов. Реализация живёт в `EVA-Core` и `EVA-Agent`; этот проект — источник истины по контрактам.

## Документы

| Документ | Назначение |
|---|---|
| [`CONTRACTS.md`](CONTRACTS.md) | Каталог контрактов со статусами и приоритетами |
| [`EVENT_TYPES.md`](EVENT_TYPES.md) | Реестр типов событий (`event_type`) |
| [`VERSIONING.md`](VERSIONING.md) | Политика версионирования (SemVer, независимые версии) |
| [`AUTH.md`](AUTH.md) | Аутентификация агентов, оборот ключей |
| [`protocols/http/v1/README.md`](protocols/http/v1/README.md) | HTTP API v1 (регистрация, решение админа, узлы, события) |
| [`protocols/websocket/v1/README.md`](protocols/websocket/v1/README.md) | WebSocket-протокол v1 (соединение, команды, события, heartbeat) |

## Структура

```
EVA-Contracts/
├── schemas/v1/       # JSON Schema контракты (node, common, websocket, security)
├── events/v1/        # общая оболочка событий
├── examples/v1/      # примеры сообщений для каждой схемы
├── protocols/        # описания транспортов HTTP и WebSocket
├── tools/            # скрипты валидации схем, ссылок и примеров
├── CONTRACTS.md
├── EVENT_TYPES.md
├── VERSIONING.md
└── AUTH.md
```

## Принципы

- **JSON Schema Draft 2020-12** для всех структур.
- **Независимое версионирование** контрактов по Semantic Versioning.
- **HTTP** — запросы и ответы; **WebSocket** — события и обновления.
- Все компоненты обмениваются сообщениями строго определённого формата.
- Любое изменение контракта проходит валидацию и, при несовместимости, требует новой MAJOR-версии.

## Валидация

```bash
# в каталоге EVA-Contracts, через .venv
python tools/validate_schemas.py
python tools/validate_examples.py
python tools/validate_refs.py
```

## Требования

- Python 3.13+
- `jsonschema[format]` (см. `tools/requirements.txt`)

## Быстрый старт

```bash
python -m venv .venv
.venv/Scripts/pip install -r tools/requirements.txt
```

Затем запустите валидаторы из раздела «Валидация».