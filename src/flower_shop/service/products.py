"""Каталог товаров: полный CRUD. Правил немного, сервис почти передает вызовы репозиторию."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from flower_shop.domain.errors import InvalidInputError
from flower_shop.domain.models import Category, Product, ProductType
from flower_shop.repository.interfaces import clamp_page
from flower_shop.service.common import UnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class ProductData:
    """Полное описание товара для создания и замены (PUT)."""

    category_id: UUID
    sku: str
    name: str
    product_type: ProductType
    unit: str
    price: Decimal
    min_quantity: Decimal = Decimal("1")
    max_quantity: Decimal | None = None
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class ProductPage:
    items: list[Product]
    limit: int
    offset: int
    total: int


class ProductService:
    def __init__(self, uow: UnitOfWorkFactory) -> None:
        self._uow = uow

    def create(self, data: ProductData) -> Product:
        product = self._build(data)
        with self._uow() as uow:
            return uow.products.create(product)

    def get(self, product_id: UUID) -> Product:
        with self._uow() as uow:
            return uow.products.get_by_id(product_id)

    def list(
        self,
        limit: int,
        offset: int,
        *,
        category_id: UUID | None = None,
        product_type: ProductType | None = None,
        is_active: bool | None = True,
    ) -> ProductPage:
        limit, offset = clamp_page(limit, offset)
        with self._uow() as uow:
            items, total = uow.products.list(
                limit, offset, category_id=category_id, product_type=product_type, is_active=is_active
            )
        return ProductPage(items=items, limit=limit, offset=offset, total=total)

    def replace(self, product_id: UUID, data: ProductData) -> Product:
        product = self._build(data)
        product.id = product_id
        with self._uow() as uow:
            return uow.products.update(product)

    def delete(self, product_id: UUID) -> None:
        # Товар из заказов, черновиков или остатков удалить нельзя: репозиторий
        # вернет ConflictError. Такой товар архивируют через is_active=false.
        with self._uow() as uow:
            uow.products.delete(product_id)

    def categories(self) -> list[Category]:
        with self._uow() as uow:
            return uow.categories.list()

    @staticmethod
    def _build(data: ProductData) -> Product:
        if data.max_quantity is not None and data.max_quantity < data.min_quantity:
            raise InvalidInputError("max_quantity must be greater than or equal to min_quantity")
        return Product(
            category_id=data.category_id,
            sku=data.sku.strip().upper(),
            name=data.name.strip(),
            product_type=data.product_type,
            unit=data.unit.strip(),
            price=data.price,
            min_quantity=data.min_quantity,
            max_quantity=data.max_quantity,
            is_active=data.is_active,
        )
