import io
import json
import logging
import os
from datetime import datetime
from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

MetricKey = tuple[str, tuple[tuple[str, str], ...]]


def scrape(client: TestClient) -> tuple[str, dict[MetricKey, float]]:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain; version=")
    return response.text, {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in text_string_to_metric_families(response.text)
        for sample in family.samples
    }


def value(
    metrics: dict[MetricKey, float], name: str, **labels: str
) -> float:
    return metrics.get((name, tuple(sorted(labels.items()))), 0)


def total_requests(metrics: dict[MetricKey, float]) -> float:
    return sum(
        sample_value
        for (name, _), sample_value in metrics.items()
        if name == "ticket_lab_http_requests_total"
    )


def test_booking_metrics_outcomes_and_private_logs(
    client: TestClient, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    caplog.set_level(logging.INFO, logger="ticket_lab.telemetry")
    sentinel = "private-telemetry-sentinel"
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO acara (id, nama, kapasitas_tiket) VALUES (1, %s, 1)",
            (sentinel,),
        )
    _, before = scrape(client)
    created = client.post(
        f"/pesanan?secret={sentinel}",
        json={"acara_id": 1},
        headers={"Idempotency-Key": sentinel, "X-Private": sentinel},
    )
    assert created.status_code == 201
    order_id = created.json()["id"]
    replay = client.post(
        "/pesanan", json={"acara_id": 1}, headers={"Idempotency-Key": sentinel}
    )
    assert replay.status_code == 200
    assert replay.json() == created.json()
    assert client.get(f"/pesanan/{order_id}").json() == created.json()
    assert client.post(
        "/pesanan", json={"acara_id": 1}, headers={"Idempotency-Key": "second"}
    ).status_code == 409
    assert client.post(
        "/pesanan", json={"acara_id": 999}, headers={"Idempotency-Key": "missing"}
    ).status_code == 404
    assert client.get(f"/pesanan/{uuid4()}").status_code == 404
    assert client.get(f"/pesanan/{sentinel}").status_code == 422
    assert client.get("/pesanan/another-invalid-uuid").status_code == 422
    assert client.post(
        "/pesanan", json={"acara_id": sentinel}, headers={"Idempotency-Key": sentinel}
    ).status_code == 422
    assert client.get(f"/{sentinel}?token={sentinel}").status_code == 404
    assert client.get("/another-unmatched-path").status_code == 404
    assert client.request("PRIVATE-METHOD", f"/{sentinel}").status_code == 404
    assert client.get("/readyz").status_code == 200
    text, after = scrape(client)

    expected = {
        ("POST", "/pesanan", "success"): 2,
        ("GET", "/pesanan/{pesanan_id}", "success"): 1,
        ("POST", "/pesanan", "business_rejection"): 2,
        ("GET", "/pesanan/{pesanan_id}", "business_rejection"): 1,
        ("POST", "/pesanan", "invalid_request"): 1,
        ("GET", "/pesanan/{pesanan_id}", "invalid_request"): 2,
        ("GET", "unmatched", "invalid_request"): 2,
        ("OTHER", "unmatched", "invalid_request"): 1,
    }
    for (method, route, outcome), count in expected.items():
        labels = {"method": method, "route": route, "outcome": outcome}
        for name in (
            "ticket_lab_http_requests_total",
            "ticket_lab_http_request_duration_seconds_count",
        ):
            assert value(after, name, **labels) - value(before, name, **labels) == count
    assert total_requests(after) - total_requests(before) == 12
    assert sentinel not in text
    assert order_id not in text
    assert "another-invalid-uuid" not in text
    assert "another-unmatched-path" not in text
    assert "PRIVATE-METHOD" not in text
    assert sentinel not in caplog.text
    assert order_id not in caplog.text
    records = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "ticket_lab.telemetry"
    ]
    assert len(records) == 12
    assert {record["status"] for record in records} == {200, 201, 404, 409, 422}
    for record in records:
        assert set(record) == {
            "timestamp", "event", "method", "route", "status", "outcome", "duration_seconds"
        }
        assert record["event"] == "http_request"
        assert datetime.fromisoformat(record["timestamp"]).utcoffset().total_seconds() == 0
        assert record["duration_seconds"] >= 0


