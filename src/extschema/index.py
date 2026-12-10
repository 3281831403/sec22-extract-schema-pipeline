"""Filing and scoring for fields.

Every accepted item is filed under each target profile whose length and
nesting ceilings it satisfies, so a request walks one short posting list
instead of the whole table.  The score is the shared deterministic model
(``200 + 6*conf + hits//5 - 20*depth``) clamped to the documented
``0..1000`` integer range; the target only decides eligibility.

Serialisation writes a canonical, compressed payload.  Item rows are ordered
by their own contents rather than arrival order, so the same batch arriving in
a different order writes byte-identical bytes; a payload read back and written
again is byte-identical to the original.  The stream carries no clock or other
run-varying reading.

One unit is charged per eligible item/target placement when a meter is
supplied.
"""

from __future__ import annotations

import zlib

from . import Meter

PROFILES = (
    {"name": "p_narrow", "length": 32, "depth": 2},
    {"name": "p_std", "length": 64, "depth": 4},
    {"name": "p_wide", "length": 160, "depth": 6},
    {"name": "p_raw", "length": 512, "depth": 8},
)

PROFILE_BY_NAME = {tgt["name"]: tgt for tgt in PROFILES}

SCORE_MAX = 1000
SCORE_MIN = 0

_MAGIC = b"EXT1\n"

# Item kinds, in the order their code is written on the wire.
KIND_NAMES = ("text", "price", "date")
KIND_POS = {name: position for position, name in enumerate(KIND_NAMES)}

# The serialised item fields, in wire order.
_WIRE_FIELDS = ("field", "type", "length", "depth", "hits", "conf")


def score_of(record, tgt=None):
    """Predicted score for one item at one target.

    The model is target-independent (the profile ceilings decide whether the
    item is eligible); the result is a plain integer clamped to ``0..1000``.
    """
    score = 200 + 6 * record["conf"] + record["hits"] // 5 - 20 * record["depth"]
    if score < SCORE_MIN:
        return SCORE_MIN
    if score > SCORE_MAX:
        return SCORE_MAX
    return int(score)


def feeds(record, tgt):
    """True when the item fits the target's length and nesting ceilings."""
    return record["length"] <= tgt["length"] and record["depth"] <= tgt["depth"]


def _structure(records, postings):
    return {
        "records": list(records),
        "profiles": [dict(tgt) for tgt in PROFILES],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every fitting item under each target; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {tgt["name"]: [] for tgt in PROFILES}
    for position, record in enumerate(records):
        for tgt in PROFILES:
            if not feeds(record, tgt):
                continue
            meter.charge(1)
            postings[tgt["name"]].append(position)
    return _structure(records, postings)


def _canonical(records):
    """Total order that depends only on the item contents.

    Records with identical wire tuples encode to identical lines, so the
    stable tie order among duplicates cannot change the emitted bytes.
    """
    return sorted(records, key=lambda record: tuple(record[name] for name in _WIRE_FIELDS))


def _postings_for(records):
    postings = {tgt["name"]: [] for tgt in PROFILES}
    for position, record in enumerate(records):
        for tgt in PROFILES:
            if feeds(record, tgt):
                postings[tgt["name"]].append(position)
    return postings


def serialize(index):
    """Write the index out as canonical compressed bytes."""
    rows = []
    for record in _canonical(index["records"]):
        rows.append(
            "%s|%d|%d|%d|%d|%d"
            % (
                record["field"],
                KIND_POS[record["type"]],
                record["length"],
                record["depth"],
                record["hits"],
                record["conf"],
            )
        )
    body = "\n".join(rows).encode("utf-8")
    return _MAGIC + zlib.compress(body, 9)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if not isinstance(data, (bytes, bytearray)) or not data.startswith(_MAGIC):
        raise ValueError("unknown index payload")
    body = zlib.decompress(bytes(data)[len(_MAGIC):]).decode("utf-8")
    records = []
    for line in body.split("\n"):
        if not line:
            continue
        field, kind_pos, length, depth, hits, conf = line.split("|")
        records.append(
            {
                "id": len(records),
                "field": field,
                "type": KIND_NAMES[int(kind_pos)],
                "length": int(length),
                "depth": int(depth),
                "hits": int(hits),
                "conf": int(conf),
            }
        )
    return _structure(records, _postings_for(records))
