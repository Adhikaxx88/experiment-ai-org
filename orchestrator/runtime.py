"""Fixture-only runtime interface for a local HTTP adapter."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, replace
from decimal import Decimal
import json
from pathlib import Path
from threading import Event, Lock, Thread, local
from time import monotonic
from typing import Literal
from uuid import UUID, uuid5

from contracts import Subtask, Tier
from control.t16 import RunControl, RunStopped, Watchdog, WatchdogExpired
from executor.integration import Artifact, CallRecord
from executor.quality import QualityResult
from gateway.budget import BudgetExceeded
from gateway.transport import CompletionReceipt

from orchestrator.coordinator import Coordinator, calculator_specs, plan_calculator
from orchestrator.coordinator_probe import RUBRIC
from orchestrator.fixture import calculator_request
from orchestrator.runtime_settings import CallLimits, RuntimeSettings
from orchestrator.scheduler import BudgetStop, TraceEntry


StopReason = Literal["budget", "limit", "user"]


class RuntimeStopped(Exception):
    def __init__(self, reason: StopReason):
        super().__init__(f"stopped, {reason}")
        self.reason = reason


class RunBoundary:
    def __init__(self, limits: CallLimits, *, clock):
        self.control = RunControl(model_limit=limits.model, tool_limit=limits.tool)
        self.clock = clock
        self._attempt = local()
        self._budget = False
        self._lock = Lock()

    @property
    def watchdog(self):
        return getattr(self._attempt, "watchdog", None)

    @watchdog.setter
    def watchdog(self, watchdog):
        self._attempt.watchdog = watchdog

    @property
    def stop_reason(self) -> StopReason | None:
        with self._lock:
            return "budget" if self._budget else self.control.stop_reason

    def stop(self):
        with self._lock:
            if not self._budget:
                self.control.stop()

    def checkpoint(self):
        reason = self.stop_reason
        if reason:
            raise RuntimeStopped(reason)

    def admit(self, kind, action):
        with self._lock:
            if self._budget:
                raise RuntimeStopped("budget")
            try:
                self.control.dispatch(kind, lambda: None)
            except RunStopped as error:
                raise RuntimeStopped(error.reason) from error
        try:
            return action()
        except BudgetExceeded as error:
            with self._lock:
                reason = self.control.stop_reason
                if reason is None:
                    self._budget = True
                    reason = "budget"
            raise RuntimeStopped(reason) from error

    def attempt(self, _task_id, _attempt_no, _tier):
        self.checkpoint()
        self.watchdog = Watchdog(self.clock)

    def poll(self):
        self.checkpoint()
        if self.watchdog:
            self.watchdog.poll()

    def progress(self, event_id):
        if self.watchdog:
            self.watchdog.progress(event_id)


@dataclass(frozen=True)
class RuntimeEvent:
    name: str
    task_id: UUID | None = None
    detail: str | None = None
    tier: Tier | None = None
    attempt_no: int | None = None


@dataclass(frozen=True)
class PaidCall:
    task_id: UUID
    logical_attempt_id: UUID
    role: Literal["planning", "execution", "evaluator"]
    tier: Tier
    attempt_no: int
    evaluator_attempt: int | None
    receipt: CompletionReceipt
    status: Literal["completed", "invalid_response", "unclassified"]


@dataclass(frozen=True)
class IntegrationBatch:
    run_id: UUID
    repository: Path
    run_base: str
    tasks: tuple[Subtask, ...]
    artifacts: tuple[tuple[UUID, Artifact], ...]


@dataclass(frozen=True)
class IntegrationResult:
    combined_passed: bool
    tested_commit: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class RuntimeSnapshot:
    run_id: UUID
    status: Literal["running", "passed", "stopped", "failed"]
    stop_reason: StopReason | None
    limits: CallLimits
    goal: str
    opening_spend: Decimal
    model_calls: int
    tool_calls: int
    tasks: tuple[Subtask, ...]
    passing: tuple[tuple[UUID, Artifact], ...]
    retained: tuple[tuple[UUID, Artifact], ...]
    paid: tuple[tuple[PaidCall, Decimal], ...]
    calls: tuple[CallRecord, ...]
    events: tuple[RuntimeEvent, ...]
    results: tuple[tuple[UUID, QualityResult], ...] = ()
    unsettled: tuple[PaidCall, ...] = ()
    concurrency: int = RuntimeSettings().concurrency
    scheduler_trace: tuple[TraceEntry, ...] = ()
    integration: IntegrationResult | None = None
    error: str | None = None

    @property
    def cost_usd(self) -> Decimal:
        return sum((cost for _, cost in self.paid), Decimal("0"))

    @property
    def total_spend(self) -> Decimal:
        return self.opening_spend + self.cost_usd


class RuntimeHandle:
    def __init__(self, run_id, goal, opening_spend, settings, clock, observe):
        self.boundary = RunBoundary(settings.limits, clock=clock)
        self._view = RuntimeSnapshot(run_id, "running", None, settings.limits, goal, opening_spend,
                                     0, 0, (), (), (), (), (), (), concurrency=settings.concurrency)
        self._observe = observe
        self._lock = Lock()
        self._done = Event()

    def _update(self, **changes):
        with self._lock:
            self._view = replace(self._view, **changes)

    def _finish(self, status, **changes):
        with self._lock:
            if self.boundary.stop_reason:
                status = "stopped"
                changes.pop("integration", None)
                task_states = {task_id: "succeeded" for task_id, _ in self._view.passing}
                tasks = changes.get("tasks", self._view.tasks)
                changes["tasks"] = tuple(
                    replace(task, status=task_states.get(task.id, "cancelled"))
                    if task.status == "running" else task for task in tasks
                )
            self._view = replace(self._view, status=status, **changes)

    def _append(self, field, *values):
        with self._lock:
            self._view = replace(self._view, **{field: (*getattr(self._view, field), *values)})

    def _accept_pass(self, coordinator, task_id, result, *, release=True):
        with self._lock:
            reason = self.boundary.stop_reason
            if reason == "budget":
                return
            if reason or not release:
                # The Executor has finished quality checks. Keep its pass without releasing children.
                passing = (*self._view.passing, (task_id, result.artifact))
                self._view = replace(self._view, passing=passing)
                return
            coordinator.report(task_id, result)
            self._view = replace(self._view, passing=tuple(coordinator.passing.items()),
                                 tasks=coordinator.scheduler.subtasks)

    def _event(self, event):
        self._append("events", event)
        if self._observe:
            self._observe(event)

    def snapshot(self) -> RuntimeSnapshot:
        with self._lock:
            calls = self.boundary.control.calls
            return replace(self._view, stop_reason=self.boundary.stop_reason,
                           model_calls=calls["model"], tool_calls=calls["tool"])

    def stop(self) -> None:
        with self._lock:
            if self._view.status == "running":
                self.boundary.stop()

    def wait(self, timeout: float | None = None) -> RuntimeSnapshot:
        if not self._done.wait(timeout):
            raise TimeoutError("Fixture run is still active")
        return self.snapshot()


def _executor_with_hooks(handle, task, *args, **kwargs):
    from executor.integration import RuntimeHooks, RuntimeStop, execute_fixture
    from executor.quality import ProposalError

    boundary = handle.boundary

    def translate(action):
        try:
            return action()
        except RuntimeStopped as error:
            raise RuntimeStop(error.reason) from error

    def attempt_started(tier, attempt_no):
        translate(lambda: boundary.attempt(task.id, attempt_no, tier))
        handle._event(RuntimeEvent("attempt_started", task.id, tier=tier, attempt_no=attempt_no))

    def progress(event_id):
        translate(lambda: boundary.progress(event_id))
        handle._event(RuntimeEvent("progress", task.id, event_id))

    def tool(name, action):
        translate(boundary.poll)
        result = translate(lambda: boundary.admit("tool", action))
        handle._event(RuntimeEvent("tool_completed", task.id, name))
        return result

    @contextmanager
    def attempt_boundary(tier, attempt_no):
        try:
            yield
        except WatchdogExpired as error:
            handle._event(RuntimeEvent("watchdog_expired", task.id, error.reason, tier, attempt_no))
            raise ProposalError(f"Watchdog expired: {error.reason}") from error
        finally:
            boundary.watchdog = None

    hooks = RuntimeHooks(
        tool=tool, checkpoint=lambda: translate(boundary.poll), attempt_started=attempt_started,
        progress=progress, attempt_boundary=attempt_boundary,
    )
    return execute_fixture(task, *args, hooks=hooks, **kwargs)


def _dispatch(handle, coordinator, settle_calls, concurrency):
    from executor.integration import FixtureInterrupted, RuntimeStop

    scheduler = coordinator.scheduler
    boundary = handle.boundary
    boundary.checkpoint()
    scheduler.step()
    futures = {}
    failed = None

    def publish():
        handle._update(tasks=scheduler.subtasks, scheduler_trace=scheduler.trace)

    def budget_stop(task_id):
        if boundary.stop_reason == "budget" and scheduler.stop_reason is None:
            scheduler.step(BudgetStop(coordinator.run_id, task_id))

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        while scheduler.active or futures:
            publish()
            if not (boundary.stop_reason or failed):
                submitted = set(futures.values())
                for task_id in scheduler.active:
                    if task_id not in submitted and not boundary.stop_reason:
                        futures[pool.submit(coordinator.prepare(task_id))] = task_id
            if not futures:
                break
            completed, _ = wait(futures, return_when=FIRST_COMPLETED)
            for future in completed:
                task_id = futures.pop(future)
                try:
                    result = future.result()
                    handle._append("calls", *result.calls)
                    handle._append("results", (task_id, result.quality))
                    if result.artifact:
                        handle._append("retained", (task_id, result.artifact))
                    if result.quality.status == "passed":
                        assert result.artifact is not None
                        handle._accept_pass(coordinator, task_id, result, release=failed is None)
                    elif result.quality.status == "stopped_budget":
                        budget_stop(task_id)
                    elif not (boundary.stop_reason or failed):
                        task = next(item for item in scheduler.subtasks if item.id == task_id)
                        is_followup = any(entry.task_id == task_id and entry.event == "intake_exhausted_large"
                                          for entry in scheduler.trace)
                        followup = (task.goal if result.quality.status == "new_task"
                                    and result.quality.tier == "large" and not is_followup else None)
                        coordinator.report(task_id, result, followup_goal=followup)
                    settle_calls(result.calls)
                except FixtureInterrupted as error:
                    handle._append("calls", *error.calls)
                    if error.artifact is not None:
                        handle._append("retained", (task_id, error.artifact))
                    try:
                        settle_calls(error.calls)
                    except Exception as settlement_error:
                        failed = failed or settlement_error
                except (BudgetExceeded, RuntimeStop, RuntimeStopped) as error:
                    if not boundary.stop_reason:
                        failed = failed or error
                    elif isinstance(error, BudgetExceeded):
                        budget_stop(task_id)
                except Exception as error:
                    failed = failed or error
            publish()

    if failed:
        raise failed


def integrate_fixture(batch: IntegrationBatch) -> IntegrationResult:
    """Adapt the reviewed T15 combined-test gate for a disposable repository."""
    from merge.t19 import merge_artifacts

    task_ids = {task.id for task in batch.tasks}
    passing = dict(batch.artifacts)
    if (not task_ids or len(task_ids) != len(batch.tasks)
            or any(task.run_id != batch.run_id for task in batch.tasks)
            or len(passing) != len(batch.artifacts) or passing.keys() != task_ids):
        raise ValueError("Integration batch must contain unique tasks and their artifacts from this run")
    result = merge_artifacts(batch.repository, batch.run_base, batch.tasks, passing, owner_approved=False)
    passed = result.status == "passed" and result.tested_commit is not None
    return IntegrationResult(passed, result.tested_commit if passed else None, result.detail)


def start_fixture(run_id, repository, root, run_base, *, goal, transport, record_paid, integrate,
                  kb_context=None, opening_spend=Decimal("0"), limits=None, settings=None,
                  clock=monotonic, observe=None) -> RuntimeHandle:
    """Start one nested calculator run on a caller-owned disposable checkout."""
    if not goal.strip() or not opening_spend.is_finite() or opening_spend < 0:
        raise ValueError("Fixture requires a goal and nonnegative finite opening spend")
    if settings is not None and limits is not None:
        raise ValueError("Specify settings or legacy limits, not both")
    settings = settings if settings is not None else RuntimeSettings(
        limits=limits if limits is not None else CallLimits(),
    )
    handle = RuntimeHandle(run_id, goal, opening_spend, settings, clock, observe)
    boundary = handle.boundary
    pending: dict[str, PaidCall] = {}
    seen: set[str] = set()
    receipt_lock = Lock()

    def settle(native_id, status):
        with receipt_lock:
            call = pending.pop(native_id, None)
        if call is None:
            return
        call = replace(call, status=status)
        try:
            cost = record_paid(call)
        except Exception:
            handle._append("unsettled", call)
            raise
        handle._append("paid", (call, cost))

    def settle_calls(calls):
        for call in calls:
            if call.receipt is not None:
                settle(call.receipt.native_request_id, call.status)

    def model(alias, messages, maximum):
        payload = json.loads(messages[-1]["content"])
        role = payload["role"]
        if role == "planning":
            payload["submitted_goal"] = goal
            if kb_context:
                payload["kb_context"] = kb_context
            messages = [{"role": "user", "content": json.dumps(payload)}]
        try:
            content, receipt = boundary.admit("model", lambda: transport(alias, messages, maximum))
        except RuntimeStopped as error:
            if role != "planning":
                from executor.integration import RuntimeStop
                if error.reason == "budget" and isinstance(error.__cause__, BudgetExceeded):
                    raise error.__cause__ from None
                raise RuntimeStop(error.reason) from error
            raise

        native_id = receipt.native_request_id

        with receipt_lock:
            if native_id not in seen:
                seen.add(native_id)
                planning_id = uuid5(run_id, "planning")
                pending[native_id] = PaidCall(
                    UUID(payload["task_id"]) if role != "planning" else planning_id,
                    UUID(payload["attempt_id"]) if role != "planning" else planning_id,
                    role, "medium" if role == "evaluator" else alias,
                    payload.get("attempt_no", 1), payload.get("evaluator_attempt"), receipt, "unclassified",
                )
        return content, receipt

    def plan_run(request):
        try:
            # Plan costs are reconciled on the runtime snapshot after validation.
            planned = plan_calculator(run_id, request, model, lambda _: Decimal("0"))
        except (ValueError, TypeError, KeyError):
            for native_id in tuple(pending):
                settle(native_id, "invalid_response")
            raise
        for native_id in tuple(pending):
            settle(native_id, "completed")
        return planned

    def run():
        coordinator = None
        status = "failed"
        terminal = {}
        try:
            request = calculator_request(nested=True)
            request = replace(request, outcomes=(
                *request.outcomes[:-1], replace(request.outcomes[-1], rubric=RUBRIC),
            ))
            plan = plan_run(request)
            specs = calculator_specs(plan.subtasks, nested=True)
            if kb_context:
                specs = tuple((replace(task, context=(*task.context, kb_context)), files, checks)
                              for task, files, checks in specs)
            coordinator = Coordinator(
                run_id, specs, repository, root, run_base, model, concurrency=settings.concurrency,
                executor=lambda task, *args, **kwargs: _executor_with_hooks(
                    handle, task, *args, **kwargs,
                ),
            )
            _dispatch(handle, coordinator, settle_calls, settings.concurrency)
            boundary.checkpoint()
            tasks = coordinator.scheduler.subtasks
            if not all(task.status == "succeeded" for task in tasks):
                raise ValueError("Subtasks remain failed or blocked after follow-up dispatch")
            batch = IntegrationBatch(run_id, repository, run_base, tasks, tuple(coordinator.passing.items()))
            result = boundary.admit("tool", lambda: integrate(batch))
            terminal["integration"] = result
            if result.combined_passed and result.tested_commit:
                status = "passed"
            else:
                terminal["error"] = result.detail or "Combined tests did not pass"
        except RuntimeStopped:
            status = "stopped"
            if coordinator:
                terminal["tasks"] = coordinator.scheduler.subtasks
        except Exception as error:
            terminal["error"] = f"{type(error).__name__}: {error}"
        finally:
            for native_id in tuple(pending):
                try:
                    settle(native_id, "unclassified")
                except Exception as error:
                    status = "failed"
                    terminal["error"] = f"Receipt settlement failed: {type(error).__name__}: {error}"
            handle._finish(status, **terminal)
            handle._done.set()

    Thread(target=run, name=f"t19-{run_id}").start()
    return handle
