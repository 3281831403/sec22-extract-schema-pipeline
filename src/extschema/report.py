"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: exactly eleven fixed columns covering intake counts, the filed
placements, request/answer counters, cache counters and the busiest kinds.
It is rendered as JSON with one space of indentation because it is pasted into
hand-over tickets.  Nothing here reads a clock or any other run-varying
source, reason codes and kind rankings are deterministically ordered, so the
same state always renders the same text.
"""

from __future__ import annotations

import json

VERSION = "1"

REPORT_KEYS = (
    "fields",
    "rejected",
    "reject_reasons",
    "total",
    "profiled",
    "requests",
    "emitted",
    "cache_hits",
    "cache_misses",
    "top_types",
    "version",
)


def _top_types(records, top=3):
    """Busiest kinds: count first, name as the deterministic tie breaker."""
    counts = {}
    for record in records:
        name = record["type"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    return [[name, count] for name, count in ranked]


def _reject_reasons(stats):
    """Reason codes in a fixed sorted order, so line order cannot move text."""
    reasons = stats.get("reject_reasons", {})
    return {code: int(reasons[code]) for code in sorted(reasons)}


def build(state):
    """Collect the counters for a run; the key set is the fixed eleven."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    return {
        "fields": accepted,
        "rejected": rejected,
        "reject_reasons": _reject_reasons(stats),
        "total": accepted + rejected,
        "profiled": int(state["index"].get("indexed", 0)),
        "requests": int(stats.get("requests", 0)),
        "emitted": int(stats.get("emitted", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_types": _top_types(state["records"]),
        "version": VERSION,
    }


def render(report):
    """Render a summary as deterministic JSON text."""
    return json.dumps(report, indent=1)
