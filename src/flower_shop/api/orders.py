"""Заказы: создание из черновика, список, просмотр, смена статуса и отмена.

Обработчики только передают Actor из JWT в сервис; права на конкретный заказ проверяет OrderService.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response

from flower_shop.api.deps import CurrentActor, container
from flower_shop.api.dto import (
    CancelOrderRequest,
    OrderCreateRequest,
    OrderListResponse,
    OrderResponse,
    OrderStatusUpdateRequest,
)
from flower_shop.domain.models import OrderStatus
from flower_shop.service.orders import OrderRequest, OrderService

router = APIRouter(prefix="/api/v1/orders", tags=["Orders"])


def orders(c=Depends(container)) -> OrderService:
    return c.orders


Orders = Annotated[OrderService, Depends(orders)]


@router.get("", response_model=OrderListResponse, operation_id="listOrders")
def list_orders(
    actor: CurrentActor,
    service: Orders,
    status: OrderStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderListResponse:
    return OrderListResponse.from_domain(service.list(actor, limit, offset, status))


@router.post("", response_model=OrderResponse, status_code=201, operation_id="createOrder")
def create_order(body: OrderCreateRequest, actor: CurrentActor, service: Orders, response: Response) -> OrderResponse:
    order = service.create(actor, OrderRequest(**body.model_dump()))
    response.headers["Location"] = f"/api/v1/orders/{order.id}"
    return OrderResponse.from_domain(order)


@router.get("/{order_id}", response_model=OrderResponse, operation_id="getOrder")
def get_order(order_id: UUID, actor: CurrentActor, service: Orders) -> OrderResponse:
    return OrderResponse.from_domain(service.get(actor, order_id))


@router.patch("/{order_id}/status", response_model=OrderResponse, operation_id="updateOrderStatus")
def update_status(order_id: UUID, body: OrderStatusUpdateRequest, actor: CurrentActor, service: Orders) -> OrderResponse:
    return OrderResponse.from_domain(service.change_status(actor, order_id, OrderStatus(body.status), body.comment))


@router.post("/{order_id}/cancellations", response_model=OrderResponse, operation_id="cancelOrder")
def cancel_order(
    order_id: UUID, actor: CurrentActor, service: Orders,
    body: Annotated[CancelOrderRequest | None, Body()] = None,
) -> OrderResponse:
    return OrderResponse.from_domain(service.cancel(actor, order_id, body.reason if body else None))
