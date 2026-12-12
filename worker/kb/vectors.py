"""Validation for the three-dimensional fixture embedding contract."""

import json
from math import isfinite

WIDTH = 3


def vector(values):
    if len(values) != WIDTH or not all(isfinite(value) for value in values):
        raise ValueError("Expected three finite embedding components")
    return json.dumps(values, separators=(",", ":"), allow_nan=False)
