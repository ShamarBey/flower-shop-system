"""Пользователи: получение участника операции."""

from uuid import UUID

from flower_shop.domain.errors import NotFoundError
from flower_shop.domain.models import Actor
from flower_shop.service.common import UnitOfWorkFactory


class UserService:
    def __init__(self, uow: UnitOfWorkFactory) -> None:
        self._uow = uow

    def actor(self, user_id: UUID) -> Actor:
        with self._uow() as uow:
            user = uow.users.get_by_id(user_id)
        if not user.is_active:
            raise NotFoundError(f"user {user_id} not found")
        return Actor(user_id=user.id, roles=user.roles)
