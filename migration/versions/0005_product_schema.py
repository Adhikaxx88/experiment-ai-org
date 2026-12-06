"""Adopt the product and budget schema without replacing existing rows."""

from pathlib import Path
from uuid import uuid4

from alembic import op
from sqlalchemy import text

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TABLES = (
    ("public", "kb_runs"),
    ("public", "kb_chunks"),
    ("public", "web_runtime_results"),
    ("gateway_t09", "runs"),
    ("gateway_t09", "attempts"),
    ("gateway_t09", "coordinator_links"),
)

COLUMNS = """
SELECT a.attname, format_type(a.atttypid,a.atttypmod), a.attnotnull,
       a.attidentity, a.attgenerated, pg_get_expr(d.adbin,d.adrelid), a.attcollation
FROM pg_attribute a LEFT JOIN pg_attrdef d ON (d.adrelid,d.adnum)=(a.attrelid,a.attnum)
WHERE a.attrelid=to_regclass(:relation) AND a.attnum>0 AND NOT a.attisdropped
ORDER BY a.attnum
"""
CONSTRAINTS = """
SELECT contype, convalidated, condeferrable, condeferred, pg_get_constraintdef(oid)
FROM pg_constraint WHERE conrelid=to_regclass(:relation)
"""
INDEXES = """
SELECT i.indisvalid, i.indisready, i.indislive, i.indisunique, i.indisprimary,
       i.indnullsnotdistinct, split_part(pg_get_indexdef(i.indexrelid),' USING ',2)
FROM pg_index i WHERE i.indrelid=to_regclass(:relation)
"""


def _legacy_ddl():
    return Path(__file__).with_suffix(".legacy.sql").read_text(encoding="utf-8")


def upgrade():
    db = op.get_bind()
    # Use a fixed search path so deparsed catalog expressions are comparable.
    db.exec_driver_sql("SET LOCAL search_path TO pg_catalog, public")
    owner = db.exec_driver_sql("SELECT current_user").scalar_one()
    db.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS gateway_t09")
    expected_schemas = {schema: f"t26_{uuid4().hex}" for schema in ("public", "gateway_t09")}
    for schema in expected_schemas.values():
        db.exec_driver_sql(f"CREATE SCHEMA {schema}")

    statements = _legacy_ddl().strip().rstrip(";").split(";")
    for (schema, table), statement in zip(TABLES, statements, strict=True):
        reference = statement.replace("public.", expected_schemas["public"] + ".")
        reference = reference.replace("gateway_t09.", expected_schemas["gateway_t09"] + ".")
        db.exec_driver_sql(reference.replace("public_vector", "public.vector"))

    existing = set()
    for schema, table in TABLES:
        relation = f"{schema}.{table}"
        kind = db.execute(text("""
            SELECT relkind, pg_get_userbyid(relowner), relpersistence, relispartition,
                   relrowsecurity, relforcerowsecurity
            FROM pg_class WHERE oid=to_regclass(:relation)
        """), {"relation": relation}).one_or_none()
        if kind is None:
            continue
        if tuple(kind) != ("r", owner, "p", False, False, False):
            raise RuntimeError(f"Cannot adopt {relation}: kind, ownership or row security differs")
        db.exec_driver_sql(f"LOCK TABLE {relation} IN ACCESS EXCLUSIVE MODE")
        existing.add(relation)

    for (schema, table), statement in zip(TABLES, statements, strict=True):
        relation = f"{schema}.{table}"
        if relation not in existing:
            continue
        reference = f"{expected_schemas[schema]}.{table}"
        for label, query in (("columns", COLUMNS), ("constraints", CONSTRAINTS), ("indexes", INDEXES)):
            actual = db.execute(text(query), {"relation": relation}).all()
            expected = db.execute(text(query), {"relation": reference}).all()
            # public is visible in search_path, so PostgreSQL omits it from FK targets.
            normalized = [
                tuple(value.replace(expected_schemas["public"] + ".", "")
                      .replace(expected_schemas["gateway_t09"] + ".", "gateway_t09.")
                      if isinstance(value, str) else value for value in row)
                for row in expected
            ]
            if (list(map(tuple, actual)) != normalized if label == "columns"
                    else sorted(actual) != sorted(normalized)):
                raise RuntimeError(f"Cannot adopt {relation}: {label} differ from fixture shape")

    for (schema, table), statement in zip(TABLES, statements, strict=True):
        if f"{schema}.{table}" not in existing:
            db.exec_driver_sql(statement.replace("public_vector", "public.vector"))
    for schema in reversed(tuple(expected_schemas.values())):
        db.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    sql = Path(__file__).with_suffix(".up.sql").read_text(encoding="utf-8")
    op.execute(text(sql))


def downgrade():
    raise RuntimeError("Revision 0005 adopts existing data. Restore a pre-upgrade backup to roll back.")
