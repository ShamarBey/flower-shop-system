"""Применение тех же SQL-миграций, что использует golang-migrate, к тестовой БД."""

from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def migration_files(direction: str) -> list[Path]:
    files = sorted(MIGRATIONS.glob(f"*.{direction}.sql"))
    return files if direction == "up" else list(reversed(files))


def reset_schema(conninfo: str) -> None:
    with psycopg.connect(conninfo, autocommit=True) as connection:
        connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
        connection.execute("CREATE SCHEMA public")


def apply(conninfo: str, direction: str) -> None:
    with psycopg.connect(conninfo) as connection:
        for path in migration_files(direction):
            connection.execute(path.read_text(encoding="utf-8"))
