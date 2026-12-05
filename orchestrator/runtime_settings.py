"""Validated per-run settings for the local Orchestrator runtime."""

from dataclasses import dataclass


DEFAULT_CONCURRENCY = 2


@dataclass(frozen=True)
class CallLimits:
    model: int = 40
    tool: int = 100

    def __post_init__(self):
        if any(type(limit) is not int or limit < 0 for limit in (self.model, self.tool)):
            raise ValueError("Model and tool limits must be nonnegative integers")


def validate_concurrency(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("Concurrency must be a positive integer")


@dataclass(frozen=True)
class RuntimeSettings:
    concurrency: int = DEFAULT_CONCURRENCY
    limits: CallLimits = CallLimits()

    def __post_init__(self):
        validate_concurrency(self.concurrency)
        if not isinstance(self.limits, CallLimits):
            raise ValueError("Runtime limits must be CallLimits")
