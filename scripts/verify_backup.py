"""Restore a private Git bundle in a new mirror and check all frozen refs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def git(directory, *args):
    return subprocess.check_output(["git", *args], cwd=directory, text=True).strip()


def verify(bundle: Path) -> None:
    sidecar = bundle.with_suffix(".json")
    if not sidecar.is_file():
        raise SystemExit(f"Missing private backup manifest: {sidecar}")
    manifest = json.loads(sidecar.read_text(encoding="utf-8"))
    with bundle.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["sha256"]:
            raise SystemExit("Backup SHA-256 mismatch")
    with TemporaryDirectory(prefix="nusa-restore-") as tmp:
        base = Path(tmp)
        git(base, "init", "--bare", "-q", "-b", "main", "verification.git")
        git(base / "verification.git", "bundle", "verify", str(bundle))
        restored = base / "restored.git"
        git(base, "clone", "-q", "--mirror", str(bundle), str(restored))
        git(restored, "fsck", "--full", "--strict")
        lines = git(restored, "for-each-ref", "--format=%(refname) %(objectname)",
                    "refs/heads", "refs/tags")
        refs = dict(line.split() for line in lines.splitlines())
        if refs != manifest["refs"]:
            raise SystemExit("Missing, extra or changed refs")
        total = int(git(restored, "rev-list", "--count", "--all"))
        if total != manifest["commits"]:
            raise SystemExit("Unexpected commit count")
        print(f"Verified {len(refs)} refs and {total} commits in temporary mirror")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    verify(parser.parse_args().bundle.resolve(strict=True))
