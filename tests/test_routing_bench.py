"""The routing benchmarks' work, pinned (#605, R14).

The two smallest halls of ``routing.bench.SIZES`` (40 and 160 cabinets) are measured in
states settled and edges relaxed, which do not depend on the machine, and kept in
``tests/contracts/routing_bench.json``. A change that makes a search settle more states fails
here: it is slower everywhere, whatever the timings say. One that settles fewer passes, and
locks the gain in with

    ICTDESIGN_UPDATE_ROUTING=1 uv run pytest tests/test_routing_bench.py

The routes themselves (lengths, cables placed, the stamp) must not change while
``ALGORITHM_VERSION`` stays the same, as with the goldens. Timings for every size come from
``scripts/bench_routing.py`` and the nightly Routing benchmarks workflow.

Row P1 of the catalog (#604), 800 cabinets and 1,000 cables, takes minutes, so it runs in that
workflow and on request. Its budget is kept in ``tests/contracts/routing_p1.json``:

    ICTDESIGN_ROUTING_P1=1 uv run pytest tests/test_routing_bench.py -k p1
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ictdesign.routing import ALGORITHM_VERSION
from ictdesign.routing.bench import P1, SIZES, measure

BASELINE = Path(__file__).parent / "contracts" / "routing_bench.json"
UPDATE = os.environ.get("ICTDESIGN_UPDATE_ROUTING") == "1"
PINNED = SIZES[:2]
BUDGET = BASELINE.with_name("routing_p1.json")
WORK = ("route_settled", "route_relaxed", "assign_settled", "assign_relaxed")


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
        for k in WORK:
            assert counts[k] <= old[k], (
                f"{size} cabinets: {k} rose from {old[k]} to {counts[k]}; if that is meant, "
                "rewrite the baseline with ICTDESIGN_UPDATE_ROUTING=1."
            )
        same = {k: v for k, v in counts.items() if k not in WORK}
        assert same == {k: v for k, v in old.items() if k not in WORK}, (
            f"{size} cabinets: routes changed while ALGORITHM_VERSION stayed {ALGORITHM_VERSION}"
        )


@pytest.mark.skipif(os.environ.get("ICTDESIGN_ROUTING_P1") != "1",
                    reason="takes minutes; set ICTDESIGN_ROUTING_P1=1")  # fmt: skip
def test_p1_a_thousand_cables_in_800_cabinets_stay_within_their_budget():
    rows, per, cables = P1
    now = {"algorithm_version": ALGORITHM_VERSION, **measure(rows, per, cables=cables).counts()}
    if UPDATE:
        BUDGET.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return
    was = json.loads(BUDGET.read_text(encoding="utf-8"))
    over = {k: (was[k], now[k]) for k in WORK if now[k] > was[k]}
    assert not over, f"over budget (recorded, now): {over}"
    assert {k: v for k, v in now.items() if k not in WORK} == {
        k: v for k, v in was.items() if k not in WORK
    }


def test_p1_has_a_recorded_budget_for_this_algorithm():
    was = json.loads(BUDGET.read_text(encoding="utf-8"))
    assert (was["rows"], was["per"], was["cables"]) == P1
    assert was["algorithm_version"] == ALGORITHM_VERSION, (
        "rewrite the budget with ICTDESIGN_UPDATE_ROUTING=1 ICTDESIGN_ROUTING_P1=1"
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
        assert inner[0] > 0 and inner[1] > 0
    assert outer[0] > inner[0] and outer[1] > inner[1]
    with counting() as alone:
        shortest(g, "rack:R000", "rack:R003")
    assert outer == [alone[0] + inner[0], alone[1] + inner[1]]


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
