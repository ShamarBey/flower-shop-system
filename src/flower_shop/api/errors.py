"""Единственное место, где ошибки предметной области превращаются в коды HTTP."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from flower_shop.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    DomainError,
    InvalidInputError,
    NotFoundError,
)

STATUS_BY_ERROR: dict[type[DomainError], int] = {
    InvalidInputError: 400,
    NotFoundError: 404,
    AlreadyExistsError: 409,
    ConflictError: 409,
}


async def domain_error_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    status = next((code for kind, code in STATUS_BY_ERROR.items() if isinstance(error, kind)), 500)
    return JSONResponse(status_code=status, content={"error": error.message})


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error_handler)
