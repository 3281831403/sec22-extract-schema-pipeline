"""End to end wiring.

``build`` turns a batch of manifest lines into the state every later call works
against; ``plan`` answers one request; ``summarize`` and ``text`` expose the run
summary.

Intake stamps ids in acceptance order, the index is filed once per accepted
item and target, and every counter lives in the state, so building the same
batch twice gives the same bytes and the same summary.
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
    # Filing is its own stage: it keeps its own accounting so the intake meter
    # reports intake only.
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
    """Answer one request; ``{"ok": bool, "hits": [...]}``."""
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
