from fastapi.testclient import TestClient

from flower_shop.config.settings import Settings
from flower_shop.service.health import HealthService
from tests.fakes import FakeProbe, make_app


def test_health_reports_up_when_database_is_available():
    app = make_app(Settings(app_name="Flower Shop QA", app_version="3.2.1", app_env="test"))

    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"status", "db", "app_name", "version", "environment", "uptime"}
    assert body["status"] == "UP"
    assert body["db"] == "UP"
    assert body["app_name"] == "Flower Shop QA"
    assert body["version"] == "3.2.1"
    assert body["environment"] == "test"
    assert isinstance(body["uptime"], (int, float)) and body["uptime"] >= 0


def test_health_returns_503_when_database_is_unavailable():
    probe = FakeProbe(available=False)

    with TestClient(make_app(probe=probe)) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json()["status"] == "DOWN"
    assert response.json()["db"] == "DOWN"


def test_health_recovers_after_database_returns():
    probe = FakeProbe(available=False)

    with TestClient(make_app(probe=probe)) as client:
        assert client.get("/api/v1/health").status_code == 503
        probe.available = True
        assert client.get("/api/v1/health").status_code == 200


def test_repeated_health_checks_have_nondecreasing_uptime():
    with TestClient(make_app()) as client:
        first = client.get("/api/v1/health").json()
        second = client.get("/api/v1/health").json()

    assert second["uptime"] >= first["uptime"] >= 0


def test_live_openapi_documents_public_health():
    with TestClient(make_app()) as client:
        specification = client.get("/openapi.json")

    assert specification.status_code == 200
    operation = specification.json()["paths"]["/api/v1/health"]["get"]
    assert {"200", "503"} <= set(operation["responses"])


def test_service_uses_elapsed_clock_instead_of_calendar_time():
    ticks = iter([100.0, 104.25])
    service = HealthService(
        "Flower Shop API", "1.0.0", "test", database=FakeProbe(), clock=lambda: next(ticks)
    )

    snapshot = service.get_health()

    assert snapshot.uptime == 4.25
    assert snapshot.status == "UP"
