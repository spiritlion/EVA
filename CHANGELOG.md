# Changelog

Все заметные изменения EVA. Версии — SemVer; для pre-release используется PEP 440.

## [0.1.0a1] — 2026-12-07

Первый alpha-релиз: проверка связки Core ↔ Agent на реальном оборудовании.

### EVA-Contracts

- Протокол v1: регистрация, capabilities, telemetry, команды, ошибки.
- WebSocket: соединение (`hello`/`accepted`/`rejected`/`close`), команды (`dispatch`/`accepted`/`result`/`failed`), события (`publish`/`ack`/`replay`), heartbeat (`ping`/`pong`).
- `agent-credentials` и обязательные `credentials` в `connection.hello` (bearer).
- Реестр типов событий, политика версионирования, таблица HTTP-статусов и кодов ошибок.
- Инструменты валидации схем, ссылок и примеров (в CI).

### EVA-Core

- HTTP API: регистрация узла, approve/reject, информация об узле, capabilities, telemetry, команды.
- Bearer-токен: выдача при одобрении; `capabilities` и `telemetry` защищены (401/403).
- In-memory хранилище кластера и токенов.
- WebSocket `/ws/v1`: handshake с credentials, heartbeat, шина событий с журналом и `event.replay`.
- Диспетчеризация команд `POST /nodes/{id}/commands`.
- Swagger UI `/swagger`; конфигурация `eva.toml` с приоритетом переменных окружения.

### EVA-Agent

- Регистрация с ожиданием одобрения, автоматическое получение `node_id` и токена.
- Сбор capabilities и телеметрии (CPU, память, диски) через `psutil`.
- WebSocket: handshake, heartbeat, события (`ack`/`replay`), авто-переподключение с backoff.
- Выполнение команд из белого списка: `ping`, `get_telemetry`.

### Инфраструктура

- CI (GitHub Actions): валидация контрактов, тесты Core/Agent, интеграционные тесты.
- Шаблоны Issue/PR, `CONTRIBUTING.md`, `ROADMAP.md` и планы по фазам.

### Известные ограничения

- Нет TLS — только доверенная локальная сеть.
- Состояние Core в памяти: перезапуск теряет узлы и токены.
- Нет административного веб-интерфейса (approve через HTTP API).
- Команды ограничены белым списком; произвольное исполнение не поддерживается.
- Один экземпляр Core, без резервирования.