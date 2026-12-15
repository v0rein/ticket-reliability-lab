import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = "ghcr.io/v0rein/ticket-reliability-lab@sha256:84abb90f1b709aa60a368a60aca5723d809fb23264259cb1c2128a0b6466f450"
LOCAL_ID = "sha256:" + "a" * 64


def test_broken_release_route_returns_503() -> None:
    code = (
        "import json\n"
        "from fastapi.testclient import TestClient\n"
        "import broken_release\n"
        "from ticket_lab.main import app\n"
        "with TestClient(app) as client:\n"
        "    response = client.post('/pesanan', json={'acara_id': 900009}, headers={'Idempotency-Key': 'testkey'})\n"
        "    print(json.dumps({'status': response.status_code, 'body': response.json()}))\n"
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src") + os.pathsep + str(ROOT / "experiments"),
    }
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload == {"status": 503, "body": {"detail": "controlled_broken_release"}}


@pytest.fixture(scope="module")
def deploy_gate() -> Any:
    spec = importlib.util.spec_from_file_location("proof_deploy_gate", ROOT / "scripts/deploy.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "target,project,experiment",
    [
        (CANONICAL, "ticket-lab-release", False),
        (LOCAL_ID, "ticket-lab-broken-proof-x", True),
    ],
)
def test_deploy_gate_accepts_valid(deploy_gate: Any, target: str, project: str, experiment: bool) -> None:
    deploy_gate.validate_deployment(target, project, experiment)
    assert deploy_gate.image_argument(target, experiment) == target


@pytest.mark.parametrize(
    "target,project,experiment",
    [
        (LOCAL_ID, "ticket-lab-release", False),
        (CANONICAL, "ticket-lab-broken-proof-x", True),
        (LOCAL_ID, "ticket-lab-release", True),
        ("sha256:" + "a" * 63, "ticket-lab-broken-proof-x", True),
    ],
)
def test_deploy_gate_rejects_mismatches(deploy_gate: Any, target: str, project: str, experiment: bool) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        deploy_gate.validate_deployment(target, project, experiment)


@pytest.fixture
def proof_script(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("proof_broken_release", ROOT / "scripts/prove_broken_release.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_scan_validator_accepts_clean_matching_report(proof_script: Any) -> None:
    report = {
        "ArtifactType": "container_image",
        "ArtifactName": LOCAL_ID,
        "Results": [{"Vulnerabilities": [{"Severity": "LOW"}, {"Severity": "MEDIUM"}]}],
    }
    assert proof_script.validate_image_scan_report(report, LOCAL_ID) == {
        "artifact_name": LOCAL_ID,
        "high": 0,
        "critical": 0,
        "total_findings": 2,
    }


@pytest.mark.parametrize(
    "report,message",
    [
        (
            {"ArtifactType": "container_image", "ArtifactName": "sha256:" + "b" * 64, "Results": []},
            "ArtifactName",
        ),
        (
            {"ArtifactType": "filesystem", "ArtifactName": LOCAL_ID, "Results": []},
            "container image scan",
        ),
        (
            {
                "ArtifactType": "container_image",
                "ArtifactName": LOCAL_ID,
                "Results": [{"Vulnerabilities": [{"Severity": "HIGH"}]}],
            },
            "1 HIGH",
        ),
        (
            {
                "ArtifactType": "container_image",
                "ArtifactName": LOCAL_ID,
                "Results": [{"Vulnerabilities": [{"Severity": "CRITICAL"}]}],
            },
            "1 CRITICAL",
        ),
    ],
)
def test_scan_validator_rejects_invalid_report(proof_script: Any, report: dict[str, Any], message: str) -> None:
    with pytest.raises(AssertionError, match=message):
        proof_script.validate_image_scan_report(report, LOCAL_ID)
