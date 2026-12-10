"""DTO запросов и ответов каталога, конструктора и заказов.

Доменные модели наружу не отдаются: ответы собираются функциями from_domain.
Деньги и количества в JSON — числа.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    PlainSerializer,
    StringConstraints,
    ValidationInfo,
    field_validator,
)

from flower_shop.domain.models import (
    BouquetDraft,
    Category,
    FulfillmentType,
    MovementType,
    Order,
    OrderStatus,
    Product,
    ProductType,
    Role,
    StockBalance,
    StockMovement,
    User,
    primary_role,
)
from flower_shop.service.drafts import DraftCheck
from flower_shop.service.orders import OrderPage

Number = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]

# Правила не слабее ограничений БД из ЛР5: NUMERIC(12,2) для денег, NUMERIC(10,3) для количеств.
Price = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=3)]
Text = Annotated[str, Field(min_length=1)]


class RequestModel(BaseModel):
    """Строгий разбор тела: неизвестные поля запрещены (защита от массового присваивания)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProductRequest(RequestModel):
    category_id: UUID
    sku: Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")]
    name: Annotated[str, Field(min_length=1, max_length=255)]
    product_type: ProductType
    unit: Annotated[str, Field(min_length=1, max_length=20)]
    price: Price
    min_quantity: Quantity = Decimal("1")
    max_quantity: Quantity | None = None
    is_active: bool = True

    @field_validator("max_quantity")
    @classmethod
    def max_not_less_than_min(cls, value: Decimal | None, info: ValidationInfo) -> Decimal | None:
        """Связь двух полей: максимум не меньше минимума (CHECK chk_products_quantity_range)."""
        minimum = info.data.get("min_quantity")
        if value is not None and minimum is not None and value < minimum:
            raise ValueError("must be greater than or equal to min_quantity")
        return value


class ProductResponse(BaseModel):
    id: UUID
    category_id: UUID
    sku: str
    name: str
    product_type: ProductType
    unit: str
    price: Number
    min_quantity: Number
    max_quantity: Number | None
    is_active: bool
    created_at: datetime

    @classmethod
    def from_domain(cls, p: Product) -> "ProductResponse":
        return cls(
            id=p.id, category_id=p.category_id, sku=p.sku, name=p.name,
            product_type=p.product_type, unit=p.unit, price=p.price,
            min_quantity=p.min_quantity, max_quantity=p.max_quantity,
            is_active=p.is_active, created_at=p.created_at,
        )


class ProductListResponse(BaseModel):
    items: list[ProductResponse]
    limit: int
    offset: int
    total: int


class CategoryResponse(BaseModel):
    id: UUID
    name: str

    @classmethod
    def from_domain(cls, c: Category) -> "CategoryResponse":
        return cls(id=c.id, name=c.name)


class DraftCreateRequest(RequestModel):
    name: Annotated[str, Field(min_length=1, max_length=255)] | None = None


class DraftItemRequest(RequestModel):
    product_id: UUID
    quantity: Quantity


class DraftItemQuantityRequest(RequestModel):
    quantity: Quantity


class DraftItemResponse(BaseModel):
    id: UUID
    product_id: UUID
    product_name: str
    quantity: Number
    unit_price: Number
    line_total: Number


class DraftResponse(BaseModel):
    id: UUID
    name: str | None
    items: list[DraftItemResponse]
    total_price: Number
    is_valid: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, d: BouquetDraft, is_valid: bool) -> "DraftResponse":
        return cls(
            id=d.id, name=d.name, total_price=d.total_price, is_valid=is_valid,
            created_at=d.created_at, updated_at=d.updated_at,
            items=[
                DraftItemResponse(
                    id=i.id, product_id=i.product.id, product_name=i.product.name,
                    quantity=i.quantity, unit_price=i.product.price, line_total=i.line_total,
                )
                for i in d.items
            ],
        )


class DraftValidationResponse(BaseModel):
    valid: bool
    total_price: Number
    errors: list[str]
    warnings: list[str]
    unavailable_product_ids: list[UUID]

    @classmethod
    def from_domain(cls, c: DraftCheck) -> "DraftValidationResponse":
        return cls(
            valid=c.valid, total_price=c.total_price, errors=c.errors,
            warnings=c.warnings, unavailable_product_ids=c.unavailable_product_ids,
        )


