"""Isolated PostgreSQL acceptance for revision 0019a."""

from contextlib import contextmanager
from decimal import Decimal
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen
from uuid import UUID, uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
import psycopg
from psycopg import sql

from backend.schema_readiness import SCHEMA_READY
from migration.upgrade import upgrade


LEGACY = ("public.kb_runs", "public.kb_chunks", "public.web_runtime_results", "gateway_t09.runs",
          "gateway_t09.attempts", "gateway_t09.coordinator_links")
CORE = ("public.projects", "public.runs", "public.subtasks", "public.subtask_dependencies",
        "public.subtask_attempts", "public.merge_batches", "public.merge_batch_items")
G = "gateway_t09."
START = "2026-01-01T00:00:00Z"
END = "2026-01-02T00:00:00Z"
LATER = "2026-01-03T00:00:00Z"
ACTION = "2026-01-01T00:01:00Z"
CORRECTION = "2026-01-02T00:01:00Z"
RUN = UUID(int=1)
WINDOW = UUID(int=2)
NEXT = UUID(int=3)


def connect(database="nusa", admin=False):
    return psycopg.connect(
        host="postgres", dbname=database, user="postgres" if admin else "nusa",
        password=os.environ["POSTGRES_ADMIN_PASSWORD" if admin else "NUSA_POSTGRES_PASSWORD"],
        autocommit=True, connect_timeout=5,
    )


def snapshot(db, tables, *, legacy=False):
    data = {}
    for table in tables:
        value = "to_jsonb(t) - 'reservation_id'" if legacy and table == G + "attempts" else "to_jsonb(t)"
        data[table] = (
            db.execute("SELECT to_regclass(%s)::oid", (table,)).fetchone(),
            db.execute(f"SELECT {value}::text FROM {table} t ORDER BY 1").fetchall()
            if value == "to_jsonb(t)" else db.execute(
                f"SELECT ({value})::text FROM {table} t ORDER BY 1").fetchall(),
        )
    return data


def seed_core(db):
    db.execute("INSERT INTO projects(id,name,repo_path) VALUES (%s,'fixture','calculator')", (UUID(int=4),))
    db.execute("INSERT INTO runs(id,goal,project_id) VALUES (%s,'preserve me',%s)", (RUN, UUID(int=4)))
    db.execute("INSERT INTO subtasks(id,run_id,brief) VALUES (%s,%s,'{}')", (UUID(int=5), RUN))
    db.execute("INSERT INTO subtask_attempts(id,subtask_id,attempt_no,tier) VALUES (%s,%s,1,'small')",
               (UUID(int=6), UUID(int=5)))
    db.execute("INSERT INTO merge_batches(id,project_id) VALUES (%s,%s)", (UUID(int=7), UUID(int=4)))
    db.execute("INSERT INTO merge_batch_items(batch_id,subtask_id,position) VALUES (%s,%s,0)",
               (UUID(int=7), UUID(int=5)))


def seed_legacy(db, subset=False):
    fixture = Path(__file__).with_name("versions") / "0005_product_schema.legacy.sql"
    ddl = fixture.read_text().replace("public_vector", "public.vector").strip().rstrip(";").split(";")
    db.execute("CREATE SCHEMA gateway_t09")
    for statement in ddl[:2] if subset else ddl:
        db.execute(statement)
    legacy_id = UUID(int=40)
    for name in ("catalog / A", "calculator:B"):
        db.execute("INSERT INTO kb_runs VALUES (%s,%s,'task','summary',ARRAY['x'],true,0.12,ARRAY[%s]::uuid[])",
                   (name, legacy_id, UUID(int=41)))
        db.execute("INSERT INTO kb_chunks VALUES (%s,%s,'linked',%s,'[1,2,3]')", (name, uuid4(), legacy_id))
        db.execute("INSERT INTO kb_chunks VALUES (%s,%s,'unlinked',NULL,'[3,2,1]')", (name, uuid4()))
        if not subset:
            db.execute("INSERT INTO web_runtime_results VALUES (%s,%s,'{\"stop_reason\":\"budget\"}')",
                       (name, legacy_id))
    if not subset:
        db.execute("INSERT INTO gateway_t09.runs VALUES (%s,0)", (legacy_id,))
        for receipt in ("legacy-receipt", None, None):
            ledger = uuid4()
            db.execute("INSERT INTO gateway_t09.attempts VALUES (%s,%s,%s,%s,NULL,'small',1,.03,1,2,3)",
                       (ledger, legacy_id, UUID(int=42), receipt))
            db.execute("INSERT INTO gateway_t09.coordinator_links VALUES (%s,%s,'execution',NULL,'ok')",
                       (ledger, UUID(int=43)))


