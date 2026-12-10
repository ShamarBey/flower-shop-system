"""Заказы: создание из черновика с резервом остатков, просмотр и отмена."""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from flower_shop.domain.errors import ConflictError, InvalidInputError, NotFoundError
from flower_shop.domain.models import (
    Actor,
    FulfillmentType,
    Order,
    OrderItem,
    OrderStatus,
    StockLine,
)
from flower_shop.service.common import Clock, UnitOfWorkFactory
from flower_shop.service.drafts import check_draft

MIN_LEAD_TIME = timedelta(hours=2)  # букет нужно успеть собрать
MAX_LEAD_TIME = timedelta(days=30)
DELIVERY_FEE = Decimal("300.00")

OWNER_CANCELLABLE = {OrderStatus.NEW, OrderStatus.CONFIRMED}
STAFF_CANCELLABLE = OWNER_CANCELLABLE | {OrderStatus.NEEDS_APPROVAL}


@dataclass(frozen=True, slots=True)
class OrderRequest:
    draft_id: UUID
    fulfillment_type: FulfillmentType
    scheduled_at: object  # datetime с часовым поясом
    delivery_address: str | None = None
    comment: str | None = None


class OrderService:
    def __init__(self, uow: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def create(self, actor: Actor, request: OrderRequest) -> Order:
        # 1. Правила, не требующие БД.
        now = self._clock()
        if request.scheduled_at < now + MIN_LEAD_TIME:
            raise InvalidInputError("scheduled_at must be at least 2 hours in the future")
        if request.scheduled_at > now + MAX_LEAD_TIME:
            raise InvalidInputError("orders are accepted at most 30 days in advance")
        address = (request.delivery_address or "").strip() or None
        if request.fulfillment_type is FulfillmentType.DELIVERY and address is None:
            raise InvalidInputError("delivery_address is required for DELIVERY")
        if request.fulfillment_type is FulfillmentType.PICKUP:
            address = None

        with self._uow() as uow:
            # 2. Черновик должен принадлежать клиенту и быть корректным.
            draft = uow.drafts.get_by_id(request.draft_id)
            if draft.customer_id != actor.user_id:
                raise NotFoundError(f"bouquet draft {request.draft_id} not found")
            check = check_draft(draft, available={i.product.id: i.quantity for i in draft.items})
            if not check.valid:
                raise InvalidInputError("bouquet is not valid: " + "; ".join(check.errors))

            # 3. Заказ, история и резерв — в одной транзакции.
            order = uow.orders.create(
                Order(
                    customer_id=actor.user_id,
                    fulfillment_type=request.fulfillment_type,
                    delivery_address=address,
                    scheduled_at=request.scheduled_at,
                    delivery_fee=DELIVERY_FEE if address else Decimal("0.00"),
                    items=[
                        OrderItem(
                            product_id=i.product.id,
                            product_name=i.product.name,
                            unit_price=i.product.price,  # исторический снимок цены
                            quantity=i.quantity,
                        )
                        for i in draft.items
                    ],
                )
            )
            uow.orders.add_status_history(order.id, None, OrderStatus.NEW, actor.user_id, request.comment)
            # Недостаточно товара → ConflictError, вся транзакция откатывается.
            uow.stock.reserve(
                order.id,
                uow.stock.default_warehouse_id(),
                [StockLine(i.product_id, i.quantity) for i in order.items],
                request.scheduled_at,
                actor.user_id,
            )
            return order

    def get(self, actor: Actor, order_id: UUID) -> Order:
        with self._uow() as uow:
            return uow.orders.get_by_id(order_id)

    def cancel(self, actor: Actor, order_id: UUID, reason: str | None = None) -> Order:
        with self._uow() as uow:
            order = uow.orders.get_for_update(order_id)
            if order.status is OrderStatus.CANCELLED:
                raise ConflictError("order is already cancelled")
            allowed = STAFF_CANCELLABLE if actor.is_staff else OWNER_CANCELLABLE
            if order.status not in allowed:
                raise ConflictError(f"order in status {order.status} cannot be cancelled")
            uow.stock.release(order.id, actor.user_id, reason or "order cancelled")
            uow.orders.update_status(order.id, OrderStatus.CANCELLED)
            uow.orders.add_status_history(order.id, order.status, OrderStatus.CANCELLED, actor.user_id, reason)
            return order.with_status(OrderStatus.CANCELLED)
