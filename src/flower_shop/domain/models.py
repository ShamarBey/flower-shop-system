"""Доменные модели. Поля соответствуют столбцам таблиц из миграции ЛР5.

Деньги и количества — Decimal: float дает ошибки округления.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from uuid import UUID

MONEY = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(MONEY, rounding=ROUND_HALF_UP)


class Role(StrEnum):
    CUSTOMER = "CUSTOMER"
    MANAGER = "MANAGER"
    STOCKKEEPER = "STOCKKEEPER"
    FLORIST = "FLORIST"
    ADMIN = "ADMIN"


class ProductType(StrEnum):
    FLOWER = "FLOWER"
    PACKAGING = "PACKAGING"
    DECOR = "DECOR"
    SERVICE = "SERVICE"


class OrderStatus(StrEnum):
    NEW = "NEW"
    CONFIRMED = "CONFIRMED"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"
    ASSEMBLING = "ASSEMBLING"
    READY = "READY"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class FulfillmentType(StrEnum):
    DELIVERY = "DELIVERY"
    PICKUP = "PICKUP"


class MovementType(StrEnum):
    RECEIPT = "RECEIPT"
    RESERVATION = "RESERVATION"
    RELEASE = "RELEASE"
    WRITE_OFF = "WRITE_OFF"
    SALE = "SALE"
    ADJUSTMENT = "ADJUSTMENT"
    TRANSFER = "TRANSFER"


@dataclass(slots=True)
class User:
    email: str
    password_hash: str = field(repr=False)  # никогда не отдается клиенту и не пишется в журнал
    full_name: str
    phone: str | None = None
    roles: tuple[Role, ...] = (Role.CUSTOMER,)
    is_active: bool = True
    id: UUID | None = None
    created_at: datetime | None = None

    def has_any_role(self, *roles: Role) -> bool:
        return any(role in self.roles for role in roles)


@dataclass(frozen=True, slots=True)
class Category:
    id: UUID
    name: str


@dataclass(slots=True)
class Product:
    category_id: UUID
    sku: str
    name: str
    product_type: ProductType
    unit: str
    price: Decimal
    min_quantity: Decimal = Decimal("1")
    max_quantity: Decimal | None = None
    is_active: bool = True
    id: UUID | None = None
    created_at: datetime | None = None

    def accepts_quantity(self, quantity: Decimal) -> bool:
        if quantity < self.min_quantity:
            return False
        return self.max_quantity is None or quantity <= self.max_quantity


@dataclass(slots=True)
class DraftItem:
    product: Product
    quantity: Decimal
    id: UUID | None = None

    @property
    def line_total(self) -> Decimal:
        return money(self.product.price * self.quantity)


@dataclass(slots=True)
class BouquetDraft:
    customer_id: UUID
    name: str | None = None
    items: list[DraftItem] = field(default_factory=list)
    id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def total_price(self) -> Decimal:
        return money(sum((item.line_total for item in self.items), Decimal("0")))

    def item(self, item_id: UUID) -> DraftItem | None:
        return next((item for item in self.items if item.id == item_id), None)


@dataclass(slots=True)
class OrderItem:
    product_id: UUID
    product_name: str
    unit_price: Decimal
    quantity: Decimal
    id: UUID | None = None

    @property
    def line_total(self) -> Decimal:
        return money(self.unit_price * self.quantity)


@dataclass(slots=True)
class Order:
    customer_id: UUID
    fulfillment_type: FulfillmentType
    items: list[OrderItem]
    status: OrderStatus = OrderStatus.NEW
    delivery_address: str | None = None
    scheduled_at: datetime | None = None
    delivery_fee: Decimal = Decimal("0.00")
    number: str | None = None
    id: UUID | None = None
    created_at: datetime | None = None

    @property
    def subtotal(self) -> Decimal:
        return money(sum((item.line_total for item in self.items), Decimal("0")))

    @property
    def total(self) -> Decimal:
        return money(self.subtotal + self.delivery_fee)

    def with_status(self, status: OrderStatus) -> "Order":
        return replace(self, status=status)


@dataclass(frozen=True, slots=True)
class StockLine:
    """Строка резерва или списания: товар и количество."""

    product_id: UUID
    quantity: Decimal


@dataclass(frozen=True, slots=True)
class StockBalance:
    warehouse_id: UUID
    product_id: UUID
    on_hand: Decimal
    reserved: Decimal
    updated_at: datetime | None = None

    @property
    def available(self) -> Decimal:
        return self.on_hand - self.reserved


@dataclass(slots=True)
class StockMovement:
    warehouse_id: UUID
    product_id: UUID
    movement_type: MovementType
    quantity: Decimal
    reason: str
    created_by: UUID
    order_id: UUID | None = None
    id: UUID | None = None
    created_at: datetime | None = None


STAFF_ROLES = (Role.MANAGER, Role.ADMIN)
# Порядок старшинства: основная роль пользователя — первая из его ролей в этом списке.
ROLE_PRIORITY = (Role.ADMIN, Role.MANAGER, Role.STOCKKEEPER, Role.FLORIST, Role.CUSTOMER)


def primary_role(roles: tuple[Role, ...]) -> Role:
    return next((role for role in ROLE_PRIORITY if role in roles), Role.CUSTOMER)


@dataclass(frozen=True, slots=True)
class Actor:
    """Кто выполняет операцию. Сервис получает его как значение, а не из HTTP."""

    user_id: UUID
    roles: tuple[Role, ...] = (Role.CUSTOMER,)

    def has_any_role(self, *roles: Role) -> bool:
        return any(role in self.roles for role in roles)

    @property
    def is_staff(self) -> bool:
        return self.has_any_role(*STAFF_ROLES)

    @property
    def role(self) -> Role:
        return primary_role(self.roles)