def park_database(name):
    with connect("postgres", admin=True) as db:
        db.execute(sql.SQL("ALTER DATABASE nusa RENAME TO {}").format(sql.Identifier("t26_" + name)))


def healthy_restarts():
    env = {**os.environ, "PGAPPNAME": "t26-agent"}
    for _ in range(3):
        with subprocess.Popen(
            [sys.executable, "-B", "-m", "uvicorn", "backend.agent:app", "--host", "127.0.0.1",
             "--port", "18026", "--log-level", "warning"], env=env,
        ) as agent:
            try:
                deadline = monotonic() + 15
                while True:
                    try:
                        with urlopen("http://127.0.0.1:18026/ready", timeout=1) as response:
                            assert response.status == 200
                            break
                    except URLError:
                        if agent.poll() is not None or monotonic() >= deadline:
                            raise
                        sleep(0.2)
            finally:
                agent.terminate()
                agent.wait(timeout=10)
        with connect() as db:
            assert db.execute(SCHEMA_READY).fetchone() == (True,)


def successful(name, adoption=None):
    before = {}
    if name != "empty":
        upgrade("0004")
        with connect() as db:
            seed_core(db)
            before = snapshot(db, CORE)
            if adoption is not None:
                seed_legacy(db, subset=adoption == "subset")
                before |= snapshot(db, LEGACY[:2] if adoption == "subset" else LEGACY, legacy=True)
    if name != "empty":
        upgrade("0005")
        with connect() as db:
            assert db.execute(SCHEMA_READY).fetchone() == (False,)
            tables = db.execute("""
                SELECT schemaname || '.' || tablename FROM pg_tables
                WHERE schemaname IN ('public','gateway_t09') AND tablename <> 'alembic_version'
            """).fetchall()
            before_0006 = snapshot(db, [name for name, in tables])
        upgrade("0006")
        with connect() as db:
            assert db.execute(SCHEMA_READY).fetchone() == (False,)
            # Preserve a real pre-audit case and its old event. No synthetic outcome.
            project, run, event = UUID(int=4), RUN, uuid4()
            db.execute("""
                INSERT INTO cases(project_id,case_id,run_id,owner_id,request_key,config_version,payload)
                VALUES (%s,'prior',%s,'a','one','v1',
                  jsonb_build_object('schema_version','1.0','case_id','prior','owner','a',
                                     'scope',jsonb_build_object('project',%s::text)))
            """, (project, run, project))
            db.execute("INSERT INTO run_events(project_id,run_id,seq,event_id,kind) VALUES(%s,%s,1,%s,'prior')",
                       (project, run, event))
            before_0007 = snapshot(db, ["public.cases", "public.runs", "public.projects"])
    if name != "empty":
        upgrade("0007")
        with connect() as db:
            assert db.execute(SCHEMA_READY).fetchone() == (False,)
    upgrade()
    with connect() as db:
        if name != "empty":
            assert snapshot(db, before_0007) == before_0007
            assert db.execute("SELECT kind,schema_version,trace_id FROM run_events WHERE event_id=%s",
                              (event,)).fetchone() == ("prior", 0, None)
            assert snapshot(db, before_0006) == before_0006
        assert db.execute(SCHEMA_READY).fetchone() == (True,)
        assert snapshot(db, before, legacy=True) == before
        baseline = snapshot(db, (*CORE, *LEGACY), legacy=True)
        if name == "empty":
            assert all(rows == [] for _, rows in baseline.values())
    upgrade()
    healthy_restarts()
    with connect() as db:
        assert snapshot(db, baseline, legacy=True) == baseline
        if name == "empty":
            boundary_cases(db)
    park_database(name)
    print(f"{name}: head 0019a, replay and two healthy agent restarts, row and OID parity", flush=True)


