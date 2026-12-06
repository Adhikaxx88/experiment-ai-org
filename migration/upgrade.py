import os
from pathlib import Path

from alembic import command
from alembic.config import Config
import psycopg
from psycopg import sql
from sqlalchemy import create_engine, pool, text

from backend.database import database_url
from backend.schema_readiness import SCHEMA_READY


def upgrade(revision: str = "head") -> None:
    target = database_url()
    if target.database == "litellm":
        raise RuntimeError("Application migration cannot target litellm")
    username = os.environ["POSTGRES_ADMIN_USER"]
    password = os.environ["POSTGRES_ADMIN_PASSWORD"]
    role = sql.Identifier(target.username)
    database = sql.Identifier(target.database)

    with psycopg.connect(
        host=target.host, port=target.port, dbname="postgres",
        user=username, password=password, autocommit=True, connect_timeout=5,
    ) as admin:
        admin.execute("SELECT pg_advisory_lock(hashtext('nusa:migrate'))")
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (target.username,)).fetchone():
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(target.password)))
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target.database,)).fetchone():
            admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(database, role))

        engine = create_engine(target.set(username=username, password=password), poolclass=pool.NullPool)
        try:
            with engine.begin() as connection:
                for extension in ("vector", "btree_gist"):
                    connection.exec_driver_sql(f"CREATE EXTENSION IF NOT EXISTS {extension} WITH SCHEMA public")
                    extension_identity = connection.execute(text("""
                        SELECT n.nspname, pg_get_userbyid(e.extowner)
                        FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
                        WHERE e.extname = :extension
                    """), {"extension": extension}).one()
                    if tuple(extension_identity) != ("public", username):
                        raise RuntimeError(f"Unexpected schema or owner for extension {extension}")
                connection.exec_driver_sql("SELECT NULL::public.vector(3)")
                connection.exec_driver_sql("SET LOCAL ROLE " + role.as_string())
                config = Config(str(Path(__file__).with_name("alembic.ini")))
                config.attributes["connection"] = connection
                command.upgrade(config, revision)
                if revision == "head" and not connection.execute(text(SCHEMA_READY)).scalar_one():
                    raise RuntimeError("Migrated database does not match the required application schema")
        finally:
            engine.dispose()
    print(f"Nusa database migration completed at {revision}.")


if __name__ == "__main__":
    upgrade()
