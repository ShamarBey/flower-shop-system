"""Выпуск и проверка JWT (RFC 7519), подпись HMAC-SHA256 секретом JWT_SECRET."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

from flower_shop.domain.errors import UnauthorizedError
from flower_shop.domain.models import Actor, Role, User, primary_role

ALGORITHM = "HS256"


def utc_now() -> datetime:
    return datetime.now(UTC)


class JwtTokenService:
    def __init__(self, secret: str, ttl_seconds: int, clock: Callable[[], datetime] = utc_now) -> None:
        self._secret = secret
        self._ttl = ttl_seconds
        self._clock = clock

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    def issue(self, user: User) -> str:
        """Payload только с идентификатором и ролями: он читается без ключа, секретов в нем нет."""
        now = self._clock()
        payload = {
            "sub": str(user.id),
            "role": primary_role(user.roles).value,
            "roles": [role.value for role in user.roles],
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=self._ttl)).timestamp()),
        }
        return jwt.encode(payload, self._secret, algorithm=ALGORITHM)

    def verify(self, token: str) -> Actor:
        """Проверяет подпись, алгоритм и exp; возвращает участника операции без обращения к БД."""
        try:
            # algorithms задан явно: токен с alg=none или другим алгоритмом отклоняется.
            claims = jwt.decode(
                token, self._secret, algorithms=[ALGORITHM], options={"require": ["sub", "iat", "exp"]}
            )
            user_id = UUID(claims["sub"])
            roles = tuple(Role(code) for code in claims.get("roles") or [claims["role"]])
        except jwt.ExpiredSignatureError:
            raise UnauthorizedError("token has expired") from None
        except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
            raise UnauthorizedError("invalid token") from None
        return Actor(user_id=user_id, roles=roles)
