"""Extraction schema profile pipeline

An extraction stack keeps a small ladder of schema profiles, each with a
field length ceiling and a nesting ceiling.  Every extracted field is filed
under the profiles that can hold it, and a request picks the fields with the
best confidence score for one profile.

Stages talk to each other through plain dicts.  The shapes below are part of the
public contract and must stay stable:

    Record = {"id": int, "field": str, "type": str, "length": int,
              "depth": int, "hits": int, "conf": int}
    Hit    = {"id": str, "profile": str, "quality": int, "conf": int}
    Request = {"profile": str, "min_score": int, "limit": int}
    State  = see :mod:`extschema.pipeline`

Target profiles are ``p_narrow``, ``p_std``, ``p_wide`` and ``p_raw``; the
profile table lives in :mod:`extschema.index`.

Work is accounted in abstract units.  Intake charges one unit for reading a
raw line and one more for the segments of an accepted line (a rejected line
costs only the read); filing charges one unit per item/target placement on its
own stage meter; a request charges one unit per emitted hit, and a request
answered from the store is free.  When a caller supplies a meter the intake
stage charges that one, otherwise it charges a throw-away meter; the request
meter lives on the state, so accounting stays free of module level state and
reproducible from run to run.
"""

__all__ = ["Meter", "__version__"]

__version__ = "1"


class Meter:
    """Accumulates abstract work units."""

    __slots__ = ("ops",)

    def __init__(self):
        self.ops = 0

    def charge(self, units=1):
        units = int(units)
        if units > 0:
            self.ops += units

    def reset(self):
        self.ops = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Meter(ops=%d)" % self.ops
