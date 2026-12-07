"""HTTP-маршруты управления узлами EVA-Core."""

from __future__ import annotations

import asyncio
import secrets
import uuid
from pathlib import Path

from aiohttp import web
from aiohttp_swagger3 import SwaggerDocs

from eva.app import CONFIG_KEY, REGISTRY_KEY
from eva.routes.ws import (
    COMMAND_BROKER_KEY,
    EVENT_BUS_KEY,
    send_message,
)
from eva.validation import validate_json


def add_node_routes(app: SwaggerDocs) -> None:
    """Регистрирует маршруты узлов в приложении."""
    app.add_post(
        "/api/v1/nodes/registration-requests",
        handle_registration_request,
    )
    app.add_get(
        "/api/v1/nodes/registration-requests/{request_id}",
        handle_registration_status,
    )
    app.add_post(
        "/api/v1/nodes/registration-requests/{request_id}/approve",
        handle_registration_approve,
    )
    app.add_post(
        "/api/v1/nodes/registration-requests/{request_id}/reject",
        handle_registration_reject,
    )
    app.add_get(
        "/api/v1/nodes/{node_id}",
        handle_node_info,
    )
    app.add_put(
        "/api/v1/nodes/{node_id}/capabilities",
        handle_node_capabilities,
    )
    app.add_post(
        "/api/v1/nodes/{node_id}/telemetry",
        handle_node_telemetry,
    )
    app.add_post(
        "/api/v1/nodes/{node_id}/commands",
        handle_node_command,
    )


async def handle_registration_request(request: web.Request) -> web.StreamResponse:
    """Обрабатывает запрос на регистрацию нового узла.

    ---
    tags: [nodes]
    summary: Отправить запрос на регистрацию узла
    requestBody:
      required: true
      content:
        application/json:
          schema:
            $ref: '#/components/schemas/RegistrationRequest'
    responses:
      '202':
        description: Регистрация принята, ожидает подтверждения
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/RegistrationResponse'
      '400':
        description: Некорректный запрос
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    config = request.app[CONFIG_KEY]

    try:
        payload = await request.json()
    except Exception:
        return web.json_response(
            {
                "contract_version": "1.0.0",
                "code": "INVALID_JSON",
                "message": "Request body is not valid JSON.",
                "retryable": False,
                "occurred_at": _now(),
            },
            status=400,
        )

    errors = validate_json(
        payload,
        config.registration_request_schema_path,
    )

    if errors:
        return web.json_response(
            {
                "contract_version": "1.0.0",
                "code": "VALIDATION_ERROR",
                "message": "Registration request does not match the contract.",
                "retryable": False,
                "occurred_at": _now(),
                "details": {"errors": errors},
            },
            status=400,
        )

    response = _registration_response(payload)

    request.app[REGISTRY_KEY].put_request(
        payload["request_id"],
        response,
        payload,
    )

    print(
        "EVA-Core: pending registration — "
        f"request_id={payload['request_id']}, "
        f"node_name={payload['node_name']}, "
        f"agent_id={payload['agent_id']}"
    )

    return web.json_response(response, status=202)


async def handle_registration_status(
    request: web.Request,
) -> web.StreamResponse:
    """Возвращает статус запроса на регистрацию узла.

    ---
    tags: [nodes]
    summary: Получить статус запроса на регистрацию узла
    parameters:
      - name: request_id
        in: path
        required: true
        schema:
          type: string
          format: uuid
    responses:
      '200':
        description: Информация о запросе регистрации
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/RegistrationResponse'
      '404':
        description: Запрос не найден
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    request_id = request.match_info["request_id"]
    entry = request.app[REGISTRY_KEY].get_request(request_id)

    if entry is None:
        return web.json_response(
            {
                "contract_version": "1.0.0",
                "code": "NOT_FOUND",
                "message": "Registration request not found.",
                "retryable": False,
                "occurred_at": _now(),
            },
            status=404,
        )

    return web.json_response(entry, status=200)


