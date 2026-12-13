"""Quality loop for independently reviewed, Broker-backed artifact attempts."""
from dataclasses import dataclass
from uuid import UUID

from worker.evaluators.quality import TIERS, Tier


@dataclass(frozen=True)
class ActionOutcome:
    state: str
    receipt: UUID | None = None
    digest: str | None = None
    verdict: str | None = None


@dataclass(frozen=True)
class QualityOutcome:
    state: str
    attempts: tuple[tuple[Tier, int], ...]
    receipt: UUID | None = None


def quality_loop(initial_tier: Tier, produce, independent_review, release):
    """Callbacks perform bound Broker actions; only a confirmed rejection allows revision."""
    attempted = []
    for tier in TIERS[TIERS.index(initial_tier):]:
        for attempt in (1, 2):
            attempted.append((tier, attempt))
            try:
                candidate = produce(tier, attempt)
                if candidate.state != "COMPLETED":
                    return QualityOutcome(candidate.state, tuple(attempted))
                if candidate.receipt is None or not candidate.digest:
                    return QualityOutcome("NEEDS_REVIEW", tuple(attempted))
                review = independent_review(candidate)
            except (ConnectionError, TimeoutError):
                return QualityOutcome("NEEDS_REVIEW", tuple(attempted))
            if review.state != "COMPLETED":
                return QualityOutcome(review.state, tuple(attempted))
            if review.receipt is None or review.digest != candidate.digest:
                return QualityOutcome("NEEDS_REVIEW", tuple(attempted))
            if review.verdict == "REJECTED":
                continue
            if review.verdict != "VERIFIED":
                return QualityOutcome("EVALUATOR_ERROR", tuple(attempted), review.receipt)
            try:
                outcome = release(candidate, review)
            except (ConnectionError, TimeoutError):
                return QualityOutcome("NEEDS_REVIEW", tuple(attempted))
            if outcome.state == "COMPLETED" and (outcome.receipt is None or outcome.digest != candidate.digest):
                return QualityOutcome("NEEDS_REVIEW", tuple(attempted))
            return QualityOutcome(outcome.state, tuple(attempted), outcome.receipt)
    return QualityOutcome("NEEDS_REVISION", tuple(attempted))
