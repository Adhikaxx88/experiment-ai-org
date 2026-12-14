"""Shared by Alembic, the legacy FastAPI probes and the Go API."""

from pathlib import Path

SCHEMA_READY = Path(__file__).with_name("schema_ready.sql").read_text(encoding="utf-8")
