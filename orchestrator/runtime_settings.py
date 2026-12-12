"""Compatibility import for the original orchestrator/runtime_settings module."""

import sys

from worker.orchestrator import runtime_settings as _implementation

sys.modules[__name__] = _implementation
