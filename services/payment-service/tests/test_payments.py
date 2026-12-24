import json
import logging

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app import main, telemetry


@pytest.fixture
def client():
    main.faults = main.Faults()
    return TestClient(main.app)


def requests_total(status, route="/payments", method="POST"):
    labels = {"method": method, "route": route, "status": status}
    return REGISTRY.get_sample_value("http_requests_total", labels) or 0


def test_payment_succeeds_and_is_counted(client):
    before = requests_total("201")
    res = client.post("/payments", json={"order_id": "o1", "amount": 10})
    assert res.status_code == 201
    assert res.json()["status"] == "succeeded"
    assert requests_total("201") == before + 1


def test_invalid_amount_is_a_client_error(client):
    assert client.post("/payments", json={"order_id": "o1", "amount": 0}).status_code == 422


def test_injected_faults_are_counted_as_5xx(client):
    main.faults = main.Faults(error_rate=1)
    before = requests_total("503")
    assert client.post("/payments", json={"order_id": "o1", "amount": 10}).status_code == 503
    assert requests_total("503") == before + 1


def test_unknown_paths_share_one_route_label(client):
    before = requests_total("404", "unmatched", "GET")
    client.get("/no/such/1")
    client.get("/no/such/2")
    assert requests_total("404", "unmatched", "GET") == before + 2


def test_probes_are_not_measured(client):
    assert client.get("/health").status_code == 200
    body = client.get("/metrics").text
    assert "http_request_duration_seconds_bucket" in body
    assert 'route="/health"' not in body


def test_fault_endpoint_is_off_by_default(client):
    assert client.put("/admin/faults", json={"error_rate": 1}).status_code == 404


def test_logs_are_json():
    record = logging.LogRecord("payment", logging.INFO, "", 0, "hello", None, None)
    record.fields = {"status": 201}
    entry = json.loads(telemetry.JsonFormatter().format(record))
    assert entry["msg"] == "hello" and entry["status"] == 201 and entry["level"] == "info"
