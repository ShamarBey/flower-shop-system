"""Заказы: создание из черновика, просмотр и отмена."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Response

from flower_shop.api.deps import CurrentActor, container
from flower_shop.api.dto import CancelOrderRequest, OrderCreateRequest, OrderResponse
from flower_shop.service.orders import OrderRequest, OrderService

router = APIRouter(prefix="/api/v1/orders", tags=["Orders"])


def orders(c=Depends(container)) -> OrderService:
    return c.orders


Orders = Annotated[OrderService, Depends(orders)]


@router.post("", response_model=OrderResponse, status_code=201, operation_id="createOrder")
def create_order(body: OrderCreateRequest, actor: CurrentActor, service: Orders, response: Response) -> OrderResponse:
    order = service.create(actor, OrderRequest(**body.model_dump()))
    response.headers["Location"] = f"/api/v1/orders/{order.id}"
    return OrderResponse.from_domain(order)


@router.get("/{order_id}", response_model=OrderResponse, operation_id="getOrder")
def get_order(order_id: UUID, actor: CurrentActor, service: Orders) -> OrderResponse:
    return OrderResponse.from_domain(service.get(actor, order_id))


@router.post("/{order_id}/cancellations", response_model=OrderResponse, operation_id="cancelOrder")
def cancel_order(
    order_id: UUID, actor: CurrentActor, service: Orders,
    body: Annotated[CancelOrderRequest | None, Body()] = None,
) -> OrderResponse:
    return OrderResponse.from_domain(service.cancel(actor, order_id, body.reason if body else None))
