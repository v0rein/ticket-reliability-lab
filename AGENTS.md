# Repository Guidelines

## Project Overview

Ticket Reliability Lab is a local DevSecOps/SRE portfolio project: an atomic idempotent Acara/Pesanan API, readiness, HTTP metrics, JSON logs, local monitoring/baseline, gated GitHub Actions/GHCR releases, explicit API deployment/rollback preserving PostgreSQL data, and isolated database-outage and controlled broken-release experiments. Evidence, postmortem, and a recorded demo live under `reports/` and `docs/`. Results are local loopback measurements, not production uptime or monthly SLOs.

## Architecture & Data Flow

FastAPI exposes synchronous HTTP handlers backed by PostgreSQL through psycopg. Requests open a bounded database connection; `/acara` reads ordered Acara rows and `/readyz` verifies the required Acara/Pesanan columns can be queried. Database failures return a sanitized HTTP 503, not a false empty result.

`POST /pesanan` serializes a global idempotency key with a transaction-scoped PostgreSQL advisory lock, then checks stored Pesanan before touching inventory. An atomic guarded update increments tickets sold only below fixed Kapasitas Tiket; the Pesanan and unique key are inserted in the same transaction. Return success only after the connection context commits. Replay returns the original Pesanan without checking remaining capacity; different input with the same key is a conflict. `GET /pesanan/{UUID}` reads the persisted result.

A one-shot Compose bootstrap initializes the table and seeds a stable sample ID before the API starts. PostgreSQL owns persistent data in a named volume; application startup itself does not mutate data. Tests use a separate Compose project and disposable databases.

Host proof CLIs create unique Compose projects and loopback ports from `compose.release.yaml` or `compose.database-experiment.yaml`, drive real HTTP traffic, inject real faults, and verify recovery by HTTP plus read-only PostgreSQL audits. The controlled broken image is built locally from a good CI digest, carries `io.ticket-lab.experiment=broken-release`, is scanned before use, and is never published; `scripts/deploy.py` only accepts it with `--experiment-image` on a `ticket-lab-broken-proof-*` project.

## Key Directories

- `src/ticket_lab/`: HTTP application and database CLI.
- `tests/`: HTTP integration tests against real, isolated PostgreSQL, plus broken-release gate/route tests.
- `scripts/`: bounded workload, deploy CLI, and host-side proof CLIs; strict typing applies here as well.
- `experiments/`: local broken-release image Dockerfile and route wrapper; not part of the runtime image.
- `monitoring/`: Prometheus scrape/alert rules, Alertmanager, native Grafana provisioning and dashboard.
- `reports/`: observed local baseline, frozen targets, environment metadata, alert/deployment/database-outage/broken-release proofs, CI evidence index, and final guide verification. Never invent values.
- `docs/`: deployment, security CI, database-outage, and broken-release runbooks; portfolio guide, postmortem, demo guide/recording; `docs/agents/` rules.
- `.scratch/ticket-reliability-lab/`: approved specification and numbered local tickets.

## Development Commands

Read `README.md` before starting or stopping containers, especially its data-deletion warning. Full command set and expected outputs are in README and `docs/portfolio.md`.

- Run/build: `docker compose up --build --wait`.
- Check API: `curl --fail http://127.0.0.1:8000/readyz` and `curl --fail http://127.0.0.1:8000/acara`.
- Install host tooling: `uv sync --frozen`.
- Typecheck: `uv run --frozen mypy`.
- Lint: `uv run --frozen ruff check src scripts tests`.
- Check documentation links: `uv run --frozen python scripts/check_docs.py`.
- Build test image: `docker compose -f compose.test.yaml build tests`.
- Test: `docker compose -f compose.test.yaml run --rm tests`.
- Focus one test file: append `uv run --frozen pytest -q tests/test_acara.py` to the test command instead of its default command.
- Deploy/rollback: follow `docs/deployment.md`, then run `uv run --frozen python scripts/deploy.py "$API_IMAGE"`. The same command with the previous healthy digest performs rollback; no database lifecycle commands run inside it.
- Deployment proof: `uv run --frozen python scripts/prove_deployment.py --before-image "$A" --candidate-image "$B" --output reports/deployment-proof.json` after checking digests in `docs/deployment.md`.
- Database-outage proof: `uv run --frozen python scripts/prove_database_outage.py --output reports/database-outage.json`; fault timing, frozen criteria, and cleanup are in `docs/database-outage.md`.
- Broken-release proof: build/scan the local experiment image per `docs/broken-release.md`, then run `uv run --frozen python scripts/prove_broken_release.py --broken-image "$BROKEN_ID" --image-scan "$SCAN_DIR/broken-image-trivy.json" --output reports/broken-release.json`.
- Demo cast playback: `asciinema play docs/demo/broken-release.cast` (see `docs/demo.md`).

## Code Conventions & Common Patterns

Use glossary domain terms: Acara, Tiket, Kapasitas Tiket, Pesanan. Python functions use snake_case; models use PascalCase. Keep synchronous psycopg work in synchronous FastAPI handlers, not directly in an async event loop.

Database connections are transaction context managers with connection/statement timeouts. Read `DATABASE_URL` from the environment; avoid production fallback credentials. SQL values are bound parameters; test-only database identifiers use psycopg SQL identifiers. Seed is idempotent and preserves existing rows. Init upgrades the initial Acara schema additively and preserves sales; it is not a general schema migration system.

There is no service-layer abstraction, custom DI container, async database stack, or process-local application state. Prefer the existing direct boundary until actual complexity warrants a new seam.

Proof and experiment scripts freeze targets/rules before fault injection, assert fail-closed gates, record actual failures with non-zero exit, and clean up only their own project with `down` without `-v`. Do not inject metrics/logs or alter targets after a fault to make a result pass.

