FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

FROM base AS worker
COPY worker/__init__.py worker/service.py ./worker/
COPY worker/contracts/ ./worker/contracts/
COPY worker/telemetry/ ./worker/telemetry/
COPY contracts/v1/contracts.schema.json ./contracts/v1/
USER 65532:65532
ENTRYPOINT ["python", "-m", "worker.service"]

FROM worker AS worker-dev
COPY docker/dev-watch.sh /dev-watch.sh
ENTRYPOINT ["/bin/sh", "/dev-watch.sh", "worker"]

FROM base AS migrate
COPY --from=ghcr.io/astral-sh/uv:0.9.22 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --only-group migration --no-cache
COPY backend ./backend
COPY migration ./migration
USER 65532:65532
CMD ["/app/.venv/bin/python", "-m", "migration.upgrade"]
