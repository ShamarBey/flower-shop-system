"""Конструктор букета: черновики клиента и их состав."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from flower_shop.domain.errors import ConflictError, InvalidInputError, NotFoundError
from flower_shop.domain.models import Actor, BouquetDraft, Product, ProductType
from flower_shop.service.common import UnitOfWorkFactory


@dataclass(slots=True)
class DraftCheck:
    valid: bool
    total_price: Decimal
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unavailable_product_ids: list[UUID] = field(default_factory=list)


def check_quantity(product: Product, quantity: Decimal) -> None:
    if not product.accepts_quantity(quantity):
        upper = f"..{product.max_quantity}" if product.max_quantity is not None else " and more"
        raise InvalidInputError(
            f"quantity of {product.name} must be {product.min_quantity}{upper}"
        )


def check_draft(draft: BouquetDraft, available: dict[UUID, Decimal]) -> DraftCheck:
    """Правила состава: не пусто, есть цветок, товары активны, количества в пределах, хватает остатка."""
    result = DraftCheck(valid=True, total_price=draft.total_price)
    if not draft.items:
        result.errors.append("bouquet is empty")
    if draft.items and not any(i.product.product_type is ProductType.FLOWER for i in draft.items):
        result.errors.append("bouquet must contain at least one flower")
    for item in draft.items:
        product = item.product
        if not product.is_active:
            result.errors.append(f"{product.name} is no longer available")
            result.unavailable_product_ids.append(product.id)
        elif not product.accepts_quantity(item.quantity):
            result.errors.append(f"quantity of {product.name} is out of allowed range")
        elif available.get(product.id, Decimal("0")) < item.quantity:
            result.warnings.append(f"not enough {product.name} in stock right now")
            result.unavailable_product_ids.append(product.id)
    result.valid = not result.errors
    return result


class DraftService:
    def __init__(self, uow: UnitOfWorkFactory) -> None:
        self._uow = uow

    def create(self, actor: Actor, name: str | None) -> BouquetDraft:
        with self._uow() as uow:
            return uow.drafts.create(BouquetDraft(customer_id=actor.user_id, name=name))

    def list(self, actor: Actor) -> list[BouquetDraft]:
        with self._uow() as uow:
            return uow.drafts.list_by_customer(actor.user_id)

    def get(self, actor: Actor, draft_id: UUID) -> BouquetDraft:
        with self._uow() as uow:
            return self._own_draft(uow, actor, draft_id)

    def add_item(self, actor: Actor, draft_id: UUID, product_id: UUID, quantity: Decimal) -> BouquetDraft:
        with self._uow() as uow:
            self._own_draft(uow, actor, draft_id)
            product = uow.products.get_by_id(product_id)
            if not product.is_active:
                raise ConflictError(f"product {product.name} is not available")
            check_quantity(product, quantity)
            uow.drafts.add_item(draft_id, product_id, quantity)  # дубликат → AlreadyExistsError
            return uow.drafts.get_by_id(draft_id)

    def update_item(self, actor: Actor, draft_id: UUID, item_id: UUID, quantity: Decimal) -> BouquetDraft:
        with self._uow() as uow:
            draft = self._own_draft(uow, actor, draft_id)
            item = draft.item(item_id)
            if item is None:
                raise NotFoundError(f"item {item_id} not found in draft {draft_id}")
            check_quantity(item.product, quantity)
            uow.drafts.update_item(draft_id, item_id, quantity)
            return uow.drafts.get_by_id(draft_id)

    def remove_item(self, actor: Actor, draft_id: UUID, item_id: UUID) -> None:
        with self._uow() as uow:
            self._own_draft(uow, actor, draft_id)
            uow.drafts.remove_item(draft_id, item_id)

    def validate(self, actor: Actor, draft_id: UUID) -> DraftCheck:
        with self._uow() as uow:
            draft = self._own_draft(uow, actor, draft_id)
            warehouse = uow.stock.default_warehouse_id()
            available = {
                b.product_id: b.available for b in uow.stock.list_balances(warehouse_id=warehouse)
            }
        return check_draft(draft, available)

    @staticmethod
    def _own_draft(uow, actor: Actor, draft_id: UUID) -> BouquetDraft:
        draft = uow.drafts.get_by_id(draft_id)
        # Чужой черновик неотличим от отсутствующего: его существование не раскрывается.
        if draft.customer_id != actor.user_id:
            raise NotFoundError(f"bouquet draft {draft_id} not found")
        return draft
