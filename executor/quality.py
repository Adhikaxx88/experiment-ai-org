"""Ordered quality checks and routing policy for the T13-a fixture."""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal


Tier = Literal["small", "medium", "large"]
Verdict = Literal["satisfied", "needs_revision", "failed", "grader_error"]
TIERS: tuple[Tier, ...] = ("small", "medium", "large")


class BudgetStop(Exception):
    """Gateway refused dispatch under the run cap."""


class ProposalError(Exception):
    """Execution returned no usable candidate."""


@dataclass(frozen=True)
class Candidate:
    patch: str
    summary: str


@dataclass(frozen=True)
class Evaluation:
    verdict: Verdict
    cost_usd: Decimal | None
    trace_id: str | None


Check = Callable[[Candidate], str | None]


@dataclass(frozen=True)
class QualityChecks:
    patch_scope: Check
    build_lint: Check
    done_when: Check
    regression: Check


@dataclass(frozen=True)
class QualityResult:
    status: Literal["passed", "new_task", "held_for_review", "stopped_budget"]
    tier: Tier
    candidate: Candidate | None
    checks: tuple[str, ...]
    failures: tuple[str, ...]
    evaluations: tuple[Evaluation, ...]


def run_quality(
    initial_tier: Tier,
    rubric: str | None,
    propose: Callable[[Tier, int, str | None], Candidate],
    checks: QualityChecks,
    evaluate: Callable[[Candidate, str, Tier, int, int], Evaluation],
    *,
    attempt_boundary: Callable[[Tier, int], AbstractContextManager[None]] | None = None,
) -> QualityResult:
    failures: list[str] = []
    evaluations: list[Evaluation] = []
    attempt = 0
    candidate = None
    passed: list[str] = []
    for tier in TIERS[TIERS.index(initial_tier):]:
        for _ in range(2):
            attempt += 1
            try:
                boundary = attempt_boundary(tier, attempt) if attempt_boundary else nullcontext()
                with boundary:
                    candidate = propose(tier, attempt, failures[-1] if failures else None)
                    passed = []
                    for stage in ("patch_scope", "build_lint", "done_when", "regression"):
                        error = getattr(checks, stage)(candidate)
                        if error is not None:
                            failures.append(f"{stage}: {error}")
                            break
                        passed.append(stage)
                    else:
                        if not rubric:
                            return QualityResult("passed", tier, candidate, tuple(passed),
                                                 tuple(failures), tuple(evaluations))
                        for evaluator_attempt in (1, 2):
                            evaluation = evaluate(candidate, rubric, tier, attempt, evaluator_attempt)
                            evaluations.append(evaluation)
                            if evaluation.verdict != "grader_error":
                                break

                        match evaluation.verdict:
                            case "satisfied":
                                return QualityResult("passed", tier, candidate, tuple(passed),
                                                     tuple(failures), tuple(evaluations))
                            case "grader_error":
                                return QualityResult("held_for_review", tier, candidate, tuple(passed),
                                                     tuple(failures), tuple(evaluations))
                            case "needs_revision" | "failed":
                                failures.append(evaluation.verdict)
                            case _:
                                raise ValueError(f"Unexpected evaluator verdict: {evaluation.verdict}")
            except BudgetStop:
                return QualityResult("stopped_budget", tier, candidate, tuple(passed),
                                     tuple(failures), tuple(evaluations))
            except ProposalError as error:
                passed = []
                failures.append(f"execution: {error}")
    return QualityResult("new_task", tier, candidate, tuple(passed),
                         tuple(failures), tuple(evaluations))
