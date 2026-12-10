"""Конфигурация загружается явно в точке сборки приложения."""

from typing import Literal

from psycopg.conninfo import make_conninfo
from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        str_strip_whitespace=True,
        frozen=True,
        hide_input_in_errors=True,
    )

    app_name: str = Field(default="Flower Shop API", validation_alias="APP_NAME", min_length=1)
    app_version: str = Field(default="1.0.0", validation_alias="APP_VERSION", min_length=1)
    app_env: Literal["development", "test", "production"] = Field(
        default="development", validation_alias="APP_ENV"
    )
    http_host: str = Field(default="127.0.0.1", validation_alias="HTTP_HOST", min_length=1)
    http_port: int = Field(default=8000, validation_alias="HTTP_PORT", ge=1, le=65535)

    # Подключение к PostgreSQL (ЛР5): без значений по умолчанию для адреса и учетных данных.
    db_host: str = Field(validation_alias="DB_HOST", min_length=1)
    db_port: int = Field(default=5432, validation_alias="DB_PORT", ge=1, le=65535)
    db_user: str = Field(validation_alias="DB_USER", min_length=1)
    db_password: SecretStr = Field(validation_alias="DB_PASSWORD", min_length=1)
    db_name: str = Field(validation_alias="DB_NAME", min_length=1)
    db_max_conns: int = Field(default=10, validation_alias="DB_MAX_CONNS", ge=1, le=100)

    # JWT (ЛР9): секрет подписи HS256 только из окружения, в коде значения по умолчанию нет.
    jwt_secret: SecretStr = Field(validation_alias="JWT_SECRET", min_length=32)
    jwt_ttl: int = Field(default=3600, validation_alias="JWT_TTL", ge=60, le=86400)

    def database_conninfo(self) -> str:
        """Строка подключения libpq; спецсимволы пароля экранируются библиотекой."""
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            user=self.db_user,
            password=self.db_password.get_secret_value(),
            dbname=self.db_name,
            connect_timeout=3,
            application_name="flower-shop-api",
        )


class ConfigurationError(RuntimeError):
    """Понятное сообщение о неверной конфигурации без значений секретов."""


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        messages = []
        for issue in error.errors():
            name = str(issue["loc"][0]) if issue["loc"] else "configuration"
            if issue["type"] == "missing":
                messages.append(f"required environment variable {name} is not set")
            else:
                messages.append(f"environment variable {name} is invalid: {issue['msg']}")
        raise ConfigurationError("; ".join(messages)) from None
