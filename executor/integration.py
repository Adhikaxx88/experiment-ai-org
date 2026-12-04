"""Executor-local calculator fixture API for the T14 coordinator."""

from collections.abc import Callable
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
import json
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
from typing import Literal, Protocol, TypeVar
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


StopReason = Literal["budget", "limit", "user"]
ToolResult = TypeVar("ToolResult")


class ToolAdmission(Protocol):
    def __call__(self, name: str, action: Callable[[], ToolResult], /) -> ToolResult: ...


@dataclass(frozen=True)
class RuntimeHooks:
    tool: ToolAdmission | None = None
    checkpoint: Callable[[], None] | None = None
    attempt_started: Callable[[Tier, int], None] | None = None
    progress: Callable[[str], None] | None = None
    attempt_boundary: Callable[[Tier, int], AbstractContextManager[None]] | None = None


class RuntimeStop(Exception):
    def __init__(self, reason: StopReason):
        self.reason = reason
        super().__init__(f"stopped, {reason}")


class FixtureInterrupted(RuntimeStop):
    def __init__(
        self, reason: StopReason, artifact: Artifact | None, calls: tuple[CallRecord, ...],
    ):
        super().__init__(reason)
        self.artifact = artifact
        self.calls = calls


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
    hooks: RuntimeHooks | None = None,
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
    calls: list[CallRecord] = []
    attempt_ids: dict[int, UUID] = {}
    artifact = None
    runtime = hooks or RuntimeHooks()

    def checkpoint():
        if runtime.checkpoint is not None:
            runtime.checkpoint()

    def progress(event_id):
        checkpoint()
        if runtime.progress is not None:
            runtime.progress(event_id)
        checkpoint()

    def tool(name, action):
        checkpoint()
        if runtime.tool is None:
            return action()
        return runtime.tool(name, action)

    @contextmanager
    def interruption():
        try:
            yield
        except RuntimeStop as stop:
            raise FixtureInterrupted(stop.reason, artifact, tuple(calls)) from stop

    @contextmanager
    def attempt_boundary(tier, attempt):
        boundary = runtime.attempt_boundary(tier, attempt) if runtime.attempt_boundary else nullcontext()
        with boundary:
            checkpoint()
            if runtime.attempt_started is not None:
                runtime.attempt_started(tier, attempt)
            checkpoint()
            yield

    with interruption():
        _check_checkout_root(checkout)
        tool("prepare_checkout", lambda: prepare_checkout(subtask, repository, checkout, run_base, parents))
        checkpoint()

    base = _git(checkout, "rev-parse", "HEAD")
    branch = _git(checkout, "branch", "--show-current")
    targets = {path: checkout / path for path in allowed_files}
    _check_targets(checkout, allowed_files)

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
        checkpoint()
        receipt = None
        status = "invalid_response"
        response_error = None

        def record(status):
            calls.append(CallRecord(
                subtask.id, attempt_id, attempt, role, tier, evaluator_attempt, receipt, status,
            ))

        try:
            content, receipt = transport(alias, [{"role": "user", "content": prompt}], 100)
            result = parse(_response_object(content))
            status = "completed"
        except BudgetExceeded as error:
            record("budget_refused")
            raise BudgetStop from error
        except (ValueError, KeyError, TypeError, IndexError) as error:
            response_error = error

        record(status)
        if receipt is not None:
            progress(f"receipt:{receipt.native_request_id}")
        if response_error is not None:
            raise ProposalError("Invalid fixture completion") from response_error
        return result, receipt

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
        (files, summary), _ = call("execution", tier, attempt, {
            "goal": subtask.goal, "done_when": subtask.done_when,
            "context": subtask.context, "allowed_files": allowed_files, "feedback": feedback,
        }, parse_proposal)
        previous = artifact
        candidate = tool("write_commit", lambda: write_commit(files, summary))
        if artifact is not previous:
            progress(f"commit:{artifact.commit}")
        else:
            checkpoint()
        return candidate

    def write_commit(files, summary):
        nonlocal artifact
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

    with interruption(), TemporaryDirectory(prefix="t14-check-", dir=checkout.parent) as root:
        verified = Path(root) / "checkout"
        tool("prepare_checks", lambda: _git(
            repository, "worktree", "add", "--detach", "--", str(verified.resolve()), base,
        ))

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

        def checked(stage, action):
            error = tool(stage, action)
            if error is None:
                progress(f"check:{stage}")
            else:
                checkpoint()
            return error

        try:
            checkpoint()
            quality = run_quality(subtask.tier, subtask.rubric, propose, QualityChecks(
                lambda candidate: checked("patch_scope", lambda: patch_scope(candidate)),
                lambda _: checked("build_lint", lambda: checks.build_lint(verified)),
                lambda _: checked("done_when", lambda: checks.done_when(verified)),
                lambda _: checked("regression", lambda: checks.regression(verified)),
            ), evaluate, attempt_boundary=attempt_boundary if hooks is not None else None)
            checkpoint()
        finally:
            _git(repository, "worktree", "remove", "--force", "--", str(verified.resolve()))
    return FixtureResult(quality, artifact, tuple(calls))
