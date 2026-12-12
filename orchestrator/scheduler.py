"""Compatibility import for the original orchestrator/scheduler module."""

import sys

from worker.orchestrator import scheduler as _implementation

sys.modules[__name__] = _implementation
