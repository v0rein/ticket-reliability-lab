import argparse
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
IMAGE_PATTERN = re.compile(r"ghcr\.io/v0rein/ticket-reliability-lab@sha256:[0-9a-f]{64}")
LOCAL_IMAGE_PATTERN = re.compile(r"sha256:[0-9a-f]{64}")
REVISION_PATTERN = re.compile(r"[0-9a-fA-F]{40}")
SOURCE = "https://github.com/v0rein/ticket-reliability-lab"


def image_argument(value: str, experiment_image: bool = False) -> str:
    if experiment_image:
        if not LOCAL_IMAGE_PATTERN.fullmatch(value):
            raise argparse.ArgumentTypeError("experiment IMAGE must be a local sha256:64hex image ID")
    elif not IMAGE_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError("IMAGE must be the canonical GHCR repository with a sha256 digest")
    return value


def project_argument(value: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise argparse.ArgumentTypeError("project must contain lowercase letters, digits, hyphens or underscores")
    return value


def validate_deployment(target: str, project: str, experiment_image: bool) -> None:
    image_argument(target, experiment_image)
    project_argument(project)
    if experiment_image and not project.startswith("ticket-lab-broken-proof-"):
        raise argparse.ArgumentTypeError("experiment images require a ticket-lab-broken-proof- project")


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def port_argument(value: str) -> int:
    number = positive_int(value)
    if number > 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return number


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


def append_record(journal: TextIO, record: dict[str, Any]) -> None:
    journal.write(json.dumps(record, allow_nan=False) + "\n")
    journal.flush()
    os.fsync(journal.fileno())


def api_state(compose: list[str], environment: dict[str, str]) -> dict[str, Any] | None:
    process = subprocess.run(
        [*compose, "ps", "--all", "--quiet", "api"], env=environment,
        check=True, stdout=subprocess.PIPE, text=True,
    )
    containers = process.stdout.split()
    if not containers:
        return None
    if len(containers) != 1:
        raise ValueError("API state is ambiguous: more than one container exists")
    inspected = subprocess.run(
        ["docker", "inspect", "--type", "container", containers[0]],
        check=True, stdout=subprocess.PIPE, text=True,
    )
    data = json.loads(inspected.stdout)
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        raise ValueError("Docker returned invalid container inspection data")
    container = data[0]
    config = container["Config"]
    state = container["State"]
    labels = config.get("Labels") or {}
    revision = labels.get("org.opencontainers.image.revision")
    if not isinstance(revision, str) or not REVISION_PATTERN.fullmatch(revision):
        revision = None
    health = state.get("Health", {}).get("Status")
    if (
        not isinstance(container["Id"], str)
        or not isinstance(config["Image"], str)
        or not isinstance(container["Image"], str)
        or not isinstance(state["Running"], bool)
        or health not in (None, "starting", "healthy", "unhealthy")
    ):
        raise ValueError("Docker returned invalid API state")
    return {
        "container_id": container["Id"],
        "image": config["Image"],
        "image_id": container["Image"],
        "revision": revision,
        "running": state["Running"],
        "health": health or "none",
    }


def release_identity(target: str, experiment_image: bool = False) -> tuple[str, str]:
    image_argument(target, experiment_image)
    inspected = subprocess.run(
        ["docker", "image", "inspect", target], check=True,
        stdout=subprocess.PIPE, text=True,
    )
    data = json.loads(inspected.stdout)
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        raise ValueError("Docker returned invalid image inspection data")
    image = data[0]
    if not experiment_image:
        digests = image.get("RepoDigests")
        if not isinstance(digests, list) or target not in digests:
            raise ValueError("Pulled image RepoDigests does not contain the exact target")
    labels = image["Config"].get("Labels") or {}
    if experiment_image and labels.get("io.ticket-lab.experiment") != "broken-release":
        raise ValueError("Local image lacks the broken-release experiment label")
    if labels.get("org.opencontainers.image.source") != SOURCE:
        raise ValueError("Pulled image has an unexpected OCI source")
    revision = labels.get("org.opencontainers.image.revision")
    if not isinstance(revision, str) or not REVISION_PATTERN.fullmatch(revision):
        raise ValueError("Pulled image lacks a valid 40-hex OCI revision")
    image_id = image["Id"]
    if not isinstance(image_id, str) or not image_id:
        raise ValueError("Pulled image lacks a Docker image ID")
    if experiment_image and image_id != target:
        raise ValueError("Local image ID does not match the exact target")
    return image_id, revision


def error_message(error: OSError | subprocess.CalledProcessError | ValueError | KeyError | TypeError) -> str:
    if isinstance(error, subprocess.CalledProcessError):
        return f"Docker command failed with exit status {error.returncode}"
    if isinstance(error, OSError):
        return "Docker execution or deployment journal I/O failed"
    if isinstance(error, (KeyError, TypeError, json.JSONDecodeError)):
        return "Docker returned malformed inspection data"
    return str(error)


def deploy(
    target: str, project: str, port: int, wait_timeout: int, experiment_image: bool = False,
) -> dict[str, Any]:
    validate_deployment(target, project, experiment_image)
    environment = {**os.environ, "API_IMAGE": target, "API_PORT": str(port)}
    compose = ["docker", "compose", "-p", project, "-f", str(ROOT / "compose.release.yaml")]
    journal_path = ROOT / ".scratch" / "ticket-reliability-lab" / "deployments" / f"{project}.jsonl"
    result: dict[str, Any] = {
        "event": "completed", "attempt_id": str(uuid4()), "started_at": timestamp(),
        "target": target, "project": project, "port": port,
        "experiment_image": experiment_image,
        "before": None, "after": None, "result": "failure",
        "failure_phase": None, "error": None, "journal": str(journal_path),
    }
    phase = "journal"
    journal: TextIO | None = None
    started = False
    try:
        journal_path.parent.mkdir(parents=True, exist_ok=True)
        journal = journal_path.open("a", encoding="utf-8")
        phase = "before"
        result["before"] = api_state(compose, environment)
        phase = "journal"
        append_record(journal, {**result, "event": "start", "result": None})
        started = True
        if not experiment_image:
            phase = "pull"
            subprocess.run(["docker", "pull", target], check=True, stdout=sys.stderr)
        phase = "validate_image"
        image_id, revision = release_identity(target, experiment_image)
        phase = "replace"
        subprocess.run(
            [*compose, "up", "-d", "--no-deps", "--no-build", "--pull", "never",
             "--wait", "--wait-timeout", str(wait_timeout), "api"],
            env=environment, check=True, stdout=sys.stderr,
        )
        phase = "validate_after"
        result["after"] = api_state(compose, environment)
        after = result["after"]
        if after is None or (
            after["image"] != target or after["image_id"] != image_id
            or after["revision"] != revision or not after["running"] or after["health"] != "healthy"
        ):
            raise ValueError("API is not running healthy with the requested image and revision")
        result["result"] = "success"
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError) as error:
        result["failure_phase"] = phase
        result["error"] = error_message(error)
        try:
            result["after"] = api_state(compose, environment)
        except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError) as state_error:
            result["after_error"] = error_message(state_error)
    finally:
        result["completed_at"] = timestamp()
        if journal is not None:
            try:
                if not started:
                    append_record(journal, {**result, "event": "start", "result": None})
                append_record(journal, result)
            except OSError:
                result["result"] = "failure"
                result["failure_phase"] = "journal"
                result["error"] = "Deployment journal could not be written; inspect actual API state"
            finally:
                try:
                    journal.close()
                except OSError:
                    result["result"] = "failure"
                    result["failure_phase"] = "journal"
                    result["error"] = "Deployment journal could not be closed; inspect actual API state"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Explicitly replace only the local release API image.")
    parser.add_argument("image")
    parser.add_argument("--experiment-image", action="store_true")
    parser.add_argument("--project", type=project_argument, default="ticket-lab-release")
    parser.add_argument("--port", type=port_argument, default=8001)
    parser.add_argument("--wait-timeout", type=positive_int, default=45)
    args = parser.parse_args()
    try:
        validate_deployment(args.image, args.project, args.experiment_image)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))
    result = deploy(args.image, args.project, args.port, args.wait_timeout, args.experiment_image)
    print(json.dumps(result, allow_nan=False))
    sys.exit(0 if result["result"] == "success" else 1)


if __name__ == "__main__":
    main()