def test_probes_scrapes_and_redirects_do_not_inflate_success(client: TestClient) -> None:
    _, before = scrape(client)
    assert client.get("/readyz").status_code == 200
    scrape(client)
    _, after_probes = scrape(client)
    assert after_probes == before
    assert client.get("/acara/", follow_redirects=False).status_code == 307
    _, after_redirect = scrape(client)
    assert total_requests(after_redirect) - total_requests(before) == 1
    assert value(
        after_redirect, "ticket_lab_http_requests_total",
        method="GET", route="unmatched", outcome="unexpected_response",
    ) - value(
        before, "ticket_lab_http_requests_total",
        method="GET", route="unmatched", outcome="unexpected_response",
    ) == 1
    assert sum(
        sample_value
        for (name, labels), sample_value in after_redirect.items()
        if name == "ticket_lab_http_requests_total" and ("outcome", "success") in labels
    ) == sum(
        sample_value
        for (name, labels), sample_value in before.items()
        if name == "ticket_lab_http_requests_total" and ("outcome", "success") in labels
    )


def test_real_database_denial_counts_errors_without_details(
    client: TestClient, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    caplog.set_level(logging.INFO, logger="ticket_lab.telemetry")
    database_name = conninfo_to_dict(database_url)["dbname"]
    _, before = scrape(client)
    with psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as connection:
        connection.execute(
            sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(
                sql.Identifier(database_name)
            )
        )
        try:
            response = client.get("/acara")
            readiness = client.get("/readyz")
        finally:
            connection.execute(
                sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(
                    sql.Identifier(database_name)
                )
            )
    text, after = scrape(client)
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert readiness.status_code == 503
    assert value(after, "ticket_lab_database_errors_total") - value(
        before, "ticket_lab_database_errors_total"
    ) == 2
    assert value(
        after, "ticket_lab_http_requests_total",
        method="GET", route="/acara", outcome="server_error",
    ) - value(
        before, "ticket_lab_http_requests_total",
        method="GET", route="/acara", outcome="server_error",
    ) == 1
    assert total_requests(after) - total_requests(before) == 1
    assert database_url not in caplog.text
    assert database_name not in caplog.text
    assert database_name not in text
    records = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "ticket_lab.telemetry"
    ]
    database_records = [record for record in records if record["event"] == "database_error"]
    assert len(database_records) == 2
    assert all(set(record) == {"timestamp", "event"} for record in database_records)
    assert client.get("/acara").status_code == 200


def test_unhandled_exception_is_server_error_without_exception_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from ticket_lab.main import metrics
    from ticket_lab.telemetry import HttpTelemetry

    caplog.set_level(logging.WARNING)
    caplog.set_level(logging.INFO, logger="ticket_lab.telemetry")
    app = FastAPI()
    app.add_middleware(HttpTelemetry)
    app.add_api_route("/metrics", metrics, methods=["GET"])

    @app.get("/telemetry-test-error")
    def fail() -> None:
        raise RuntimeError("private-exception-sentinel")

    with TestClient(app, raise_server_exceptions=False) as client:
        _, before = scrape(client)
        response = client.get("/telemetry-test-error")
        text, after = scrape(client)
    assert response.status_code == 500
    assert value(
        after, "ticket_lab_http_requests_total",
        method="GET", route="/telemetry-test-error", outcome="server_error",
    ) - value(
        before, "ticket_lab_http_requests_total",
        method="GET", route="/telemetry-test-error", outcome="server_error",
    ) == 1
    assert "private-exception-sentinel" not in caplog.text
    assert "private-exception-sentinel" not in text
    record = json.loads(caplog.records[-1].getMessage())
    assert record["event"] == "http_request"
    assert record["status"] == 500
    assert record["outcome"] == "server_error"


def test_system_log_formatter_drops_message_and_traceback() -> None:
    from ticket_lab.telemetry import JsonFormatter

    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("uvicorn.error")
    logger.addHandler(handler)
    try:
        try:
            raise RuntimeError("private-system-sentinel")
        except RuntimeError:
            logger.exception("URL /private-system-sentinel?secret=password")
    finally:
        logger.removeHandler(handler)
    record = json.loads(output.getvalue())
    assert set(record) == {"timestamp", "level", "logger", "event"}
    assert record["level"] == "ERROR"
    assert record["logger"] == "uvicorn.error"
    assert record["event"] == "system"
    assert "private-system-sentinel" not in output.getvalue()
    assert "password" not in output.getvalue()
