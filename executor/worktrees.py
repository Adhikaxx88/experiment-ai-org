from pathlib import Path
import subprocess
from uuid import UUID


def _git(path: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(path), *args], text=True
    ).strip()


def create_worktree(
    repository: Path,
    checkout: Path,
    subtask_id: UUID,
    run_base: str,
    *,
    parent_branch: str | None = None,
) -> None:
    """Create a subtask branch from the run base or one already-passed parent."""
    if parent_branch is None:
        base = run_base
    else:
        base = f"refs/heads/{parent_branch}"
        _git(repository, "check-ref-format", base)

    base_commit = _git(
        repository, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}"
    )
    _git(
        repository, "worktree", "add", "-b", f"subagent/{subtask_id}",
        "--", str(checkout.resolve()), base_commit,
    )


def commit_worktree(checkout: Path, subtask_id: UUID, message: str) -> str:
    """Commit the staged changes on this subtask branch and return its commit ID."""
    branch = _git(checkout, "branch", "--show-current")
    if branch != f"subagent/{subtask_id}":
        raise ValueError(f"Checkout is not on the branch for subtask {subtask_id}")

    _git(checkout, "commit", "-m", message)
    return _git(checkout, "rev-parse", "HEAD")
