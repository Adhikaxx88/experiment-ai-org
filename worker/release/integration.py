"""Merge actual Executor artifacts in a caller-owned disposable repository."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from worker.release.gates import next_ready, promotion_allowed

if TYPE_CHECKING:
    from contracts import Subtask
    from executor.integration import Artifact

SIMULATED_TARGET = "refs/heads/simulated-target"
Status = Literal["passed", "incomplete", "invalid_artifact", "conflict", "combined_failed"]


@dataclass(frozen=True)
class MergeResult:
    status: Status
    order: tuple[UUID, ...] = ()
    integration_commit: str | None = None
    tested_commit: str | None = None
    promoted: bool = False
    detail: str = ""


def nested_calculator_check(checkout: Path) -> str | None:
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", """
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path.cwd()))
suite = unittest.defaultTestLoader.loadTestsFromName("test_calculator")
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful() or result.testsRun < 2:
    raise SystemExit("Expected at least two passing calculator tests")
module = sys.modules.get("src.calculator")
if module is None or Path(module.__file__).resolve() != Path("src/calculator.py").resolve():
    raise SystemExit("Expected tests against the nested calculator")
if module.subtract(-6, 2) != -8:
    raise SystemExit("Combined check failed: negative subtraction")
"""],
        cwd=checkout, capture_output=True, text=True, timeout=30,
    )
    return (result.stdout + result.stderr).strip() if result.returncode else None


def _git(path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(path), "-c", "commit.gpgsign=false", *args],
        capture_output=True, text=True, check=check,
    )


def merge_artifacts(
    repository: Path,
    run_base: str,
    expected_tasks: Iterable[Subtask],
    passing: Mapping[UUID, Artifact],
    *,
    combined_check: Callable[[Path], str | None] = nested_calculator_check,
    owner_approved: bool = False,
) -> MergeResult:
    """Check one complete run; update only an expressly approved simulated target."""
    repository = Path(repository).resolve()
    tasks = tuple(expected_tasks)
    remaining = {task.id: task for task in tasks}
    if (not tasks or len(remaining) != len(tasks) or len({task.run_id for task in tasks}) != 1
            or remaining.keys() != passing.keys()):
        return MergeResult("incomplete", detail="Expected all and only the run's planned tasks")

    order = []
    ready_ids = set()
    while remaining:
        ready = next_ready(remaining.items(), ready_ids)
        if ready is None:
            return MergeResult("incomplete", detail="Missing or cyclic task dependency")
        order.append(ready)
        ready_ids.add(ready)
        del remaining[ready]
    order = tuple(order)
    artifacts = tuple(passing[task_id] for task_id in order)

    base = _git(repository, "rev-parse", "--verify", "--end-of-options",
                f"{run_base}^{{commit}}", check=False)
    if base.returncode or base.stdout.strip() != run_base:
        return MergeResult("invalid_artifact", order, detail="Expected the explicit run base commit")

    for task_id, artifact in zip(order, artifacts, strict=True):
        branch = f"subagent/{task_id}"
        ref = f"refs/heads/{branch}"
        tip = _git(repository, "rev-parse", "--verify", "--end-of-options", ref, check=False)
        if artifact.branch != branch or tip.returncode or tip.stdout.strip() != artifact.commit:
            return MergeResult("invalid_artifact", order, detail=f"Missing or stale artifact for {task_id}")
        ancestor = _git(repository, "merge-base", "--is-ancestor", run_base, artifact.commit, check=False)
        if ancestor.returncode:
            return MergeResult("invalid_artifact", order, detail=f"Artifact outside run base for {task_id}")

    with TemporaryDirectory(prefix=".t19-merge-", dir=repository.parent) as scratch:
        checkout = Path(scratch) / "checkout"
        _git(repository, "worktree", "add", "--detach", "--", str(checkout), run_base)
        try:
            for task_id, artifact in zip(order, artifacts, strict=True):
                merged = _git(checkout, "merge", "--no-edit", "--", artifact.commit, check=False)
                if merged.returncode:
                    unmerged = _git(checkout, "diff", "--name-only", "--diff-filter=U").stdout.strip()
                    if unmerged:
                        return MergeResult("conflict", order, detail=f"{task_id}: {unmerged}")
                    merged.check_returncode()
            head = _git(checkout, "rev-parse", "HEAD").stdout.strip()
            error = combined_check(checkout)
            checked_head = _git(checkout, "rev-parse", "HEAD").stdout.strip()
            if checked_head != head or _git(checkout, "status", "--porcelain").stdout.strip():
                return MergeResult("combined_failed", order, head, detail="Combined check changed checkout")
            if error is not None:
                return MergeResult("combined_failed", order, head, detail=error)

            if not promotion_allowed(owner_approved=owner_approved, tested_commit=head,
                                     integration_commit=checked_head):
                return MergeResult("passed", order, head, head)
            symbolic = _git(repository, "symbolic-ref", "-q", SIMULATED_TARGET, check=False)
            worktrees = _git(repository, "worktree", "list", "--porcelain").stdout.splitlines()
            if symbolic.returncode != 1 or f"branch {SIMULATED_TARGET}" in worktrees:
                return MergeResult("passed", order, head, head, detail="Simulation target is unavailable")
            updated = _git(repository, "update-ref", "--no-deref", SIMULATED_TARGET, head, run_base,
                           check=False)
            return MergeResult("passed", order, head, head, updated.returncode == 0,
                               updated.stderr.strip())
        finally:
            _git(repository, "worktree", "remove", "--force", "--", str(checkout))
