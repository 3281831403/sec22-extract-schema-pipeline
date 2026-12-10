"""Request validation and result assembly.

Validation checks the whole request before any work is done: a request must
be a dict carrying exactly the three documented keys, with a known profile
and strictly-typed integer floor/limit inside their ranges.  A request that
fails is rejected at the door and leaves every state counter, the cache and
the meter untouched.

Assembly walks the target's posting list, keeps items at or above the score
floor, orders them best first (score descending, then field name, then
acceptance position as a stable tie break) and only then trims to the limit,
matching the independent reference answer exactly.

One unit is charged per emitted hit on a cache miss; a cache hit is not
charged again.  Replies are freshly copied so callers can mutate their own
objects without affecting the store or later answers.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = index_mod.SCORE_MAX
SCORE_MIN = index_mod.SCORE_MIN
LIMIT_MIN = 1
LIMIT_MAX = 50

_FIELDS = ("profile", "min_score", "limit")


def _is_int(value):
    # bool is a subclass of int but is not a legal count/floor.
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    name = spec["profile"]
    floor = spec["min_score"]
    limit = spec["limit"]
    if not isinstance(name, str) or name not in index_mod.PROFILE_BY_NAME:
        return False, "bad_target"
    if not _is_int(floor) or not (SCORE_MIN <= floor <= SCORE_MAX):
        return False, "bad_min_score"
    if not _is_int(limit) or not (LIMIT_MIN <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["field"],
        "profile": name,
        "quality": score,
        "conf": record["conf"],
    }


def _assemble(index, name, floor, limit):
    """Build the ordered, trimmed answer for a validated request."""
    tgt = index_mod.PROFILE_BY_NAME[name]
    records = index["records"]
    rows = []
    for position in index["postings"][name]:
        record = records[position]
        score = index_mod.score_of(record, tgt)
        if score < floor:
            continue
        rows.append((score, record["field"], position, record))
    rows.sort(key=lambda row: (-row[0], row[1], row[2]))
    return [_hit(record, name, score) for score, _field, _position, record in rows[:limit]]


def _copy_hits(hits):
    return [dict(hit) for hit in hits]


def run(index, cache, spec, meter=None):
    """Assemble the hits for one validated request.

    Raises :class:`ValueError` for an invalid spec (the pipeline validates
    before calling); direct callers such as the round-trip test only pass
    valid requests.
    """
    meter = meter if meter is not None else Meter()
    ok, _reason = validate(spec)
    if not ok:
        raise ValueError("invalid request")
    name = spec["profile"]
    limit = spec["limit"]
    floor = spec["min_score"]

    hits = cache.get(spec)
    if hits is None:
        hits = _assemble(index, name, floor, limit)
        cache.put(spec, hits)
        meter.charge(len(hits))
    return _copy_hits(hits)
