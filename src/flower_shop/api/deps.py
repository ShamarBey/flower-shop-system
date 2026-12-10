"""Зависимости HTTP-слоя: сервисы из контейнера, аутентификация по JWT и проверка ролей.

current_actor — аналог middleware из методички: читает Authorization: Bearer <token>,
проверяет подпись и exp и передает Actor(user_id, roles) обработчику и сервису.
БД при этом не запрашивается: личность и роли берутся из подписанных claims.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from flower_shop.domain.errors import ForbiddenError, UnauthorizedError
from flower_shop.domain.models import Actor, Role

# auto_error=False: отсутствие заголовка обрабатываем сами, чтобы ответ был в едином формате (401).
bearer = HTTPBearer(auto_error=False, bearerFormat="JWT", description="Токен из POST /api/v1/auth/login")
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def container(request: Request):
    return request.app.state.container


def authenticate(request: Request, credentials: HTTPAuthorizationCredentials) -> Actor:
    actor = request.app.state.container.tokens.verify(credentials.credentials)
    request.state.actor = actor  # контекст запроса: кто выполняет операцию
    return actor


def current_actor(request: Request, credentials: Credentials) -> Actor:
    """Нет заголовка, не Bearer, неверная подпись или истекший exp → 401 UNAUTHORIZED."""
    if credentials is None:
        raise UnauthorizedError("authentication required")
    return authenticate(request, credentials)


def optional_actor(request: Request, credentials: Credentials) -> Actor | None:
    """Для публичного каталога: без токена — аноним, с недействительным токеном — 401."""
    return authenticate(request, credentials) if credentials is not None else None


CurrentActor = Annotated[Actor, Depends(current_actor)]
OptionalActor = Annotated[Actor | None, Depends(optional_actor)]


def require_roles(*roles: Role) -> Callable[[Actor], Actor]:
    """RBAC: пропускает пользователя, у которого есть хотя бы одна из ролей, иначе 403 FORBIDDEN."""

    def dependency(actor: CurrentActor) -> Actor:
        if not actor.has_any_role(*roles):
            raise ForbiddenError("insufficient role for this operation")
        return actor

    return dependency
