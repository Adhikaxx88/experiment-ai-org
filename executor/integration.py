"""Executor-local calculator fixture API for the T14 coordinator."""

from collections.abc import Callable
from dataclasses import dataclass
import json
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID, uuid4

from contracts import Subtask, Tier
from gateway.budget import BudgetExceeded
from gateway.transport import CompletionReceipt

from executor.quality import (
    BudgetStop, Candidate, Evaluation, ProposalError, QualityChecks, QualityResult, run_quality,
)
from executor.runner import PassingParent, prepare_checkout
from executor.worktrees import _git, commit_worktree


Transport = Callable[[str, list[dict], int], tuple[str, CompletionReceipt]]
Check = Callable[[Path], str | None]


@dataclass(frozen=True)
class FixtureChecks:
    build_lint: Check
    done_when: Check
    regression: Check


@dataclass(frozen=True)
class Artifact:
    branch: str
    commit: str
    base: str
    changed_files: tuple[str, ...]
    patch: str
    summary: str


@dataclass(frozen=True)
class CallRecord:
    subtask_id: UUID
    attempt_id: UUID
    attempt_no: int
    role: Literal["execution", "evaluator"]
    tier: Tier
    evaluator_attempt: int | None
    receipt: CompletionReceipt | None
    status: Literal["completed", "budget_refused", "invalid_response"]


@dataclass(frozen=True)
class FixtureResult:
    quality: QualityResult
    artifact: Artifact | None
    calls: tuple[CallRecord, ...]


def _response_object(content: str) -> dict:
    response = json.loads(content)
    if not isinstance(response, dict):
        raise ValueError("Expected a JSON object")
    return response


