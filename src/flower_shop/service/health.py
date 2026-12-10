"""Состояние сервиса без зависимости от веб-фреймворка и драйвера БД."""

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from typing import Protocol


class DatabaseProbe(Protocol):
    def is_available(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class HealthSnapshot:
    status: str
    db: str
    app_name: str
    version: str
    environment: str
    uptime: float

    @property
    def is_up(self) -> bool:
        return self.status == "UP"


class HealthService:
    def __init__(
        self,
        app_name: str,
        version: str,
        environment: str,
        database: DatabaseProbe,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._app_name = app_name
        self._version = version
        self._environment = environment
        self._database = database
        self._clock = clock
        self._started_at = clock()

    def get_health(self) -> HealthSnapshot:
        db_up = self._database.is_available()
        state = "UP" if db_up else "DOWN"
        return HealthSnapshot(
            status=state,
            db=state,
            app_name=self._app_name,
            version=self._version,
            environment=self._environment,
            uptime=round(max(0.0, self._clock() - self._started_at), 3),
        )
