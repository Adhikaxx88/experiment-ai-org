FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.22 /uv /usr/local/bin/uv
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock .
RUN uv sync --locked --no-dev

COPY backend ./backend

USER 65532:65532
CMD ["uvicorn", "backend.agent:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "/app/backend"]
