"""Run-scoped dispatch and cancellation policy for a Gateway budget stop."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from .budget import BudgetExceeded


Result = TypeVar("Result")


class RunBudgetStop:
    """Track operations for one run on one event loop."""

    def __init__(self):
        self._active: set[asyncio.Task] = set()
        self._stopped = False

    def start(self, operation: Callable[[], Awaitable[Result]]) -> asyncio.Task[Result]:
        """Start one operation or raise BudgetExceeded if the run was stopped."""
        if self._stopped:
            raise BudgetExceeded("Run dispatch is stopped")
        task = asyncio.create_task(self._execute(operation))
        self._active.add(task)
        task.add_done_callback(self._active.discard)
        return task

    async def _execute(self, operation: Callable[[], Awaitable[Result]]) -> Result:
        try:
            return await operation()
        except BudgetExceeded:
            # Close dispatch before delivering cancellation to active siblings.
            self._stopped = True
            current = asyncio.current_task()
            for sibling in self._active:
                if sibling is not current and not sibling.done():
                    sibling.cancel()
            raise
