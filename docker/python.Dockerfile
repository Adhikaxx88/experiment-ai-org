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

FROM base AS orchestrator
COPY --from=ghcr.io/astral-sh/uv:0.9.22 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project && install -d -m 0700 -o 65532 -g 65532 /checkpoints
COPY worker ./worker
ENV PATH="/app/.venv/bin:$PATH" LANGSMITH_TRACING=false
USER 65532:65532
ENTRYPOINT ["python", "-m", "worker.service"]
