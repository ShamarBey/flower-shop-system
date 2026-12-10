"""Composition root: связывает конфигурацию, пул соединений, сервисы и HTTP."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
import logging

from fastapi import FastAPI

from flower_shop.api.health import router as health_router
from flower_shop.config.settings import Settings
from flower_shop.repository.interfaces import UnitOfWork
from flower_shop.repository.postgres.pool import PostgresProbe, connect
from flower_shop.repository.postgres.unit_of_work import PostgresUnitOfWorkFactory
from flower_shop.service.health import HealthService

logger = logging.getLogger("flower_shop")


@dataclass(frozen=True, slots=True)
class Container:
    """Готовые сервисы, которые HTTP-слой получает через app.state."""

    health: HealthService
    # Фабрика транзакций с репозиториями PostgreSQL; ее получают сервисы.
    uow: Callable[[], UnitOfWork] | None = None


ContainerFactory = Callable[[Settings], tuple[Container, Callable[[], None]]]


def build_postgres_container(settings: Settings) -> tuple[Container, Callable[[], None]]:
    pool = connect(
        settings.database_conninfo(),
        settings.db_max_conns,
        target=f"{settings.db_host}:{settings.db_port}",
    )
    container = Container(
        health=HealthService(
            app_name=settings.app_name,
            version=settings.app_version,
            environment=settings.app_env,
            database=PostgresProbe(pool),
        ),
        uow=PostgresUnitOfWorkFactory(pool),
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
    app.include_router(health_router)
    return app
