"""Resolve registered product checkouts under the operator's repo root."""

import os
import subprocess
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from backend.models import Project


ROOT_ENV = "NUSA_PROJECT_REPO_ROOT"
DEFAULT_ROOT = "/var/lib/nusagent/project-repos"
DEVELOPMENT_CHECKOUT = Path(__file__).resolve().parents[1]


class ProjectRepoError(ValueError):
    """The registry entry or repository path cannot be used."""


def project_repo_root() -> Path:
    """Return the configured, existing container or host repository root."""
    root = Path(os.environ.get(ROOT_ENV, DEFAULT_ROOT))
    if not root.is_absolute():
        raise ProjectRepoError(f"{ROOT_ENV} must be an absolute path")
    try:
        resolved = root.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise ProjectRepoError("Configured repository root does not exist") from error
    if not resolved.is_dir():
        raise ProjectRepoError("Configured repository root is not a directory")
    return resolved


def _git_paths(repo: Path, *options: str) -> tuple[Path, ...]:
    # Inherited Git variables could redirect the checkout or metadata.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    output = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "--path-format=absolute", *options],
        env=env, stderr=subprocess.DEVNULL, timeout=5, encoding="utf-8",
    )
    return tuple(Path(line).resolve(strict=True) for line in output.splitlines())


def resolve_project_repo(session: Session, project_id: UUID) -> Path:
    """Look up projects.id and validate projects.repo_path as a Git checkout root."""
    project = session.get(Project, project_id)
    if project is None:
        raise ProjectRepoError("Unknown project ID")

    if not project.repo_path:
        raise ProjectRepoError("Project has no registered repository")
    root = project_repo_root()
    try:
        repo = (root / project.repo_path).resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as error:
        raise ProjectRepoError("Registered project path does not exist") from error
    if repo == root or not repo.is_relative_to(root):
        raise ProjectRepoError("Project must be inside the configured repository root")
    if repo.is_relative_to(DEVELOPMENT_CHECKOUT) or repo.samefile(DEVELOPMENT_CHECKOUT):
        raise ProjectRepoError("The Nusagent development checkout is reserved")

    try:
        top, git_dir, common_dir = _git_paths(repo, "--show-toplevel", "--git-dir", "--git-common-dir")
        is_development_repo = False
        if (DEVELOPMENT_CHECKOUT / ".git").exists():
            development_git, = _git_paths(DEVELOPMENT_CHECKOUT, "--git-common-dir")
            is_development_repo = common_dir.samefile(development_git)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        raise ProjectRepoError("Project path is not an accessible Git checkout") from error

    if is_development_repo:
        raise ProjectRepoError("The Nusagent development repository is reserved")
    if top != repo:
        raise ProjectRepoError("Project path must be the Git checkout root")
    if not all(path.is_relative_to(root) for path in (git_dir, common_dir)):
        raise ProjectRepoError("Git metadata must be inside the configured repository root")
    return repo
