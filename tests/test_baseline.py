import json
import re
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any
from uuid import uuid4

import pytest

RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "baseline.py"


@contextmanager
def service(mode: str) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            if mode == "connection_error":
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                self.close_connection = True
                return
            if mode == "timeout":
                time.sleep(0.15)
            if mode in ("drain", "drain_timeout"):
                time.sleep(0.35)
            if mode == "invalid":
                self.reply(200, {"status": "ready"})
            elif mode == "redirect":
                self.reply(307, {}, {"Location": "/acara"})
            elif mode == "server_error":
                self.reply(503, {"status": "not_ready"})
            else:
                self.reply(200, [{"id": 42, "nama": "Baseline", "kapasitas_tiket": 100000}])

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if mode == "post_timeout":
                time.sleep(0.15)
            if mode == "business_rejection":
                self.reply(409, {"detail": "kapasitas_habis"})
            elif mode == "invalid":
                self.reply(200, {"id": str(uuid4()), "acara_id": body["acara_id"]})
            else:
                self.reply(201, {"id": str(uuid4()), "acara_id": body["acara_id"]})

        def reply(
            self, status: int, body: Any, headers: dict[str, str] | None = None
        ) -> None:
            encoded = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            try:
                self.wfile.write(encoded)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def invoke(url: str, output: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable, str(RUNNER), "--url", url, "--acara-id", "42",
            "--duration", "0.4", "--concurrency", "1", "--timeout", "0.05",
            "--output", str(output), *extra,
        ],
        check=False, text=True, capture_output=True, timeout=10,
    )


@pytest.mark.parametrize(
    "mode,outcome",
    [
        ("timeout", "timeout"),
        ("connection_error", "connection_error"),
        ("business_rejection", "business_rejection"),
        ("server_error", "server_error"),
        ("redirect", "unexpected_response"),
        ("invalid", "unexpected_response"),
    ],
)
def test_report_keeps_failed_attempts_in_denominator(
    tmp_path: Path, mode: str, outcome: str
) -> None:
    output = tmp_path / "report.json"
    with service(mode) as url:
        result = invoke(url, output)
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    totals = report["totals"]
    assert totals[outcome] > 0
    assert report["baseline_eligible"] is False
    assert totals["attempts"] == totals["successes"] + totals[outcome]
    assert totals["success_ratio"] == totals["successes"] / totals["attempts"]
    assert totals["successful_latency_seconds"]["sample_count"] == totals["successes"]
    assert report["actual_duration_seconds"] >= 0.4
    if mode == "business_rejection":
        assert report["baseline_eligible"] is False
        assert report["operations"][1]["business_rejection"] > 0
    if mode == "invalid":
        assert totals["successes"] == 0
        assert totals["successful_latency_seconds"]["p99"] is None
    summary = json.loads(result.stdout)
    assert summary["totals"] == totals


def test_connection_refusal_is_not_missing_from_denominator(tmp_path: Path) -> None:
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        result = invoke(
            f"http://127.0.0.1:{unavailable.getsockname()[1]}", tmp_path / "report.json"
        )
    assert result.returncode == 0, result.stderr
    totals = json.loads(result.stdout)["totals"]
    assert totals["connection_error"] == totals["attempts"] > 0
    assert json.loads(result.stdout)["baseline_eligible"] is False
    assert totals["success_ratio"] == 0
    assert totals["successful_latency_seconds"]["p50"] is None


@pytest.mark.parametrize(
    "mode,timeout,outcome,minimum_duration",
    [("drain", "1", "successes", 0.35), ("drain_timeout", "0.3", "timeout", 0.3)],
)
def test_inflight_result_is_included_after_scheduling_deadline(
    tmp_path: Path, mode: str, timeout: str, outcome: str, minimum_duration: float
) -> None:
    output = tmp_path / "report.json"
    with service(mode) as url:
        result = invoke(url, output, "--duration", "0.2", "--timeout", timeout)
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    assert report["actual_duration_seconds"] >= minimum_duration
    assert report["totals"]["attempts"] == report["totals"][outcome] == 1
    assert report["operations"][0][outcome] == 1


def test_successful_percentiles_and_environment_metadata(tmp_path: Path) -> None:
    output = tmp_path / "report.json"
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps({"machine": "isolated HTTP test", "dataset": {"acara": 1}}))
    with service("success") as url:
        result = invoke(url, output, "--metadata", str(metadata))
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    assert report["metadata"] == {"machine": "isolated HTTP test", "dataset": {"acara": 1}}
    assert report["totals"]["success_ratio"] == 1
    assert report["baseline_eligible"] is True
    assert report["ended_at_utc"] >= report["started_at_utc"]
    for operation in [*report["operations"], report["totals"]]:
        latency = operation["successful_latency_seconds"]
        assert operation["successes"] > 0
        assert latency["sample_count"] == operation["successes"]
        assert 0 < latency["p50"] <= latency["p95"] <= latency["p99"]


@pytest.mark.parametrize(
    "extra",
    [
        ("--duration", "nan"), ("--duration", "0"), ("--timeout", "-1"),
        ("--concurrency", "0"), ("--acara-id", "0"),
        ("--url", "http://user:password@127.0.0.1"),
    ],
)
def test_invalid_parameters_exit_nonzero(tmp_path: Path, extra: tuple[str, ...]) -> None:
    result = invoke("http://127.0.0.1:1", tmp_path / "report.json", *extra)
    assert result.returncode != 0
    assert not (tmp_path / "report.json").exists()


def test_bad_metadata_and_output_fail_before_traffic(tmp_path: Path) -> None:
    metadata = tmp_path / "metadata.json"
    metadata.write_text("not JSON")
    result = invoke(
        "http://127.0.0.1:1", tmp_path / "report.json", "--metadata", str(metadata)
    )
    assert result.returncode != 0
    assert not (tmp_path / "report.json").exists()
    result = invoke("http://127.0.0.1:1", tmp_path / "absent" / "report.json")
    assert result.returncode != 0


def test_post_timeout_preserves_retriable_key_and_payload(tmp_path: Path) -> None:
    output = tmp_path / "report.json"
    with service("post_timeout") as url:
        result = invoke(url, output)
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    uncertain = report["uncertain_posts"]
    assert len(uncertain) == report["operations"][1]["timeout"] > 0
    assert len({entry["idempotency_ref"] for entry in uncertain}) == len(uncertain)
    for entry in uncertain:
        assert re.fullmatch(r"load-\d{6}", entry["idempotency_ref"])
        assert entry["body"] == {"acara_id": 42}
        assert entry["outcome"] == "timeout"
