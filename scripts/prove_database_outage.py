import argparse
import hashlib
import json
import os
import platform
import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import baseline
import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IMAGE = "ghcr.io/v0rein/ticket-reliability-lab@sha256:84abb90f1b709aa60a368a60aca5723d809fb23264259cb1c2128a0b6466f450"


def now() -> str:
    return datetime.now(UTC).isoformat()


def image_argument(value: str) -> str:
    if not re.fullmatch(r"ghcr\.io/v0rein/ticket-reliability-lab@sha256:[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError("Use a canonical GHCR sha256 image")
    return value


class Experiment:
    def __init__(self, image: str, output: Path) -> None:
        ports = []
        sockets = []
        try:
            for _ in range(3):
                listener = socket.socket()
                listener.bind(("127.0.0.1", 0))
                ports.append(listener.getsockname()[1])
                sockets.append(listener)
        finally:
            for listener in sockets:
                listener.close()
        self.project = f"ticket-lab-db-proof-{uuid4().hex}"
        self.output = output
        self.env = {**os.environ, "API_IMAGE": image, **dict(zip(
            ("API_PORT", "PROMETHEUS_PORT", "ALERTMANAGER_PORT"), map(str, ports), strict=True,
        ))}
        self.compose = ["docker", "compose", "-p", self.project, "-f", str(ROOT / "compose.database-experiment.yaml")]
        self.api, self.prom, self.am = [f"http://127.0.0.1:{port}" for port in ports]
        self.client = httpx.Client(timeout=5, trust_env=False)
        self.owned = False
        self.stopped = False
        self.report: dict[str, Any] = {
            "success": False, "started_at": now(), "project": self.project,
            "environment": {k: self.env[k] for k in ("API_IMAGE", "API_PORT", "PROMETHEUS_PORT", "ALERTMANAGER_PORT")},
            "http": [], "commands": [], "scope": "Local temporary database outage; no production HA claim",
        }
        self.targets = json.loads((ROOT / "reports/targets.json").read_text())

    def save(self) -> None:
        self.output.write_text(json.dumps(self.report, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    def command(self, *args: str) -> str:
        result = subprocess.run(list(args), cwd=ROOT, env=self.env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", check=False)
        self.report["commands"].append({"argv": args, "at": now(), "exit": result.returncode})
        if result.returncode:
            print(result.stderr, file=sys.stderr)
        result.check_returncode()
        return result.stdout

    def dc(self, *args: str) -> str:
        return self.command(*self.compose, *args)

    def request(self, method: str, path: str, status: int, key: str | None = None) -> Any:
        kwargs: dict[str, Any] = {}
        if key is not None:
            kwargs = {"json": {"acara_id": 900007}, "headers": {"Idempotency-Key": key}}
        response = self.client.request(method, self.api + path, **kwargs)
        body = response.json()
        self.report["http"].append({"at": now(), "method": method, "path": path, "status": response.status_code, "body": body})
        assert response.status_code == status, f"{method} {path}: expected {status}, got {response.status_code}"
        return body

    def database(self) -> dict[str, Any]:
        container_id = self.dc("ps", "-a", "-q", "postgres").strip()
        data = json.loads(self.command("docker", "inspect", container_id))[0]
        return {"id": data["Id"], "volumes": [m["Name"] for m in data["Mounts"] if m["Type"] == "volume"]}

    def workload(self, duration: int, prefix: str) -> dict[str, Any]:
        args = argparse.Namespace(url=self.api, acara_id=900006, duration=duration, concurrency=4, timeout=3, key_prefix=prefix)
        return baseline.run(args, {})

    def booking_state(self) -> dict[str, Any]:
        state: dict[str, Any] = json.loads(self.dc(
            "exec", "-T", "postgres", "psql", "-U", "ticket_lab", "-d", "ticket_lab", "-At", "-c",
            "SELECT json_build_object('sold', tiket_terjual, 'orders', "
            "(SELECT count(*) FROM pesanan WHERE acara_id=900006)) FROM acara WHERE id=900006"))
        return state

    def reconcile(self) -> None:
        uncertain = self.report["incident_traffic"]["uncertain_posts"]
        assert any(entry["outcome"] == "timeout" for entry in uncertain), "No actual POST timeout exercised"
        evidence: dict[str, Any] = {"before": self.booking_state(), "entries": []}
        self.report["reconciliation"] = evidence
        created = 0
        for entry in uncertain:
            key = entry["idempotency_ref"]
            first = self.client.post(self.api + "/pesanan", json=entry["body"], headers={"Idempotency-Key": key})
            assert first.status_code in (200, 201)
            order = first.json()
            assert order["acara_id"] == entry["body"]["acara_id"]
            replay = self.client.post(self.api + "/pesanan", json=entry["body"], headers={"Idempotency-Key": key})
            assert replay.status_code == 200 and replay.json() == order
            read = self.client.get(self.api + "/pesanan/" + order["id"])
            assert read.status_code == 200 and read.json() == order
            assert re.fullmatch(r"incident-\d{6}", key)
            stored = json.loads(self.dc(
                "exec", "-T", "postgres", "psql", "-U", "ticket_lab", "-d", "ticket_lab", "-At", "-c",
                "SELECT json_build_object('count',count(*),'id',min(id::text)) FROM pesanan "
                f"WHERE kunci_idempotensi='{key}' AND acara_id=900006"))
            assert stored == {"count": 1, "id": order["id"]}
            created += first.status_code == 201
            evidence["entries"].append({**entry, "retry_status": first.status_code, "replay_status": replay.status_code, "order": order, "stored": stored})
        evidence["after"] = self.booking_state()
        assert evidence["before"]["sold"] == evidence["before"]["orders"]
        assert evidence["after"]["sold"] == evidence["after"]["orders"]
        assert evidence["after"]["sold"] - evidence["before"]["sold"] == created
        assert len({e["order"]["id"] for e in evidence["entries"]}) == len(uncertain)
        evidence["new_orders"] = created
        self.save()

    def healthy(self, report: dict[str, Any]) -> None:
        target = self.targets["healthy"]
        totals = report["totals"]
        assert totals["attempts"] > 0
        assert totals["success_ratio"] >= target["success_ratio_min"], "Client success below frozen target"
        assert totals["successful_latency_seconds"]["p95"] is not None
        assert totals["successful_latency_seconds"]["p95"] <= target["successful_latency_p95_seconds_max"], "Latency above frozen target"
        assert totals["business_rejection"] == totals["unexpected_response"] == 0
        assert all(op["successes"] > 0 for op in report["operations"])
        assert not report["operation_limit_reached"]

    def alerts(self) -> dict[str, Any]:
        p = self.client.get(self.prom + "/api/v1/alerts")
        a = self.client.get(self.am + "/api/v2/alerts?active=true&silenced=false&inhibited=false")
        p.raise_for_status()
        a.raise_for_status()
        return {
            "prometheus": [x for x in p.json()["data"]["alerts"] if x["labels"]["alertname"].startswith("TicketLab") and x["state"] == "firing"],
            "alertmanager": [x for x in a.json() if x["labels"]["alertname"].startswith("TicketLab") and x["status"]["state"] == "active"],
        }

    def wait_alerts(self, firing: bool) -> dict[str, Any]:
        deadline = time.monotonic() + 30
        observed: dict[str, Any] = {}
        while time.monotonic() < deadline:
            observed = self.alerts()
            if firing:
                for source, entries in observed.items():
                    if source not in self.report["detection"] and any(x["labels"]["alertname"] == "TicketLabRequestFailures" for x in entries):
                        self.report["detection"][source] = {"at": now(), "seconds": time.monotonic() - self.fault_clock, "alerts": entries}
                if len(self.report["detection"]) == 2:
                    return observed
            elif not any(observed.values()):
                return observed
            time.sleep(0.25)
        raise AssertionError(f"Alert {'firing' if firing else 'resolution'} deadline exceeded: {observed}")

    def restore(self) -> None:
        if self.stopped:
            self.dc("start", "--wait", "--wait-timeout", "45", "postgres")
            self.stopped = False
            self.report["database_restored_at"] = now()

    def run(self) -> None:
        assert not self.dc("ps", "-a", "-q").strip(), "Generated project already exists"
        self.owned = True
        self.save()
        self.dc("up", "-d", "--wait", "postgres")
        self.dc("run", "--rm", "--no-deps", "bootstrap")
        self.dc("up", "-d", "--wait", "api", "prometheus", "alertmanager")
        self.report["database_before"] = self.database()
        self.report["docker"] = json.loads(self.command("docker", "info", "--format", '{"cpus":{{.NCPU}},"memory_bytes":{{.MemTotal}},"version":"{{.ServerVersion}}"}'))
        self.report["machine"] = {"platform": platform.platform(), "python": platform.python_version()}
        api_id = self.dc("ps", "-q", "api").strip()
        api_data = json.loads(self.command("docker", "inspect", api_id))[0]
        self.report["image"] = {"reference": api_data["Config"]["Image"], "id": api_data["Image"], "revision": api_data["Config"]["Labels"].get("org.opencontainers.image.revision")}
        self.dc("exec", "-T", "postgres", "psql", "-U", "ticket_lab", "-d", "ticket_lab", "-v", "ON_ERROR_STOP=1", "-c",
                "INSERT INTO acara (id,nama,kapasitas_tiket) VALUES (900006,'Outage Load',100000),(900007,'Outage Correctness',2)")
        before = self.request("POST", "/pesanan", 201, "before-outage")
        self.report["dataset_before"] = json.loads(self.dc(
            "exec", "-T", "postgres", "psql", "-U", "ticket_lab", "-d", "ticket_lab", "-At", "-c",
            "SELECT json_build_object('acara', (SELECT count(*) FROM acara), 'pesanan', "
            "(SELECT count(*) FROM pesanan), 'database_bytes', pg_database_size(current_database()), "
            "'load_capacity',100000,'correctness_capacity',2)"))
        self.report["baseline"] = self.workload(5, "baseline")
        self.save()
        self.healthy(self.report["baseline"])
        targets = self.client.get(self.prom + "/api/v1/targets")
        targets.raise_for_status()
        assert any(t["health"] == "up" for t in targets.json()["data"]["activeTargets"])
        self.report["frozen"] = {"at": now(), "targets": self.targets, "baseline_sha256": hashlib.sha256(json.dumps(self.report["baseline"], sort_keys=True).encode()).hexdigest(), "rules_sha256": hashlib.sha256((ROOT / "monitoring/prometheus/alerts.yaml").read_bytes()).hexdigest()}
        assert self.report["frozen"]["rules_sha256"] == self.targets["alert_rules_sha256"]
        assert not any(self.alerts().values()), "Start with no active alerts"
        self.report["metrics_before"] = self.client.get(self.api + "/metrics").text
        self.save()
        with ThreadPoolExecutor(max_workers=1) as executor:
            traffic = executor.submit(self.workload, 30, "incident")
            try:
                self.report["stop_requested_at"] = now()
                self.stopped = True
                self.dc("stop", "postgres")
                self.fault_clock = time.monotonic()
                self.report["fault_started_at"] = now()
                self.report["detection"] = {}
                assert self.request("GET", "/readyz", 503) == {"status": "not_ready"}
                assert self.request("POST", "/pesanan", 503, "during-outage") == {"status": "not_ready"}
                self.wait_alerts(True)
                self.report["metrics_during"] = self.client.get(self.api + "/metrics").text
                logs = self.dc("logs", "--no-log-prefix", "--tail", "200", "api")
                records = [json.loads(line) for line in logs.splitlines() if line.strip()]
                self.report["log_evidence"] = [r for r in records if r.get("event") == "database_error" or r.get("status") == 503]
            finally:
                self.restore()
                self.report["incident_traffic"] = traffic.result(timeout=40)
                self.save()
        self.reconcile()
        assert self.request("GET", "/readyz", 200) == {"status": "ready"}
        assert self.request("GET", f"/pesanan/{before['id']}", 200) == before
        assert self.request("POST", "/pesanan", 200, "before-outage") == before
        during = self.request("POST", "/pesanan", 201, "during-outage")
        assert self.request("POST", "/pesanan", 200, "during-outage") == during
        assert self.request("GET", f"/pesanan/{during['id']}", 200) == during
        assert before["id"] != during["id"]
        assert self.request("POST", "/pesanan", 409, "third-outage") == {"detail": "kapasitas_habis"}
        self.report["recovery"] = self.workload(2, "recovery")
        self.healthy(self.report["recovery"])
        self.report["resolved"] = self.wait_alerts(False)
        self.report["healthy_at"] = now()
        self.report["time_to_recover_seconds"] = time.monotonic() - self.fault_clock
        self.report["database_after"] = self.database()
        assert self.report["database_after"] == self.report["database_before"]
        assert self.report["log_evidence"], "Missing actual JSON error logs"
        metrics = self.report["metrics_during"]
        assert re.search(r'ticket_lab_database_errors_total [1-9]', metrics)
        assert 'outcome="server_error"' in metrics
        assert self.report["incident_traffic"]["totals"]["server_error"] > 0
        self.report["post_cleanup_traffic"] = self.workload(2, "cleanup")
        self.healthy(self.report["post_cleanup_traffic"])
        assert self.request("GET", f"/pesanan/{before['id']}", 200) == before
        assert self.request("POST", "/pesanan", 200, "during-outage") == during
        assert not any(self.alerts().values()), "Alerts reactivated during post-cleanup traffic"
        self.report["success"] = True

    def cleanup(self) -> None:
        if self.owned:
            self.restore()
            volumes = self.dc("ps", "-a", "-q", "postgres").strip()
            if volumes:
                self.report["retained_database"] = self.database()
            self.dc("down")
            for volume in self.report.get("retained_database", {}).get("volumes", []):
                inspected = json.loads(self.command("docker", "volume", "inspect", volume))[0]
                assert inspected["Name"] == volume
            self.report["cleanup"] = {"at": now(), "containers_stopped": True, "volume_deleted": False}
        self.client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Prove a real isolated PostgreSQL outage and recovery")
    if not __debug__:
        parser.error("Run without -O or PYTHONOPTIMIZE; assertions are required")
    parser.add_argument("--image", type=image_argument, default=DEFAULT_IMAGE)
    parser.add_argument("--output", type=Path, default=Path("reports/database-outage.json"))
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8"):
        pass
    experiment = Experiment(args.image, args.output)
    try:
        experiment.run()
    finally:
        error = sys.exception()
        if error is not None:
            experiment.report.update(success=False, error=f"{type(error).__name__}: {error}")
        try:
            experiment.cleanup()
        except (OSError, subprocess.SubprocessError, httpx.HTTPError, ValueError, AssertionError) as cleanup_error:
            experiment.report.update(success=False, cleanup_error=str(cleanup_error))
        experiment.report["completed_at"] = now()
        experiment.save()
        print(json.dumps({"output": str(args.output), "success": experiment.report["success"]}))
    if not experiment.report["success"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
