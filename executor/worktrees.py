"""Compatibility import for the original executor/worktrees module."""

import sys

from worker.executor import worktrees as _implementation

sys.modules[__name__] = _implementation
