"""Модульные тесты сервисов: заглушки вместо репозиториев, фиксированные часы, без БД."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from flower_shop.domain.errors import ConflictError, ForbiddenError, InvalidInputError, NotFoundError
from flower_shop.domain.models import (
    Actor,
    BouquetDraft,
    DraftItem,
    FulfillmentType,
    Order,
    OrderStatus,
    Product,
    ProductType,
    Role,
)
from flower_shop.service.orders import DELIVERY_FEE, OrderRequest, OrderService
from flower_shop.service.products import ProductData, ProductService

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
CUSTOMER = Actor(user_id=uuid4())


def fake_uow():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    uow.__exit__.return_value = None
    return uow


def rose(**overrides) -> Product:
    values = dict(id=uuid4(), category_id=uuid4(), sku="ROSE", name="Роза", product_type=ProductType.FLOWER,
                  unit="stem", price=Decimal("350.00"), max_quantity=Decimal("101"))
    values.update(overrides)
    return Product(**values)


def draft_of(*items: DraftItem, owner=CUSTOMER.user_id) -> BouquetDraft:
    return BouquetDraft(id=uuid4(), customer_id=owner, items=list(items))


def service_with(uow) -> OrderService:
    return OrderService(lambda: uow, clock=lambda: NOW)


def request(draft: BouquetDraft, **overrides) -> OrderRequest:
    values = dict(draft_id=draft.id, fulfillment_type=FulfillmentType.PICKUP, scheduled_at=NOW + timedelta(days=1))
    values.update(overrides)
    return OrderRequest(**values)


def test_order_in_the_past_is_rejected_before_touching_storage():
    uow = fake_uow()

    with pytest.raises(InvalidInputError, match="2 hours"):
        service_with(uow).create(CUSTOMER, request(draft_of(), scheduled_at=NOW - timedelta(hours=1)))

    uow.__enter__.assert_not_called()


def test_delivery_without_address_is_rejected():
    with pytest.raises(InvalidInputError, match="delivery_address"):
        service_with(fake_uow()).create(
            CUSTOMER, request(draft_of(), fulfillment_type=FulfillmentType.DELIVERY, delivery_address="  ")
        )


def test_bouquet_without_flowers_is_rejected():
    uow = fake_uow()
    wrap = rose(product_type=ProductType.PACKAGING, name="Упаковка")
    uow.drafts.get_by_id.return_value = draft_of(DraftItem(product=wrap, quantity=Decimal("1")))

    with pytest.raises(InvalidInputError, match="flower"):
        service_with(uow).create(CUSTOMER, request(uow.drafts.get_by_id.return_value))
    uow.orders.create.assert_not_called()


def test_foreign_draft_is_reported_as_not_found():
    uow = fake_uow()
    uow.drafts.get_by_id.return_value = draft_of(DraftItem(product=rose(), quantity=Decimal("3")), owner=uuid4())

    with pytest.raises(NotFoundError):
        service_with(uow).create(CUSTOMER, request(uow.drafts.get_by_id.return_value))


def test_insufficient_stock_is_a_conflict():
    uow = fake_uow()
    draft = draft_of(DraftItem(product=rose(), quantity=Decimal("3")))
    uow.drafts.get_by_id.return_value = draft
    uow.orders.create.side_effect = lambda order: order
    uow.stock.reserve.side_effect = ConflictError("insufficient stock")

    with pytest.raises(ConflictError):
        service_with(uow).create(CUSTOMER, request(draft))


def test_successful_delivery_order_snapshots_prices_and_reserves_stock():
    uow = fake_uow()
    draft = draft_of(DraftItem(product=rose(), quantity=Decimal("3")))
    uow.drafts.get_by_id.return_value = draft
    uow.orders.create.side_effect = lambda order: order

    order = service_with(uow).create(
        CUSTOMER, request(draft, fulfillment_type=FulfillmentType.DELIVERY, delivery_address="ул. Садовая, 1")
    )

    assert order.subtotal == Decimal("1050.00")
    assert order.delivery_fee == DELIVERY_FEE
    assert order.total == Decimal("1050.00") + DELIVERY_FEE
    uow.stock.reserve.assert_called_once()


def test_second_cancellation_is_a_conflict():
    uow = fake_uow()
    uow.orders.get_for_update.return_value = Order(
        id=uuid4(), customer_id=CUSTOMER.user_id, fulfillment_type=FulfillmentType.PICKUP,
        items=[], status=OrderStatus.CANCELLED,
    )

    with pytest.raises(ConflictError, match="already cancelled"):
        service_with(uow).cancel(CUSTOMER, uow.orders.get_for_update.return_value.id)
    uow.stock.release.assert_not_called()


def test_customer_cannot_cancel_order_waiting_for_approval_but_manager_can():
    uow = fake_uow()
    order = Order(id=uuid4(), customer_id=CUSTOMER.user_id, fulfillment_type=FulfillmentType.PICKUP,
                  items=[], status=OrderStatus.NEEDS_APPROVAL)
    uow.orders.get_for_update.return_value = order

    with pytest.raises(ConflictError):
        service_with(uow).cancel(CUSTOMER, order.id)
    cancelled = service_with(uow).cancel(Actor(user_id=uuid4(), roles=(Role.MANAGER,)), order.id)

    assert cancelled.status is OrderStatus.CANCELLED
    uow.stock.release.assert_called_once()


def order_in(status: OrderStatus) -> Order:
    return Order(id=uuid4(), customer_id=CUSTOMER.user_id, fulfillment_type=FulfillmentType.PICKUP,
                 items=[], status=status)


FLORIST = Actor(user_id=uuid4(), roles=(Role.FLORIST,))
MANAGER = Actor(user_id=uuid4(), roles=(Role.MANAGER,))


def test_florist_cannot_perform_manager_transition():
    uow = fake_uow()

    with pytest.raises(ForbiddenError):
        service_with(uow).change_status(FLORIST, uuid4(), OrderStatus.COMPLETED)
    uow.__enter__.assert_not_called()  # 403 по роли до чтения заказа


def test_transition_outside_status_graph_is_conflict():
    uow = fake_uow()
    uow.orders.get_for_update.return_value = order_in(OrderStatus.NEW)

    with pytest.raises(ConflictError, match="NEW to READY"):
        service_with(uow).change_status(MANAGER, uuid4(), OrderStatus.READY)
    with pytest.raises(ConflictError):
        service_with(uow).change_status(FLORIST, uuid4(), OrderStatus.ASSEMBLING)  # NEW -> ASSEMBLING
    uow.orders.update_status.assert_not_called()
    uow.stock.consume.assert_not_called()


def test_start_of_assembly_consumes_reserved_stock_and_writes_history():
    uow = fake_uow()
    order = order_in(OrderStatus.CONFIRMED)
    uow.orders.get_for_update.return_value = order

    updated = service_with(uow).change_status(FLORIST, order.id, OrderStatus.ASSEMBLING, "начали сборку")

    assert updated.status is OrderStatus.ASSEMBLING
    uow.stock.consume.assert_called_once_with(order.id, FLORIST.user_id)
    uow.orders.update_status.assert_called_once_with(order.id, OrderStatus.ASSEMBLING)
    uow.orders.add_status_history.assert_called_once_with(
        order.id, OrderStatus.CONFIRMED, OrderStatus.ASSEMBLING, FLORIST.user_id, "начали сборку"
    )


def test_manager_confirms_order_without_touching_stock():
    uow = fake_uow()
    uow.orders.get_for_update.return_value = order_in(OrderStatus.NEW)

    assert service_with(uow).change_status(MANAGER, uuid4(), OrderStatus.CONFIRMED).status is OrderStatus.CONFIRMED
    uow.stock.consume.assert_not_called()


def test_customer_cannot_cancel_foreign_order():
    uow = fake_uow()
    order = order_in(OrderStatus.NEW)
    order.customer_id = uuid4()
    uow.orders.get_for_update.return_value = order

    with pytest.raises(ForbiddenError):
        service_with(uow).cancel(CUSTOMER, order.id)
    uow.stock.release.assert_not_called()


def test_product_with_inverted_quantity_range_is_rejected():
    data = ProductData(category_id=uuid4(), sku="x", name="x", product_type=ProductType.FLOWER, unit="stem",
                       price=Decimal("1"), min_quantity=Decimal("5"), max_quantity=Decimal("2"))

    with pytest.raises(InvalidInputError):
        ProductService(lambda: fake_uow()).create(data)
