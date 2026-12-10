"""Composition root: связывает конфигурацию, пул соединений, сервисы и HTTP."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
import logging

from fastapi import FastAPI

from flower_shop.api.auth import router as auth_router
from flower_shop.api.access_log import register_access_log
from flower_shop.api.bouquets import router as bouquets_router
from flower_shop.api.catalog import router as catalog_router
from flower_shop.api.errors import register_error_handlers
from flower_shop.api.health import router as health_router
from flower_shop.api.inventory import router as inventory_router
from flower_shop.api.orders import router as orders_router
from flower_shop.config.settings import Settings
from flower_shop.repository.interfaces import UnitOfWork
from flower_shop.repository.postgres.pool import PostgresProbe, connect
from flower_shop.repository.postgres.unit_of_work import PostgresUnitOfWorkFactory
from flower_shop.security import BcryptPasswordHasher, JwtTokenService
from flower_shop.service.auth import AuthService, PasswordHasher, TokenService
from flower_shop.service.common import utc_now
from flower_shop.service.drafts import DraftService
from flower_shop.service.health import HealthService
from flower_shop.service.inventory import InventoryService
from flower_shop.service.orders import OrderService
from flower_shop.service.products import ProductService

logger = logging.getLogger("flower_shop")


@dataclass(frozen=True, slots=True)
class Container:
    """Готовые сервисы, которые HTTP-слой получает через app.state."""

    health: HealthService
    tokens: TokenService
    auth: AuthService
    products: ProductService
    drafts: DraftService
    orders: OrderService
    inventory: InventoryService


def build_services(
    health: HealthService,
    uow: Callable[[], UnitOfWork],
    tokens: TokenService,
    hasher: PasswordHasher,
) -> Container:
    """Внедрение зависимостей: сервисы получают фабрику транзакций, часы и криптографию извне."""
    return Container(
        health=health,
        tokens=tokens,
        auth=AuthService(uow, hasher, tokens),
        products=ProductService(uow),
        drafts=DraftService(uow),
        orders=OrderService(uow, clock=utc_now),
        inventory=InventoryService(uow),
    )


def build_tokens(settings: Settings) -> JwtTokenService:
    return JwtTokenService(settings.jwt_secret.get_secret_value(), settings.jwt_ttl)


ContainerFactory = Callable[[Settings], tuple[Container, Callable[[], None]]]


def build_postgres_container(settings: Settings) -> tuple[Container, Callable[[], None]]:
    pool = connect(
        settings.database_conninfo(),
        settings.db_max_conns,
        target=f"{settings.db_host}:{settings.db_port}",
    )
    health = HealthService(
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database=PostgresProbe(pool),
    )
    container = build_services(
        health, PostgresUnitOfWorkFactory(pool), tokens=build_tokens(settings), hasher=BcryptPasswordHasher()
    )
    return container, pool.close


def create_app(
    settings: Settings | None = None,
    container_factory: ContainerFactory = build_postgres_container,
) -> FastAPI:
    configuration = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container, close = container_factory(configuration)
        app.state.container = container
        try:
            yield
        finally:
            close()

    app = FastAPI(
        title=configuration.app_name,
        version=configuration.app_version,
        description="Сервер цветочного магазина. Полный проектный контракт находится в openapi.yaml.",
        lifespan=lifespan,
    )
    # Порядок: middleware, добавленный позже, внешний. Access log — внутри middleware
    # requestId, поэтому видит идентификатор и итоговый статус, включая 500.
    register_access_log(app)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(catalog_router)
    app.include_router(bouquets_router)
    app.include_router(orders_router)
    app.include_router(inventory_router)
    return app
