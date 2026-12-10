"""Склад: остатки (кладовщик, менеджер, администратор) и ручные движения (кладовщик, администратор)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from flower_shop.api.deps import container, require_roles
from flower_shop.api.dto import StockBalanceResponse, StockMovementRequest, StockMovementResponse
from flower_shop.domain.models import Actor, MovementType, Role
from flower_shop.service.inventory import InventoryService, MovementData

router = APIRouter(prefix="/api/v1/inventory", tags=["Inventory"])


def inventory(c=Depends(container)) -> InventoryService:
    return c.inventory


Inventory = Annotated[InventoryService, Depends(inventory)]
StockViewer = Annotated[Actor, Depends(require_roles(Role.STOCKKEEPER, Role.MANAGER, Role.ADMIN))]
StockEditor = Annotated[Actor, Depends(require_roles(Role.STOCKKEEPER, Role.ADMIN))]


@router.get("/stock", response_model=list[StockBalanceResponse], operation_id="listStockBalances")
def list_stock(
    actor: StockViewer,
    service: Inventory,
    warehouse_id: UUID | None = None,
    product_id: UUID | None = None,
    only_available: bool = False,
) -> list[StockBalanceResponse]:
    balances = service.balances(warehouse_id=warehouse_id, product_id=product_id, only_available=only_available)
    return [StockBalanceResponse.from_domain(b) for b in balances]


@router.post("/movements", response_model=StockMovementResponse, status_code=201, operation_id="createStockMovement")
def create_movement(body: StockMovementRequest, actor: StockEditor, service: Inventory) -> StockMovementResponse:
    data = MovementData(**{**body.model_dump(), "movement_type": MovementType(body.movement_type)})
    return StockMovementResponse.from_domain(service.create_movement(actor, data))
