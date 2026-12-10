"""Регистрация и вход на реальной PostgreSQL (ЛР9): HTTP → AuthService → users/user_roles/customer_profiles."""

from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
import pytest

from flower_shop.config.settings import Settings
from flower_shop.main import build_services, build_tokens, create_app
from flower_shop.repository.postgres.pool import PostgresProbe, connect
from flower_shop.repository.postgres.unit_of_work import PostgresUnitOfWorkFactory
from flower_shop.security import BcryptPasswordHasher
from flower_shop.service.health import HealthService


@pytest.fixture
def client(database_url):
    pool = connect(database_url, 2, target="test database")

    def factory(settings: Settings):
        health = HealthService(app_name="test", version="test", environment="test", database=PostgresProbe(pool))
        container = build_services(
            health, PostgresUnitOfWorkFactory(pool), tokens=build_tokens(settings), hasher=BcryptPasswordHasher(rounds=4)
        )
        return container, pool.close

    with TestClient(create_app(Settings(), container_factory=factory)) as test_client:
        yield test_client


def test_register_login_and_access_by_token(client, database_url):
    email = f"client-{uuid4().hex[:12]}@example.com"
    registration = {"email": email, "password": "Str0ng-pass", "full_name": "Анна Иванова", "phone": "+79991234567"}

    created = client.post("/api/v1/auth/register", json=registration)
    duplicate = client.post("/api/v1/auth/register", json={**registration, "email": email.upper()})
    wrong = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-pass"})
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Str0ng-pass"})

    assert created.status_code == 201 and "password" not in created.text
    assert created.json()["roles"] == ["CUSTOMER"] and created.json()["phone"] == "+79991234567"
    assert duplicate.status_code == 409 and duplicate.json()["error"]["message"] == "email is already registered"
    assert wrong.status_code == 401 and wrong.json()["error"]["message"] == "invalid email or password"
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=headers).json()["email"] == email
    assert client.get("/api/v1/orders", headers=headers).json()["total"] == 0
    assert client.post("/api/v1/products", json={}, headers=headers).status_code == 403

    with psycopg.connect(database_url) as connection:
        (password_hash,) = connection.execute("SELECT password_hash FROM users WHERE email = %s", (email,)).fetchone()
    assert password_hash.startswith("$2b$") and "Str0ng-pass" not in password_hash
