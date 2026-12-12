"""Compatibility import for the original merge/t19 module."""

import sys

from worker.release import integration as _implementation

sys.modules[__name__] = _implementation
