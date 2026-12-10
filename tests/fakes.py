"""Заглушки внешних зависимостей для тестов без PostgreSQL."""

from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import MagicMock
from uuid import UUID, uuid4

from flower_shop.config.settings import Settings
from flower_shop.domain.models import Role, User
from flower_shop.main import Container, build_services, build_tokens, create_app
from flower_shop.security import BcryptPasswordHasher, JwtTokenService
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
    container = build_services(
        health,
        uow=MagicMock(side_effect=AssertionError("no database in unit tests")),
        tokens=build_tokens(settings),
        hasher=BcryptPasswordHasher(rounds=4),  # минимальная стоимость: тесты быстрые
    )
    return replace(container, **services)


def make_app(settings: Settings | None = None, probe: FakeProbe | None = None, **services):
    """Приложение без БД; сервисы можно подменить заглушками: make_app(products=MagicMock())."""
    configuration = settings or Settings()
    return create_app(
        configuration,
        container_factory=lambda s: (make_container(s, probe, **services), lambda: None),
    )


def token_for(*roles: Role, user_id: UUID | None = None, issued_at: datetime | None = None) -> str:
    """Настоящий JWT, подписанный тестовым JWT_SECRET (тот же, что у приложения в тестах)."""
    settings = Settings()
    clock = (lambda: issued_at) if issued_at else (lambda: datetime.now(UTC))
    tokens = JwtTokenService(settings.jwt_secret.get_secret_value(), settings.jwt_ttl, clock=clock)
    user = User(email="user@example.com", password_hash="", full_name="Test User",
                roles=roles or (Role.CUSTOMER,), id=user_id or uuid4())
    return tokens.issue(user)


def auth_header(*roles: Role, user_id: UUID | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(*roles, user_id=user_id)}"}