def incompatible():
    defects = (
        "ALTER TABLE public.kb_runs ALTER COLUMN task TYPE varchar(50)",
        "ALTER TABLE public.kb_chunks ALTER COLUMN embedding TYPE public.vector(4)",
        "ALTER TABLE public.web_runtime_results ALTER COLUMN view DROP NOT NULL",
        "ALTER TABLE gateway_t09.runs ALTER COLUMN opening_spend SET DEFAULT 0",
        "ALTER TABLE gateway_t09.attempts DROP CONSTRAINT attempts_native_request_id_key",
        "CREATE INDEX extra_fixture_index ON gateway_t09.coordinator_links(role)",
    )
    for number, (name, statement) in enumerate(zip(LEGACY, defects, strict=True)):
        upgrade("0004")
        with connect() as db:
            seed_core(db)
            seed_legacy(db, subset=False)
            if number == 1:
                db.execute("ALTER TABLE public.kb_chunks ALTER COLUMN embedding TYPE public.vector(4) "
                           "USING '[1,2,3,4]'::public.vector(4)")
            else:
                db.execute(statement)
            before = snapshot(db, (*CORE, *LEGACY))
            ddl = db.execute(
                "SELECT relname, attname, atttypmod, attnotnull FROM pg_class c JOIN pg_attribute a ON "
                "a.attrelid=c.oid WHERE c.oid=%s::regclass AND a.attnum>0 ORDER BY a.attnum", (name,)
            ).fetchall()
        try:
            upgrade()
        except RuntimeError as error:
            assert f"Cannot adopt {name}:" in str(error), error
        else:
            raise AssertionError(f"Accepted incompatible {name}")
        with connect() as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("0004",)
            assert db.execute("SELECT to_regclass('gateway_t09.reservations')").fetchone() == (None,)
            assert snapshot(db, before) == before
            assert db.execute(
                "SELECT relname, attname, atttypmod, attnotnull FROM pg_class c JOIN pg_attribute a ON "
                "a.attrelid=c.oid WHERE c.oid=%s::regclass AND a.attnum>0 ORDER BY a.attnum", (name,)
            ).fetchall() == ddl
        park_database(f"bad_{number}")
        print(f"{name}: incompatible, unchanged rows and revision 0004", flush=True)


@contextmanager
def reject(db, label, *, deferred=False):
    reached_end = False
    try:
        with db.transaction():
            yield
            reached_end = True
    except psycopg.IntegrityError:
        if deferred:
            assert reached_end, f"{label} failed before commit"
        print(f"rejected: {label}", flush=True)
    else:
        raise AssertionError(f"Accepted {label}")


def seed_reservation(db, state=None):
    identity = uuid4()
    db.execute("""INSERT INTO gateway_t09.reservations (
        id,scope_id,admitted_window_id,run_id,key_hash,fingerprint,operation,deployment,config_version,
        price_version,tokenizer_version,input_tokens_bound,max_tokens,input_usd_per_million,
        output_usd_per_million,fixed_usd,reserved_usd,state,admitted_at,updated_at,expires_at
        ) VALUES (%s,'scope',%s,%s,%s,%s,'embedding','deployment','c1','p1','t1',1,NULL,
        0,0,.30,.30,'held',%s,%s,%s)""", (identity, WINDOW, RUN, "a" * 64, "b" * 64, START, START, END))
    if state is not None:
        db.execute("UPDATE gateway_t09.reservations SET native_correlation=id::text WHERE id=%s", (identity,))
        db.execute("""UPDATE gateway_t09.reservations SET state='dispatching',
            dispatch_started_at=%s,updated_at=%s WHERE id=%s""", (ACTION, ACTION, identity))
        if state == "indeterminate":
            db.execute("UPDATE gateway_t09.reservations SET state='indeterminate' WHERE id=%s", (identity,))
    return identity


