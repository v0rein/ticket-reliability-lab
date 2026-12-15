import argparse
import itertools
import json
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

MAX_ATTEMPTS = 100_000
OUTCOMES = (
    "successes", "timeout", "connection_error", "server_error",
    "business_rejection", "unexpected_response",
)
OPERATIONS = (("GET", "/acara"), ("POST", "/pesanan"))


def positive_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("must be finite and greater than zero")
    return result


def positive_int(value: str) -> int:
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return result


def valid_response(response: httpx.Response, method: str, acara_id: int) -> bool:
    try:
        body = response.json()
        if method == "POST":
            return (
                response.status_code == 201
                and isinstance(body, dict)
                and set(body) == {"id", "acara_id"}
                and type(body["acara_id"]) is int
                and body["acara_id"] == acara_id
                and isinstance(body["id"], str)
                and str(UUID(body["id"])) == body["id"]
            )
        if response.status_code != 200 or not isinstance(body, list):
            return False
        ids = set()
        for acara in body:
            if not (
                isinstance(acara, dict)
                and set(acara) == {"id", "nama", "kapasitas_tiket"}
                and type(acara["id"]) is int
                and 0 < acara["id"] <= 9223372036854775807
                and isinstance(acara["nama"], str)
                and type(acara["kapasitas_tiket"]) is int
                and acara["kapasitas_tiket"] > 0
                and acara["id"] not in ids
            ):
                return False
            ids.add(acara["id"])
        return acara_id in ids
    except (ValueError, TypeError):
        return False


def summarize(counts: dict[str, int], samples: list[float]) -> dict[str, Any]:
    ordered = sorted(samples)
    attempts = sum(counts.values())
    return {
        "attempts": attempts,
        **counts,
        "success_ratio": counts["successes"] / attempts if attempts else None,
        "successful_latency_seconds": {
            "sample_count": len(ordered),
            "p50": ordered[math.ceil(len(ordered) * 0.50) - 1] if ordered else None,
            "p95": ordered[math.ceil(len(ordered) * 0.95) - 1] if ordered else None,
            "p99": ordered[math.ceil(len(ordered) * 0.99) - 1] if ordered else None,
        },
    }


