"""Каталог: категории и CRUD товаров.

Чтение активного каталога публично; изменение — только менеджер и администратор (RBAC).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from flower_shop.api.deps import OptionalActor, container, require_roles
from flower_shop.api.dto import CategoryResponse, ProductListResponse, ProductRequest, ProductResponse
from flower_shop.domain.errors import ForbiddenError
from flower_shop.domain.models import ProductType, Role
from flower_shop.service.products import ProductData, ProductService

router = APIRouter(prefix="/api/v1", tags=["Catalog"])


def products(c=Depends(container)) -> ProductService:
    return c.products


Products = Annotated[ProductService, Depends(products)]
CATALOG_EDITORS = (Role.MANAGER, Role.ADMIN)
catalog_editor = [Depends(require_roles(*CATALOG_EDITORS))]


def to_data(body: ProductRequest) -> ProductData:
    return ProductData(**body.model_dump())


@router.get("/categories", response_model=list[CategoryResponse], operation_id="listCategories")
def list_categories(service: Products) -> list[CategoryResponse]:
    return [CategoryResponse.from_domain(c) for c in service.categories()]


@router.get("/products", response_model=ProductListResponse, operation_id="listProducts")
def list_products(
    service: Products,
    actor: OptionalActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    category_id: UUID | None = None,
    product_type: ProductType | None = None,
    is_active: bool = True,
) -> ProductListResponse:
    if not is_active and (actor is None or not actor.has_any_role(*CATALOG_EDITORS)):
        raise ForbiddenError("archived products are visible to manager and administrator only")
    page = service.list(limit, offset, category_id=category_id, product_type=product_type, is_active=is_active)
    return ProductListResponse(
        items=[ProductResponse.from_domain(p) for p in page.items],
        limit=page.limit, offset=page.offset, total=page.total,
    )


@router.post("/products", response_model=ProductResponse, status_code=201, operation_id="createProduct",
             dependencies=catalog_editor)
def create_product(body: ProductRequest, response: Response, service: Products) -> ProductResponse:
    product = service.create(to_data(body))
    response.headers["Location"] = f"/api/v1/products/{product.id}"
    return ProductResponse.from_domain(product)


@router.get("/products/{product_id}", response_model=ProductResponse, operation_id="getProduct")
def get_product(product_id: UUID, service: Products) -> ProductResponse:
    return ProductResponse.from_domain(service.get(product_id))


@router.put("/products/{product_id}", response_model=ProductResponse, operation_id="replaceProduct",
            dependencies=catalog_editor)
def replace_product(product_id: UUID, body: ProductRequest, service: Products) -> ProductResponse:
    return ProductResponse.from_domain(service.replace(product_id, to_data(body)))


@router.delete("/products/{product_id}", status_code=204, operation_id="deleteProduct", dependencies=catalog_editor)
def delete_product(product_id: UUID, service: Products) -> Response:
    service.delete(product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


