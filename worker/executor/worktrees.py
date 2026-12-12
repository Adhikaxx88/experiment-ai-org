from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID


def _git(path: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(path), *args], text=True
    ).rstrip("\n")


def _resolve_commit(repository: Path, ref: str) -> str:
    return _git(repository, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")


def _branch_commit(repository: Path, branch: str) -> str:
    ref = f"refs/heads/{branch}"
    _git(repository, "check-ref-format", ref)
    return _resolve_commit(repository, ref)


def create_worktree(
    repository: Path,
    checkout: Path,
    subtask_id: UUID,
    run_base: str,
    *,
    parent_branch: str | None = None,
) -> None:
    """Create a subtask branch from the run base or one already-passed parent."""
    base_commit = (
        _resolve_commit(repository, run_base)
        if parent_branch is None
        else _branch_commit(repository, parent_branch)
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


class ParentConflict(ValueError):
    def __init__(self, branch: str, paths: tuple[str, ...]):
        self.branch = branch
        self.paths = paths
        super().__init__(f"Cannot integrate {branch}: conflicts in {', '.join(paths)}")


def combine_parents(
    repository: Path, run_base: str, branches: tuple[str, ...], scratch_root: Path
) -> str:
    """Build a disposable integration base in the supplied dependency order."""
    parents = tuple((branch, _branch_commit(repository, branch)) for branch in branches)
    base = _resolve_commit(repository, run_base)
    with TemporaryDirectory(prefix="integrate-", dir=scratch_root) as scratch:
        checkout = Path(scratch).resolve() / "base"
        temporary_branch = f"fixture-integration/{Path(scratch).name}"
        _git(repository, "worktree", "add", "-b", temporary_branch, "--", str(checkout), base)
        try:
            for branch, commit in parents:
                try:
                    _git(checkout, "merge", "--no-ff", "-m", f"Integrate {branch}", "--", commit)
                except subprocess.CalledProcessError as error:
                    paths = tuple(filter(None, _git(
                        checkout, "diff", "--name-only", "--diff-filter=U", "-z"
                    ).split("\0")))
                    if not paths:
                        raise
                    raise ParentConflict(branch, paths) from error
            return _git(checkout, "rev-parse", "HEAD")
        finally:
            _git(repository, "worktree", "remove", "--force", "--", str(checkout))
            _git(repository, "branch", "-D", "--", temporary_branch)
