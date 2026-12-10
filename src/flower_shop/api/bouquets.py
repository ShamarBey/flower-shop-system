"""Конструктор букета: черновики текущего клиента."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Response

from flower_shop.api.deps import CurrentActor, container
from flower_shop.api.dto import (
    DraftCreateRequest,
    DraftItemQuantityRequest,
    DraftItemRequest,
    DraftResponse,
    DraftValidationResponse,
)
from flower_shop.service.drafts import DraftService

router = APIRouter(prefix="/api/v1/bouquet-drafts", tags=["Bouquets"])


def drafts(c=Depends(container)) -> DraftService:
    return c.drafts


Drafts = Annotated[DraftService, Depends(drafts)]


def respond(service: DraftService, actor, draft) -> DraftResponse:
    return DraftResponse.from_domain(draft, is_valid=service.validate(actor, draft.id).valid)


@router.get("", response_model=list[DraftResponse], operation_id="listBouquetDrafts")
def list_drafts(actor: CurrentActor, service: Drafts) -> list[DraftResponse]:
    return [respond(service, actor, d) for d in service.list(actor)]


@router.post("", response_model=DraftResponse, status_code=201, operation_id="createBouquetDraft")
def create_draft(
    actor: CurrentActor, service: Drafts, response: Response,
    body: Annotated[DraftCreateRequest | None, Body()] = None,
) -> DraftResponse:
    draft = service.create(actor, body.name if body else None)
    response.headers["Location"] = f"/api/v1/bouquet-drafts/{draft.id}"
    return DraftResponse.from_domain(draft, is_valid=False)


@router.get("/{draft_id}", response_model=DraftResponse, operation_id="getBouquetDraft")
def get_draft(draft_id: UUID, actor: CurrentActor, service: Drafts) -> DraftResponse:
    return respond(service, actor, service.get(actor, draft_id))


@router.post("/{draft_id}/items", response_model=DraftResponse, status_code=201, operation_id="addBouquetItem")
def add_item(draft_id: UUID, body: DraftItemRequest, actor: CurrentActor, service: Drafts) -> DraftResponse:
    return respond(service, actor, service.add_item(actor, draft_id, body.product_id, body.quantity))


@router.patch("/{draft_id}/items/{item_id}", response_model=DraftResponse, operation_id="updateBouquetItem")
def update_item(
    draft_id: UUID, item_id: UUID, body: DraftItemQuantityRequest, actor: CurrentActor, service: Drafts
) -> DraftResponse:
    return respond(service, actor, service.update_item(actor, draft_id, item_id, body.quantity))


@router.delete("/{draft_id}/items/{item_id}", status_code=204, operation_id="removeBouquetItem")
def remove_item(draft_id: UUID, item_id: UUID, actor: CurrentActor, service: Drafts) -> Response:
    service.remove_item(actor, draft_id, item_id)
    return Response(status_code=204)


@router.post("/{draft_id}/validations", response_model=DraftValidationResponse, operation_id="validateBouquetDraft")
def validate_draft(draft_id: UUID, actor: CurrentActor, service: Drafts) -> DraftValidationResponse:
    return DraftValidationResponse.from_domain(service.validate(actor, draft_id))
