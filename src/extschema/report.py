"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: eleven counters plus the busiest kinds.  It is rendered with a readable
layout because it is pasted into hand-over tickets.  Nothing here reads a clock,
so the same state always renders the same text.
"""

from __future__ import annotations

import json

VERSION = "1"


def _top_types(records, top=3):
    counts = {}
    for record in records:
        name = record["type"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [[name, count] for name, count in ranked[:top]]


def _reject_reasons(stats):
    """Reason codes in a fixed order, so line order cannot change the text."""
    reasons = stats.get("reject_reasons", {})
    return {code: int(reasons[code]) for code in sorted(reasons)}


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    return {
        "fields": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": _reject_reasons(stats),
        "total": int(stats.get("accepted", 0)) + int(stats.get("rejected", 0)),
        "profiled": int(state["index"].get("indexed", 0)),
        "requests": int(stats.get("requests", 0)),
        "emitted": int(stats.get("emitted", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_types": _top_types(state["records"]),
        "version": VERSION,
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)
