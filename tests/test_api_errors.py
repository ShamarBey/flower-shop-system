"""Тесты на уровне HTTP (ЛР8): валидация, единый формат ошибок, X-Request-ID. БД не нужна."""

import logging
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from flower_shop.domain.errors import ConflictError, InvalidInputError, NotFoundError
from flower_shop.domain.models import Role
from tests.fakes import auth_header, make_app

VALID_PRODUCT = {
    "category_id": "10000000-0000-0000-0000-000000000001",
    "sku": "ROSE-RED",
    "name": "Роза красная",
    "product_type": "FLOWER",
    "unit": "stem",
    "price": 350,
}


@pytest.fixture
def products():
    return MagicMock()


@pytest.fixture
def client(products):
    # С ЛР9 изменение каталога требует JWT менеджера; публичные запросы токен не мешает.
    with TestClient(make_app(products=products), headers=auth_header(Role.MANAGER),
                    raise_server_exceptions=False) as test_client:
        yield test_client


def assert_error(response, status: int, code: str):
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code
    assert error["requestId"] == response.headers["X-Request-ID"]
    assert error["timestamp"].endswith("Z")
    return error


def test_several_invalid_fields_are_reported_together(client, products):
    body = {**VALID_PRODUCT, "name": "", "price": -10, "min_quantity": 0}

    error = assert_error(client.post("/api/v1/products", json=body), 400, "VALIDATION_ERROR")

    assert {d["field"] for d in error["details"]} == {"name", "price", "min_quantity"}
    products.create.assert_not_called()


def test_relation_between_two_fields_is_validated(client):
    body = {**VALID_PRODUCT, "min_quantity": 5, "max_quantity": 2}

    error = assert_error(client.post("/api/v1/products", json=body), 400, "VALIDATION_ERROR")

    assert error["details"][0]["field"] == "max_quantity"


def test_delivery_without_address_is_rejected_by_dto(client):
    body = {"draft_id": str(uuid4()), "fulfillment_type": "DELIVERY", "scheduled_at": "2027-01-15T09:00:00Z"}

    error = assert_error(client.post("/api/v1/orders", json=body), 400, "VALIDATION_ERROR")

    assert error["details"][0]["field"] == "delivery_address"


def test_unknown_field_is_rejected_as_malformed(client):
    error = assert_error(client.post("/api/v1/products", json={**VALID_PRODUCT, "role": "admin"}), 400, "MALFORMED_JSON")

    assert error["details"] == [{"field": "role", "issue": "unknown field"}]


def test_syntax_error_in_json_is_malformed(client):
    response = client.post("/api/v1/products", content='{"name":', headers={"Content-Type": "application/json"})

    assert_error(response, 400, "MALFORMED_JSON")


def test_query_and_path_parameters_are_validated(client):
    limit = assert_error(client.get("/api/v1/products?limit=1000"), 400, "VALIDATION_ERROR")
    path = assert_error(client.get("/api/v1/products/abc"), 400, "VALIDATION_ERROR")

    assert limit["details"][0]["field"] == "limit"
    assert path["details"][0]["field"] == "product_id"


def test_not_found_from_service_and_unknown_path(client, products):
    products.get.side_effect = NotFoundError("product not found")

    assert_error(client.get(f"/api/v1/products/{uuid4()}"), 404, "NOT_FOUND")
    assert_error(client.get("/api/v1/no-such-path"), 404, "NOT_FOUND")


def test_business_rule_and_conflict_codes(client, products):
    products.replace.side_effect = InvalidInputError("bad")
    products.delete.side_effect = ConflictError("product is used")

    assert_error(client.put(f"/api/v1/products/{uuid4()}", json=VALID_PRODUCT), 400, "INVALID_INPUT")
    assert_error(client.delete(f"/api/v1/products/{uuid4()}"), 409, "CONFLICT")


def test_internal_error_is_hidden_from_client_but_logged_with_request_id(client, products, caplog):
    products.get.side_effect = RuntimeError('relation "products" does not exist')

    with caplog.at_level(logging.ERROR):
        response = client.get(f"/api/v1/products/{uuid4()}")

    error = assert_error(response, 500, "INTERNAL_ERROR")
    assert error["message"] == "internal server error"
    assert "relation" not in response.text
    assert 'relation "products" does not exist' in caplog.text


def test_every_response_has_request_id(client):
    first = client.get("/api/v1/health")
    second = client.get("/api/v1/health")

    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]


def test_access_log_has_request_fields_and_no_secrets(client, caplog):
    import json as _json

    with caplog.at_level(logging.INFO, logger="flower_shop.access"):
        response = client.get("/api/v1/health?token=secret", headers={"Authorization": "Bearer secret-token"})

    record = next(r for r in caplog.records if r.name == "flower_shop.access")
    entry = _json.loads(record.getMessage())
    assert entry["requestId"] == response.headers["X-Request-ID"]
    assert (entry["method"], entry["path"], entry["status"]) == ("GET", "/api/v1/health", 200)
    assert entry["latency_ms"] >= 0
    assert "secret" not in record.getMessage()
