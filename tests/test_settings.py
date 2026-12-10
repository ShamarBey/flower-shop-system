import os
from pathlib import Path
import subprocess
import sys

from pydantic import ValidationError
import pytest

from flower_shop.config.settings import ConfigurationError, Settings, load_settings


def test_defaults_allow_local_start_with_only_database_variables():
    settings = Settings()

    assert settings.app_name == "Flower Shop API"
    assert settings.app_env == "development"
    assert settings.http_host == "127.0.0.1"
    assert settings.http_port == 8000
    assert settings.db_port == 5432
    assert settings.db_max_conns == 10


def test_dotenv_loads_utf8_configuration(monkeypatch):
    for name in ("DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME"):
        monkeypatch.delenv(name)
    Path(".env").write_text(
        'APP_NAME="Цветочный магазин"\nAPP_ENV=test\nHTTP_PORT=8123\n'
        "DB_HOST=localhost\nDB_PORT=5433\nDB_USER=app_user\nDB_PASSWORD=secret1\n"
        "DB_NAME=flower_shop\nDB_MAX_CONNS=4\n",
        encoding="utf-8",
    )

    settings = Settings()

    assert settings.app_name == "Цветочный магазин"
    assert settings.http_port == 8123
    assert settings.db_host == "localhost"
    assert settings.db_port == 5433
    assert settings.db_max_conns == 4


def test_process_environment_overrides_dotenv(monkeypatch):
    Path(".env").write_text("APP_NAME=From file\nDB_HOST=from-file\n", encoding="utf-8")
    monkeypatch.setenv("APP_NAME", "From environment")
    monkeypatch.setenv("DB_HOST", "db")

    settings = Settings()

    assert settings.app_name == "From environment"
    assert settings.db_host == "db"


@pytest.mark.parametrize("name", ["DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME"])
def test_missing_required_database_variable_stops_start_with_clear_message(monkeypatch, name):
    monkeypatch.delenv(name)

    with pytest.raises(ConfigurationError, match=f"required environment variable {name} is not set"):
        load_settings()


def test_password_is_hidden_in_representation_and_errors(monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", "TopSecret42")
    monkeypatch.setenv("DB_MAX_CONNS", "0")

    with pytest.raises(ConfigurationError) as error:
        load_settings()

    assert "TopSecret42" not in str(error.value)
    monkeypatch.setenv("DB_MAX_CONNS", "5")
    assert "TopSecret42" not in repr(Settings())


def test_conninfo_escapes_special_characters_in_password(monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", "p@ss word'")

    conninfo = Settings().database_conninfo()

    assert "password='p@ss word\\''" in conninfo


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("APP_NAME", ""),
        ("APP_ENV", "staging"),
        ("HTTP_PORT", "0"),
        ("HTTP_PORT", "not-a-port"),
        ("DB_PORT", "70000"),
        ("DB_MAX_CONNS", "0"),
        ("DB_MAX_CONNS", "1000"),
        ("DB_HOST", ""),
    ],
)
def test_invalid_configuration_fails_before_serving_requests(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings()


def test_import_does_not_read_invalid_configuration():
    environment = os.environ.copy()
    environment["APP_ENV"] = "invalid-import-test"
    result = subprocess.run(
        [sys.executable, "-c", "import flower_shop.main; print('imported')"],
        env=environment,
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "imported"


def test_entrypoint_exits_with_message_when_database_is_not_configured():
    environment = {key: value for key, value in os.environ.items() if not key.startswith("DB_")}
    result = subprocess.run(
        [sys.executable, "-m", "flower_shop"],
        env=environment,
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )

    assert result.returncode == 1
    assert "[CONFIG] required environment variable DB_HOST is not set" in result.stderr
