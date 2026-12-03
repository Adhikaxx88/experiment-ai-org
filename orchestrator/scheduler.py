"""Deterministic LangGraph scheduler for the local T11 fixture."""

from dataclasses import dataclass, replace
from graphlib import TopologicalSorter
from typing import TypedDict
from uuid import UUID, uuid5

from langgraph.graph import END, START, StateGraph

from contracts import Subtask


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


@dataclass(frozen=True)
class TraceEntry:
    step: int
    task_id: UUID
    event: str
    source_id: UUID | None = None


class State(TypedDict):
    jobs: dict[UUID, Job]
    trace: tuple[TraceEntry, ...]
    step: int
    reports: tuple[Completion | ExhaustedLarge, ...]


def apply_reports(state: State) -> dict:
    jobs = state["jobs"].copy()
    trace = list(state["trace"])
    for report in state["reports"]:
        job = jobs.get(report.task_id)
        if job is None:
            raise ValueError(f"Unknown task {report.task_id}")
        task = job.task
        if isinstance(report, ExhaustedLarge):
            followup_id = uuid5(task.id, "t11-exhausted-large")
            if followup_id in jobs:
                if jobs[followup_id].task.goal != report.followup_goal:
                    raise ValueError("Conflicting exhausted-large report")
                continue
            if task.tier != "large" or not report.followup_goal.strip():
                raise ValueError("Exhausted-large intake requires a large task and a follow-up goal")
        if task.status != "running":
            raise ValueError(f"Task {task.id} is not active")

        passed = isinstance(report, Completion) and report.passed
        status = "succeeded" if passed else "failed"
        jobs[task.id] = replace(job, task=replace(task, status=status))
        trace.append(TraceEntry(state["step"], task.id, status))
        if isinstance(report, ExhaustedLarge):
            followup = replace(task, id=followup_id, goal=report.followup_goal, status="queued")
            jobs[followup_id] = replace(job, task=followup)
            trace.append(TraceEntry(state["step"], followup_id, "intake_exhausted_large", task.id))
    return {"jobs": jobs, "trace": tuple(trace), "reports": ()}


def release_ready(state: State) -> dict:
    jobs = state["jobs"].copy()
    trace = list(state["trace"])
    active = [job for job in jobs.values() if job.task.status == "running"]
    occupied_files = {path for job in active for path in job.files}
    available = 2 - len(active)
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
graph.add_node("apply_reports", apply_reports)
graph.add_node("release_ready", release_ready)
graph.add_edge(START, "apply_reports")
graph.add_edge("apply_reports", "release_ready")
graph.add_edge("release_ready", END)
cycle = graph.compile()


class Scheduler:
    def __init__(self, run_id: UUID, jobs: tuple[Job, ...]):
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
        self._state: State = {"jobs": by_id, "trace": (), "step": 0, "reports": ()}

    def step(self, *reports: Completion | ExhaustedLarge) -> None:
        self._state = cycle.invoke({
            **self._state, "step": self._state["step"] + 1, "reports": reports,
        })

    @property
    def subtasks(self) -> tuple[Subtask, ...]:
        return tuple(job.task for job in self._state["jobs"].values())

    @property
    def active(self) -> tuple[UUID, ...]:
        return tuple(task.id for task in self.subtasks if task.status == "running")

    @property
    def trace(self) -> tuple[TraceEntry, ...]:
        return self._state["trace"]
