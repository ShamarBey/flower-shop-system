"""Интерфейсы репозиториев. Сервисы зависят от них, а не от PostgreSQL.

Каждый метод либо возвращает доменные модели, либо поднимает доменные ошибки
(NotFoundError, AlreadyExistsError, ConflictError, InvalidInputError).
Ошибки драйвера наружу не выходят.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from flower_shop.domain.models import (
    BouquetDraft,
    Category,
    DraftItem,
    Order,
    OrderStatus,
    Product,
    ProductType,
    Role,
    StockBalance,
    StockLine,
    StockMovement,
    User,
)

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20


def clamp_page(limit: int, offset: int) -> tuple[int, int]:
    """Ограничивает размер страницы, чтобы клиент не выгрузил всю таблицу."""
    if limit <= 0 or limit > MAX_PAGE_SIZE:
        limit = DEFAULT_PAGE_SIZE
    return limit, max(offset, 0)


class UserRepository(Protocol):
    def create(self, user: User) -> User: ...
    def get_by_id(self, user_id: UUID) -> User: ...
    def get_by_email(self, email: str) -> User: ...
    def list(self, limit: int, offset: int) -> list[User]: ...
    def set_roles(self, user_id: UUID, roles: tuple[Role, ...]) -> User: ...
    def delete(self, user_id: UUID) -> None: ...


class CategoryRepository(Protocol):
    def list(self) -> list[Category]: ...


class ProductRepository(Protocol):
    def create(self, product: Product) -> Product: ...
    def get_by_id(self, product_id: UUID) -> Product: ...
    def list(
        self,
        limit: int,
        offset: int,
        *,
        category_id: UUID | None = None,
        product_type: ProductType | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[Product], int]: ...
    def update(self, product: Product) -> Product: ...
    def delete(self, product_id: UUID) -> None: ...


class DraftRepository(Protocol):
    def create(self, draft: BouquetDraft) -> BouquetDraft: ...
    def get_by_id(self, draft_id: UUID) -> BouquetDraft: ...
    def list_by_customer(self, customer_id: UUID) -> list[BouquetDraft]: ...
    def add_item(self, draft_id: UUID, product_id: UUID, quantity: Decimal) -> DraftItem: ...
    def update_item(self, draft_id: UUID, item_id: UUID, quantity: Decimal) -> None: ...
    def remove_item(self, draft_id: UUID, item_id: UUID) -> None: ...


class OrderRepository(Protocol):
    def create(self, order: Order) -> Order: ...
    def get_by_id(self, order_id: UUID) -> Order: ...
    def get_for_update(self, order_id: UUID) -> Order: ...
    def list(
        self,
        limit: int,
        offset: int,
        *,
        customer_id: UUID | None = None,
        status: OrderStatus | None = None,
    ) -> tuple[list[Order], int]: ...
    def update_status(self, order_id: UUID, status: OrderStatus) -> None: ...
    def add_status_history(
        self,
        order_id: UUID,
        from_status: OrderStatus | None,
        to_status: OrderStatus,
        changed_by: UUID,
        comment: str | None,
    ) -> None: ...


class StockRepository(Protocol):
    def default_warehouse_id(self) -> UUID: ...
    def list_balances(
        self,
        *,
        warehouse_id: UUID | None = None,
        product_id: UUID | None = None,
        only_available: bool = False,
    ) -> list[StockBalance]: ...
    def reserve(
        self,
        order_id: UUID,
        warehouse_id: UUID,
        lines: list[StockLine],
        expires_at: datetime,
        actor_id: UUID,
    ) -> None: ...
    def release(self, order_id: UUID, actor_id: UUID, reason: str) -> None: ...
    def consume(self, order_id: UUID, actor_id: UUID) -> None: ...
    def apply_movement(self, movement: StockMovement) -> StockMovement: ...


class UnitOfWork(Protocol):
    """Граница транзакции: все репозитории внутри работают в одной транзакции.

    Выход без исключения фиксирует изменения (COMMIT), с исключением — отменяет (ROLLBACK).
    """

    users: UserRepository
    categories: CategoryRepository
    products: ProductRepository
    drafts: DraftRepository
    orders: OrderRepository
    stock: StockRepository

    def __enter__(self) -> Self: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


__all__ = [
    "CategoryRepository",
    "DraftRepository",
    "OrderRepository",
    "ProductRepository",
    "StockRepository",
    "UnitOfWork",
    "UserRepository",
    "clamp_page",
]
