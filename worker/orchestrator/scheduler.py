"""Deterministic LangGraph scheduler for the local T11 fixture."""

from dataclasses import dataclass, replace
from graphlib import TopologicalSorter
from typing import Literal, TypedDict
from uuid import UUID, uuid5

from langgraph.graph import END, START, StateGraph

from contracts import Subtask, Tier

from worker.orchestrator.runtime_settings import DEFAULT_CONCURRENCY, validate_concurrency


@dataclass(frozen=True)
class Job:
    task: Subtask
    files: tuple[str, ...]


@dataclass(frozen=True)
class Completion:
    task_id: UUID
    passed: bool


@dataclass(frozen=True)
class ExhaustedLarge:
    task_id: UUID
    followup_goal: str
    final_tier: Tier | None = None
    failure_gaps: tuple[str, ...] = ()


@dataclass(frozen=True)
class BudgetStop:
    run_id: UUID
    task_id: UUID


Report = Completion | ExhaustedLarge | BudgetStop
StopReason = Literal["budget"]


@dataclass(frozen=True)
class TraceEntry:
    step: int
    task_id: UUID
    event: str
    source_id: UUID | None = None
    failure_gaps: tuple[str, ...] = ()


class State(TypedDict):
    jobs: dict[UUID, Job]
    trace: tuple[TraceEntry, ...]
    step: int
    reports: tuple[Report, ...]
    run_id: UUID
    stop_reason: StopReason | None
    concurrency: int


def latch_budget_stop(state: State) -> dict:
    reports = state["reports"]
    stops = [(index, report) for index, report in enumerate(reports)
             if isinstance(report, BudgetStop)]
    if not stops:
        return {}
    jobs = state["jobs"]
    expected_status = "cancelled" if state["stop_reason"] else "running"
    for _, report in stops:
        if report.run_id != state["run_id"]:
            raise ValueError("Budget stop belongs to another run")
        job = jobs.get(report.task_id)
        if job is None or job.task.status != expected_status:
            raise ValueError("Budget stop must identify a dispatched task in this run")
    if state["stop_reason"]:
        return {}

    jobs = jobs.copy()
    trace = list(state["trace"])
    first_stop, refusal = stops[0]
    refused_ids = {report.task_id for _, report in stops}
    for report in reports[:first_stop]:
        if not isinstance(report, Completion) or not report.passed:
            continue
        job = jobs.get(report.task_id)
        if job is None:
            raise ValueError(f"Unknown task {report.task_id}")
        if job.task.status != "running" or report.task_id in refused_ids:
            continue
        jobs[report.task_id] = replace(job, task=replace(job.task, status="succeeded"))
        trace.append(TraceEntry(state["step"], report.task_id, "succeeded"))

    trace.append(TraceEntry(state["step"], refusal.task_id, "stopped_budget"))
    for task_id, job in jobs.items():
        if job.task.status == "running":
            jobs[task_id] = replace(job, task=replace(job.task, status="cancelled"))
            trace.append(TraceEntry(state["step"], task_id, "cancelled_budget"))
    return {"jobs": jobs, "trace": tuple(trace), "stop_reason": "budget"}


def apply_reports(state: State) -> dict:
    if state["stop_reason"]:
        return {"reports": ()}
    jobs = state["jobs"].copy()
    trace = list(state["trace"])
    for report in state["reports"]:
        job = jobs.get(report.task_id)
        if job is None:
            raise ValueError(f"Unknown task {report.task_id}")
        task = job.task
        if isinstance(report, ExhaustedLarge):
            followup_id = uuid5(task.id, "t11-exhausted-large")
            context = (*task.context, *report.failure_gaps)
            if followup_id in jobs:
                followup = jobs[followup_id].task
                if (followup.goal, followup.context) != (report.followup_goal, context):
                    raise ValueError("Conflicting exhausted-large report")
                continue
            if (report.final_tier or task.tier) != "large" or not report.followup_goal.strip():
                raise ValueError("Exhausted-large intake requires a large task and a follow-up goal")
        if task.status != "running":
            raise ValueError(f"Task {task.id} is not active")

        passed = isinstance(report, Completion) and report.passed
        status = "succeeded" if passed else "failed"
        jobs[task.id] = replace(job, task=replace(task, status=status))
        trace.append(TraceEntry(state["step"], task.id, status))
        if isinstance(report, ExhaustedLarge):
            followup = replace(task, id=followup_id, goal=report.followup_goal,
                               tier="large", context=context, status="queued")
            jobs[followup_id] = replace(job, task=followup)
            trace.append(TraceEntry(state["step"], followup_id, "intake_exhausted_large", task.id,
                                    report.failure_gaps))
    return {"jobs": jobs, "trace": tuple(trace), "reports": ()}


def release_ready(state: State) -> dict:
    if state["stop_reason"]:
        return {}
    jobs = state["jobs"].copy()
    trace = list(state["trace"])
    active = [job for job in jobs.values() if job.task.status == "running"]
    occupied_files = {path for job in active for path in job.files}
    available = state["concurrency"] - len(active)
    for task_id, job in jobs.items():
        task = job.task
        if task.status != "queued":
            continue
        if any(jobs[parent].task.status != "succeeded" for parent in task.depends_on):
            event = "waiting_dependencies"
        elif occupied_files.intersection(job.files):
            event = "waiting_files"
        elif available == 0:
            event = "waiting_capacity"
        else:
            jobs[task_id] = replace(job, task=replace(task, status="running"))
            occupied_files.update(job.files)
            available -= 1
            event = "started"
        trace.append(TraceEntry(state["step"], task_id, event))
    return {"jobs": jobs, "trace": tuple(trace)}


graph = StateGraph(State)
graph.add_node("latch_budget_stop", latch_budget_stop)
graph.add_node("apply_reports", apply_reports)
graph.add_node("release_ready", release_ready)
graph.add_edge(START, "latch_budget_stop")
graph.add_edge("latch_budget_stop", "apply_reports")
graph.add_edge("apply_reports", "release_ready")
graph.add_edge("release_ready", END)
cycle = graph.compile()


class Scheduler:
    def __init__(self, run_id: UUID, jobs: tuple[Job, ...], *, concurrency: int = DEFAULT_CONCURRENCY):
        validate_concurrency(concurrency)
        by_id = {job.task.id: job for job in jobs}
        if len(by_id) != len(jobs):
            raise ValueError("Task IDs must be unique within a run")
        for job in jobs:
            if job.task.run_id != run_id or job.task.status != "queued":
                raise ValueError("Initial tasks must be queued in the given run")
            if not by_id.keys() >= set(job.task.depends_on):
                raise ValueError("Dependencies must refer to tasks in the run")
        tuple(TopologicalSorter({
            job.task.id: job.task.depends_on for job in jobs
        }).static_order())
        self._state: State = {
            "jobs": by_id, "trace": (), "step": 0, "reports": (),
            "run_id": run_id, "stop_reason": None, "concurrency": concurrency,
        }

    def step(self, *reports: Report) -> None:
        self._state = cycle.invoke({
            **self._state, "step": self._state["step"] + 1, "reports": reports,
        })

    @property
    def stop_reason(self) -> StopReason | None:
        return self._state["stop_reason"]

    @property
    def subtasks(self) -> tuple[Subtask, ...]:
        return tuple(job.task for job in self._state["jobs"].values())

    @property
    def active(self) -> tuple[UUID, ...]:
        return tuple(task.id for task in self.subtasks if task.status == "running")

    @property
    def trace(self) -> tuple[TraceEntry, ...]:
        return self._state["trace"]
