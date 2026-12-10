"""Склад: просмотр остатков и ручные движения (приход, списание)."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from flower_shop.domain.errors import InvalidInputError
from flower_shop.domain.models import Actor, MovementType, StockBalance, StockMovement
from flower_shop.service.common import UnitOfWorkFactory

# Резерв, освобождение и продажа выполняются только логикой заказа.
MANUAL_MOVEMENTS = {MovementType.RECEIPT, MovementType.WRITE_OFF}


@dataclass(frozen=True, slots=True)
class MovementData:
    warehouse_id: UUID
    product_id: UUID
    movement_type: MovementType
    quantity: Decimal
    reason: str
    order_id: UUID | None = None


class InventoryService:
    def __init__(self, uow: UnitOfWorkFactory) -> None:
        self._uow = uow

    def balances(
        self, *, warehouse_id: UUID | None = None, product_id: UUID | None = None, only_available: bool = False
    ) -> list[StockBalance]:
        with self._uow() as uow:
            return uow.stock.list_balances(
                warehouse_id=warehouse_id, product_id=product_id, only_available=only_available
            )

    def create_movement(self, actor: Actor, data: MovementData) -> StockMovement:
        if data.movement_type not in MANUAL_MOVEMENTS:
            raise InvalidInputError(f"movement type {data.movement_type} is managed by orders")
        with self._uow() as uow:
            uow.products.get_by_id(data.product_id)  # неизвестный товар → 404
            # Списание больше свободного (незарезервированного) остатка → ConflictError (409).
            return uow.stock.apply_movement(
                StockMovement(
                    warehouse_id=data.warehouse_id, product_id=data.product_id,
                    movement_type=data.movement_type, quantity=data.quantity,
                    reason=data.reason.strip(), created_by=actor.user_id, order_id=data.order_id,
                )
            )
