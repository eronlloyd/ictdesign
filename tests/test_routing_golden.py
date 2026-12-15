"""Golden routes (#604, R4): each catalog fixture's route (its keys, cost, length) and stamps,
kept in ``tests/contracts/routing.json``. A route or stamp that changes while
``routing.ALGORITHM_VERSION`` stays the same fails: either the change is a bug, or it is meant,
and then the version goes up and the goldens are rewritten on purpose:

    ICTDESIGN_UPDATE_ROUTING=1 uv run pytest tests/test_routing_golden.py
"""

import dataclasses
import json
import os
from pathlib import Path

import pytest

from ictdesign.routing import ALGORITHM_VERSION, RoutingError, build, shortest
from ictdesign.routing.assign import assign
from ictdesign.routing.catalog import fixture, ids

GOLDEN = Path(__file__).parent / "contracts" / "routing.json"
UPDATE = os.environ.get("ICTDESIGN_UPDATE_ROUTING") == "1"


def _route(r) -> dict:
    return {"keys": list(r.keys), "cost": list(dataclasses.astuple(r.cost)),
            "length_mm": r.length_mm, "stamp": r.stamp}  # fmt: skip


def results() -> dict:
    """What the engine makes of every fixture of the catalog, as plain data."""
    out: dict = {}
    for i in ids():
        f = fixture(i)
        if f.zones or f.hook_runs:
            h = f.horizontal()
            out[i] = {"stamp": h.stamp, "links": {k.outlet: k.length_mm for k in h.links}}
            continue
        g = build(f.layout)
        rec: dict = {"graph": g.stamp}
        if f.requests:
            a = assign(g, f.layout, f.requests, **f.options)
            rec["stamp"] = a.stamp
            rec["placed"] = {p.request.name: p.route.length_mm if p.route else list(p.conflict)
                             for p in a.placed}  # fmt: skip
        else:
            try:
                rec["route"] = _route(
                    shortest(
                        g, f.a, f.b, slack_mm=f.slack_mm, rules=f.make_rules() if f.rules else None
                    )
                )
            except RoutingError as e:
                rec["error"] = str(e)
        out[i] = rec
    return {"algorithm_version": ALGORITHM_VERSION, "fixtures": out}


def test_routes_match_their_goldens():
    now = results()
    text = json.dumps(now, indent=1, sort_keys=True) + "\n"
    if UPDATE or not GOLDEN.exists():
        GOLDEN.write_text(text, encoding="utf-8")
        if not UPDATE:
            pytest.fail(f"Wrote {GOLDEN.name}; review it and commit it.")
        return
    was = json.loads(GOLDEN.read_text(encoding="utf-8"))
    if was["algorithm_version"] != ALGORITHM_VERSION:
        pytest.fail(
            f"ALGORITHM_VERSION is {ALGORITHM_VERSION}, the goldens are for "
            f"{was['algorithm_version']}: rewrite them with ICTDESIGN_UPDATE_ROUTING=1."
        )
    changed = sorted(k for k in set(was["fixtures"]) | set(now["fixtures"])
                     if was["fixtures"].get(k) != now["fixtures"].get(k))  # fmt: skip
    assert not changed, (
        f"Routes or stamps changed for {', '.join(changed)} while ALGORITHM_VERSION stayed "
        f"{ALGORITHM_VERSION}. If that is meant, raise ALGORITHM_VERSION and rewrite the "
        "goldens with ICTDESIGN_UPDATE_ROUTING=1."
    )


def test_cost_adds_every_part():
    from ictdesign.routing import Cost

    names = [f.name for f in dataclasses.fields(Cost)]
    one = Cost(*range(1, len(names) + 1))
    assert dataclasses.astuple(one + one) == tuple(2 * v for v in range(1, len(names) + 1))
