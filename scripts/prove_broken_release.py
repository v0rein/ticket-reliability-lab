import argparse
import hashlib
import json
import os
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
SOURCE = "https://github.com/v0rein/ticket-reliability-lab"
REVISION = re.compile(r"[0-9a-fA-F]{40}")
BROKEN_ID = re.compile(r"sha256:[0-9a-f]{64}")


def validate_image_scan_report(parsed: Any, expected_image: str) -> dict[str, Any]:
    assert isinstance(parsed, dict), "Trivy report is not a JSON object"
    assert parsed.get("ArtifactType") == "container_image", "Trivy report is not a container image scan"
    artifact_name: Any = parsed.get("ArtifactName")
    assert artifact_name == expected_image, (
        f"Trivy report ArtifactName {artifact_name!r} does not match --broken-image {expected_image}"
    )
    results_any: Any = parsed.get("Results")
    assert isinstance(results_any, list), "Trivy report missing Results list; refusing broken-release proof"
    high = 0
    critical = 0
    total = 0
    for result_any in results_any:
        assert isinstance(result_any, dict)
        vulns_any: Any = result_any.get("Vulnerabilities") or []
        assert isinstance(vulns_any, list)
        for vuln_any in vulns_any:
            assert isinstance(vuln_any, dict)
            total += 1
            severity: Any = vuln_any.get("Severity")
            if severity == "HIGH":
                high += 1
            elif severity == "CRITICAL":
                critical += 1
    assert high == 0 and critical == 0, (
        f"Trivy image scan has {high} HIGH and {critical} CRITICAL findings; refusing broken-release proof"
    )
    return {"artifact_name": artifact_name, "high": high, "critical": critical, "total_findings": total}


def now() -> str:
    return datetime.now(UTC).isoformat()


def progress(message: str) -> None:
    print(f"[{now()}] {message}", file=sys.stderr, flush=True)


