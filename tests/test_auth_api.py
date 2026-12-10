"""Тесты безопасности на уровне HTTP (ЛР9): регистрация, вход, 401 и 403. БД не нужна.

Токены — настоящие JWT, подписанные тестовым JWT_SECRET из conftest.py.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
import jwt
import pytest

from flower_shop.config.settings import Settings
from flower_shop.domain.errors import AlreadyExistsError, NotFoundError
from flower_shop.domain.models import FulfillmentType, Order, OrderStatus, Product, ProductType, Role, User
from flower_shop.main import build_tokens
from flower_shop.security import BcryptPasswordHasher
from flower_shop.service.auth import AuthService
from flower_shop.service.orders import OrderService
from tests.fakes import auth_header, make_app, token_for

PRODUCT = {
    "category_id": "10000000-0000-0000-0000-000000000001",
    "sku": "ROSE-RED",
    "name": "Роза красная",
    "product_type": "FLOWER",
    "unit": "stem",
    "price": 350,
}
REGISTRATION = {
    "email": "anna@example.com",
    "password": "Str0ng-pass",
    "full_name": "Анна Иванова",
    "phone": "+79991234567",
}


class InMemoryUsers:
    """Хранилище пользователей в памяти вместо PostgreSQL; UNIQUE email как в БД."""

    def __init__(self) -> None:
        self.rows: dict[str, User] = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    @property
    def users(self):
        return self

    def get_by_email(self, email: str) -> User:
        if email not in self.rows:
            raise NotFoundError("user not found")
        return self.rows[email]

    def get_by_id(self, user_id) -> User:
        return next(u for u in self.rows.values() if u.id == user_id)

    def create(self, user: User) -> User:
        if user.email in self.rows:
            raise AlreadyExistsError("record already exists (users_email_key)")
        user.id, user.created_at = uuid4(), datetime.now(UTC)
        self.rows[user.email] = user
        return user


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["requestId"] == response.headers["X-Request-ID"]
    return error


def order_of(owner, status=OrderStatus.NEW) -> Order:
    return Order(id=uuid4(), customer_id=owner, fulfillment_type=FulfillmentType.PICKUP, items=[], status=status,
                 number="FS-20261210-0001", created_at=datetime.now(UTC))


@pytest.fixture
def storage():
    return InMemoryUsers()


@pytest.fixture
def products():
    return MagicMock()


@pytest.fixture
def order_uow():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    return uow


@pytest.fixture
def client(storage, products, order_uow):
    auth = AuthService(lambda: storage, BcryptPasswordHasher(rounds=4), build_tokens(Settings()))
    orders = OrderService(lambda: order_uow, clock=lambda: datetime.now(UTC))
    app = make_app(auth=auth, products=products, orders=orders)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


# --- Регистрация и вход -----------------------------------------------------------


def test_register_returns_201_without_password_and_stores_bcrypt_hash(client, storage):
    response = client.post("/api/v1/auth/register", json=REGISTRATION)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "anna@example.com"
    assert body["roles"] == ["CUSTOMER"] and body["role"] == "CUSTOMER"
    assert "password" not in response.text and "password_hash" not in response.text
    stored = storage.rows["anna@example.com"].password_hash
    assert stored.startswith("$2b$") and REGISTRATION["password"] not in stored


def test_register_with_existing_email_is_conflict(client):
    client.post("/api/v1/auth/register", json=REGISTRATION)

    error = assert_error(client.post("/api/v1/auth/register", json=REGISTRATION), 409, "CONFLICT")

    assert error["message"] == "email is already registered"


def test_register_validates_email_and_password_length(client):
    body = {**REGISTRATION, "email": "not-an-email", "password": "short"}

    error = assert_error(client.post("/api/v1/auth/register", json=body), 400, "VALIDATION_ERROR")

    assert {d["field"] for d in error["details"]} == {"email", "password"}


def test_login_returns_jwt_with_user_id_and_role(client):
    user_id = client.post("/api/v1/auth/register", json=REGISTRATION).json()["id"]

    response = client.post("/api/v1/auth/login", json={"email": "anna@example.com", "password": "Str0ng-pass"})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer" and body["expires_in"] == 3600
    claims = jwt.decode(body["access_token"], options={"verify_signature": False})
    assert claims["sub"] == user_id and claims["role"] == "CUSTOMER" and claims["exp"] - claims["iat"] == 3600
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["id"] == user_id


def test_wrong_password_and_unknown_email_get_the_same_401(client):
    client.post("/api/v1/auth/register", json=REGISTRATION)

    wrong = client.post("/api/v1/auth/login", json={"email": "anna@example.com", "password": "wrong-pass"})
    unknown = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "Str0ng-pass"})

    for response in (wrong, unknown):
        error = assert_error(response, 401, "UNAUTHORIZED")
        assert error["message"] == "invalid email or password"
        assert response.headers["WWW-Authenticate"] == "Bearer"


# --- 401: нет токена, поврежден, истек, чужая подпись ------------------------------


def test_protected_endpoint_without_token_is_401(client):
    assert_error(client.get("/api/v1/orders"), 401, "UNAUTHORIZED")
    assert_error(client.post("/api/v1/bouquet-drafts"), 401, "UNAUTHORIZED")
    assert_error(client.get("/api/v1/auth/me", headers={"Authorization": "Basic YTpi"}), 401, "UNAUTHORIZED")


def test_corrupted_token_is_401(client):
    response = client.get("/api/v1/orders", headers={"Authorization": "Bearer invalid.token"})

    assert assert_error(response, 401, "UNAUTHORIZED")["message"] == "invalid token"


def test_expired_token_is_401(client):
    token = token_for(Role.CUSTOMER, issued_at=datetime.now(UTC) - timedelta(hours=2))

    response = client.get("/api/v1/orders", headers={"Authorization": f"Bearer {token}"})

    assert assert_error(response, 401, "UNAUTHORIZED")["message"] == "token has expired"


def test_token_signed_with_another_secret_is_401(client):
    forged = jwt.encode({"sub": str(uuid4()), "role": "ADMIN", "roles": ["ADMIN"], "iat": 1, "exp": 4102444800},
                        "attacker-secret-attacker-secret-0000", algorithm="HS256")

    assert_error(client.post("/api/v1/products", json=PRODUCT, headers={"Authorization": f"Bearer {forged}"}),
                 401, "UNAUTHORIZED")


def test_public_endpoints_do_not_need_token(client, products):
    products.list.return_value = MagicMock(items=[], limit=20, offset=0, total=0)

    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/products").status_code == 200


# --- 403: роль и владение ---------------------------------------------------------


def test_customer_cannot_create_product_but_admin_can(client, products):
    products.create.return_value = Product(
        id=uuid4(), category_id=uuid4(), sku="ROSE-RED", name="Роза красная", product_type=ProductType.FLOWER,
        unit="stem", price=Decimal("350.00"), created_at=datetime.now(UTC),
    )

    assert_error(client.post("/api/v1/products", json=PRODUCT, headers=auth_header(Role.CUSTOMER)), 403, "FORBIDDEN")
    products.create.assert_not_called()

    assert client.post("/api/v1/products", json=PRODUCT, headers=auth_header(Role.ADMIN)).status_code == 201
    products.create.assert_called_once()


def test_archived_products_are_visible_to_manager_only(client, products):
    products.list.return_value = MagicMock(items=[], limit=20, offset=0, total=0)

    assert_error(client.get("/api/v1/products?is_active=false"), 403, "FORBIDDEN")
    assert_error(client.get("/api/v1/products?is_active=false", headers=auth_header(Role.CUSTOMER)), 403, "FORBIDDEN")
    assert client.get("/api/v1/products?is_active=false", headers=auth_header(Role.MANAGER)).status_code == 200


def test_customer_cannot_view_or_cancel_another_customers_order(client, order_uow):
    order = order_of(owner=uuid4())
    order_uow.orders.get_by_id.return_value = order
    order_uow.orders.get_for_update.return_value = order
    stranger = auth_header(Role.CUSTOMER)

    assert_error(client.get(f"/api/v1/orders/{order.id}", headers=stranger), 403, "FORBIDDEN")
    assert_error(client.post(f"/api/v1/orders/{order.id}/cancellations", headers=stranger), 403, "FORBIDDEN")
    order_uow.stock.release.assert_not_called()


def test_owner_and_florist_can_view_order(client, order_uow):
    owner = uuid4()
    order = order_of(owner=owner)
    order_uow.orders.get_by_id.return_value = order

    assert client.get(f"/api/v1/orders/{order.id}", headers=auth_header(Role.CUSTOMER, user_id=owner)).status_code == 200
    assert client.get(f"/api/v1/orders/{order.id}", headers=auth_header(Role.FLORIST)).status_code == 200


def test_stockkeeper_cannot_list_orders_and_customer_cannot_see_stock(client, order_uow):
    assert_error(client.get("/api/v1/orders", headers=auth_header(Role.STOCKKEEPER)), 403, "FORBIDDEN")
    assert_error(client.get("/api/v1/inventory/stock", headers=auth_header(Role.CUSTOMER)), 403, "FORBIDDEN")
    order_uow.orders.list.assert_not_called()


def test_customer_lists_only_own_orders(client, order_uow):
    owner = uuid4()
    order_uow.orders.list.return_value = ([], 0)

    response = client.get("/api/v1/orders?status=NEW", headers=auth_header(Role.CUSTOMER, user_id=owner))

    assert response.status_code == 200
    order_uow.orders.list.assert_called_once_with(20, 0, customer_id=owner, status=OrderStatus.NEW)


def test_customer_cannot_change_order_status(client, order_uow):
    response = client.patch(f"/api/v1/orders/{uuid4()}/status", json={"status": "COMPLETED"},
                            headers=auth_header(Role.CUSTOMER))

    assert_error(response, 403, "FORBIDDEN")
    order_uow.orders.get_for_update.assert_not_called()
