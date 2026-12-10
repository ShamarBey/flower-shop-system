"""Заглушки внешних зависимостей для тестов без PostgreSQL."""

from flower_shop.config.settings import Settings
from dataclasses import replace
from unittest.mock import MagicMock

from flower_shop.main import Container, build_services, create_app
from flower_shop.service.health import HealthService


class FakeProbe:
    def __init__(self, available: bool = True) -> None:
        self.available = available

    def is_available(self) -> bool:
        return self.available


def make_container(settings: Settings, probe: FakeProbe | None = None, **services) -> Container:
    health = HealthService(
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database=probe or FakeProbe(),
    )
    container = build_services(health, uow=MagicMock(side_effect=AssertionError("no database in unit tests")))
    return replace(container, **services)


def make_app(settings: Settings | None = None, probe: FakeProbe | None = None, **services):
    """Приложение без БД; сервисы можно подменить заглушками: make_app(products=MagicMock())."""
    configuration = settings or Settings()
    return create_app(
        configuration,
        container_factory=lambda s: (make_container(s, probe, **services), lambda: None),
    )