def run(args: argparse.Namespace, metadata: dict[str, Any]) -> dict[str, Any]:
    lock = threading.Lock()
    attempts = 0
    limit_reached = False
    started_at = datetime.now(UTC).isoformat()
    started = time.monotonic()
    deadline = started + args.duration

    def worker() -> tuple[list[dict[str, int]], list[list[float]], list[dict[str, Any]]]:
        nonlocal attempts, limit_reached
        counts = [dict.fromkeys(OUTCOMES, 0) for _ in OPERATIONS]
        samples: list[list[float]] = [[], []]
        uncertain_posts: list[dict[str, Any]] = []
        with httpx.Client(base_url=args.url, timeout=args.timeout, trust_env=False) as client:
            for index in itertools.cycle(range(len(OPERATIONS))):
                with lock:
                    if time.monotonic() >= deadline:
                        break
                    if attempts >= MAX_ATTEMPTS:
                        limit_reached = True
                        break
                    attempts += 1
                method, route = OPERATIONS[index]
                prefix_obj: Any = getattr(args, "key_prefix", "load")
                key = f"{prefix_obj}-{attempts:06d}" if method == "POST" else None
                request_started = time.monotonic()
                try:
                    if method == "POST":
                        response = client.post(
                            route, json={"acara_id": args.acara_id},
                            headers={"Idempotency-Key": str(key)},
                        )
                    else:
                        response = client.get(route)
                    if response.status_code >= 500:
                        outcome = "server_error"
                    elif method == "POST" and response.status_code in (404, 409):
                        outcome = "business_rejection"
                    elif valid_response(response, method, args.acara_id):
                        outcome = "successes"
                    else:
                        outcome = "unexpected_response"
                except httpx.TimeoutException:
                    outcome = "timeout"
                except httpx.RequestError:
                    outcome = "connection_error"
                elapsed = time.monotonic() - request_started
                if method == "POST" and outcome in ("timeout", "connection_error", "server_error", "unexpected_response"):
                    uncertain_posts.append({"idempotency_ref": key, "body": {"acara_id": args.acara_id}, "outcome": outcome})
                counts[index][outcome] += 1
                if outcome == "successes":
                    samples[index].append(elapsed)
        return counts, samples, uncertain_posts

    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        results = list(executor.map(lambda _: worker(), range(args.concurrency)))
    ended = time.monotonic()
    ended_at = datetime.now(UTC).isoformat()
    operations = []
    total_counts = dict.fromkeys(OUTCOMES, 0)
    total_samples: list[float] = []
    for index, (method, route) in enumerate(OPERATIONS):
        counts = {name: sum(result[0][index][name] for result in results) for name in OUTCOMES}
        samples = [sample for result in results for sample in result[1][index]]
        operations.append({"method": method, "route": route, **summarize(counts, samples)})
        for name in OUTCOMES:
            total_counts[name] += counts[name]
        total_samples.extend(samples)
    totals = summarize(total_counts, total_samples)
    return {
        "started_at_utc": started_at,
        "ended_at_utc": ended_at,
        "actual_duration_seconds": ended - started,
        "parameters": {
            "url": args.url, "acara_id": args.acara_id,
            "duration_seconds": args.duration, "concurrency": args.concurrency,
            "timeout_seconds": args.timeout,
            "mix": "Each worker alternates GET /acara then POST /pesanan; no retries.",
            "max_attempts": MAX_ATTEMPTS,
        },
        "operation_limit_reached": limit_reached,
        "success_ratio_denominator": "All attempts, including business rejections, timeouts, connection errors, server errors, and unexpected responses.",
        "latency_method": "Exact nearest-rank percentiles of all successful attempts; failures excluded from latency only.",
        "baseline_eligible": (
            totals["attempts"] > 0
            and totals["successes"] == totals["attempts"]
            and all(operation["successes"] > 0 for operation in operations)
            and not limit_reached
        ),
        "operations": operations,
        "totals": totals,
        "uncertain_posts": [entry for result in results for entry in result[2]],
        "metadata": metadata,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run bounded closed-loop Acara/Pesanan traffic.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--acara-id", type=positive_int, required=True)
    parser.add_argument("--duration", type=positive_float, required=True)
    parser.add_argument("--concurrency", type=positive_int, required=True)
    parser.add_argument("--timeout", type=positive_float, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--key-prefix", default="load",
        help="Synthetic idempotency-key prefix, unique per workload invocation",
    )
    parser.add_argument(
        "--metadata", type=Path,
        help="JSON object containing only non-secret machine, image, dataset, and test conditions",
    )
    args = parser.parse_args()
    try:
        url = urlsplit(args.url)
        port = url.port
    except ValueError:
        parser.error("--url must be an HTTP(S) origin without credentials, path, query, or fragment")
    if (
        url.scheme not in ("http", "https") or not url.hostname
        or url.username is not None or url.password is not None
        or url.path not in ("", "/") or url.query or url.fragment or port == 0
    ):
        parser.error("--url must be an HTTP(S) origin without credentials, path, query, or fragment")
    if args.concurrency > 128 or args.acara_id > 9223372036854775807:
        parser.error("--concurrency must be <= 128 and --acara-id <= 9223372036854775807")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,15}", args.key_prefix):
        parser.error("--key-prefix must match [a-z][a-z0-9-]{0,15}")
    metadata: dict[str, Any] = {}
    if args.metadata:
        metadata = json.loads(args.metadata.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict):
            parser.error("--metadata must contain a JSON object; provide only non-secret environment information")
        json.dumps(metadata, allow_nan=False)
    # Fail before sending mutating requests when the report destination is unusable.
    with args.output.open("w", encoding="utf-8") as output:
        report = run(args, metadata)
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print(json.dumps({
        "output": str(args.output), "actual_duration_seconds": report["actual_duration_seconds"],
        "baseline_eligible": report["baseline_eligible"], "totals": report["totals"],
    }, allow_nan=False))


if __name__ == "__main__":
    main()
