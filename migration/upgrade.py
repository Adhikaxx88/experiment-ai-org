import os
from pathlib import Path

from alembic import command
from alembic.config import Config
import psycopg
from psycopg import sql

from backend.database import database_url


def upgrade() -> None:
    target = database_url()
    role = sql.Identifier(target.username)
    database = sql.Identifier(target.database)

    with psycopg.connect(
        host=target.host,
        port=target.port,
        dbname="postgres",
        user=os.environ["POSTGRES_ADMIN_USER"],
        password=os.environ["POSTGRES_ADMIN_PASSWORD"],
        autocommit=True,
        connect_timeout=5,
    ) as admin:
        # The session lock covers provisioning and the upgrade, including concurrent jobs.
        admin.execute("SELECT pg_advisory_lock(hashtext('nusa:migrate'))")
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (target.username,)).fetchone():
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(target.password)))
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target.database,)).fetchone():
            admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(database, role))

        command.upgrade(Config(str(Path(__file__).with_name("alembic.ini"))), "head")
    print("Nusa database is at the latest migration.")


if __name__ == "__main__":
    upgrade()
