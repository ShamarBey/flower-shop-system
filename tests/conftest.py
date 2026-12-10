"""Изоляция конфигурации: тесты не используют локальный .env разработчика."""

import pytest

CONFIG_VARIABLES = (
    "APP_NAME",
    "APP_VERSION",
    "APP_ENV",
    "HTTP_HOST",
    "HTTP_PORT",
    "DB_HOST",
    "DB_PORT",
    "DB_USER",
    "DB_PASSWORD",
    "DB_NAME",
    "DB_MAX_CONNS",
    "JWT_SECRET",
    "JWT_TTL",
)

TEST_DB_ENV = {
    "DB_HOST": "db.invalid",
    "DB_USER": "test_user",
    "DB_PASSWORD": "test_password",
    "DB_NAME": "test_db",
    "JWT_SECRET": "test-only-jwt-secret-0123456789abcdef",
}


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in CONFIG_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    for name, value in TEST_DB_ENV.items():
        monkeypatch.setenv(name, value)
