"""Общий код репозиториев PostgreSQL: выполнение запросов и преобразование ошибок.

Все запросы параметризованы: текст SQL и значения передаются в СУБД раздельно
(плейсхолдеры %(name)s psycopg — это не форматирование строк Python).
"""

from collections.abc import Mapping
from typing import Any, NoReturn

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from flower_shop.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
)

Row = dict[str, Any]
Params = Mapping[str, Any] | None


class DatabaseError(RuntimeError):
    """Прочие ошибки СУБД (сеть, таймаут). Исходная ошибка сохраняется в __cause__."""


def raise_mapped(error: psycopg.Error) -> NoReturn:
    """SQLSTATE → доменная ошибка. HTTP-статус выбирает уже транспортный слой."""
    constraint = getattr(error.diag, "constraint_name", None) or "constraint"
    if isinstance(error, errors.UniqueViolation):  # 23505
        raise AlreadyExistsError(f"record already exists ({constraint})") from error
    if isinstance(error, errors.ForeignKeyViolation):  # 23503
        raise ConflictError(f"operation violates a relation ({constraint})") from error
    if isinstance(error, (errors.CheckViolation, errors.NotNullViolation)):  # 23514, 23502
        raise InvalidInputError(f"value violates a database rule ({constraint})") from error
    if isinstance(error, (errors.InvalidTextRepresentation, errors.NumericValueOutOfRange)):  # 22P02, 22003
        raise InvalidInputError("invalid value format") from error
    raise DatabaseError(f"database error: {type(error).__name__}") from error


def fetch_one(connection: psycopg.Connection, query: str, params: Params = None) -> Row | None:
    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(query, params)
            return cursor.fetchone()
    except psycopg.Error as error:
        raise_mapped(error)


def fetch_required(
    connection: psycopg.Connection, query: str, params: Params, not_found: str
) -> Row:
    row = fetch_one(connection, query, params)
    if row is None:
        raise NotFoundError(not_found)
    return row


def fetch_all(connection: psycopg.Connection, query: str, params: Params = None) -> list[Row]:
    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(query, params)
            return cursor.fetchall()
    except psycopg.Error as error:
        raise_mapped(error)


def execute(connection: psycopg.Connection, query: str, params: Params = None) -> int:
    """Выполняет INSERT/UPDATE/DELETE и возвращает число затронутых строк."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(query, params)
            return cursor.rowcount
    except psycopg.Error as error:
        raise_mapped(error)
