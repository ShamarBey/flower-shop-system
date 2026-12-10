"""Регистрация, вход и текущий пользователь.

Сервис зависит от протоколов PasswordHasher и TokenService, а не от bcrypt и PyJWT:
реализации подключаются в main.py, в тестах их можно заменить заглушками.
Пароли и токены не пишутся в журнал и не возвращаются в ответах.
"""

from dataclasses import dataclass, field
import logging
from typing import Protocol

from flower_shop.domain.errors import AlreadyExistsError, NotFoundError, UnauthorizedError
from flower_shop.domain.models import Actor, Role, User
from flower_shop.service.common import UnitOfWorkFactory

logger = logging.getLogger("flower_shop.auth")

# Одно сообщение для неизвестного email, неверного пароля и неактивной учетной записи:
# по ответу нельзя узнать, зарегистрирован ли email.
INVALID_CREDENTIALS = "invalid email or password"


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, password_hash: str) -> bool: ...


class TokenService(Protocol):
    @property
    def ttl_seconds(self) -> int: ...
    def issue(self, user: User) -> str: ...
    def verify(self, token: str) -> Actor: ...  # UnauthorizedError, если токен недействителен


@dataclass(frozen=True, slots=True)
class Registration:
    email: str
    password: str = field(repr=False)
    full_name: str
    phone: str


@dataclass(frozen=True, slots=True)
class IssuedToken:
    access_token: str = field(repr=False)
    expires_in: int
    user: User


class AuthService:
    def __init__(self, uow: UnitOfWorkFactory, hasher: PasswordHasher, tokens: TokenService) -> None:
        self._uow = uow
        self._hasher = hasher
        self._tokens = tokens
        self._dummy_hash: str | None = None

    def register(self, data: Registration) -> User:
        email = data.email.strip().lower()
        # bcrypt медленный намеренно, поэтому хэш считается до открытия транзакции.
        password_hash = self._hasher.hash(data.password)
        with self._uow() as uow:
            if self._find(uow, email) is not None:
                raise AlreadyExistsError("email is already registered")
            try:
                user = uow.users.create(
                    User(email=email, password_hash=password_hash, full_name=data.full_name.strip(),
                         phone=data.phone.strip(), roles=(Role.CUSTOMER,))
                )
            except AlreadyExistsError:
                # Параллельная регистрация того же email: сработал UNIQUE в БД.
                raise AlreadyExistsError("email is already registered") from None
        logger.info("user registered: id=%s", user.id)
        return user

    def login(self, email: str, password: str) -> IssuedToken:
        with self._uow() as uow:
            user = self._find(uow, email.strip().lower())
        if user is None:
            # Проверка с фиктивным хэшем выравнивает время ответа для неизвестного email.
            self._hasher.verify(password, self._fake_hash())
            raise self._rejected()
        if not self._hasher.verify(password, user.password_hash) or not user.is_active:
            raise self._rejected()
        return IssuedToken(access_token=self._tokens.issue(user), expires_in=self._tokens.ttl_seconds, user=user)

    def me(self, actor: Actor) -> User:
        with self._uow() as uow:
            try:
                user = uow.users.get_by_id(actor.user_id)
            except NotFoundError:
                raise UnauthorizedError("user no longer exists") from None
        if not user.is_active:
            raise UnauthorizedError("user is not active")
        return user

    @staticmethod
    def _find(uow, email: str) -> User | None:
        try:
            return uow.users.get_by_email(email)
        except NotFoundError:
            return None

    @staticmethod
    def _rejected() -> UnauthorizedError:
        logger.warning("failed login attempt")  # без email и пароля
        return UnauthorizedError(INVALID_CREDENTIALS)

    def _fake_hash(self) -> str:
        if self._dummy_hash is None:
            self._dummy_hash = self._hasher.hash("timing-equalizer-password")
        return self._dummy_hash
