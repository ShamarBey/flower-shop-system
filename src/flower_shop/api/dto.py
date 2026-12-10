"""DTO запросов и ответов каталога, конструктора и заказов.

Доменные модели наружу не отдаются: ответы собираются функциями from_domain.
Деньги и количества в JSON — числа.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, PlainSerializer

from flower_shop.domain.models import (
    BouquetDraft,
    Category,
    FulfillmentType,
    Order,
    OrderStatus,
    Product,
    ProductType,
)
from flower_shop.service.drafts import DraftCheck

Number = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class ProductRequest(BaseModel):
    category_id: UUID
    sku: str
    name: str
    product_type: ProductType
    unit: str
    price: Decimal
    min_quantity: Decimal = Decimal("1")
    max_quantity: Decimal | None = None
    is_active: bool = True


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


class DraftCreateRequest(BaseModel):
    name: str | None = None


class DraftItemRequest(BaseModel):
    product_id: UUID
    quantity: Decimal


class DraftItemQuantityRequest(BaseModel):
    quantity: Decimal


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


class OrderCreateRequest(BaseModel):
    draft_id: UUID
    fulfillment_type: FulfillmentType
    scheduled_at: datetime
    delivery_address: str | None = None
    comment: str | None = None


class CancelOrderRequest(BaseModel):
    reason: str | None = None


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
