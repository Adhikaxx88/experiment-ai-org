"""Compatibility import for the original executor/quality module."""

import sys

from worker.evaluators import quality as _implementation

sys.modules[__name__] = _implementation
