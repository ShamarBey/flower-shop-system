"""Централизованная обработка ошибок и идентификатор запроса.

Обработчики HTTP только поднимают исключения. Здесь, в одном месте, выбирается
код состояния, формируется ответ единого формата и делается запись в журнал:

{"error": {"code", "message", "details": [{"field", "issue"}], "requestId", "timestamp"}}
"""

from datetime import UTC, datetime
from http import HTTPStatus
import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from flower_shop.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    DomainError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    UnauthorizedError,
)
from flower_shop.request_context import request_id_var

logger = logging.getLogger("flower_shop.errors")

REQUEST_ID_HEADER = "X-Request-ID"

# Доменная ошибка → (HTTP-статус, машиночитаемый код)
DOMAIN_ERRORS: list[tuple[type[DomainError], int, str]] = [
    (InvalidInputError, 400, "INVALID_INPUT"),
    (UnauthorizedError, 401, "UNAUTHORIZED"),
    (ForbiddenError, 403, "FORBIDDEN"),
    (NotFoundError, 404, "NOT_FOUND"),
    (AlreadyExistsError, 409, "CONFLICT"),
    (ConflictError, 409, "CONFLICT"),
]

# Ошибки разбора тела: синтаксис JSON, неизвестное поле, неверный тип значения.
MALFORMED_TYPES = {"json_invalid", "extra_forbidden", "model_attributes_type", "dict_type"}


def error_response(
    status: int, code: str, message: str, details: list[dict[str, str]] | None = None
) -> JSONResponse:
    """Ответ единого формата; для 401 добавляется WWW-Authenticate: Bearer (RFC 6750)."""
    request_id = request_id_var.get()
    body = {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "requestId": request_id,
            "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    }
    headers = {REQUEST_ID_HEADER: request_id}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(status_code=status, content=body, headers=headers)


def field_name(location: tuple[Any, ...]) -> str:
    parts = [str(part) for part in location[1:]] if location and location[0] in {"body", "query", "path", "header"} else [str(p) for p in location]
    return ".".join(parts) or str(location[0] if location else "request")


def describe_field(error: dict[str, Any]) -> str:
    if error["type"] == "json_invalid":
        return "body"
    return field_name(tuple(error["loc"]))


def describe_issue(error: dict[str, Any]) -> str:
    if error["type"] == "extra_forbidden":
        return "unknown field"
    return str(error["msg"]).removeprefix("Value error, ")


def is_malformed(error: dict[str, Any]) -> bool:
    if not error["loc"] or error["loc"][0] != "body":
        return False
    kind = error["type"]
    return kind in MALFORMED_TYPES or kind.endswith("_type") or kind.endswith("_parsing")


async def validation_error_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    errors = list(error.errors())
    details = [{"field": describe_field(e), "issue": describe_issue(e)} for e in errors]
    if any(is_malformed(e) for e in errors):
        malformed = [d for d, e in zip(details, errors, strict=True) if is_malformed(e)]
        return error_response(400, "MALFORMED_JSON", "request body is not valid JSON for this operation", malformed)
    return error_response(400, "VALIDATION_ERROR", "request validation failed", details)


async def domain_error_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    for kind, status, code in DOMAIN_ERRORS:
        if isinstance(error, kind):
            return error_response(status, code, error.message)
    return await unhandled_error(error)


async def http_error_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, StarletteHTTPException)
    status = HTTPStatus(error.status_code)
    if status == HTTPStatus.NOT_FOUND:
        return error_response(404, "NOT_FOUND", "resource not found")
    return error_response(status.value, status.name, str(error.detail))


async def unhandled_error(error: BaseException) -> JSONResponse:
    # Полный текст и стек — только в журнал; клиент получает общее сообщение и requestId.
    logger.error("Unhandled error: %s", error, exc_info=error)
    return error_response(500, "INTERNAL_ERROR", "internal server error")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        """Выполняется до обработчика: присваивает идентификатор и перехватывает непредвиденные ошибки."""
        request_id = str(uuid4())
        token = request_id_var.set(request_id)
        try:
            try:
                response = await call_next(request)
            except Exception as error:  # noqa: BLE001 - любая непредвиденная ошибка → 500
                response = await unhandled_error(error)
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            request_id_var.reset(token)
