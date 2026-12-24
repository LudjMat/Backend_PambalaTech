"""Tests for the FastAPI application and the /health endpoint."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def test_app_initializes():
    assert app.title == "PambalaTech API"
    paths = {getattr(route, "path", None) for route in app.routes}
    paths.discard(None)
    assert "/health" in paths
    assert "/docs" in paths


def test_health_endpoint_shape(client):
    response = client.get("/health")
    assert response.status_code in (200, 503)
    body = response.json()
    assert body["service"] == "pambalatech-api"
    assert body["status"] in ("healthy", "degraded")
    assert body["database"] in ("connected", "unavailable")
    # No sensitive data may leak
    assert "DATABASE_URL" not in response.text
    assert "password" not in response.text.lower()


def test_health_consistency(client):
    response = client.get("/health")
    body = response.json()
    if body["database"] == "connected":
        assert response.status_code == 200
        assert body["status"] == "healthy"
    else:
        assert response.status_code == 503
        assert body["status"] == "degraded"
