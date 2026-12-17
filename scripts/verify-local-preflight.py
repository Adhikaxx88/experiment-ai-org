#!/usr/bin/env python3
"""Read-only verification that a disposable checkout contains its raw Git tree."""
import hashlib
import os
import stat
import subprocess
import sys


def git(*args):
    return subprocess.check_output(("git", *args))


def raw_blob(path, size):
    digest = hashlib.sha1(f"blob {size}\0".encode("ascii"), usedforsecurity=False)
    count = 0
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            count += len(chunk)
            digest.update(chunk)
    if count != size:
        raise ValueError(f"file size changed during verification: {path!r}")
    return digest.hexdigest().encode("ascii")


def verify(expected):
    # git status alone can hide cached special index flags and clean filters.
    if git("rev-parse", "--verify", "HEAD").strip() != expected.encode("ascii"):
        raise ValueError("wrong HEAD")
    if git("-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "status",
           "--porcelain=v1", "--untracked-files=all", "--ignored"):
        raise ValueError("tracked, untracked, or ignored changes")
    for row in git("ls-files", "-v", "-z").split(b"\0"):
        if row and not row.startswith(b"H "):
            raise ValueError("non-ordinary index entry (including assume-unchanged/skip-worktree)")

    verified_directories = set()
    seen = 0
    for entry in git("ls-tree", "-r", "-z", "--full-tree", expected).split(b"\0"):
        if not entry:
            continue
        fields, path = entry.split(b"\t", 1)
        mode, kind, sha = fields.split()
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError(f"unsupported Git mode (includes symlink/gitlink): {path!r}")
        parent = b""
        for part in path.split(b"/")[:-1]:
            parent = os.path.join(parent, part)
            if parent not in verified_directories:
                if not stat.S_ISDIR(os.lstat(parent).st_mode):
                    raise ValueError(f"tracked parent is not a real directory: {parent!r}")
                verified_directories.add(parent)
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"tracked path is not a regular file: {path!r}")
        executable = bool(info.st_mode & stat.S_IXUSR)
        if executable != (mode == b"100755"):
            raise ValueError(f"executable mode mismatch: {path!r}")
        if raw_blob(path, info.st_size) != sha:
            raise ValueError(f"raw Git blob mismatch: {path!r}")
        seen += 1
    if seen == 0:
        raise ValueError("empty checkout")
    print(f"VERIFIED_RAW_BLOBS={seen}")


if __name__ == "__main__":
    try:
        verify(sys.argv[1])
    except (IndexError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Checkout verification: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