def settle_state(db, identity, cost=Decimal(".20"), window=WINDOW, at=ACTION, native_id=None):
    db.execute("""UPDATE gateway_t09.reservations SET state='settled',actual_usd=%s,settled_window_id=%s,
        observed_native_request_id=%s,updated_at=%s,resolved_at=%s,evidence_kind='native_receipt',evidence_ref='receipt'
        WHERE id=%s""", (cost, window, native_id or str(identity), at, at, identity))


def ledger(db, identity, cost=Decimal(".20"), receipt=None):
    db.execute("""INSERT INTO gateway_t09.attempts
        (id,run_id,native_request_id,routed_model,cost_usd,input_tokens,output_tokens,total_tokens,reservation_id)
        VALUES (%s,%s,%s,'deployment',%s,1,0,1,%s)""",
        (uuid4(), RUN, receipt or str(identity), cost, identity))


def release_state(db, identity):
    db.execute("""UPDATE gateway_t09.reservations SET state='released',updated_at=%s,resolved_at=%s,
        evidence_kind='never_claimed',evidence_ref='claim-fence' WHERE id=%s""", (ACTION, ACTION, identity))


def release_audit(db, identity, amount=Decimal(".30"), window=WINDOW):
    db.execute("""INSERT INTO gateway_t09.reservation_release_audit VALUES
        (%s,'scope',%s,%s,%s,'never_claimed','claim-fence','fixture-operator')""",
        (identity, window, ACTION, amount))


def writeoff_state(db, identity):
    db.execute("""UPDATE gateway_t09.reservations SET state='written_off',updated_at=%s,resolved_at=%s,
        evidence_kind='operator_writeoff',evidence_ref='audit' WHERE id=%s""", (ACTION, ACTION, identity))


def writeoff_audit(db, identity, amount=Decimal(".30")):
    db.execute("""INSERT INTO gateway_t09.reservation_writeoff_audit VALUES
        (%s,'scope',%s,%s,%s,'fixture-operator','undetermined charge')""",
        (identity, WINDOW, ACTION, amount))



def claim(db, identity):
    db.execute("""UPDATE gateway_t09.reservations SET state='dispatching',
        dispatch_started_at=%s,updated_at=%s WHERE id=%s""", (ACTION, ACTION, identity))


def correlation_cases(db):
    identity = seed_reservation(db)
    get_mapping = "SELECT state,native_correlation FROM gateway_t09.reservations WHERE id=%s"
    assert db.execute(get_mapping, (identity,)).fetchone() == ("held", None)
    with reject(db, "claim without mapping"):
        claim(db, identity)
    with reject(db, "mapping for another UUID"):
        db.execute("UPDATE gateway_t09.reservations SET native_correlation=%s WHERE id=%s",
                   (str(uuid4()), identity))
    set_mapping = "UPDATE gateway_t09.reservations SET native_correlation=id::text WHERE id=%s"
    with reject(db, "same transaction mapping and claim"):
        db.execute(set_mapping, (identity,))
        claim(db, identity)
    with reject(db, "savepoint mapping and claim"):
        db.execute("SAVEPOINT mapping")
        db.execute(set_mapping, (identity,))
        db.execute("RELEASE SAVEPOINT mapping")
        claim(db, identity)
    assert db.execute(get_mapping, (identity,)).fetchone() == ("held", None)

    with db.transaction():
        db.execute("SAVEPOINT discarded_mapping")
        db.execute(set_mapping, (identity,))
        db.execute("ROLLBACK TO SAVEPOINT discarded_mapping")
    assert db.execute(get_mapping, (identity,)).fetchone() == ("held", None)
    with reject(db, "caller-supplied mapping transaction marker"):
        db.execute("""UPDATE gateway_t09.reservations SET native_correlation=id::text,
            native_correlation_written_xid='1'::xid8 WHERE id=%s""", (identity,))

    with db.transaction():
        db.execute("SAVEPOINT mapping")
        db.execute(set_mapping, (identity,))
        db.execute("RELEASE SAVEPOINT mapping")
    with db.transaction():
        db.execute("UPDATE gateway_t09.reservations SET updated_at=updated_at WHERE id=%s", (identity,))
        claim(db, identity)
    assert db.execute(get_mapping, (identity,)).fetchone() == ("dispatching", str(identity))
    receipt = f"native-{identity}"
    with db.transaction():
        settle_state(db, identity, native_id=receipt)
        ledger(db, identity, receipt=receipt)
    assert db.execute("""SELECT r.native_correlation,a.native_request_id
        FROM gateway_t09.reservations r JOIN gateway_t09.attempts a ON a.reservation_id=r.id
        WHERE r.id=%s""", (identity,)).fetchone() == (str(identity), receipt)
    print("Committed mapping claimed and settled with independent native receipt identity", flush=True)