async def handle_registration_approve(
    request: web.Request,
) -> web.StreamResponse:
    """Одобряет запрос на регистрацию узла.

    ---
    tags: [admin]
    summary: Одобрить запрос на регистрацию узла
    parameters:
      - name: request_id
        in: path
        required: true
        schema:
          type: string
          format: uuid
    responses:
      '200':
        description: Узел одобрен, выдан node_id
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/RegistrationResponse'
      '404':
        description: Запрос не найден
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '409':
        description: Запрос уже обработан
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    return await _decide_registration(request, approve=True)


async def handle_registration_reject(
    request: web.Request,
) -> web.StreamResponse:
    """Отклоняет запрос на регистрацию узла.

    ---
    tags: [admin]
    summary: Отклонить запрос на регистрацию узла
    parameters:
      - name: request_id
        in: path
        required: true
        schema:
          type: string
          format: uuid
    requestBody:
      required: false
      content:
        application/json:
          schema:
            type: object
            properties:
              reason:
                type: string
                maxLength: 512
    responses:
      '200':
        description: Запрос отклонён
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/RegistrationResponse'
      '404':
        description: Запрос не найден
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '409':
        description: Запрос уже обработан
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    return await _decide_registration(request, approve=False)


async def _decide_registration(
    request: web.Request,
    *,
    approve: bool,
) -> web.StreamResponse:
    """Применяет решение администратора к запросу регистрации."""
    request_id = request.match_info["request_id"]
    registry = request.app[REGISTRY_KEY]
    current = registry.get_request(request_id)

    if current is None:
        return _error_response(
            "NOT_FOUND", "Registration request not found.", 404
        )
    if current.get("status") != "pending_approval":
        return _error_response(
            "ALREADY_DECIDED",
            "Registration request has already been decided.",
            409,
        )

    payload = registry.get_request_payload(request_id) or {}
    updated = dict(current)
    updated["issued_at"] = _now()

    if approve:
        node_id = str(uuid.uuid4())
        token = secrets.token_urlsafe(32)
        updated["status"] = "approved"
        updated["node_id"] = node_id
        updated["bearer_token"] = token
        updated.pop("reason", None)
        registry.mark_approved(
            node_id,
            updated["agent_id"],
            payload.get("node_name", "unknown"),
        )
        registry.register_token(token, updated["agent_id"], node_id)
    else:
        updated["status"] = "rejected"
        updated["reason"] = await _reject_reason(request)
        updated.pop("node_id", None)

    registry.put_request(request_id, updated, payload)
    return web.json_response(updated, status=200)


async def _reject_reason(request: web.Request) -> str:
    """Извлекает причину отказа из тела (опционально)."""
    default = "Rejected by administrator"
    try:
        body = await request.json()
    except Exception:
        return default
    if isinstance(body, dict):
        reason = body.get("reason")
        if isinstance(reason, str) and reason.strip():
            return reason.strip()[:512]
    return default


def _authorize_node(
    request: web.Request,
    node_id: str,
) -> web.StreamResponse | None:
    """Проверяет bearer-токен и право агента управлять узлом.

    Возвращает готовый ответ с ошибкой (401/403) или None, если доступ разрешён.
    """
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return _error_response(
            "AUTH_INVALID", "Missing bearer token.", 401
        )

    token = header[len("Bearer "):].strip()
    if not token:
        return _error_response(
            "AUTH_INVALID", "Missing bearer token.", 401
        )

    owner = request.app[REGISTRY_KEY].get_token_owner(token)
    if owner is None:
        return _error_response(
            "AUTH_INVALID", "Invalid bearer token.", 401
        )

    if owner["node_id"] != node_id:
        return _error_response(
            "FORBIDDEN",
            "Token does not grant access to this node.",
            403,
        )

    return None


