import json
from io import StringIO

from fastapi.testclient import TestClient

from app.core.observability import configure_logging
from app.main import app


def test_correlation_id_is_echoed_and_logged(monkeypatch):
    output = StringIO()
    monkeypatch.setattr("app.core.observability.sys.stdout", output)
    configure_logging()
    with TestClient(app) as client:
        response = client.get("/metrics", headers={"X-Correlation-ID": "lab9-test-42"})
    assert response.headers["X-Correlation-ID"] == "lab9-test-42"
    records = [
        json.loads(line)
        for line in output.getvalue().splitlines()
        if line.startswith("{")
    ]
    assert any(
        row.get("event") == "http_request" and row.get("correlation_id") == "lab9-test-42"
        for row in records
    )


def test_invalid_correlation_id_is_replaced():
    with TestClient(app) as client:
        response = client.get("/menu/items", headers={"X-Correlation-ID": "bad value"})
    generated = response.headers["X-Correlation-ID"]
    assert generated != "bad value"
    assert len(generated) == 36


def test_metrics_endpoint_exposes_http_instrumentation():
    with TestClient(app) as client:
        client.get("/menu/items")
        response = client.get("/metrics")
    assert response.status_code == 200
    assert "sirius_http_requests_total" in response.text
    assert "sirius_http_request_duration_seconds" in response.text
