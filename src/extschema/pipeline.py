"""End to end wiring.

``build`` turns a batch of manifest lines into the state every later call
works against; ``plan`` answers one request; ``summarize`` and ``text`` expose
the run summary.

Intake validates and counts the raw lines (charging the caller's meter), the
index is filed once per accepted item and fitting target on its own stage
meter, and the request meter lives on the state.  Because validation is strict,
serialisation is canonical and all ordering is content-determined, building
the same batch twice - even in a different arrival order - yields the same
bytes and the same summary text.

A request that fails validation is rejected at the door with
``{"ok": False, "reason": ..., "hits": []}`` and does not increment the
request/answer counters, touch the cache or charge the meter; rejection
storms therefore leave text, bytes and every counter immobile.
"""

from __future__ import annotations

from . import Meter
from . import cache as cache_mod
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 8


def build(lines, capacity=DEFAULT_CAPACITY, meter=None):
    """Build the state for a batch of manifest lines."""
    meter = meter if meter is not None else Meter()
    records, reasons = ingest_mod.parse_lines(lines, meter=meter)
    # Filing is its own stage with its own accounting: the caller meter
    # reports intake work only, matching the counted intake budget.
    index_obj = index_mod.build(records)
    return {
        "capacity": capacity,
        "records": records,
        "index": index_obj,
        "cache": cache_mod.Cache(capacity),
        "meter": Meter(),
        "stats": {
            "accepted": len(records),
            "rejected": sum(reasons.values()),
            "reject_reasons": dict(reasons),
            "requests": 0,
            "emitted": 0,
        },
    }


def plan(state, spec):
    """Answer one request.

    Returns ``{"ok": True, "hits": [...]}`` for a valid request or
    ``{"ok": False, "reason": <code>, "hits": []}`` for a rejected one;
    this function never raises for a malformed request.
    """
    ok, reason = query_mod.validate(spec)
    if not ok:
        return {"ok": False, "reason": reason, "hits": []}
    state["stats"]["requests"] += 1
    hits = query_mod.run(state["index"], state["cache"], spec, meter=state["meter"])
    state["stats"]["emitted"] += len(hits)
    return {"ok": True, "hits": hits}


def summarize(state):
    """Return the run summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run summary for a state."""
    return report_mod.render(report_mod.build(state))