async def handle_node_info(request: web.Request) -> web.StreamResponse:
    """Возвращает информацию о зарегистрированном узле.

    ---
    tags: [nodes]
    summary: Получить информацию об узле
    parameters:
      - name: node_id
        in: path
        required: true
        schema:
          type: string
          format: uuid
    responses:
      '200':
        description: Информация об узле
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/NodeInfo'
      '404':
        description: Узел не найден
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    node_id = request.match_info["node_id"]
    node = request.app[REGISTRY_KEY].get_node(node_id)

    if node is None:
        return _error_response("NOT_FOUND", "Node not found.", 404)

    return web.json_response(node, status=200)


async def _handle_body_submission(
    request: web.Request,
    schema_path: Path,
) -> tuple[dict | None, web.StreamResponse | None]:
    """Извлекает и валидирует тело запроса узла.

    Возвращает (payload, None) либо (None, готовый ответ с ошибкой).
    """
    try:
        payload = await request.json()
    except Exception:
        return None, _error_response(
            "INVALID_JSON", "Request body is not valid JSON.", 400
        )

    errors = validate_json(payload, schema_path)
    if errors:
        return None, _error_response(
            "VALIDATION_ERROR",
            "Body does not match the contract.",
            400,
            details={"errors": errors},
        )
    return payload, None


async def handle_node_capabilities(request: web.Request) -> web.StreamResponse:
    """Принимает и обновляет возможности (capabilities) узла.

    ---
    tags: [nodes]
    summary: Передать или обновить возможности узла
    parameters:
      - name: node_id
        in: path
        required: true
        schema:
          type: string
          format: uuid
    requestBody:
      required: true
      content:
        application/json:
          schema:
            $ref: '#/components/schemas/Capabilities'
    security:
      - bearerAuth: []
    responses:
      '204':
        description: Возможности приняты
      '400':
        description: Некорректные данные
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '401':
        description: Отсутствует или недействителен токен
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '403':
        description: Токен не даёт доступа к этому узлу
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '404':
        description: Узел не найден
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    node_id = request.match_info["node_id"]
    auth_error = _authorize_node(request, node_id)
    if auth_error is not None:
        return auth_error

    registry = request.app[REGISTRY_KEY]
    node = registry.get_node(node_id)

    if node is None:
        approved = registry.get_approved(node_id)
        if approved is None:
            return _error_response("NOT_FOUND", "Node not found.", 404)
        node = {
            "contract_version": "1.0.0",
            "node_id": node_id,
            "agent_id": approved["agent_id"],
            "node_name": approved.get("node_name", "unknown"),
            "status": "online",
            "registered_at": _now(),
        }

    body, error = await _handle_body_submission(
        request,
        request.app[CONFIG_KEY].capabilities_schema_path,
    )
    if error is not None:
        return error

    node = dict(node)
    node["capabilities"] = body
    node["last_seen_at"] = _now()
    registry.put_node(node)
    return web.Response(status=204)


