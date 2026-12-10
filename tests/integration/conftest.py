"""Интеграционные тесты на реальной PostgreSQL.

Строка подключения к отдельной тестовой БД задается в TEST_DATABASE_URL, например:
postgresql://app_user:change_me@localhost:5432/flower_shop_test
Без переменной тесты пропускаются. Схема пересоздается из migrations/ перед сессией.
"""

import os

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
import pytest

from tests.integration import migrations


def pytest_collection_modifyitems(items):
    for item in items:
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    ensure_database(url)
    migrations.reset_schema(url)
    migrations.apply(url, "up")
    return url


def ensure_database(url: str) -> None:
    """Создает тестовую БД, если ее нет (в Compose пользователь БД — владелец кластера)."""
    try:
        psycopg.connect(url, connect_timeout=5).close()
        return
    except psycopg.OperationalError as error:
        if "does not exist" not in str(error):
            raise
    params = conninfo_to_dict(url)
    name = params["dbname"]
    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
