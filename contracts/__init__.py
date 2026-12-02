from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import UUID

__all__ = ["Subtask", "Attempt", "RunRecord", "Tier"]

Tier = Literal["small", "medium", "large"]
RunStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
AttemptStatus = Literal["running", "succeeded", "failed", "cancelled"]


@dataclass(frozen=True, slots=True)
class Subtask:
    id: UUID
    run_id: UUID
    goal: str
    done_when: str
    tier: Tier
    depends_on: tuple[UUID, ...] = ()
    context: tuple[str, ...] = ()
    rubric: str | None = None
    status: RunStatus = "queued"


@dataclass(frozen=True, slots=True)
class Attempt:
    id: UUID
    subtask_id: UUID
    attempt_no: int
    tier: Tier
    status: AttemptStatus = "running"
    model: str | None = None
    cost_usd: Decimal | None = None


@dataclass(frozen=True, slots=True)
class RunRecord:
    id: UUID
    goal: str
    subtasks: tuple[Subtask, ...] = ()
    attempts: tuple[Attempt, ...] = ()
    status: RunStatus = "queued"
