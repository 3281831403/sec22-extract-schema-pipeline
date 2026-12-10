"""Intake for raw manifest lines.

Every line is validated against the documented manifest contract before it
becomes a record, using exactly the same rules as the independent reference
reader: six pipe segments, a lower-case field name, one of the three known
kinds, decimal integer segments and inclusive ranges.  A line that cannot be
read exactly is rejected with a short reason code; only accepted lines reach
later stages, so a malformed value can never widen a score or leak into an
answer.  Reason buckets are mutually exclusive and their counts always sum to
the number of rejected lines.

A line is charged one unit for being read; an accepted line is charged one
more unit for the segments it contributes.  A rejected line therefore costs a
single unit.  Non-string input (numbers, ``None``, bytes, objects) is treated
as an unreadable line and bucketed as ``bad_fields`` instead of raising.
"""

from __future__ import annotations

import re

from . import Meter

TYPES = ('text', 'price', 'date')
TYPE_BY_NAME = {name: position for position, name in enumerate(TYPES)}

# Field names: lower-case lead, then one to fifteen of a-z / 0-9 / _ / -.
_FIELD = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")

LENGTH_MIN, LENGTH_MAX = 1, 512
DEPTH_MIN, DEPTH_MAX = 0, 8
HITS_MIN, HITS_MAX = 0, 500
CONF_MIN, CONF_MAX = 0, 100


def clean_type(kind):
    """Normalise a kind spelling for display."""
    return kind.lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _number(text):
    """Return a plain decimal integer, or ``None`` when it is not one."""
    if not _DIGITS.match(text):
        return None
    return int(text)


def _reject(parts):
    """Return ``(ok, reason)`` for the six split segments."""
    if len(parts) != 6:
        return False, "bad_fields"
    field, type_name, length_text, depth_text, hits_text, conf_text = parts
    if not _FIELD.match(field):
        return False, "bad_field"
    type_name = clean_type(type_name)
    if type_name not in TYPE_BY_NAME:
        return False, "bad_type"
    length = _number(length_text)
    depth = _number(depth_text)
    hits = _number(hits_text)
    conf = _number(conf_text)
    if length is None or depth is None or hits is None or conf is None:
        return False, "bad_number"
    if not (LENGTH_MIN <= length <= LENGTH_MAX):
        return False, "bad_length"
    if not (DEPTH_MIN <= depth <= DEPTH_MAX):
        return False, "bad_depth"
    if not (HITS_MIN <= hits <= HITS_MAX):
        return False, "bad_hits"
    if not (CONF_MIN <= conf <= CONF_MAX):
        return False, "bad_conf"
    return True, ""


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        if not isinstance(line, str):
            _bump(reasons, "bad_fields")
            continue
        parts = line.strip().split("|")
        ok, code = _reject(parts)
        if not ok:
            _bump(reasons, code)
            continue
        meter.charge(1)
        field, type_name, length_text, depth_text, hits_text, conf_text = parts
        records.append(
            {
                "id": len(records),
                "field": field,
                "type": clean_type(type_name),
                "length": int(length_text),
                "depth": int(depth_text),
                "hits": int(hits_text),
                "conf": int(conf_text),
            }
        )
    return records, reasons
