"""Пул соединений PostgreSQL с ограниченным размером и повторными попытками при старте."""

from collections.abc import Callable
import logging
import time

from psycopg_pool import ConnectionPool

logger = logging.getLogger("flower_shop.database")

MAX_ATTEMPTS = 10


class DatabaseUnavailableError(RuntimeError):
    pass


def connect(
    conninfo: str,
    max_size: int,
    *,
    target: str,
    attempts: int = MAX_ATTEMPTS,
    open_timeout: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
) -> ConnectionPool:
    """Открывает пул и проверяет его запросом SELECT 1.

    СУБД может быть еще не готова (например, после перезапуска контейнера db),
    поэтому подключение повторяется с линейно растущей паузой.
    """
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        pool = ConnectionPool(
            conninfo,
            min_size=min(2, max_size),  # «теплые» соединения
            max_size=max_size,  # верхняя граница пула
            max_lifetime=30 * 60,
            max_idle=5 * 60,
            timeout=5,  # ожидание свободного соединения
            check=ConnectionPool.check_connection,
            open=False,
            name="flower-shop",
        )
        try:
            pool.open(wait=True, timeout=open_timeout)
            with pool.connection(timeout=3) as connection:
                connection.execute("SELECT 1")
        except Exception as error:  # noqa: BLE001 - причина пишется в журнал
            pool.close()
            last_error = error
            wait = float(attempt)
            logger.warning(
                "[DATABASE] attempt %d/%d failed: %s; retry in %.0fs",
                attempt,
                attempts,
                type(error).__name__,
                wait,
            )
            if attempt < attempts:
                sleep(wait)
            continue
        logger.info("[DATABASE] Successfully connected to PostgreSQL at %s (pool max %d)", target, max_size)
        return pool
    raise DatabaseUnavailableError(
        f"database is unavailable after {attempts} attempts: {type(last_error).__name__}"
    )


class PostgresProbe:
    """Быстрая проверка доступности СУБД для health-check."""

    def __init__(self, pool: ConnectionPool, timeout: float = 2.0) -> None:
        self._pool = pool
        self._timeout = timeout

    def is_available(self) -> bool:
        try:
            with self._pool.connection(timeout=self._timeout) as connection:
                connection.execute("SELECT 1")
        except Exception:  # noqa: BLE001 - любая ошибка означает недоступность
            return False
        return True
