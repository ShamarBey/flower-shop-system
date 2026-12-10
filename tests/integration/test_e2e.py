"""Сквозной сценарий через HTTP на реальной PostgreSQL (ЛР10, Ф4).

Регистрация → вход → черновик букета → заказ → карточка и список →
конфликт из-за нехватки остатка → удаление позиции → отмена и повторная отмена.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import psycopg
from psycopg.conninfo import conninfo_to_dict
import pytest

from flower_shop.config.settings import Settings
from flower_shop.domain.models import MovementType, Product, ProductType, Role, StockMovement, User
from flower_shop.main import create_app
from flower_shop.repository.postgres.products import PostgresProductRepository
from flower_shop.repository.postgres.stock import PostgresStockRepository
from flower_shop.repository.postgres.users import PostgresUserRepository

FLOWERS = UUID("10000000-0000-0000-0000-000000000001")
WAREHOUSE = UUID("20000000-0000-0000-0000-000000000001")
PASSWORD = "StrongPass123"


@pytest.fixture
def client(database_url, monkeypatch):
    params = conninfo_to_dict(database_url)
    monkeypatch.setenv("DB_HOST", params.get("host", "localhost"))
    monkeypatch.setenv("DB_PORT", str(params.get("port", 5432)))
    monkeypatch.setenv("DB_USER", params["user"])
    monkeypatch.setenv("DB_PASSWORD", params["password"])
    monkeypatch.setenv("DB_NAME", params["dbname"])
    with TestClient(create_app(Settings())) as test_client:
        yield test_client


@pytest.fixture
def rose(database_url) -> Product:
    """5 роз на складе; приход оформлен служебным пользователем."""
    with psycopg.connect(database_url) as connection:
        keeper = PostgresUserRepository(connection).create(
            User(email=f"keeper-{uuid4().hex[:8]}@example.com", password_hash="!",
                 full_name="Кладовщик", roles=(Role.STOCKKEEPER,))
        )
        product = PostgresProductRepository(connection).create(
            Product(category_id=FLOWERS, sku=f"E2E-{uuid4().hex[:8]}", name="Роза E2E",
                    product_type=ProductType.FLOWER, unit="stem", price=Decimal("300.00"))
        )
        PostgresStockRepository(connection).apply_movement(
            StockMovement(warehouse_id=WAREHOUSE, product_id=product.id, movement_type=MovementType.RECEIPT,
                          quantity=Decimal("5"), reason="поставка", created_by=keeper.id)
        )
    return product


def test_customer_journey_from_registration_to_cancellation(client, rose):
    email = f"student-{uuid4().hex[:8]}@example.com"

    # 1. Регистрация и вход
    registered = client.post("/api/v1/auth/register", json={
        "email": email, "password": PASSWORD, "full_name": "Анна Иванова", "phone": "+79991234567",
    })
    assert registered.status_code == 201, registered.text
    assert "password" not in registered.text and "password_hash" not in registered.text

    login = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/orders").status_code == 401

    # 2. Черновик букета: 3 розы
    draft = client.post("/api/v1/bouquet-drafts", json={"name": "Для мамы"}, headers=auth)
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]
    added = client.post(f"/api/v1/bouquet-drafts/{draft_id}/items",
                        json={"product_id": str(rose.id), "quantity": 3}, headers=auth)
    assert added.status_code == 201, added.text
    assert added.json()["total_price"] == 900.0
    assert client.post(f"/api/v1/bouquet-drafts/{draft_id}/validations", headers=auth).json()["valid"] is True

    # 3. Заказ, карточка и список
    scheduled = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    order_body = {"draft_id": draft_id, "fulfillment_type": "PICKUP", "scheduled_at": scheduled}
    created = client.post("/api/v1/orders", json=order_body, headers=auth)
    assert created.status_code == 201, created.text
    assert created.headers["Location"].endswith(created.json()["id"])
    order_id = created.json()["id"]
    assert client.get(f"/api/v1/orders/{order_id}", headers=auth).json()["status"] == "NEW"
    listed = client.get("/api/v1/orders", headers=auth).json()
    assert [order["id"] for order in listed["items"]] == [order_id]

    # 4. Конфликт: на складе осталось 2 розы из 5
    conflict = client.post("/api/v1/orders", json=order_body, headers=auth)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "CONFLICT"

    # 5. Удаление позиции из черновика
    item_id = added.json()["items"][0]["id"]
    assert client.delete(f"/api/v1/bouquet-drafts/{draft_id}/items/{item_id}", headers=auth).status_code == 204

    # 6. Отмена освобождает резерв; повторная отмена — конфликт
    cancelled = client.post(f"/api/v1/orders/{order_id}/cancellations", headers=auth)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    assert client.post(f"/api/v1/orders/{order_id}/cancellations", headers=auth).status_code == 409


def test_health_reports_database_up(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["db"]) == ("UP", "UP")
