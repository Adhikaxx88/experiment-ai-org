"""T07 acceptance against a disposable, internal PostgreSQL cluster."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def docker(*args, capture=False):
    return subprocess.run(["docker", *args], cwd=ROOT, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


class QuotaFixture:
    def __init__(self):
        if os.getenv("DOCKER_HOST"):
            raise RuntimeError("Use a local Docker context for the synthetic fixture")
        self.key = "nusa-t07-" + uuid4().hex[:12]
        self.db = self.key + "-db"
        self.database = self.key + "-database"
        self.provider = self.key + "-provider"
        self.go = self.key + "-go"
        self.migrate = self.key + "-migrate"
        self.broker_image = self.key + "-broker-image"
        self.broker = self.key + "-broker"
        self.admin = secrets.token_hex(24)
        self.app = secrets.token_hex(24)
        self.nonce = secrets.token_hex(24)

    @property
    def pg(self):
        return ["-e", "PGHOST=postgres", "-e", "PGPORT=5432", "-e", "PGDATABASE=nusa",
                "-e", "PGUSER=nusa", "-e", "PGPASSWORD=" + self.app]

    def wait_db(self):
        for _ in range(90):
            result = subprocess.run(["docker", "exec", self.db, "pg_isready", "-h",
                                     "127.0.0.1", "-U", "postgres", "-d", "postgres"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if result.returncode == 0:
                return
            time.sleep(1)
        raise RuntimeError("fixture PostgreSQL unavailable")

    def sql(self, statement):
        return docker("exec", "-e", "PGPASSWORD=" + self.app, self.db, "psql",
                      "-h", "127.0.0.1", "-U", "nusa", "-d", "nusa",
                      "-v", "ON_ERROR_STOP=1", "-At", "-c", statement, capture=True)

    def upgrade(self, revision):
        docker("run", "--rm", "--network", self.database,
               "-e", "NUSA_POSTGRES_HOST=postgres", "-e", "NUSA_POSTGRES_PORT=5432",
               "-e", "POSTGRES_ADMIN_USER=postgres", "-e", "POSTGRES_ADMIN_PASSWORD=" + self.admin,
               "-e", "NUSA_POSTGRES_PASSWORD=" + self.app, self.migrate,
               "/app/.venv/bin/python", "-c",
               "from migration.upgrade import upgrade; upgrade(" + repr(revision) + ")")

    def __enter__(self):
        try:
            docker("build", "-f", "docker/subscription-gateway.Dockerfile", "--target", "build", "-t", self.go, ".")
            docker("build", "-f", "docker/python.Dockerfile", "--target", "migrate", "-t", self.migrate, ".")
            docker("network", "create", "--internal", self.database, capture=True)
            docker("network", "create", "--internal", self.provider, capture=True)
            docker("run", "-d", "--name", self.db, "--network", self.database,
                   "--network-alias", "postgres", "-e", "POSTGRES_PASSWORD=" + self.admin,
                   "-e", "POSTGRES_USER=postgres", "-e", "POSTGRES_DB=litellm",
                   "pgvector/pgvector:pg16", capture=True)
            self.wait_db()
            self.upgrade("0007")
            self.sql("CREATE TABLE public.t07_test_cluster(nonce text NOT NULL); "
                     "INSERT INTO public.t07_test_cluster VALUES ('" + self.nonce + "')")
            self.upgrade("head")
            assert self.sql("SELECT nonce FROM public.t07_test_cluster").strip() == self.nonce
            return self
        except BaseException:
            self.cleanup()
            raise

    def test(self, mode, name):
        docker("run", "--rm", "--network", self.database, *self.pg,
               "-e", "NUSA_T07_TEST=" + mode, "-e", "NUSA_T07_TEST_NONCE=" + self.nonce,
               "-e", "GOPROXY=off", "-e", "GOTOOLCHAIN=local", "-e", "CGO_ENABLED=1",
               "--entrypoint", "go", self.go, "test", "-race", "-count=1", "-timeout=120s",
               "-v", "-run", "^" + name + "$", "./internal/quota")

    def verify_ledger(self):
        self.test("ledger", "TestQuotaLedger")
        self.test("restart-write", "TestQuotaPersistentWrite")
        docker("restart", self.db, capture=True)
        self.wait_db()
        self.test("restart-read", "TestQuotaPersistentRead")
        self.verify_restore()
        print("PASS T07 PostgreSQL concurrency, reconciliation, restart, upgrade and restore")

    def verify_restore(self):
        tables = ("call_quota_runs", "call_quota_agents", "call_quota_reservations", "call_quota_events")
        query = " UNION ALL ".join(
            "SELECT '" + t + "', count(*), md5(string_agg(row_to_json(x)::text, ',' ORDER BY row_to_json(x)::text)) "
            "FROM gateway_t09." + t + " x" for t in tables)
        before = self.sql(query).strip().splitlines()
        args = ("exec", "-e", "PGPASSWORD=" + self.admin, self.db)
        docker(*args, "pg_dump", "-h", "127.0.0.1", "-U", "postgres", "-d", "nusa", "-Fc", "-f", "/tmp/t07.dump")
        docker(*args, "createdb", "-h", "127.0.0.1", "-U", "postgres", "-O", "nusa", "nusa_restore")
        docker(*args, "pg_restore", "--exit-on-error", "-h", "127.0.0.1", "-U", "postgres", "-d", "nusa_restore", "/tmp/t07.dump")
        after = docker("exec", "-e", "PGPASSWORD=" + self.app, self.db, "psql",
                       "-h", "127.0.0.1", "-U", "nusa", "-d", "nusa_restore",
                       "-v", "ON_ERROR_STOP=1", "-At", "-c", query, capture=True).strip().splitlines()
        assert before and sorted(before) == sorted(after), "quota ledger changed across backup/restore"

    def seed_gateway(self):
        self.test("gateway-seed", "TestQuotaGatewaySeed")

    def start_broker(self, token_path):
        docker("build", "-f", "docker/go.Dockerfile", "--build-arg", "SERVICE=broker",
               "-t", self.broker_image, ".")
        docker("run", "-d", "--name", self.broker, "--network", self.database,
               "--read-only", "--user", "65532:65532", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges:true", *self.pg,
               "-e", "PORT=1587", "-e", "NUSA_QUOTA_ENABLED=1",
               "-e", "NUSA_GATEWAY_TOKEN_FILE=/fixture/token",
               "--mount", f"type=bind,source={token_path},target=/fixture/token,readonly",
               self.broker_image, capture=True)
        docker("network", "connect", "--alias", "broker", self.provider, self.broker)
        scope = {"project_id": "10000000-0000-4000-a000-000000000001",
                 "run_id": "20000000-0000-4000-a000-000000000002"}
        limits = {"max_total": 5, "max_model": 5, "max_tool": 0, "max_concurrent": 1,
                  "deadline": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
        for operation in ("configure-run", "configure-agent"):
            if operation == "configure-agent":
                scope["agent_id"] = "judge"
            command = ["docker", "exec", "-i", self.broker, "/service", operation]
            payload = json.dumps({"scope": scope, "limits": limits})
            for _ in range(2):
                subprocess.run(command, cwd=ROOT, input=payload, text=True, check=True)
            changed = json.dumps({"scope": scope, "limits": {**limits, "max_model": 4}})
            if subprocess.run(command, cwd=ROOT, input=changed, text=True).returncode == 0:
                raise RuntimeError("broker allowed an immutable budget to change")
        # Broker health includes other production dependencies. The integration
        # probes its authenticated quota endpoint directly instead.
        time.sleep(1)

    def cleanup(self):
        for args in (("rm", "-fv", self.broker), ("rm", "-fv", self.db),
                     ("network", "rm", self.provider), ("network", "rm", self.database),
                     ("image", "rm", self.broker_image), ("image", "rm", self.migrate),
                     ("image", "rm", self.go)):
            subprocess.run(["docker", *args], cwd=ROOT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def __exit__(self, *exc):
        self.cleanup()


if __name__ == "__main__":
    with QuotaFixture() as fixture:
        fixture.verify_ledger()
