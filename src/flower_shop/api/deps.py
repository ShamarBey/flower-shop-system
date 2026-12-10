"""Зависимости HTTP-слоя: сервисы из контейнера и текущий пользователь."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request

from flower_shop.domain.models import Actor


def container(request: Request):
    return request.app.state.container


def current_actor(
    request: Request,
    x_user_id: Annotated[UUID, Header(description="Временная идентификация клиента до ЛР9 (JWT)")],
) -> Actor:
    """Временная заглушка ЛР7: пользователь передается заголовком X-User-Id.

    В ЛР9 заменяется проверкой JWT; сервисы при этом не меняются, они получают Actor.
    """
    return request.app.state.container.users.actor(x_user_id)


CurrentActor = Annotated[Actor, Depends(current_actor)]
