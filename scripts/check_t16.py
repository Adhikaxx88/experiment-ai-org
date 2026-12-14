"""Native KB acceptance with a checksum-pinned model and isolated pg_dump restore."""
import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import urllib.request

from check_t07 import QuotaFixture, docker

MODEL = "https://github.com/RaRe-Technologies/gensim-data/releases/download/glove-wiki-gigaword-50/glove-wiki-gigaword-50.gz"
SHA = "5c55f98957aa9fed8d2ac5fb1dcff57af3b23c5a3ee7af3f7945f8d49198eb24"


def verify_restore(command):
    tables = ("kb_documents", "kb_versions", "kb_version_chunks", "kb_uploads")
    for table in tables:
        query = f"SELECT count(*),md5(string_agg(md5(to_jsonb(t)::text),'' ORDER BY md5(to_jsonb(t)::text))) FROM public.{table} t"
        before = command("nusa", query)
        after = command("kb_restore", query)
        if before != after or (table != "kb_uploads" and int(before.split("|")[0]) == 0):
            raise RuntimeError(f"restore mismatch for {table}")
    query = """SELECT k.document_id,k.ordinal,k.content FROM public.kb_version_chunks k
        JOIN public.kb_documents d USING (tenant_id,project_id,resource,document_id)
        JOIN public.kb_versions v ON (v.tenant_id,v.project_id,v.resource,v.document_id,v.version)
          =(k.tenant_id,k.project_id,k.resource,k.document_id,k.version)
        WHERE k.version=d.current_version AND v.expires_at>clock_timestamp()
        ORDER BY k.embedding OPERATOR(public.<=>) (SELECT embedding FROM public.kb_version_chunks
        ORDER BY document_id,version,ordinal LIMIT 1),k.document_id,k.ordinal LIMIT 1"""
    original = command("nusa", query)
    if not original or command("kb_restore", query) != original:
        raise RuntimeError("restored semantic lookup differs")


def main():
    with TemporaryDirectory() as directory, QuotaFixture() as fixture:
        path = Path(os.environ.get("NUSA_KB_MODEL_PATH", Path(directory) / "vectors.gz")).resolve()
        if not path.exists():
            if "NUSA_KB_MODEL_PATH" in os.environ:
                raise FileNotFoundError(path)
            urllib.request.urlretrieve(MODEL, path)
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
                raise RuntimeError("wrong local embedding artifact")
        go_test = ["run", "--rm", "--network", fixture.database, *fixture.pg,
               "-v", f"{path}:/models/vectors.gz:ro", "-e", "NUSA_KB_MODEL=/models/vectors.gz",
               "-e", "NUSA_KB_MODEL_SHA256=" + SHA, "-e", "NUSA_T10_TEST_NONCE=" + fixture.nonce,
               "-e", "GOPROXY=off", "-e", "GOTOOLCHAIN=local", "-e", "NUSA_T26_INDEX_TEST=1",
               "--entrypoint", "go", fixture.go, "test", "-count=1", "-v", "-run"]
        docker(*go_test, "^TestKnowledgeAcceptance$", "./internal/broker")
        admin = ["docker", "exec", "-e", "PGPASSWORD=" + fixture.admin, fixture.db]
        def run(*args):
            subprocess.run([*admin, *args], check=True)
        run("pg_dump", "-U", "postgres", "-Fc", "-f", "/tmp/kb-test.dump", "nusa")
        run("createdb", "-U", "postgres", "kb_restore")
        run("pg_restore", "--exit-on-error", "-U", "postgres", "-d", "kb_restore", "/tmp/kb-test.dump")
        def query(database, sql):
            return subprocess.check_output([*admin, "psql", "-At", "-v", "ON_ERROR_STOP=1",
                                            "-U", "postgres", "-d", database, "-c", sql], text=True).strip()
        verify_restore(query)
        docker(*go_test, "^TestScopedIndexLifecycle$", "./internal/knowledge")
        print("KB model, versioned chunks, scoped retrieval, deletion and pg_dump restore passed")


if __name__ == "__main__":
    main()