async def handle_node_telemetry(request: web.Request) -> web.StreamResponse:
    """Принимает телеметрию узла.

    ---
    tags: [nodes]
    summary: Передать динамические показатели узла
    parameters:
      - name: node_id
        in: path
        required: true
        schema:
          type: string
          format: uuid
    requestBody:
      required: true
      content:
        application/json:
          schema:
            $ref: '#/components/schemas/Telemetry'
    security:
      - bearerAuth: []
    responses:
      '204':
        description: Телеметрия принята
      '400':
        description: Некорректные данные
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '401':
        description: Отсутствует или недействителен токен
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '403':
        description: Токен не даёт доступа к этому узлу
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '404':
        description: Узел не найден
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    node_id = request.match_info["node_id"]
    auth_error = _authorize_node(request, node_id)
    if auth_error is not None:
        return auth_error

    registry = request.app[REGISTRY_KEY]
    node = registry.get_node(node_id)

    if node is None:
        return _error_response("NOT_FOUND", "Node not found.", 404)

    body, error = await _handle_body_submission(
        request,
        request.app[CONFIG_KEY].telemetry_schema_path,
    )
    if error is not None:
        return error

    node = dict(node)
    node["telemetry"] = body
    node["last_seen_at"] = _now()
    registry.put_node(node)
    return web.Response(status=204)


async def handle_node_command(request: web.Request) -> web.StreamResponse:
    """Выполняет разрешённую команду на подключённом узле.

    ---
    tags: [nodes]
    summary: Выполнить команду на узле
    parameters:
      - name: node_id
        in: path
        required: true
        schema:
          type: string
          format: uuid
    requestBody:
      required: true
      content:
        application/json:
          schema:
            $ref: '#/components/schemas/CommandRequest'
    responses:
      '200':
        description: Команда выполнена
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/CommandResponse'
      '404':
        description: Узел не найден
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '502':
        description: Команда завершилась ошибкой
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '503':
        description: Узел не подключён
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
      '504':
        description: Истёк таймаут команды
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ErrorResponse'
    """
    config = request.app[CONFIG_KEY]
    node_id = request.match_info["node_id"]

    if request.app[REGISTRY_KEY].get_node(node_id) is None:
        return _error_response("NOT_FOUND", "Node not found.", 404)

    body, error = await _handle_body_submission(
        request,
        config.command_request_schema_path,
    )
    if error is not None:
        return error

    ws = request.app[EVENT_BUS_KEY].node_ws(node_id)
    if ws is None:
        return _error_response(
            "UNAVAILABLE", "Node is not connected.", 503
        )

    broker = request.app[COMMAND_BROKER_KEY]
    command_id = str(uuid.uuid4())
    future = broker.create(command_id)
    timeout = int(body["timeout_seconds"])

    sent = await send_message(
        ws,
        "command.dispatch",
        {
            "command_id": command_id,
            "command_name": body["command_name"],
            "parameters": body["parameters"],
            "timeout_seconds": timeout,
        },
    )
    if not sent:
        broker.cancel(command_id)
        return _error_response(
            "UNAVAILABLE", "Failed to send command.", 503
        )

    try:
        kind, payload = await asyncio.wait_for(
            future, timeout=timeout + 2
        )
    except asyncio.TimeoutError:
        broker.cancel(command_id)
        return _error_response(
            "COMMAND_TIMEOUT", "Command timed out.", 504
        )
    except asyncio.CancelledError:
        broker.cancel(command_id)
        raise

    if kind == "command.result":
        return web.json_response(
            {
                "contract_version": "1.0.0",
                "command_id": command_id,
                "completed_at": payload.get("completed_at", _now()),
                "result": payload.get("result") or {},
            },
            status=200,
        )

    error_body = payload.get("error") or {}
    return _error_response(
        "COMMAND_FAILED",
        str(error_body.get("message", "Command failed.")),
        502,
        details={"command_id": command_id, "error": error_body},
    )


def _now() -> str:
    """Возвращает текущее время в формате ISO 8601 (UTC)."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _error_response(
    code: str,
    message: str,
    status: int,
    details: dict | None = None,
) -> web.StreamResponse:
    """Формирует ответ в формате error.schema.json."""
    body: dict = {
        "contract_version": "1.0.0",
        "code": code,
        "message": message,
        "retryable": False,
        "occurred_at": _now(),
    }
    if details is not None:
        body["details"] = details
    return web.json_response(body, status=status)


def _registration_response(request_payload: dict) -> dict:
    """Формирует ответ на учётную запись узла.

    Пока узел переходит в статус pending_approval: регистрация
    требует ручного подтверждения администратором.
    """
    return {
        "contract_version": "1.0.0",
        "request_id": request_payload["request_id"],
        "agent_id": request_payload["agent_id"],
        "status": "pending_approval",
        # node_id не выдаётся до одобрения; issued_at — момент ответа.
        "issued_at": _now(),
    }