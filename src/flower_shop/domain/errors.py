"""Доменные ошибки. Репозитории и сервисы сообщают о проблемах только ими.

Код HTTP по ним выбирает транспортный слой; домен ничего не знает о HTTP.
"""


class DomainError(Exception):
    """Базовая ошибка предметной области с сообщением для клиента."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    """Запись не найдена (нет строк или 0 затронутых строк)."""


class AlreadyExistsError(DomainError):
    """Нарушение уникальности: такая запись уже есть."""


class ConflictError(DomainError):
    """Нарушение связей или недопустимое состояние: товар занят, заказ уже отменен."""


class InvalidInputError(DomainError):
    """Нарушение CHECK, неверный формат значения или бизнес-правила входных данных."""


class UnauthorizedError(DomainError):
    """Личность не установлена: нет токена, токен поврежден или истек, неверный email или пароль."""


class ForbiddenError(DomainError):
    """Пользователь известен, но его роль или владение ресурсом не допускают операцию."""
