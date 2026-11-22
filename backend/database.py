import os

from sqlalchemy import URL


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username="nusa",
        password=os.environ["NUSA_POSTGRES_PASSWORD"],
        host=os.environ.get("NUSA_POSTGRES_HOST", "postgres"),
        port=int(os.environ.get("NUSA_POSTGRES_PORT", "5432")),
        database="nusa",
    )
