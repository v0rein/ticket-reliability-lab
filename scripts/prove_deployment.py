import argparse
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
IMAGE = re.compile(r"ghcr\.io/v0rein/ticket-reliability-lab@sha256:[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}")
ACARA_ID = 900005


def now() -> str:
    return datetime.now(UTC).isoformat()


def image_argument(value: str) -> str:
    if not IMAGE.fullmatch(value):
        raise argparse.ArgumentTypeError("Image must be the canonical GHCR repository with a sha256 digest")
    return value


class Proof:
    def __init__(self, before: str, candidate: str, port: int) -> None:
        self.before = before
        self.candidate = candidate
        self.project = f"ticket-lab-release-proof-{uuid4()}"
        self.port = port
        self.env = {**os.environ, "API_IMAGE": before, "API_PORT": str(port)}
        self.compose = [
            "docker", "compose", "-p", self.project,
            "-f", str(ROOT / "compose.release.yaml"),
        ]
        self.owned = False
        self.database: dict[str, Any] | None = None
        self.schema: str | None = None
        self.opener = build_opener(ProxyHandler({}))
        self.report: dict[str, Any] = {
            "started_at": now(), "success": False, "project": self.project,
            "port": port, "before_image": before, "candidate_image": candidate,
            "commands": [], "deployments": [], "observations": [], "http": [],
            "schema": [],
            "scope": "Local isolated API rollback with observed schema; no breaking migration tested",
        }
        self.last_command: tuple[dict[str, Any], subprocess.CompletedProcess[str]] | None = None

    def command(self, argv: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
        entry: dict[str, Any] = {"started_at": now(), "argv": argv}
        self.report["commands"].append(entry)
        result = subprocess.run(
            argv, cwd=ROOT, env=self.env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", check=False,
        )
        self.last_command = (entry, result)
        entry.update({"completed_at": now(), "returncode": result.returncode})
        if result.returncode != 0:
            entry.update({"stdout": result.stdout, "stderr": result.stderr})
            if result.stdout:
                print(result.stdout, end="", flush=True)
            if result.stderr:
                print(result.stderr, end="", file=sys.stderr, flush=True)
        if check:
            result.check_returncode()
        return result

    def container(self, service: str) -> dict[str, Any] | None:
        ids = self.command([*self.compose, "ps", "--all", "--quiet", service]).stdout.split()
        assert len(ids) <= 1, f"Ambiguous {service} containers: {ids}"
        if not ids:
            return None
        raw = json.loads(self.command(["docker", "inspect", ids[0]]).stdout)[0]
        assert raw["Config"]["Labels"]["com.docker.compose.project"] == self.project
        image = json.loads(self.command(["docker", "image", "inspect", raw["Image"]]).stdout)[0]
        revision = (image["Config"].get("Labels") or {}).get("org.opencontainers.image.revision")
        state: dict[str, Any] = {
            "container_id": raw["Id"], "image_reference": raw["Config"]["Image"],
            "image_id": raw["Image"],
            "revision": revision if isinstance(revision, str) and REVISION.fullmatch(revision) else None,
            "running": raw["State"]["Running"],
            "health": raw["State"].get("Health", {}).get("Status"),
            "repo_digests": image.get("RepoDigests", []),
            "volumes": sorted(
                mount["Name"] for mount in raw["Mounts"] if mount["Type"] == "volume"
            ),
        }
        return state

    def observe(self, label: str) -> dict[str, Any]:
        state: dict[str, Any] = {
            "label": label, "at": now(), "api": self.container("api"),
            "postgres": self.container("postgres"),
        }
        self.report["observations"].append(state)
        return state

    def same_database(self, state: dict[str, Any], *, running: bool = True) -> None:
        assert self.database is not None
        postgres = state["postgres"]
        assert postgres is not None, "PostgreSQL container disappeared"
        assert postgres["container_id"] == self.database["container_id"], "PostgreSQL recreated"
        assert postgres["volumes"] == self.database["volumes"], "PostgreSQL volume changed"
        assert postgres["running"] is running, "Unexpected PostgreSQL running state"

    def schema_hash(self, label: str) -> None:
        result = self.command([
            *self.compose, "exec", "-T", "postgres", "pg_dump", "-U", "ticket_lab",
            "-d", "ticket_lab", "--schema-only", "--no-owner", "--no-privileges",
        ])
        stable = "\n".join(
            line for line in result.stdout.splitlines()
            if not line.startswith(("\\restrict ", "\\unrestrict "))
        ) + "\n"
        digest = hashlib.sha256(stable.encode("utf-8")).hexdigest()
        self.report["schema"].append({
            "label": label, "at": now(), "sha256": digest,
            "method": "pg_dump --schema-only --no-owner --no-privileges; restrict/unrestrict lines excluded",
        })
        if self.schema is None:
            self.schema = digest
            self.report["initial_schema_definition"] = stable
        assert digest == self.schema, "Database schema changed during API-only deployment"

    def http(
        self, label: str, method: str, path: str, expected: int, key: str | None = None,
    ) -> Any:
        headers = {} if key is None else {"Idempotency-Key": key, "Content-Type": "application/json"}
        data = None if method == "GET" else json.dumps({"acara_id": ACARA_ID}).encode()
        request = Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers, method=method)
        entry: dict[str, Any] = {"label": label, "at": now(), "method": method, "path": path, "key": key}
        self.report["http"].append(entry)
        try:
            response = self.opener.open(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            body = response.read().decode("utf-8")
            entry.update({"status": response.status, "body": body})
        assert entry["status"] == expected, f"{label}: expected HTTP {expected}, observed {entry}"
        payload: Any = json.loads(body)
        return payload

    def recheck(self, label: str, orders: dict[str, dict[str, Any]], *, full: bool) -> None:
        assert self.http(label, "GET", "/readyz", 200) == {"status": "ready"}
        for key, order in orders.items():
            assert self.http(label, "GET", f"/pesanan/{order['id']}", 200) == order
            assert self.http(label, "POST", "/pesanan", 200, key) == order
        if full:
            assert self.http(label, "POST", "/pesanan", 409, "key-third") == {"detail": "kapasitas_habis"}

    def assert_identity(self, reported: Any, observed: dict[str, Any] | None, label: str) -> None:
        if observed is None:
            assert reported is None, f"{label}: reported a nonexistent API"
            return
        assert isinstance(reported, dict), f"{label}: omitted actual API identity"
        for public, independent in (
            ("container_id", "container_id"), ("image", "image_reference"),
            ("image_id", "image_id"), ("revision", "revision"), ("running", "running"),
        ):
            assert reported[public] == observed[independent], f"{label}: inaccurate {public}"

    def check_journal(
        self, payload: dict[str, Any], before: dict[str, Any] | None,
        after: dict[str, Any] | None, expected: str,
    ) -> list[dict[str, Any]]:
        journal = Path(payload["journal"])
        assert journal.resolve() == (
            ROOT / ".scratch" / "ticket-reliability-lab" / "deployments" / f"{self.project}.jsonl"
        ).resolve(), "Unexpected deployment journal path"
        records = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
        attempt = [record for record in records if record["attempt_id"] == payload["attempt_id"]]
        assert [record["event"] for record in attempt] == ["start", "completed"]
        for record in attempt:
            assert record["project"] == self.project and record["port"] == self.port
            assert record["target"] == payload["target"]
            self.assert_identity(record["before"], before, f"journal {record['event']} before")
        assert attempt[0]["result"] is None
        assert attempt[1]["result"] == expected
        self.assert_identity(attempt[1]["after"], after, "journal completed after")
        return attempt

    def deploy(
        self, label: str, image: str, *, success: bool = True,
        wait_timeout: int = 45, postgres_running: bool = True,
        allow_missing_result: bool = False,
    ) -> dict[str, Any]:
        before_state = self.observe(f"{label}-before")
        self.same_database(before_state, running=postgres_running)
        result = self.command([
            sys.executable, str(ROOT / "scripts" / "deploy.py"), image,
            "--project", self.project, "--port", str(self.port),
            "--wait-timeout", str(wait_timeout),
        ], check=False)
        entry: dict[str, Any] = {"label": label, "returncode": result.returncode}
        self.report["deployments"].append(entry)
        state = self.observe(label)
        if allow_missing_result and not result.stdout.strip():
            assert not success and result.returncode != 0, f"{label}: invalid image accepted"
            self.same_database(state, running=postgres_running)
            return state
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        entry["result"] = payload
        assert isinstance(payload, dict), "Deployment result must be a JSON object"
        assert payload["result"] == ("success" if success else "failure"), f"{label}: incorrect reported result"
        assert (result.returncode == 0) is success, f"{label}: incorrect exit status"
        assert payload["project"] == self.project
        assert payload["port"] == self.port
        assert payload["target"] == image
        self.assert_identity(payload["before"], before_state["api"], f"{label} before")
        entry["journal_records"] = self.check_journal(
            payload, before_state["api"], state["api"], "success" if success else "failure",
        )
        after = payload["after"]
        api = state["api"]
        self.assert_identity(after, api, f"{label} after")
        if api is not None:
            if success:
                assert after["health"] == api["health"] == "healthy"
            else:
                assert after["health"] == (api["health"] or "none") or (
                    not postgres_running and after["health"] == "starting" and api["health"] == "unhealthy"
                ), f"{label}: inaccurate after.health"
        self.same_database(state, running=postgres_running)
        if success:
            assert api is not None
            assert api["image_reference"] == image
            assert image in api["repo_digests"]
            assert api["revision"] is not None
            assert api["running"] is True
            assert api["health"] == "healthy"
            self.schema_hash(label)
        return state

    def run(self) -> None:
        existing = self.command([*self.compose, "ps", "--all", "--quiet"]).stdout.strip()
        assert not existing, "Generated project unexpectedly already exists; refusing ownership"
        self.owned = True
        self.command([*self.compose, "up", "-d", "--wait", "--wait-timeout", "60", "postgres"])
        setup = self.observe("isolated-postgres")
        self.database = setup["postgres"]
        assert self.database is not None and len(self.database["volumes"]) == 1
        self.command([*self.compose, "run", "--rm", "--no-deps", "bootstrap"])
        self.schema_hash("bootstrap-A")
        initial_a = self.deploy("initial-A", self.before)
        self.command([
            *self.compose, "exec", "-T", "postgres", "psql", "-U", "ticket_lab",
            "-d", "ticket_lab", "-v", "ON_ERROR_STOP=1", "-c",
            f"INSERT INTO acara (id, nama, kapasitas_tiket) VALUES ({ACARA_ID}, 'Deployment Proof', 2)",
        ])
        first = self.http("create-A", "POST", "/pesanan", 201, "keyA")
        assert isinstance(first, dict) and first["acara_id"] == ACARA_ID
        UUID(first["id"])
        orders = {"keyA": first}
        self.recheck("initial-A", orders, full=False)
        state_b = self.deploy("deploy-B", self.candidate)
        assert state_b["api"]["image_id"] != initial_a["api"]["image_id"], "Images resolve to identical runtime image"
        self.recheck("after-B", orders, full=False)
        second = self.http("create-B", "POST", "/pesanan", 201, "keyB")
        assert isinstance(second, dict) and second["acara_id"] == ACARA_ID
        UUID(second["id"])
        assert second["id"] != first["id"]
        orders["keyB"] = second
        stable = self.deploy("explicit-rollback-A", self.before)
        self.recheck("after-rollback", orders, full=True)
        for label, rejected in (
            ("reject-tag", "ghcr.io/v0rein/ticket-reliability-lab:latest"),
            ("reject-missing-digest", "ghcr.io/v0rein/ticket-reliability-lab@sha256:" + "0" * 64),
        ):
            state = self.deploy(label, rejected, success=False, allow_missing_result=label == "reject-tag")
            assert state["api"] == stable["api"], f"{label}: existing API changed"
            self.recheck(label, orders, full=True)
            self.schema_hash(label)
        self.command([*self.compose, "stop", "postgres"])
        stopped = self.observe("postgres-stopped")
        self.same_database(stopped, running=False)
        assert self.http("postgres-stopped", "GET", "/readyz", 503) == {"status": "not_ready"}
        unhealthy = self.deploy(
            "unhealthy-B", self.candidate, success=False, wait_timeout=5, postgres_running=False,
        )
        assert unhealthy["api"]["image_reference"] == self.candidate
        assert unhealthy["api"]["running"] is True
        assert self.http("unhealthy-B", "GET", "/readyz", 503) == {"status": "not_ready"}
        self.command([*self.compose, "start", "--wait", "--wait-timeout", "60", "postgres"])
        recovered = self.observe("same-postgres-recovered")
        self.same_database(recovered)
        self.deploy("explicit-recovery-rollback-A", self.before)
        self.recheck("recovered-A", orders, full=True)
        self.schema_hash("final")
        self.report["success"] = True

    def cleanup(self) -> None:
        entry: dict[str, Any] = {"started_at": now(), "success": False, "retained_volumes": []}
        self.report["cleanup"] = entry
        if not self.owned:
            entry.update({"skipped": "Project ownership not established", "success": True})
            return
        volumes = self.command([
            "docker", "volume", "ls", "--quiet", "--filter", f"label=com.docker.compose.project={self.project}",
        ]).stdout.split()
        entry["volume_names_before_down"] = volumes
        result = self.command([*self.compose, "down"], check=False)
        entry["returncode"] = result.returncode
        retained = entry["retained_volumes"]
        for volume in volumes:
            inspected = self.command(["docker", "volume", "inspect", volume], check=False)
            if inspected.returncode == 0:
                retained.append(json.loads(inspected.stdout)[0]["Name"])
        entry["completed_at"] = now()
        entry["success"] = result.returncode == 0 and retained == volumes
        assert entry["success"], "Cleanup failed or an owned volume was not retained"


def main() -> None:
    parser = argparse.ArgumentParser(description="Prove isolated API deployment, explicit rollback, and Pesanan persistence.")
    if not __debug__:
        parser.error("Optimized Python disables proof assertions; run without -O or PYTHONOPTIMIZE")
    parser.add_argument("--before-image", type=image_argument, required=True)
    parser.add_argument("--candidate-image", type=image_argument, required=True)
    parser.add_argument("--output", type=Path, default=Path("reports/deployment-proof.json"))
    args = parser.parse_args()
    if args.before_image == args.candidate_image:
        parser.error("Proof requires two distinct images")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8"):
        pass
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    proof = Proof(args.before_image, args.candidate_image, port)
    try:
        proof.run()
    finally:
        error = sys.exception()
        if error is not None:
            proof.report.update({"success": False, "error": f"{type(error).__name__}: {error}"})
            if proof.last_command is not None:
                command_entry, last_result = proof.last_command
                if last_result.returncode == 0:
                    command_entry.update({"stdout": last_result.stdout, "stderr": last_result.stderr})
                    print(last_result.stdout, end="", flush=True)
                    print(last_result.stderr, end="", file=sys.stderr, flush=True)
        try:
            proof.cleanup()
        except (AssertionError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as cleanup_error:
            proof.report["success"] = False
            proof.report["cleanup_error"] = f"{type(cleanup_error).__name__}: {cleanup_error}"
            traceback.print_exc()
        proof.report["completed_at"] = now()
        args.output.write_text(json.dumps(proof.report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({"output": str(args.output), "success": proof.report["success"]}), flush=True)
    if not proof.report["success"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
