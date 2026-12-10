"""Интеграционные тесты на реальной PostgreSQL.

Строка подключения к отдельной тестовой БД задается в TEST_DATABASE_URL, например:
postgresql://app_user:change_me@localhost:5432/flower_shop_test
Без переменной тесты пропускаются. Схема пересоздается из migrations/ перед сессией.
"""

import os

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
    migrations.reset_schema(url)
    migrations.apply(url, "up")
    return url
