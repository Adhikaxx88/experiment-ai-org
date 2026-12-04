"""Local run-control boundaries for the T16 fixture."""

from collections.abc import Callable
from threading import Lock
from typing import Literal, TypeVar


CHECK_INTERVAL = 15
NO_PROGRESS_SECONDS = 180
MAX_BAD_CHECKS = 10
CallKind = Literal["model", "tool"]
StopReason = Literal["limit", "user"]
WatchdogReason = Literal["no_progress", "bad_checks"]
Result = TypeVar("Result")


class RunStopped(Exception):
    def __init__(self, reason: StopReason):
        super().__init__(f"stopped, {reason}")
        self.reason = reason


class WatchdogExpired(Exception):
    def __init__(self, reason: WatchdogReason):
        super().__init__(reason)
        self.reason = reason


class RunControl:
    """Admit calls and share a cooperative cancellation signal per run."""

    def __init__(self, *, model_limit: int, tool_limit: int):
        if any(type(limit) is not int or limit < 0 for limit in (model_limit, tool_limit)):
            raise ValueError("Call limits must be nonnegative integers")
        self._limits = {"model": model_limit, "tool": tool_limit}
        self._calls = {"model": 0, "tool": 0}
        self._stop_reason: StopReason | None = None
        self._lock = Lock()

    @property
    def calls(self) -> dict[str, int]:
        with self._lock:
            return self._calls.copy()

    @property
    def stop_reason(self) -> StopReason | None:
        with self._lock:
            return self._stop_reason

    def stop(self) -> None:
        with self._lock:
            if self._stop_reason is None:
                self._stop_reason = "user"

    def checkpoint(self) -> None:
        reason = self.stop_reason
        if reason is not None:
            raise RunStopped(reason)

    def dispatch(self, kind: CallKind, action: Callable[[], Result]) -> Result:
        with self._lock:
            if self._stop_reason is None and self._calls[kind] >= self._limits[kind]:
                self._stop_reason = "limit"
            if self._stop_reason is not None:
                raise RunStopped(self._stop_reason)
            self._calls[kind] += 1
        return action()


class Watchdog:
    """Track observable progress for one attempt on a monotonic clock."""

    def __init__(self, clock: Callable[[], float]):
        self._clock = clock
        self._last_check = self._last_progress = clock()
        self._seen: set[str] = set()
        self._new_progress = False
        self._failure: WatchdogReason | None = None
        self.bad_checks = 0

    def progress(self, event_id: str) -> None:
        if self._failure is not None:
            raise WatchdogExpired(self._failure)
        if event_id in self._seen:
            return
        self._seen.add(event_id)
        self._last_progress = self._clock()
        self._new_progress = True
        self.bad_checks = 0

    def poll(self) -> None:
        if self._failure is not None:
            raise WatchdogExpired(self._failure)
        now = self._clock()
        if now - self._last_progress >= NO_PROGRESS_SECONDS:
            self._failure = "no_progress"
        elif now - self._last_check >= CHECK_INTERVAL:
            self._last_check = now
            self.bad_checks = 0 if self._new_progress else self.bad_checks + 1
            self._new_progress = False
            if self.bad_checks >= MAX_BAD_CHECKS:
                self._failure = "bad_checks"
        if self._failure is not None:
            raise WatchdogExpired(self._failure)
