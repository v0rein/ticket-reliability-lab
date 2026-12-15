FROM python:3.13-alpine3.24@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e AS base

WORKDIR /app
RUN apk upgrade --no-cache \
    && python -m pip uninstall --yes pip \
    && addgroup -S app \
    && adduser -S -G app app \
    && chown app:app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 /uv /usr/local/bin/uv
COPY --chown=app:app pyproject.toml uv.lock ./
COPY --chown=app:app src ./src
USER app
RUN uv sync --frozen --no-dev --no-editable --no-cache

FROM builder AS tests
COPY --chown=app:app tests ./tests
COPY --chown=app:app scripts ./scripts
COPY --chown=app:app experiments ./experiments
RUN uv sync --frozen --no-cache
CMD ["uv", "run", "--frozen", "pytest", "-q"]

FROM base AS runtime
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app src/ticket_lab/logging.json /app/logging.json
USER app
EXPOSE 8000
CMD ["uvicorn", "ticket_lab.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--log-config", "/app/logging.json"]