## Important Files

- `src/ticket_lab/main.py`: Acara/Pesanan models, strict booking input/header validation, atomic booking, HTTP handlers, sanitized database errors.
- `src/ticket_lab/telemetry.py`: pure ASGI metrics and allowlisted JSON request logging.
- `src/ticket_lab/logging.json`: JSON system logs; raw Uvicorn access logs disabled.
- `scripts/baseline.py`: closed-loop HTTP workload, client-attempt denominator and success-only latency.
- `src/ticket_lab/db.py`: connection policy and explicit `init`/`seed` CLI.
- `compose.yaml`: persistent local runtime, bootstrap, loopback-only API port, monitoring stack.
- `compose.test.yaml`, `compose.release.yaml`, `compose.database-experiment.yaml`: isolated tests, persistent release stack, and isolated experiment stack.
- `scripts/deploy.py`: API-only image replacement, digest/label validation, experiment gate, readiness and actual before/after JSONL audit.
- `scripts/prove_deployment.py`, `scripts/prove_database_outage.py`, `scripts/prove_broken_release.py`: host Docker/HTTP self-checks; broken-release proof binds Trivy `ArtifactName` to the broken image ID.
- `experiments/Dockerfile.broken`, `experiments/broken_release.py`: local experiment image that wraps only `POST /pesanan`; never published.
- `monitoring/prometheus/alerts.yaml`, `monitoring/grafana/dashboards/ticket-lab.json`: alert rules and provisioned dashboard used in experiments/evidence.
- `docs/deployment.md`, `docs/security-ci.md`, `docs/database-outage.md`, `docs/broken-release.md`: operator/CI runbooks with limits and repeat commands.
- `docs/portfolio.md`, `docs/postmortem-broken-release.md`, `docs/demo.md`, `reports/README.md`, `reports/ci-evidence.md`, `reports/verification.md`: reviewer index, incident analysis, demo recording guide, CI/evidence summaries.
- `.github/workflows/ci.yml`: read-only quality/security gates, isolated rejection fixtures, trusted-main image publishing.
- `Dockerfile`, `pyproject.toml`, `uv.lock`: runtime/test build targets, Python dependencies, static/test tooling.

## Runtime/Tooling Preferences

Use Python 3.13 and a security-patched uv (at least 0.13.4); commit lockfile changes with dependency changes. Docker pins Python 3.13 Alpine and uv 0.13.15 for builder/tests. The non-root runtime contains the installed venv and logging config, without uv, pip, or build caches. Compose uses PostgreSQL 17, local-only credentials, no database host port, and a loopback API port.

GitHub repository: `v0rein/ticket-reliability-lab`; issues remain local Markdown. Use standard hosted Ubuntu runners, not self-hosted or larger runners. Scanner containers and checkout action are pinned. Only the trusted-main release job gets `packages:write`; PR and fixture runs must never publish. Keep fixtures scanned, never suppress HIGH/CRITICAL findings wholesale, and verify images by registry digest plus source revision. GitHub Actions/GHCR cost limits and package visibility are documented in `docs/security-ci.md`.

Render host proof scripts without `-O` or `PYTHONOPTIMIZE`; they require assertions active and Docker CLI access on the local engine. Never point experiments or proof scripts at a user project or delete retained volumes.

## Testing & QA

Use pytest and FastAPI TestClient at the HTTP seam with real PostgreSQL, not mocked database behavior or internal call assertions. Tests create unique databases through `TEST_DATABASE_URL`, initialize via the CLI, and clean up only their own databases. Never point that variable at user data.

Run affected test files and static checks after edits. Booking tests use concurrent HTTP clients, real database fault controls, an API subprocess for restart, and a response-dropping HTTP proxy. Assertions stay at the HTTP seam; SQL in tests only prepares data or injects faults. Cover capacity, replay with full inventory, mismatched payloads, commit failure rollback, and uncertain outcomes after response loss.

Telemetry labels use route templates, bounded methods and fixed outcomes, never raw paths, identifiers, keys, or headers. Probe/scrape traffic is excluded from user request totals. Server response success is not end-to-end client success: retain timeout/network failures in workload reports. Metrics use one process per API container; adding workers requires a different aggregation strategy.

Validate dashboard queries against real Prometheus data and look at the rendered Grafana surface. Keep no-data distinguishable from healthy zero errors. Freeze baseline-derived targets before fault injection; preserve failed results and restore the environment in all failure paths.

Verify startup, restart persistence, database outage/recovery, and safe shutdown when changing Compose or bootstrap. Never delete the runtime volume to make a test pass. There is no numeric coverage target.

Release proof runs on the host through the public deploy CLI and HTTP, not inside the regular test container, because it needs Docker CLI access and real CI images. It creates its own project, compares PostgreSQL container/volume and schema identity across swaps, and checks Pesanan/replay through HTTP. Never point it at a user project or delete retained data to repair a deployment. Mutable tags are not release identities; OCI labels are not cryptographic attestations.

Database outage experiments must freeze targets before stopping the owned database, restore that same container on failure paths, and retain client transport errors in workload denominators. Successful recovery requires old Pesanan/replay correctness, bounded healthy traffic, and cleared Prometheus/Alertmanager alerts, not just a running database.

Broken-release experiments must use the labelled local experiment image and Trivy report bound to that image ID, freeze targets/rules before fault, and record failure/detection/rollback/healthy/data checks without hiding failed outcomes. Demo recordings are captured from real runs; label controlled faults as experiment behavior, not normal application failures. Preserve historical evidence before rerunning a proof that overwrites a report path.

Code review requires actual Standards and Spec reports. Treat a reviewer with no output as not run: narrow the scope, rerun once, and report the missing verdict; never record PASS without both reports.