def _checked_path(path: Path, *, directory: bool) -> bool:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    if (
        stat.S_ISLNK(metadata.st_mode)
        or getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError(f"Fixture path cannot contain a symlink or reparse point: {path.name}")
    valid_type = stat.S_ISDIR if directory else stat.S_ISREG
    if not valid_type(metadata.st_mode) or (not directory and metadata.st_nlink > 1):
        raise ValueError(f"Fixture path has an invalid file type: {path.name}")
    return True


def _check_checkout_root(checkout: Path) -> None:
    absolute = checkout.absolute()
    if ".." in absolute.parts:
        raise ValueError("Fixture checkout must have a canonical path")
    for directory in (*reversed(absolute.parents), absolute):
        _checked_path(directory, directory=True)


def _check_targets(checkout: Path, paths: tuple[str, ...]) -> None:
    _check_checkout_root(checkout)
    for name in paths:
        current = checkout
        parts = name.split("/")
        for index, part in enumerate(parts):
            if current.is_dir() and any(
                entry.name != part and entry.name.casefold() == part.casefold()
                for entry in current.iterdir()
            ):
                raise ValueError(f"Fixture path has an ambiguous spelling: {name}")
            current = current / part
            if not _checked_path(current, directory=index < len(parts) - 1):
                break
    # Git can materialize a tracked symlink as a regular file on Windows.
    entries = _git(checkout, "ls-files", "--stage", "--", *paths)
    if any(entry.startswith("120000 ") for entry in entries.splitlines()):
        raise ValueError("Tracked fixture targets must not be symlinks")


def execute_fixture(
    subtask: Subtask,
    repository: Path,
    checkout: Path,
    run_base: str,
    *,
    transport: Transport,
    allowed_files: tuple[str, ...],
    checks: FixtureChecks,
    parents: tuple[PassingParent, ...] = (),
) -> FixtureResult:
    """Run one planned subtask with the coordinator's run-bound transport."""
    allowed = set(allowed_files)
    if (
        not allowed or len(allowed) != len(allowed_files) or not allowed <= set(subtask.context)
        or any(
            path != "src/calculator.py" and (
                not re.fullmatch(r"[a-z_][a-z_0-9]*\.py", path)
                or re.fullmatch(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])\.py", path)
            )
            for path in allowed
        )
    ):
        raise ValueError("Writable paths must be unique fixture Python files in planned context")
    _check_checkout_root(checkout)
    prepare_checkout(subtask, repository, checkout, run_base, parents)
    base = _git(checkout, "rev-parse", "HEAD")
    branch = _git(checkout, "branch", "--show-current")
    targets = {path: checkout / path for path in allowed_files}
    _check_targets(checkout, allowed_files)
    calls: list[CallRecord] = []
    attempt_ids: dict[int, UUID] = {}
    artifact = None

    def call(role, tier, attempt, payload, parse, evaluator_attempt=None):
        _check_targets(checkout, allowed_files)
        if role == "execution":
            attempt_ids[attempt] = uuid4()
        attempt_id = attempt_ids[attempt]
        alias = tier if role == "execution" else "evaluator-medium"
        prompt = json.dumps({
            "fixture": "calculator-t14", "role": role, "task_id": str(subtask.id),
            "run_id": str(subtask.run_id), "attempt_id": str(attempt_id),
            "attempt_no": attempt, "evaluator_attempt": evaluator_attempt, **payload,
        })
        receipt = None
        status = "invalid_response"
        try:
            content, receipt = transport(alias, [{"role": "user", "content": prompt}], 100)
            result = parse(_response_object(content))
            status = "completed"
            return result, receipt
        except BudgetExceeded as error:
            status = "budget_refused"
            raise BudgetStop from error
        except (ValueError, KeyError, TypeError, IndexError) as error:
            raise ProposalError("Invalid fixture completion") from error
        finally:
            calls.append(CallRecord(
                subtask.id, attempt_id, attempt, role, tier, evaluator_attempt, receipt, status,
            ))

    def parse_proposal(response):
        files, summary = response.get("files"), response.get("summary")
        if (
            not isinstance(files, dict) or set(files) != allowed
            or any(not isinstance(source, str) or not source.strip() for source in files.values())
            or not isinstance(summary, str) or not summary.strip()
        ):
            raise ValueError("Expected the approved file replacements and a summary")
        return files, summary

    def propose(tier, attempt, feedback):
        nonlocal artifact
        (files, summary), _ = call("execution", tier, attempt, {
            "goal": subtask.goal, "done_when": subtask.done_when,
            "context": subtask.context, "allowed_files": allowed_files, "feedback": feedback,
        }, parse_proposal)
        _check_targets(checkout, allowed_files)
        for path, source in files.items():
            if targets[path].parent != checkout:
                targets[path].parent.mkdir(exist_ok=True)
            targets[path].write_text(source, encoding="utf-8", newline="\n")
        _git(checkout, "add", "--", *files)
        if not _git(checkout, "diff", "--cached", "--name-only", base):
            _git(checkout, "restore", "--source=HEAD", "--staged", "--worktree", "--", *files)
            raise ProposalError("Execution produced no changes against the base")
        if _git(checkout, "diff", "--cached", "--name-only"):
            commit = commit_worktree(checkout, subtask.id, summary)
        elif artifact is not None:
            return Candidate(artifact.patch, artifact.summary)
        else:
            raise ProposalError("Execution produced no changes")
        changed = tuple(_git(checkout, "diff", "--name-only", base, commit).splitlines())
        patch = _git(checkout, "diff", "--binary", base, commit) + "\n"
        artifact = Artifact(branch, commit, base, changed, patch, summary)
        return Candidate(patch, summary)

    def parse_evaluation(response):
        verdict = response.get("verdict")
        if verdict not in ("satisfied", "needs_revision", "failed", "grader_error"):
            raise ValueError("Unknown evaluator verdict")
        return verdict

    def evaluate(candidate, rubric, tier, attempt, evaluation):
        try:
            verdict, receipt = call("evaluator", "medium", attempt, {
                "rubric": rubric, "patch": candidate.patch,
                "summary": candidate.summary, "execution_tier": tier,
            }, parse_evaluation, evaluator_attempt=evaluation)
        except ProposalError:
            receipt = calls[-1].receipt
            verdict = "grader_error"
        return Evaluation(verdict, None, receipt.native_request_id if receipt else None)

    with TemporaryDirectory(prefix="t14-check-", dir=checkout.parent) as root:
        verified = Path(root) / "checkout"
        _git(repository, "worktree", "add", "--detach", "--", str(verified.resolve()), base)

        def patch_scope(candidate):
            if artifact is None or not set(artifact.changed_files) <= allowed:
                return "Patch is outside approved paths"
            _check_targets(verified, allowed_files)
            tracked = _git(verified, "ls-files", "--", *allowed_files).splitlines()
            if tracked:
                _git(verified, "restore", f"--source={base}", "--worktree", "--", *tracked)
            for path in allowed.difference(tracked):
                (verified / path).unlink(missing_ok=True)
            applied = subprocess.run(
                ["git", "-C", str(verified), "apply", "-"], input=candidate.patch,
                text=True, capture_output=True, timeout=10,
            )
            return None if applied.returncode == 0 else "Patch does not apply to the pinned base"

        try:
            quality = run_quality(subtask.tier, subtask.rubric, propose, QualityChecks(
                patch_scope,
                lambda _: checks.build_lint(verified),
                lambda _: checks.done_when(verified),
                lambda _: checks.regression(verified),
            ), evaluate)
        finally:
            _git(repository, "worktree", "remove", "--force", "--", str(verified.resolve()))
    return FixtureResult(quality, artifact, tuple(calls))
