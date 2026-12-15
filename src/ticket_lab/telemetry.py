import json
import logging
from datetime import UTC, datetime
from time import perf_counter

from prometheus_client import CollectorRegistry, Counter, Histogram
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REGISTRY = CollectorRegistry()
HTTP_REQUESTS = Counter(
    "ticket_lab_http_requests_total",
    "Completed user HTTP requests, excluding readiness and metrics requests.",
    ("method", "route", "outcome"),
    registry=REGISTRY,
)
HTTP_DURATION = Histogram(
    "ticket_lab_http_request_duration_seconds",
    "User HTTP request duration in seconds, excluding readiness and metrics requests.",
    ("method", "route", "outcome"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
    registry=REGISTRY,
)
DATABASE_ERRORS = Counter(
    "ticket_lab_database_errors_total",
    "Database errors handled by the API, including readiness requests.",
    registry=REGISTRY,
)
logger = logging.getLogger(__name__)
METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"})


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if record.name == __name__:
            return record.getMessage()
        return json.dumps(
            {
                "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "event": "system",
            },
            separators=(",", ":"),
        )


def database_error() -> None:
    DATABASE_ERRORS.inc()
    logger.error(json.dumps({"timestamp": timestamp(), "event": "database_error"}))


class HttpTelemetry:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in {"/readyz", "/metrics"}:
            await self.app(scope, receive, send)
            return

        started = perf_counter()
        status = 500
        failed = False

        async def observe_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, observe_send)
        except Exception:
            failed = True
            raise
        finally:
            duration = perf_counter() - started
            route = getattr(scope.get("route"), "path", "unmatched")
            method = scope["method"] if scope["method"] in METHODS else "OTHER"
            if failed or status >= 500:
                outcome = "server_error"
            elif status in {404, 409} and route != "unmatched":
                outcome = "business_rejection"
            elif status >= 400:
                outcome = "invalid_request"
            elif 200 <= status < 300:
                outcome = "success"
            else:
                outcome = "unexpected_response"
            labels = (method, route, outcome)
            HTTP_REQUESTS.labels(*labels).inc()
            HTTP_DURATION.labels(*labels).observe(duration)
            logger.info(
                json.dumps(
                    {
                        "timestamp": timestamp(),
                        "event": "http_request",
                        "method": method,
                        "route": route,
                        "status": 500 if failed else status,
                        "outcome": outcome,
                        "duration_seconds": duration,
                    },
                    separators=(",", ":"),
                )
            )