def image_argument(value: str) -> str:
    if not re.fullmatch(r"ghcr\.io/v0rein/ticket-reliability-lab@sha256:[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError("Use a canonical GHCR sha256 image")
    return value


def broken_image_argument(value: str) -> str:
    if not BROKEN_ID.fullmatch(value):
        raise argparse.ArgumentTypeError("Use a local sha256:<64hex> image ID")
    return value


class Experiment:
    def __init__(self, good_image: str, broken_image: str, image_scan: Path, output: Path) -> None:
        ports: list[int] = []
        sockets: list[socket.socket] = []
        try:
            for _ in range(3):
                listener = socket.socket()
                listener.bind(("127.0.0.1", 0))
                ports.append(int(listener.getsockname()[1]))
                sockets.append(listener)
        finally:
            for listener in sockets:
                listener.close()
        self.project = f"ticket-lab-broken-proof-{uuid4().hex}"
        self.output = output
        self.good_image = good_image
        self.broken_image = broken_image
        self.image_scan = image_scan
        self.api_port = ports[0]
        self.good_image_id: str | None = None
        self.env = {**os.environ, "API_IMAGE": good_image, **dict(zip(
            ("API_PORT", "PROMETHEUS_PORT", "ALERTMANAGER_PORT"), map(str, ports), strict=True,
        ))}
        self.compose = ["docker", "compose", "-p", self.project, "-f", str(ROOT / "compose.database-experiment.yaml")]
        self.api, self.prom, self.am = [f"http://127.0.0.1:{port}" for port in ports]
        self.client = httpx.Client(timeout=5, trust_env=False)
        self.owned = False
        self.broken_active = False
        self.fault_clock = 0.0
        self.report: dict[str, Any] = {
            "success": False, "started_at": now(), "project": self.project,
            "good_image": good_image, "broken_image": broken_image,
            "environment": {k: self.env[k] for k in ("API_IMAGE", "API_PORT", "PROMETHEUS_PORT", "ALERTMANAGER_PORT")},
            "http": [], "commands": [], "detection": {},
            "scope": "Local isolated broken-release experiment; no production uptime/rollback-data/Kubernetes claim",
        }
        targets: dict[str, Any] = json.loads((ROOT / "reports/targets.json").read_text(encoding="utf-8"))
        self.targets = targets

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

    def deploy_helper(self, target: str, *, experiment: bool) -> tuple[int, dict[str, Any]]:
        argv = [sys.executable, str(ROOT / "scripts/deploy.py"), target]
        if experiment:
            argv.append("--experiment-image")
        argv += ["--project", self.project, "--port", str(self.api_port), "--wait-timeout", "45"]
        result = subprocess.run(argv, cwd=ROOT, env=self.env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", check=False)
        self.report["commands"].append({"argv": argv, "at": now(), "exit": result.returncode})
        if result.returncode:
            print(result.stderr, file=sys.stderr)
        payload: dict[str, Any] = {}
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        if lines:
            parsed: Any = json.loads(lines[-1])
            if isinstance(parsed, dict):
                payload = parsed
        return result.returncode, payload

    def request(self, method: str, path: str, status: int, acara_id: int | None = None,
                key: str | None = None) -> Any:
        kwargs: dict[str, Any] = {}
        if key is not None:
            assert acara_id is not None
            kwargs = {"json": {"acara_id": acara_id}, "headers": {"Idempotency-Key": key}}
        response = self.client.request(method, self.api + path, **kwargs)
        body: Any = response.json()
        self.report["http"].append({"at": now(), "method": method, "path": path, "status": response.status_code, "body": body})
        assert response.status_code == status, f"{method} {path}: expected {status}, got {response.status_code}"
        return body

    def database(self) -> dict[str, Any]:
        container_id = self.dc("ps", "-a", "-q", "postgres").strip()
        data = json.loads(self.command("docker", "inspect", container_id))[0]
        return {"id": data["Id"], "volumes": [m["Name"] for m in data["Mounts"] if m["Type"] == "volume"]}

    def workload(self, duration: int, prefix: str, concurrency: int = 4) -> dict[str, Any]:
        args = argparse.Namespace(url=self.api, acara_id=900008, duration=duration, concurrency=concurrency, timeout=3, key_prefix=prefix)
        result: dict[str, Any] = baseline.run(args, {})
        return result

    def booking_state(self, acara_id: int) -> dict[str, Any]:
        state: dict[str, Any] = json.loads(self.dc(
            "exec", "-T", "postgres", "psql", "-U", "ticket_lab", "-d", "ticket_lab", "-At", "-c",
            "SELECT json_build_object('sold', tiket_terjual, 'orders', "
            f"(SELECT count(*) FROM pesanan WHERE acara_id={acara_id})) FROM acara WHERE id={acara_id}"))
        return state

    def reconcile(self) -> None:
        uncertain_any: Any = self.report["incident_traffic"]["uncertain_posts"]
        assert isinstance(uncertain_any, list)
        uncertain: list[Any] = uncertain_any
        evidence: dict[str, Any] = {"before": self.booking_state(900008), "entries": []}
        self.report["reconciliation"] = evidence
        created = 0
        for entry_any in uncertain:
            assert isinstance(entry_any, dict)
            entry: dict[str, Any] = entry_any
            key_obj: Any = entry["idempotency_ref"]
            assert isinstance(key_obj, str)
            key: str = key_obj
            body_any: Any = entry["body"]
            assert isinstance(body_any, dict)
            body: dict[str, Any] = body_any
            first = self.client.post(self.api + "/pesanan", json=body, headers={"Idempotency-Key": key})
            assert first.status_code in (200, 201)
            order: Any = first.json()
            assert order["acara_id"] == body["acara_id"]
            replay = self.client.post(self.api + "/pesanan", json=body, headers={"Idempotency-Key": key})
            assert replay.status_code == 200 and replay.json() == order
            read = self.client.get(self.api + "/pesanan/" + order["id"])
            assert read.status_code == 200 and read.json() == order
            assert re.fullmatch(r"incident-\d{6}", key)
            evidence["entries"].append({**entry, "retry_status": first.status_code, "replay_status": replay.status_code, "order": order})
            created += first.status_code == 201
        evidence["after"] = self.booking_state(900008)
        assert evidence["before"]["sold"] == evidence["before"]["orders"]
        assert evidence["after"]["sold"] == evidence["after"]["orders"]
        assert evidence["after"]["sold"] - evidence["before"]["sold"] == created
        assert len({e["order"]["id"] for e in evidence["entries"]}) == len(uncertain)
        evidence["new_orders"] = created
        self.audit_keys(evidence["entries"])
        self.save()

    def audit_keys(self, entries: list[dict[str, Any]]) -> None:
        rows: list[str] = []
        for entry in entries:
            stored = entry["order"]
            rows.append(f"{entry['idempotency_ref']}\t{stored['id']}")
        for start in range(0, len(rows), 500):
            chunk = rows[start:start + 500]
            sql = (
                "CREATE TEMP TABLE expected (key text PRIMARY KEY, id text NOT NULL);\n"
                + "".join(f"INSERT INTO expected VALUES ('{key}','{order_id}');\n" for key, order_id in
                          (row.split("\t") for row in chunk))
                + "SELECT json_build_object('expected', (SELECT count(*) FROM expected), 'actual', count(*), "
                "'wrong_id', count(*) FILTER (WHERE e.id IS DISTINCT FROM p.id::text)) "
                "FROM expected e LEFT JOIN pesanan p ON p.kunci_idempotensi = e.key AND p.acara_id = 900008;\n"
            )
            process = subprocess.run(
                [*self.compose, "exec", "-T", "postgres", "psql", "-U", "ticket_lab", "-d", "ticket_lab",
                 "-At", "-v", "ON_ERROR_STOP=1"],
                input=sql, cwd=ROOT, env=self.env, capture_output=True, text=True,
                encoding="utf-8", errors="replace", check=False,
            )
            self.report["commands"].append({"argv": ["audit", "keys", str(start)], "at": now(), "exit": process.returncode})
            if process.returncode:
                print(process.stderr, file=sys.stderr)
            process.check_returncode()
            audit: Any = json.loads(process.stdout.splitlines()[-1])
            assert audit == {"expected": len(chunk), "actual": len(chunk), "wrong_id": 0}, f"Key audit failed: {audit}"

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

    def validate_image_scan(self) -> None:
        scan_path = self.image_scan if self.image_scan.is_absolute() else ROOT / self.image_scan
        data = scan_path.read_bytes()
        parsed: Any = json.loads(data)
        summary = validate_image_scan_report(parsed, self.broken_image)
        self.report["image_scan"] = {
            "path": str(self.image_scan), "sha256": hashlib.sha256(data).hexdigest(), **summary,
        }

    def inspect_images(self) -> None:
        images: dict[str, Any] = {}
        for label, reference in (("good", self.good_image), ("broken", self.broken_image)):
            raw_any: Any = json.loads(self.command("docker", "image", "inspect", reference))
            assert isinstance(raw_any, list) and len(raw_any) == 1 and isinstance(raw_any[0], dict), f"{label} image inspection malformed"
            data: dict[str, Any] = raw_any[0]
            config_any: Any = data.get("Config") or {}
            assert isinstance(config_any, dict)
            config: dict[str, Any] = config_any
            labels_any: Any = config.get("Labels") or {}
            assert isinstance(labels_any, dict)
            labels: dict[str, Any] = labels_any
            image_id_any: Any = data.get("Id")
            assert isinstance(image_id_any, str) and image_id_any
            image_id: str = image_id_any
            source_any: Any = labels.get("org.opencontainers.image.source")
            revision_any: Any = labels.get("org.opencontainers.image.revision")
            experiment_any: Any = labels.get("io.ticket-lab.experiment")
            assert source_any == SOURCE, f"{label} image has unexpected OCI source"
            assert isinstance(revision_any, str) and REVISION.fullmatch(revision_any), f"{label} image lacks valid 40-hex revision"
            if label == "broken":
                assert experiment_any == "broken-release", "Broken image lacks io.ticket-lab.experiment=broken-release label"
                assert image_id == self.broken_image, "Broken image Id does not match --broken-image"
            repo_digests_any: Any = data.get("RepoDigests") or []
            images[label] = {
                "reference": reference, "id": image_id, "repo_digests": repo_digests_any,
                "source": source_any, "revision": revision_any, "experiment": experiment_any,
            }
            if label == "good":
                self.good_image_id = image_id
        self.report["images"] = images

    def assert_server_error_metric(self, text: str) -> None:
        found = False
        for line in text.splitlines():
            if 'outcome="server_error"' not in line or ',route="/pesanan"' not in line:
                continue
            parts = line.split()
            if not parts:
                continue
            try:
                value = float(parts[-1])
            except ValueError:
                continue
            if value > 0:
                found = True
                break
        assert found, "No server_error /pesanan metric observed during broken release"

    def run(self) -> None:
        self.validate_image_scan()
        self.inspect_images()
        assert not self.dc("ps", "-a", "-q").strip(), "Generated project already exists"
        self.owned = True
        self.save()
        progress(f"validated scan and labels; broken image {self.broken_image}")
        self.dc("up", "-d", "--wait", "postgres")
        self.dc("run", "--rm", "--no-deps", "bootstrap")
        self.dc("up", "-d", "--wait", "api", "prometheus", "alertmanager")
        progress(f"isolated stack ready at 127.0.0.1:{self.api_port} (project {self.project})")
        self.report["database_before"] = self.database()
        self.dc("exec", "-T", "postgres", "psql", "-U", "ticket_lab", "-d", "ticket_lab", "-v", "ON_ERROR_STOP=1", "-c",
                "INSERT INTO acara (id,nama,kapasitas_tiket) VALUES (900008,'Broken Release Load',100000),(900009,'Broken Release Correctness',2)")
        before_order: Any = self.request("POST", "/pesanan", 201, acara_id=900009, key="before-broken-release")
        self.report["before_order"] = before_order
        baseline_report: dict[str, Any] = self.workload(5, "baseline")
        self.report["baseline"] = baseline_report
        self.save()
        self.healthy(baseline_report)
        baseline_totals: Any = baseline_report["totals"]
        progress(
            f"baseline traffic healthy: {baseline_totals['successes']}/{baseline_totals['attempts']} attempts, "
            f"p95 {baseline_totals['successful_latency_seconds']['p95'] * 1000:.1f} ms"
        )
        targets_response = self.client.get(self.prom + "/api/v1/targets")
        targets_response.raise_for_status()
        assert any(t["health"] == "up" for t in targets_response.json()["data"]["activeTargets"])
        self.report["frozen"] = {
            "at": now(), "targets": self.targets,
            "baseline_sha256": hashlib.sha256(json.dumps(baseline_report, sort_keys=True).encode()).hexdigest(),
            "rules_sha256": hashlib.sha256((ROOT / "monitoring/prometheus/alerts.yaml").read_bytes()).hexdigest(),
            "compose_sha256": hashlib.sha256((ROOT / "compose.database-experiment.yaml").read_bytes()).hexdigest(),
        }
        assert self.report["frozen"]["rules_sha256"] == self.targets["alert_rules_sha256"]
        assert not any(self.alerts().values()), "Start with no active alerts"
        metrics_response = self.client.get(self.api + "/metrics")
        metrics_response.raise_for_status()
        self.report["metrics_before"] = metrics_response.text
        self.save()
        with ThreadPoolExecutor(max_workers=1) as executor:
            traffic = executor.submit(self.workload, 25, "incident", 2)
            try:
                self.report["detection"] = {}
                self.report["deploy_broken_requested_at"] = now()
                broken_exit, broken_payload = self.deploy_helper(self.broken_image, experiment=True)
                self.report["broken_deploy"] = broken_payload
                self.report["broken_deploy_exit"] = broken_exit
                assert broken_exit == 0, f"Broken deploy failed: {broken_payload}"
                assert broken_payload.get("result") == "success", f"Broken deploy did not succeed: {broken_payload}"
                broken_after_any: Any = broken_payload.get("after")
                assert isinstance(broken_after_any, dict)
                broken_after: dict[str, Any] = broken_after_any
                assert broken_after.get("image_id") == self.broken_image
                assert broken_after.get("image") == self.broken_image
                self.broken_active = True
                self.fault_clock = time.monotonic()
                self.report["fault_started_at"] = now()
                self.save()
                assert self.request("POST", "/pesanan", 503, acara_id=900009, key="during-broken-release") == {"detail": "controlled_broken_release"}
                assert self.request("GET", "/readyz", 200) == {"status": "ready"}
                assert self.request("GET", f"/pesanan/{before_order['id']}", 200) == before_order
                progress("controlled fault active: POST /pesanan -> 503 controlled_broken_release; /readyz 200; prior Pesanan intact")
                self.wait_alerts(True)
                detection_now: Any = self.report["detection"]
                progress(
                    "TicketLabRequestFailures firing: "
                    f"Prometheus {detection_now['prometheus']['seconds']:.2f}s, "
                    f"Alertmanager {detection_now['alertmanager']['seconds']:.2f}s after broken deploy"
                )
                metrics_during_response = self.client.get(self.api + "/metrics")
                metrics_during_response.raise_for_status()
                self.report["metrics_during"] = metrics_during_response.text
                self.assert_server_error_metric(self.report["metrics_during"])
            finally:
                incident_traffic: dict[str, Any] = traffic.result(timeout=60)
                self.report["incident_traffic"] = incident_traffic
                self.save()
        incident_totals_any: Any = self.report["incident_traffic"]["totals"]
        assert incident_totals_any["server_error"] > 0, "Incident traffic observed no server_error POST"
        progress(
            f"incident traffic: {incident_totals_any['successes']}/{incident_totals_any['attempts']} success, "
            f"server_error {incident_totals_any['server_error']}, connection_error {incident_totals_any['connection_error']}"
        )
        self.report["rollback_requested_at"] = now()
        rollback_requested_clock = time.monotonic()
        rollback_exit, rollback_payload = self.deploy_helper(self.good_image, experiment=False)
        self.report["rollback_deploy"] = rollback_payload
        self.report["rollback_exit"] = rollback_exit
        rollback_completed_clock = time.monotonic()
        self.report["rollback_completed_at"] = now()
        self.report["rollback_seconds"] = rollback_completed_clock - rollback_requested_clock
        assert rollback_exit == 0, f"Rollback deploy failed: {rollback_payload}"
        assert rollback_payload.get("result") == "success", f"Rollback deploy did not succeed: {rollback_payload}"
        rollback_after_any: Any = rollback_payload.get("after")
        assert isinstance(rollback_after_any, dict)
        rollback_after: dict[str, Any] = rollback_after_any
        assert rollback_after.get("image") == self.good_image
        assert rollback_after.get("image_id") == self.good_image_id
        self.broken_active = False
        self.save()
        progress(f"explicit rollback to good image completed in {self.report['rollback_seconds']:.2f}s")
        assert self.request("GET", "/readyz", 200) == {"status": "ready"}
        assert self.request("GET", f"/pesanan/{before_order['id']}", 200) == before_order
        assert self.request("POST", "/pesanan", 200, acara_id=900009, key="before-broken-release") == before_order
        during_order: Any = self.request("POST", "/pesanan", 201, acara_id=900009, key="during-broken-release")
        assert self.request("POST", "/pesanan", 200, acara_id=900009, key="during-broken-release") == during_order
        assert self.request("GET", f"/pesanan/{during_order['id']}", 200) == during_order
        assert before_order["id"] != during_order["id"]
        assert self.request("POST", "/pesanan", 409, acara_id=900009, key="third-broken-release") == {"detail": "kapasitas_habis"}
        progress("post-rollback data checks: prior Pesanan readable and replay 200; new key 201; capacity 2 full -> third 409")
        recovery_report: dict[str, Any] = self.workload(2, "recovery")
        self.report["recovery"] = recovery_report
        self.healthy(recovery_report)
        self.report["resolved"] = self.wait_alerts(False)
        healthy_clock = time.monotonic()
        self.report["healthy_at"] = now()
        recovery_totals: Any = recovery_report["totals"]
        progress(
            f"healthy after rollback in {time.monotonic() - rollback_completed_clock:.2f}s: "
            f"recovery {recovery_totals['successes']}/{recovery_totals['attempts']} attempts, alerts resolved"
        )
        detection_any: Any = self.report["detection"]
        assert isinstance(detection_any, dict) and len(detection_any) == 2
        detection_seconds_values: list[float] = []
        for detection_entry_any in detection_any.values():
            assert isinstance(detection_entry_any, dict)
            seconds_any: Any = detection_entry_any["seconds"]
            assert isinstance(seconds_any, float)
            detection_seconds_values.append(seconds_any)
        self.report["detection_seconds"] = min(detection_seconds_values)
        self.report["time_to_healthy_from_rollback_seconds"] = healthy_clock - rollback_completed_clock
        self.report["time_to_healthy_from_fault_seconds"] = healthy_clock - self.fault_clock
        self.save()
        self.reconcile()
        reconciled: Any = self.report["reconciliation"]
        progress(
            f"reconciled {len(reconciled['entries'])} uncertain POSTs: each key one row, new orders {reconciled['new_orders']}, "
            f"sold/orders {reconciled['before']['orders']} -> {reconciled['after']['orders']}"
        )
        self.report["database_after"] = self.database()
        assert self.report["database_after"] == self.report["database_before"]
        post_cleanup_report: dict[str, Any] = self.workload(2, "cleanup")
        self.report["post_cleanup_traffic"] = post_cleanup_report
        self.healthy(post_cleanup_report)
        assert self.request("GET", f"/pesanan/{before_order['id']}", 200) == before_order
        assert self.request("POST", "/pesanan", 200, acara_id=900009, key="before-broken-release") == before_order
        assert not any(self.alerts().values()), "Alerts reactivated during post-cleanup traffic"
        self.report["success"] = True

    def cleanup(self) -> None:
        try:
            if self.owned:
                if self.broken_active:
                    record: dict[str, Any] = {"at": now(), "success": False}
                    self.report["cleanup_rollback"] = record
                    try:
                        exit_code, payload = self.deploy_helper(self.good_image, experiment=False)
                        record.update({"exit": exit_code, "result": payload.get("result"), "payload": payload})
                        after_any: Any = payload.get("after")
                        if (
                            exit_code == 0 and payload.get("result") == "success"
                            and isinstance(after_any, dict)
                            and after_any.get("image") == self.good_image
                            and after_any.get("image_id") == self.good_image_id
                        ):
                            self.broken_active = False
                            record["success"] = True
                        else:
                            record["error"] = "cleanup rollback did not restore good image"
                    except (OSError, subprocess.SubprocessError, ValueError, AssertionError) as error:
                        record["error"] = f"{type(error).__name__}: {error}"
                    self.save()
                volumes: list[str] = []
                if self.dc("ps", "-a", "-q", "postgres").strip():
                    retained: dict[str, Any] = self.database()
                    self.report["retained_database"] = retained
                    volumes_any: Any = retained.get("volumes") or []
                    assert isinstance(volumes_any, list)
                    for volume_any in volumes_any:
                        assert isinstance(volume_any, str)
                        volumes.append(volume_any)
                self.dc("down")
                for volume in volumes:
                    inspected_any: Any = json.loads(self.command("docker", "volume", "inspect", volume))
                    assert isinstance(inspected_any, list) and len(inspected_any) == 1 and isinstance(inspected_any[0], dict)
                    inspected: dict[str, Any] = inspected_any[0]
                    assert inspected["Name"] == volume
                self.report["cleanup"] = {"at": now(), "containers_stopped": True, "volume_deleted": False, "volumes": volumes}
                progress(f"cleanup: containers stopped; PostgreSQL volume retained ({', '.join(volumes) or 'none'})")
        finally:
            self.client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Prove a real isolated broken release and operator rollback")
    if not __debug__:
        parser.error("Run without -O or PYTHONOPTIMIZE; assertions are required")
    parser.add_argument("--good-image", type=image_argument, default=DEFAULT_IMAGE)
    parser.add_argument("--broken-image", required=True, type=broken_image_argument)
    parser.add_argument("--image-scan", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=Path("reports/broken-release.json"))
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8"):
        pass
    experiment = Experiment(args.good_image, args.broken_image, args.image_scan, args.output)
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
