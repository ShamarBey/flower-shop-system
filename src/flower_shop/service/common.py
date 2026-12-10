"""Общие зависимости сервисов: фабрика транзакций и источник времени."""

from collections.abc import Callable
from datetime import UTC, datetime

from flower_shop.repository.interfaces import UnitOfWork

UnitOfWorkFactory = Callable[[], UnitOfWork]
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)