class OrderCreateRequest(RequestModel):
    draft_id: UUID
    fulfillment_type: FulfillmentType
    scheduled_at: AwareDatetime  # время обязательно с часовым поясом
    delivery_address: Annotated[str, Field(max_length=500)] | None = Field(default=None, validate_default=True)
    comment: Annotated[str, Field(max_length=1000)] | None = None

    @field_validator("delivery_address")
    @classmethod
    def address_required_for_delivery(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Связь двух полей: для DELIVERY нужен непустой адрес (CHECK chk_orders_delivery_address)."""
        if info.data.get("fulfillment_type") is FulfillmentType.DELIVERY and not value:
            raise ValueError("is required when fulfillment_type is DELIVERY")
        return value


class CancelOrderRequest(RequestModel):
    reason: Annotated[str, Field(max_length=255)] | None = None  # stock_movements.reason VARCHAR(255)


class OrderItemResponse(BaseModel):
    id: UUID
    product_id: UUID
    product_name: str
    unit_price: Number
    quantity: Number
    line_total: Number


class OrderResponse(BaseModel):
    id: UUID
    number: str
    status: OrderStatus
    fulfillment_type: FulfillmentType
    delivery_address: str | None
    scheduled_at: datetime | None
    items: list[OrderItemResponse]
    subtotal: Number
    delivery_fee: Number
    total: Number
    created_at: datetime

    @classmethod
    def from_domain(cls, o: Order) -> "OrderResponse":
        return cls(
            id=o.id, number=o.number, status=o.status, fulfillment_type=o.fulfillment_type,
            delivery_address=o.delivery_address, scheduled_at=o.scheduled_at,
            subtotal=o.subtotal, delivery_fee=o.delivery_fee, total=o.total, created_at=o.created_at,
            items=[
                OrderItemResponse(
                    id=i.id, product_id=i.product_id, product_name=i.product_name,
                    unit_price=i.unit_price, quantity=i.quantity, line_total=i.line_total,
                )
                for i in o.items
            ],
        )


class OrderListResponse(BaseModel):
    items: list[OrderResponse]
    limit: int
    offset: int
    total: int

    @classmethod
    def from_domain(cls, page: OrderPage) -> "OrderListResponse":
        return cls(
            items=[OrderResponse.from_domain(o) for o in page.items],
            limit=page.limit, offset=page.offset, total=page.total,
        )


class OrderStatusUpdateRequest(RequestModel):
    # NEW и CANCELLED не задаются вручную: заказ создается в NEW, отмена — POST /cancellations.
    status: Literal["CONFIRMED", "NEEDS_APPROVAL", "ASSEMBLING", "READY", "COMPLETED"]
    comment: Annotated[str, Field(max_length=1000)] | None = None


# --- Аутентификация (ЛР9) ---

# Пароль не обрезается по краям (пробелы — часть пароля). bcrypt учитывает только 72 байта,
# поэтому длиннее запрещено и в символах, и в байтах UTF-8.
# repr=False: значение пароля не попадает в журнал даже при выводе модели.
Password = Annotated[str, StringConstraints(strip_whitespace=False, min_length=8, max_length=72), Field(repr=False)]
Email = Annotated[EmailStr, Field(max_length=255)]


def password_fits_bcrypt(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("must be at most 72 bytes in UTF-8")
    return value


class RegisterRequest(RequestModel):
    email: Email
    password: Password
    full_name: Annotated[str, Field(min_length=2, max_length=255)]
    phone: Annotated[str, Field(min_length=10, max_length=30, pattern=r"^\+?[0-9][0-9 ()-]+$")]

    _password_bytes = field_validator("password")(password_fits_bcrypt)


class LoginRequest(RequestModel):
    email: Email
    password: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=72), Field(repr=False)]


class UserResponse(BaseModel):
    """Без password и password_hash: эти поля в DTO ответа отсутствуют."""

    id: UUID
    email: str
    full_name: str
    phone: str | None
    role: Role
    roles: list[Role]
    created_at: datetime | None

    @classmethod
    def from_domain(cls, u: User) -> "UserResponse":
        return cls(
            id=u.id, email=u.email, full_name=u.full_name, phone=u.phone,
            role=primary_role(u.roles), roles=list(u.roles), created_at=u.created_at,
        )


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserResponse


# --- Склад ---

class StockBalanceResponse(BaseModel):
    warehouse_id: UUID
    product_id: UUID
    on_hand: Number
    reserved: Number
    available: Number

    @classmethod
    def from_domain(cls, b: StockBalance) -> "StockBalanceResponse":
        return cls(warehouse_id=b.warehouse_id, product_id=b.product_id,
                   on_hand=b.on_hand, reserved=b.reserved, available=b.available)


class StockMovementRequest(RequestModel):
    warehouse_id: UUID
    product_id: UUID
    movement_type: Literal["RECEIPT", "WRITE_OFF"]
    quantity: Quantity
    reason: Annotated[str, Field(min_length=1, max_length=255)]
    order_id: UUID | None = None


class StockMovementResponse(BaseModel):
    id: UUID
    warehouse_id: UUID
    product_id: UUID
    movement_type: MovementType
    quantity: Number
    reason: str
    order_id: UUID | None
    created_by: UUID
    created_at: datetime

    @classmethod
    def from_domain(cls, m: StockMovement) -> "StockMovementResponse":
        return cls(
            id=m.id, warehouse_id=m.warehouse_id, product_id=m.product_id, movement_type=m.movement_type,
            quantity=m.quantity, reason=m.reason, order_id=m.order_id,
            created_by=m.created_by, created_at=m.created_at,
        )
