FROM python:3.13-slim AS base

RUN pip install --no-cache-dir uv==0.9.8 \
    && useradd --create-home app

WORKDIR /app
RUN chown app:app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --chown=app:app pyproject.toml uv.lock ./
COPY --chown=app:app src ./src
USER app

FROM base AS tests
COPY --chown=app:app tests ./tests
COPY --chown=app:app scripts ./scripts
RUN uv sync --frozen
CMD ["uv", "run", "--frozen", "pytest", "-q"]

FROM base AS runtime
RUN uv sync --frozen --no-dev
EXPOSE 8000
CMD ["uvicorn", "ticket_lab.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--log-config", "/app/src/ticket_lab/logging.json"]
