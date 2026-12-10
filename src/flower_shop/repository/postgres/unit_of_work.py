"""Unit of Work: одна транзакция PostgreSQL и репозитории, привязанные к ней.

Сервис определяет границы бизнес-операции:

    with uow_factory() as uow:
        order = uow.orders.create(order)
        uow.stock.reserve(...)

Выход без исключения — COMMIT, исключение — ROLLBACK, соединение возвращается в пул.
"""

from contextlib import AbstractContextManager
from types import TracebackType
from typing import Self

import psycopg
from psycopg_pool import ConnectionPool

from flower_shop.repository.postgres.drafts import PostgresDraftRepository
from flower_shop.repository.postgres.orders import PostgresOrderRepository
from flower_shop.repository.postgres.products import (
    PostgresCategoryRepository,
    PostgresProductRepository,
)
from flower_shop.repository.postgres.stock import PostgresStockRepository
from flower_shop.repository.postgres.users import PostgresUserRepository


class PostgresUnitOfWork:
    users: PostgresUserRepository
    categories: PostgresCategoryRepository
    products: PostgresProductRepository
    drafts: PostgresDraftRepository
    orders: PostgresOrderRepository
    stock: PostgresStockRepository

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool
        self._context: AbstractContextManager[psycopg.Connection] | None = None

    def __enter__(self) -> Self:
        self._context = self._pool.connection()
        connection = self._context.__enter__()
        self.users = PostgresUserRepository(connection)
        self.categories = PostgresCategoryRepository(connection)
        self.products = PostgresProductRepository(connection)
        self.drafts = PostgresDraftRepository(connection)
        self.orders = PostgresOrderRepository(connection)
        self.stock = PostgresStockRepository(connection)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        assert self._context is not None
        # Контекст пула сам выполняет COMMIT или ROLLBACK и возвращает соединение.
        self._context.__exit__(exc_type, exc, traceback)
        self._context = None


class PostgresUnitOfWorkFactory:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def __call__(self) -> PostgresUnitOfWork:
        return PostgresUnitOfWork(self._pool)
