"""The routing benchmarks' work, pinned (#605, R14).

The two smallest halls of ``routing.bench.SIZES`` (40 and 160 cabinets) are measured in
states settled, which do not depend on the machine, and kept in
``tests/contracts/routing_bench.json``. A change that makes a search settle more states fails
here: it is slower everywhere, whatever the timings say. One that settles fewer passes, and
locks the gain in with

    ICTDESIGN_UPDATE_ROUTING=1 uv run pytest tests/test_routing_bench.py

The routes themselves (lengths, cables placed, the stamp) must not change while
``ALGORITHM_VERSION`` stays the same, as with the goldens. Timings for every size come from
``scripts/bench_routing.py`` and the nightly Routing benchmarks workflow.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ictdesign.routing import ALGORITHM_VERSION
from ictdesign.routing.bench import SIZES, measure

BASELINE = Path(__file__).parent / "contracts" / "routing_bench.json"
UPDATE = os.environ.get("ICTDESIGN_UPDATE_ROUTING") == "1"
PINNED = SIZES[:2]


def _now() -> dict:
    halls = {str(r * p): measure(r, p, cables=n).counts() for r, p, n in PINNED}
    return {"algorithm_version": ALGORITHM_VERSION, "halls": halls}


def test_the_benchmarks_settle_no_more_states_than_their_baseline():
    now = _now()
    if UPDATE or not BASELINE.exists():
        BASELINE.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        if not UPDATE:
            pytest.fail(f"Wrote {BASELINE.name}; review it and commit it.")
        return
    was = json.loads(BASELINE.read_text(encoding="utf-8"))
    if was["algorithm_version"] != ALGORITHM_VERSION:
        pytest.fail(
            f"ALGORITHM_VERSION is {ALGORITHM_VERSION}, the baseline is for "
            f"{was['algorithm_version']}: rewrite it with ICTDESIGN_UPDATE_ROUTING=1."
        )
    for size, counts in now["halls"].items():
        old = was["halls"][size]
        for k in ("route_settled", "assign_settled"):
            assert counts[k] <= old[k], (
                f"{size} cabinets: {k} rose from {old[k]} to {counts[k]}; if that is meant, "
                "rewrite the baseline with ICTDESIGN_UPDATE_ROUTING=1."
            )
        same = {k: v for k, v in counts.items() if not k.endswith("_settled")}
        assert same == {k: v for k, v in old.items() if not k.endswith("_settled")}, (
            f"{size} cabinets: routes changed while ALGORITHM_VERSION stayed {ALGORITHM_VERSION}"
        )


def test_the_counts_are_the_same_under_every_hash_seed():
    code = ("import json; from ictdesign.routing.bench import measure; "
            "print(json.dumps(measure(4, 10, cables=50).counts(), sort_keys=True))")  # fmt: skip
    seen = set()
    for seed in ("0", "1", "4242"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                             text=True, check=True)  # fmt: skip
        seen.add(out.stdout)
    assert len(seen) == 1


def test_counting_nests_and_counts_every_search():
    from ictdesign.routing import build, shortest
    from ictdesign.routing.catalog import hall
    from ictdesign.routing.core import counting

    g = build(hall(1, 4))
    with counting() as outer:
        shortest(g, "rack:R000", "rack:R003")
        with counting() as inner:
            shortest(g, "rack:R000", "rack:R001")
        assert inner[0] > 0
    assert outer[0] > inner[0]
    with counting() as alone:
        shortest(g, "rack:R000", "rack:R003")
    assert outer[0] == alone[0] + inner[0]


def test_reviews_round_trip_and_refuse_unknown_reasons(tmp_path):
    from ictdesign.errors import ICTDesignError
    from ictdesign.routing import build, explain
    from ictdesign.routing.catalog import hall
    from ictdesign.routing.review import Review, log, read, review, summary

    g = build(hall(1, 3))
    said = explain(g, "rack:R000", "rack:R002", alternatives=1)
    path = tmp_path / "log.jsonl"
    ok = review(said, "approve", "as_designed", reviewer="EL", at="2026-12-16T01:00:00Z")
    no = review(said, "reject", "fill", reviewer="KB", at="2026-12-16T01:05:00Z", note="full")
    log(path, ok)
    log(path, no)
    assert read(path) == [ok, no]
    assert read(path)[0].narrative["stamp"] == said.route.stamp
    assert summary([ok, no, no]) == {"approve": {"as_designed": 1}, "reject": {"fill": 2}}
    with pytest.raises(ICTDesignError):
        Review("x", "approve", "because", "EL", "now")
    with pytest.raises(ICTDesignError):
        Review("x", "maybe", "fill", "EL", "now")
    with pytest.raises(ICTDesignError):
        Review("x", "approve", "fill", "", "now")
