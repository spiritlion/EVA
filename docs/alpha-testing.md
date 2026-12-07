# Alpha-тестирование на реальном оборудовании

Релиз: **v0.1.0-alpha.1**. Цель — проверить регистрацию, телеметрию и команды
между EVA-Core и агентами на разных машинах.

> **Alpha.** Не для продакшена: нет TLS, состояние в памяти, команды ограничены
> белым списком. Запускайте только в доверенной локальной сети.

## 1. Требования

- Две и более машины в одной сети.
- Python 3.13+ (проверено на 3.14).
- Свободный порт `8080` на машине Core.
- Копия репозитория (тег `v0.1.0-alpha.1`) на обеих машинах: Core читает контракты
  из соседнего каталога `EVA-Contracts`.

## 2. Core (машина A)

```bash
cd EVA/EVA-Core
python -m venv .venv
.venv/Scripts/pip install -e .
EVA_HOST=0.0.0.0 .venv/Scripts/python -m eva.main
```

Linux/macOS — те же команды с `.venv/bin/...`.

`EVA_HOST=0.0.0.0` обязателен, иначе Core слушает только `127.0.0.1` и недоступен из сети.

Проверка: откройте `http://<ip-core>:8080/swagger`.

## 3. Agent (машина B)

```bash
cd EVA/EVA-Agent
python -m venv .venv
.venv/Scripts/pip install -e .
EVA_CORE_URL=http://<ip-core>:8080 .venv/Scripts/python -m eva_agent.main
```

Агент напечатает `request_id` и подсказку, как одобрить узел.

## 4. Одобрение

На машине Core (или с любой машины, где доступен API):

```bash
curl -X POST http://<ip-core>:8080/api/v1/nodes/registration-requests/<request_id>/approve
```

Ответ содержит `node_id` и `bearer_token`. Агент получит их автоматически при
следующем опросе статуса и продолжит работу.

## 5. Что должно произойти

- В консоли Core: `pending registration`, затем приём capabilities и телеметрии.
- В консоли агента: `capabilities отправлены`, `telemetry #N отправлена`,
  `WebSocket подключён (node_id …)`.
- В Swagger: `GET /api/v1/nodes/{node_id}` возвращает узел с capabilities и telemetry.

## 6. Проверка команды

```bash
curl -X POST http://<ip-core>:8080/api/v1/nodes/<node_id>/commands \
  -H "Content-Type: application/json" \
  -d "{\"contract_version\":\"1.0.0\",\"command_name\":\"ping\",\"parameters\":{},\"timeout_seconds\":5}"
```

Ожидаемо: `200`, `result.message = "pong"`.

`get_telemetry` вместо `ping` вернёт снимок метрик узла.

## 7. Ограничения alpha

- **Нет TLS**: HTTP/WS без шифрования — только доверенная сеть.
- **Состояние в памяти**: перезапуск Core теряет узлы и токены; агент нужно
  одобрить повторно (он сам перезарегистрируется и напечатает новый `request_id`).
- **Нет админ-UI**: approve/reject — через HTTP API.
- **Команды**: только `ping` и `get_telemetry`.
- **Один Core** без резервирования.

## 8. Диагностика

| Симптом | Вероятная причина |
|---|---|
| Агент не подключается | неверный `EVA_CORE_URL`, firewall или Core слушает `127.0.0.1` |
| `401 AUTH_INVALID` | токен не выдан или устарел после перезапуска Core |
| `404 NOT_FOUND` | неверный `node_id` или узел ещё не прислал capabilities |
| `503 UNAVAILABLE` | узел не подключён по WebSocket |
| `504 COMMAND_TIMEOUT` | агент не ответил за `timeout_seconds` |

На Windows при первом запуске Core разрешите доступ к порту 8080 в брандмауэре.

## 9. Как сообщить о проблеме

Создайте Issue по шаблону **Bug report**: компонент, версия (`0.1.0a1`), ОС,
шаги воспроизведения, вывод Core и агента.