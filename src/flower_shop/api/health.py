"""Публичная проверка состояния: процесс и доступность PostgreSQL."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from flower_shop.api.schemas import HealthResponse
from flower_shop.service.health import HealthService

router = APIRouter(prefix="/api/v1", tags=["Health"])


def get_health_service(request: Request) -> HealthService:
    return request.app.state.container.health


@router.get(
    "/health",
    response_model=HealthResponse,
    operation_id="getHealth",
    summary="Проверить состояние сервиса и доступность PostgreSQL",
    responses={503: {"model": HealthResponse, "description": "PostgreSQL недоступна"}},
)
def get_health(
    response: Response,
    service: Annotated[HealthService, Depends(get_health_service)],
) -> HealthResponse:
    snapshot = service.get_health()
    if not snapshot.is_up:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status=snapshot.status,
        db=snapshot.db,
        app_name=snapshot.app_name,
        version=snapshot.version,
        environment=snapshot.environment,
        uptime=snapshot.uptime,
    )
