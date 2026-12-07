# EVA HTTP API — Version 1

## 1. General Information

- Protocol: HTTP/1.1
- Data format: JSON
- API prefix: `/api/v1`
- Content-Type: `application/json`
- Character encoding: UTF-8

## 2. Node Registration

### Submit Registration Request

`POST /api/v1/nodes/registration-requests`

Назначение: Agent отправляет запрос на регистрацию нового устройства.

Request: `node-registration-request.schema.json`

Response: `node-registration-response.schema.json`

Possible statuses:
- `pending_approval`
- `approved`
- `rejected`

### Get Registration Status

`GET /api/v1/nodes/registration-requests/{request_id}`

Назначение: Agent проверяет состояние своего запроса.

Response: `node-registration-response.schema.json`

## 3. Registration Decision (Admin)

### Approve Registration

`POST /api/v1/nodes/registration-requests/{request_id}/approve`

Назначение: администратор одобряет запрос; Core выдаёт `node_id`.

Response: `node-registration-response.schema.json` (status `approved`, `node_id`, `bearer_token`)

### Reject Registration

`POST /api/v1/nodes/registration-requests/{request_id}/reject`

Назначение: администратор отклоняет запрос.

Body (опционально): `{ "reason": "..." }`

Response: `node-registration-response.schema.json` (status `rejected`, `reason`)

Повторное решение по уже обработанному запросу возвращает `409 ALREADY_DECIDED`.

## 4. Node Management

### Get Node Information

`GET /api/v1/nodes/{node_id}`

Назначение: получить информацию о зарегистрированном узле.

### Submit Node Capabilities

`PUT /api/v1/nodes/{node_id}/capabilities`

Назначение: передать или обновить инвентаризацию оборудования.

Требует `Authorization: Bearer <token>` (токен выдан при одобрении узла).

### Submit Node Telemetry

`POST /api/v1/nodes/{node_id}/telemetry`

Назначение: передать динамические показатели состояния устройства.

Требует `Authorization: Bearer <token>`.

### Execute Node Command

`POST /api/v1/nodes/{node_id}/commands`

Назначение: выполнить разрешённую команду на подключённом узле.
Core отправляет `command.dispatch` по WebSocket и ждёт `command.result`/`command.failed`.

Request: `node-command-request.schema.json`
Response: `node-command-response.schema.json`

Разрешённые команды (v1): `ping`, `get_telemetry`.

Коды ошибок:

- `404 NOT_FOUND` — узел не найден;
- `502 COMMAND_FAILED` — команда завершилась ошибкой;
- `503 UNAVAILABLE` — узел не подключён по WebSocket;
- `504 COMMAND_TIMEOUT` — истёк таймаут.

## 5. Event Communication

### Get Events

`GET /api/v1/events`

Назначение: получить события кластера с возможностью последующей пагинации.

## 6. Error Handling

Все ошибки API используют общий формат: `schemas/v1/common/error.schema.json`.

Поля:

- `code` — машиночитаемый код в UPPER_SNAKE_CASE;
- `message` — человекочитаемое описание;
- `retryable` — можно ли повторить запрос без изменений;
- `details` — необязательные структурированные детали (например, список ошибок валидации).

### 6.1. Коды ошибок

| HTTP | `code` | Значение | `retryable` |
|---|---|---|---|
| `400` | `INVALID_JSON` | Тело запроса не является валидным JSON | `false` |
| `400` | `VALIDATION_ERROR` | Тело не соответствует контракту (`details.errors`) | `false` |
| `401` | `AUTH_INVALID` | Учётные данные отсутствуют или недействительны | `false` |
| `403` | `FORBIDDEN` | Недостаточно прав для операции | `false` |
| `404` | `NOT_FOUND` | Запрашиваемый ресурс не найден | `false` |
| `409` | `ALREADY_DECIDED` | Конфликт состояния (например, повторное решение по регистрации) | `false` |
| `422` | `UNPROCESSABLE` | Данные синтаксически верны, но семантически неприемлемы | `false` |
| `429` | `RATE_LIMITED` | Превышен лимит запросов | `true` |
| `500` | `INTERNAL_ERROR` | Внутренняя ошибка компонента | `true` |
| `503` | `UNAVAILABLE` | Компонент временно недоступен | `true` |

Правила:

- Один HTTP-статус может сопровождаться разными `code` (например, `400`).
- `retryable=true` означает, что повтор запроса без изменений допустим (обычно с задержкой).
- Неизвестные коды допустимы для совместимости вперёд: клиент ориентируется на HTTP-статус и `retryable`, а `code` использует для специфичной реакции.

## 7. Reliability

- Повторные запросы регистрации не должны создавать дубликаты.
- Повторная отправка телеметрии должна корректно обрабатываться.
- Порядок сообщений должен учитываться там, где он имеет значение.
- Временная недоступность Core не должна приводить к потере всей локальной информации Agent.

## 8. Security

- Все удалённые соединения должны использовать TLS.
- Каждый Agent должен иметь собственную идентичность.
- Неавторизованные устройства не должны получать доступ к управляющим операциям.
- Механизм аутентификации и выдачи ключей определяется отдельной спецификацией.

## 9. Compatibility

- API использует независимое версионирование.
- Несовместимые изменения требуют новой версии API.
- Core должен корректно обрабатывать неподдерживаемые версии контрактов.
