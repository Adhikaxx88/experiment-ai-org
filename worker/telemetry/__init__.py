"""Thread-local HTTP spans. No exporter, ambient provider settings or raw fields."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import re
import secrets
import sys
from time import monotonic_ns

_current = ContextVar("traceparent", default="")
_PARENT = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})")


def headers() -> dict[str, str]:
    value = _current.get()
    return {"traceparent": value} if value else {}


@contextmanager
def span(parent: str):
    match = _PARENT.fullmatch(parent)
    if match and int(match[1], 16) and int(match[2], 16):
        trace, upstream, flags = match.groups()
    else:
        trace, upstream, flags = secrets.token_hex(16), "", "01"
    current = secrets.token_hex(8)
    token = _current.set(f"00-{trace}-{current}-{flags}")
    started = monotonic_ns()
    fields = {"time": datetime.now(timezone.utc).isoformat(), "service": "worker", "msg": "http.server",
              "trace_id": trace, "span_id": current, "parent_span_id": upstream}
    try:
        yield fields
    finally:
        _current.reset(token)
        fields["duration_us"] = (monotonic_ns() - started) // 1000
        print(json.dumps(fields), file=sys.stderr)
