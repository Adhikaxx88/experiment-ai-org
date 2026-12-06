from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from backend.database import database_url
from backend.schema_readiness import SCHEMA_READY

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_async_engine(
        database_url(), pool_pre_ping=True, connect_args={"connect_timeout": 2}
    )
    app.state.db = engine
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="Nusa Agent", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, Literal["ok"]]:
    return {"status": "ok"}


@app.get("/ready", responses={503: {"description": "Nusa database is not ready"}})
async def ready(request: Request) -> dict[str, Literal["ok"]]:
    engine: AsyncEngine = request.app.state.db
    try:
        async with engine.connect() as connection:
            if not (await connection.execute(text(SCHEMA_READY))).scalar_one():
                raise HTTPException(status_code=503, detail="Nusa schema is not ready")
    except SQLAlchemyError as exc:
        logger.warning("Nusa database readiness check failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Nusa database is not ready") from exc
    return {"status": "ok"}