def boundary_cases(db):
    db.execute("INSERT INTO public.runs(id,goal) VALUES (%s,'budget fixture')", (RUN,))
    db.execute("INSERT INTO gateway_t09.runs VALUES (%s,0)", (RUN,))
    db.execute("INSERT INTO gateway_t09.budget_scopes VALUES ('scope',%s,86400,false,NULL)", (START,))
    for identity, start, end in ((WINDOW, START, END), (NEXT, END, LATER)):
        db.execute("INSERT INTO gateway_t09.budget_windows VALUES (%s,'scope',%s,%s,2,.1,0,%s,'empty')",
                   (identity, start, end, start))
    db.execute("INSERT INTO gateway_t09.budget_run_accounts VALUES (%s,'scope',2,.1,0,%s,'empty')",
               (RUN, START))

    first, second = seed_reservation(db), seed_reservation(db)
    with reject(db, "release without audit", deferred=True):
        release_state(db, first)
    with reject(db, "release audit without transition", deferred=True):
        release_audit(db, first)
    with reject(db, "release audit for wrong reservation", deferred=True):
        release_state(db, first)
        release_audit(db, second)
    with reject(db, "release audit for wrong window", deferred=True):
        release_state(db, first)
        release_audit(db, first, window=NEXT)
    with reject(db, "release below full hold", deferred=True):
        release_state(db, first)
        release_audit(db, first, Decimal(".20"))
    assert db.execute("SELECT state,reserved_usd FROM gateway_t09.reservations WHERE id=%s",
                      (first,)).fetchone() == ("held", Decimal(".30"))
    with db.transaction():
        release_audit(db, first)
        release_state(db, first)
    with db.transaction():
        release_state(db, second)
        release_audit(db, second)
    with reject(db, "delete release history"):
        db.execute("DELETE FROM gateway_t09.reservation_release_audit WHERE reservation_id=%s", (first,))

    first = seed_reservation(db, "indeterminate")
    second = seed_reservation(db, "indeterminate")
    with reject(db, "write-off without audit", deferred=True):
        writeoff_state(db, first)
    with reject(db, "write-off below full hold", deferred=True):
        writeoff_state(db, first)
        writeoff_audit(db, first, Decimal(".20"))
    with db.transaction():
        writeoff_state(db, first)
        writeoff_audit(db, first)
    with db.transaction():
        writeoff_audit(db, second)
        writeoff_state(db, second)
    with reject(db, "edit write-off amount"):
        db.execute("UPDATE gateway_t09.reservation_writeoff_audit SET written_off_usd=0 WHERE reservation_id=%s",
                   (first,))
    with reject(db, "late receipt in wrong window", deferred=True):
        settle_state(db, first, window=NEXT, at=CORRECTION)
        ledger(db, first)
    with db.transaction():
        ledger(db, first)
        settle_state(db, first, at=CORRECTION)
    assert db.execute("""SELECT r.state,r.actual_usd,r.settled_window_id,a.written_off_usd
        FROM gateway_t09.reservations r JOIN gateway_t09.reservation_writeoff_audit a
        ON a.reservation_id=r.id WHERE r.id=%s""", (first,)).fetchone() == (
        "settled", Decimal(".20"), WINDOW, Decimal(".30"),
    )

    third = seed_reservation(db, "dispatching")
    with reject(db, "settlement without ledger", deferred=True):
        settle_state(db, third)
    with reject(db, "ledger without settlement", deferred=True):
        ledger(db, third)
    with reject(db, "mismatched ledger amount", deferred=True):
        settle_state(db, third)
        ledger(db, third, cost=Decimal(".19"))
    with reject(db, "mismatched ledger native ID", deferred=True):
        settle_state(db, third)
        ledger(db, third, receipt="wrong")
    with db.transaction():
        settle_state(db, third)
        ledger(db, third)
    with reject(db, "delete linked attempt"):
        db.execute("DELETE FROM gateway_t09.attempts WHERE reservation_id=%s", (third,))
    with reject(db, "reparent linked attempt"):
        db.execute("UPDATE gateway_t09.attempts SET reservation_id=%s WHERE reservation_id=%s", (second, third))
    with reject(db, "clear terminal correlation"):
        db.execute("UPDATE gateway_t09.reservations SET native_correlation=NULL WHERE id=%s", (third,))

    with reject(db, "higher late correction without durable scope block", deferred=True):
        settle_state(db, second, cost=Decimal(".40"), at=CORRECTION)
        ledger(db, second, cost=Decimal(".40"))
    assert db.execute("SELECT state FROM gateway_t09.reservations WHERE id=%s", (second,)).fetchone() == (
        "written_off",
    )
    with db.transaction():
        settle_state(db, second, cost=Decimal(".40"), at=CORRECTION)
        ledger(db, second, cost=Decimal(".40"))
        db.execute("UPDATE gateway_t09.budget_scopes SET admission_blocked=true,block_reason='late overrun'")
    assert db.execute("SELECT admission_blocked FROM gateway_t09.budget_scopes").fetchone() == (True,)
    assert db.execute("""SELECT r.actual_usd,r.settled_window_id,a.written_off_usd
        FROM gateway_t09.reservations r JOIN gateway_t09.reservation_writeoff_audit a
        ON a.reservation_id=r.id WHERE r.id=%s""", (second,)).fetchone() == (
        Decimal(".40"), WINDOW, Decimal(".30"),
    )
    assert db.execute("SELECT count(*) FROM gateway_t09.attempts WHERE reservation_id IS NOT NULL").fetchone() == (3,)
    correlation_cases(db)

    carry = seed_reservation(db, "indeterminate")
    with connect() as reopened:
        assert reopened.execute("""
            SELECT r.admitted_window_id,r.settled_window_id,r.state,r.reserved_usd,
                   r.native_correlation,w.id
            FROM gateway_t09.reservations r JOIN gateway_t09.budget_windows w ON w.scope_id=r.scope_id
            WHERE r.id=%s AND w.starts_at <= %s::timestamptz AND %s::timestamptz < w.ends_at
        """, (carry, CORRECTION, CORRECTION)).fetchall() == [
            (WINDOW, None, "indeterminate", Decimal(".30"), str(carry), NEXT),
        ]
    print("Original unresolved reservation and mapping persist across windows and reconnect", flush=True)

    print("Audit and canonical ledger commit guards, paired writes in both orders, and late correction passed",
          flush=True)


def main():
    config = Config(str(Path(__file__).with_name("alembic.ini")))
    if ScriptDirectory.from_config(config).get_heads() != ["0026"]:
        raise RuntimeError("Historical T26 probe requires a 0026-head checkout; use a disposable fixture from that revision.")
    with connect("litellm", admin=True) as native:
        native.execute('CREATE TABLE "LiteLLM_SpendLogs" (request_id text PRIMARY KEY, spend numeric)')
        native.execute('INSERT INTO "LiteLLM_SpendLogs" VALUES (\'native-only\',.123)')
        native_before = native.execute('SELECT * FROM "LiteLLM_SpendLogs"').fetchall()
        for name, adoption in (("empty", None), ("populated", None),
                               ("adopted", "all"), ("subset", "subset")):
            successful(name, adoption)
        incompatible()
        assert native.execute('SELECT * FROM "LiteLLM_SpendLogs"').fetchall() == native_before
        assert native.execute("SELECT to_regclass('public.alembic_version')").fetchone() == (None,)
        assert native.execute("SELECT count(*) FROM pg_extension WHERE extname IN ('vector','btree_gist')").fetchone() == (0,)
    print("Native LiteLLM sentinel preserved and native schema untouched", flush=True)


if __name__ == "__main__":
    main()
