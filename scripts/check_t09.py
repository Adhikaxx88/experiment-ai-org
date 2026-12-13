"""T09 acceptance; reuse T07's disposable PostgreSQL network and image."""
import os
from check_t07 import QuotaFixture, docker


class IAMFixture(QuotaFixture):
    def upgrade(self, revision):
        if revision == "head":
            super().upgrade("0008")
            assert self.sql("SELECT version_num FROM public.alembic_version").strip() == "0008"
            self.sql("INSERT INTO public.projects(id,name) VALUES('19000000-0000-4000-a000-000000000099','pre-iam-sentinel')")
        if revision == "head":
            super().upgrade("0009")
            assert self.sql("SELECT version_num FROM public.alembic_version").strip() == "0009"
        super().upgrade(revision)
        if revision == "head":
            assert self.sql("SELECT version_num FROM public.alembic_version").strip() == "0016a"
            assert self.sql("SELECT name FROM public.projects WHERE id='19000000-0000-4000-a000-000000000099'").strip() == "pre-iam-sentinel"
            assert self.sql("SELECT count(*) FROM public.iam_projects").strip() == "0"

    def verify_iam(self):
        docker("run", "--rm", "--network", self.database, *self.pg,
               "-e", "NUSA_T09_TEST_NONCE=" + self.nonce,
               "-e", "GOPROXY=off", "-e", "GOTOOLCHAIN=local", "-e", "CGO_ENABLED=1",
               "--entrypoint", "go", self.go, "test", "-race", "-count=1",
               "-timeout=150s", "-v", "./internal/identity")
        docker("run", "--rm", "--network", self.database, *self.pg,
               "-e", "NUSA_T09_TEST_NONCE=" + self.nonce,
               "-e", "GOPROXY=off", "-e", "GOTOOLCHAIN=local", "-e", "CGO_ENABLED=1",
               "--entrypoint", "go", self.go, "test", "-race", "-count=1",
               "-timeout=90s", "-v", "-run", "^TestIAMSession$", "./internal/api")
        # No credential token is read or printed; compare only durable state
        # counts after actual container restart.
        query = ("SELECT (SELECT count(*) FROM public.iam_events),"
                 "(SELECT count(*) FROM public.iam_credentials),"
                 "(SELECT count(*) FROM public.iam_revocations)")
        before = self.sql(query).strip()
        assert all(int(v) > 0 for v in before.split("|"))
        docker("restart", self.db, capture=True)
        self.wait_db()
        assert self.sql(query).strip() == before
        print("PASS T09 0008 upgrade, isolated PostgreSQL IAM acceptance and restart")


if __name__ == "__main__":
    if os.getenv("DOCKER_HOST"):
        raise RuntimeError("Use the local Docker context")
    with IAMFixture() as fixture:
        fixture.verify_iam()
