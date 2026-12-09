"""Public checks for the sec22-extract-schema-pipeline pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the
score floor narrows a result, that the payload round-trips and that the summary
carries the documented fields.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from extschema import cache, index, pipeline, query  # noqa: E402

LENGTHS = (1, 8, 16, 32, 64, 128, 256, 512)
DEPTHS = (0, 1, 2, 4, 6, 8)
HIT_COUNTS = (0, 5, 25, 80, 160, 300, 500)
CONFS = (0, 20, 40, 55, 70, 85, 95, 100)
KINDS = ('text', 'price', 'date')
CODECS = KINDS
LAYOUTS = KINDS
TIERS = KINDS
LANGS = KINDS

FLOORS = (300, 450, 600, 750)
TIGHT_FLOORS = (0, 150, 300, 450, 600, 750, 850, 910, 960, 1000)
LIMITS = (3, 5, 8, 12)

PROFILES = index.PROFILES
PROFILE_BY_NAME = index.PROFILE_BY_NAME

_FIELD = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")


def make_lines(seed, n):
    """Deterministic batch of well formed manifest lines."""
    rng = random.Random(seed)
    lines = []
    for position in range(n):
        type_name = rng.choice(KINDS)
        if rng.random() < 0.18:
            type_name = type_name.upper()
        lines.append(
            "x%04d|%s|%d|%d|%d|%d"
            % (
                position + 1,
                type_name,
                rng.choice(LENGTHS),
                rng.choice(DEPTHS),
                rng.choice(HIT_COUNTS),
                rng.choice(CONFS),
            )
        )
    return lines


def bad_lines():
    """Twenty malformed manifest lines covering the rejection reasons."""
    return ['not-a-manifest-line', 'x0001|text|16|2|40', 'x0001|text|16|2|40|70|extra', 'zzfield|text|16|2|40', '', 'X0001|text|16|2|40|70', '0001|text|16|2|40|70', 'x|text|16|2|40|70', 'x0001|number|16|2|40|70', 'x0001||16|2|40|70', 'x0001|text|0|2|40|70', 'x0001|text|513|2|40|70', 'x0001|text|x|2|40|70', 'x0001|text|16|9|40|70', 'x0001|text|16|-1|40|70', 'x0001|text|16|2|501|70', 'x0001|text|16|2|-1|70', 'x0001|text|16|2|40|101', 'x0001|text|16|2|40|x', '  ']


def malformed_six():
    """One malformed line per rejection reason."""
    return ['not-a-manifest-line', 'ZZ0001|text|16|2|40|70', 'x0002|number|16|2|40|70', 'x0003|text|0|2|40|70', 'x0004|text|16|9|40|70', 'x0005|text|16|2|501|70']


def boundary_lines():
    """Accepted lines sitting exactly on the range boundaries."""
    return ['e001|text|1|0|0|0', 'e002|price|512|8|500|100']


def edge_lines():
    """Duplicate keys and out of range values around the edges."""
    return ['dupfield|text|32|2|120|60', 'dupfield|text|32|2|120|60', 'dupfield|date|64|4|240|80', 'edgefield|price|512|8|500|100', 'edgefield01|price|0|2|40|70', 'edgefield02|price|513|2|40|70', 'edgefield03|price|16|9|40|70', 'edgefield04|price|16|2|501|70']


def batch_with_rejects(seed, total, bad):
    """A batch of ``total`` lines that carries ``bad`` malformed lines."""
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    clips = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 6:
            continue
        field, type_name, length_text, depth_text, hits_text, conf_text = parts
        if not _FIELD.match(field):
            continue
        type_name = type_name.lower()
        if type_name not in (("text", "price", "date")):
            continue
        if not _DIGITS.match(length_text) or not _DIGITS.match(depth_text):
            continue
        if not _DIGITS.match(hits_text) or not _DIGITS.match(conf_text):
            continue
        length, depth = int(length_text), int(depth_text)
        hits, conf = int(hits_text), int(conf_text)
        if not (1 <= length <= 512):
            continue
        if not (0 <= depth <= 8):
            continue
        if not (0 <= hits <= 500):
            continue
        if not (0 <= conf <= 100):
            continue
        clips.append(
            {
                "id": len(clips),
                "field": field,
                "type": type_name,
                "length": length,
                "depth": depth,
                "hits": hits,
                "conf": conf,
            }
        )
    return clips


def reference_score(clip, tgt):
    """Independent score model, shared with no implementation code."""
    score = (200 + 6 * clip["conf"] + clip["hits"] // 5 - 20 * clip["depth"])
    if score < 0:
        return 0
    if score > 1000:
        return 1000
    return int(score)


def reference_hits(clips, spec):
    """Independent answer for one request, used as ground truth."""
    tgt = PROFILE_BY_NAME[spec["profile"]]
    rows = []
    for clip in clips:
        if not (clip["length"] <= tgt["length"] and clip["depth"] <= tgt["depth"]):
            continue
        score = reference_score(clip, tgt)
        if score < spec["min_score"]:
            continue
        rows.append((score, clip))
    rows.sort(key=lambda pair: (-pair[0], pair[1]["field"]))
    return [
        {
            "id": clip["field"],
            "profile": tgt["name"],
            "quality": score,
            "conf": clip["conf"],
        }
        for score, clip in rows[: spec["limit"]]
    ]


def make_requests(seed, n, limit=None):
    """Deterministic requests: target, score floor and limit."""
    rng = random.Random(seed)
    floors = FLOORS if limit is None else TIGHT_FLOORS
    requests = []
    seen = set()
    attempts = 0
    while len(requests) < n:
        attempts += 1
        if attempts > 20000:
            raise ValueError("cannot build %d distinct requests" % n)
        spec = {
            "profile": rng.choice([tgt["name"] for tgt in PROFILES]),
            "min_score": rng.choice(floors),
            "limit": limit if limit is not None else rng.choice(LIMITS),
        }
        key = (spec["profile"], spec["min_score"], spec["limit"])
        if key in seen:
            continue
        seen.add(key)
        requests.append(spec)
    return requests


def expected_placements(clips):
    """How many item/target placements a correct build files."""
    total = 0
    for clip in clips:
        for tgt in PROFILES:
            if (clip["length"] <= tgt["length"] and clip["depth"] <= tgt["depth"]):
                total += 1
    return total


def top_kinds(clips, top=3):
    """Busiest kinds, count first and name as the tie breaker."""
    counts = {}
    for clip in clips:
        name = clip["type"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    return [[name, count] for name, count in ranked]


def f1(got, want):
    """Identity level F1 between two answer lists."""
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


def test_batch_counts_clean_and_malformed():
    lines = make_lines(11, 40) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["fields"] == 40
    assert report["rejected"] == len(bad_lines())
    assert report["total"] == len(lines)
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_request_shape_and_order():
    lines = make_lines(12, 60)
    state = pipeline.build(lines)
    spec = {"profile": "p_raw", "min_score": 0, "limit": 5}
    answer = pipeline.plan(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list) and len(hits) == 5
    for hit in hits:
        assert set(hit) == {"id", "profile", "quality", "conf"}
        assert isinstance(hit["id"], str)
        assert hit["profile"] == "p_raw"
        assert isinstance(hit["quality"], int) and not isinstance(hit["quality"], bool)
        assert isinstance(hit["conf"], int) and not isinstance(hit["conf"], bool)
    order = [(-hit["quality"], hit["id"]) for hit in hits]
    assert order == sorted(order)


def test_score_floor_narrows_result():
    lines = make_lines(13, 80)
    clips = parse_reference(lines)
    state = pipeline.build(lines)
    for spec in (
        {"profile": "p_narrow", "min_score": 450, "limit": 4},
        {"profile": "p_std", "min_score": 600, "limit": 3},
        {"profile": "p_wide", "min_score": 450, "limit": 6},
    ):
        got = ids(pipeline.plan(state, spec)["hits"])
        want = ids(reference_hits(clips, spec))
        assert got == want, spec


def test_serialized_payload_roundtrips():
    lines = make_lines(14, 60) + bad_lines()
    clips = parse_reference(lines)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in (
        {"profile": "p_std", "min_score": 450, "limit": 4},
        {"profile": "p_wide", "min_score": 600, "limit": 2},
    ):
        from_copy = query.run(restored, cache.Cache(8), spec)
        assert ids(from_copy) == ids(reference_hits(clips, spec)), spec


def test_summary_schema_and_rendered_text():
    lines = make_lines(15, 50)
    state = pipeline.build(lines)
    assert pipeline.plan(state, {"profile": "p_narrow", "min_score": 450, "limit": 3})["ok"] is True
    report = pipeline.summarize(state)
    expected = {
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
    }
    assert set(report) == expected
    assert report["version"] == "1"
    assert report["requests"] == 1
    assert report["fields"] == 50
    rendered = pipeline.text(state)
    parsed = json.loads(rendered)
    assert parsed == report
    assert parsed["top_types"]
    for entry in parsed["top_types"]:
        assert isinstance(entry, list) and len(entry) == 2
        assert isinstance(entry[0], str) and isinstance(entry[1], int)
