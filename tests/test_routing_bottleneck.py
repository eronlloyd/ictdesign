"""Runs proven unable to hold the cables that must pass them (routing.bottleneck, #757)."""

import importlib
import random

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.demand import Bundle, Demand, plan
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type
from tests.test_routing_verify import _two_ways

ASSIGN = importlib.import_module("ictdesign.routing.assign")  # the name is the function's too


def _row(width_mm: float = 101.6) -> Layout:
    """Four cabinets under one straight basket tray 4 in deep."""
    lay = Layout(Floor("Row", rect(0, 0, 12000, 4000), ceiling_mm=3500))
    cab = Rack(rack_type("generic-cabinet-42u-600x1070"))
    for k, x in enumerate((1000, 4000, 7000, 10000), 1):
        lay.place(cab, x, 1000).facility_id = f"A0{k}"
    lay.pathways.append(Pathway("Tray", ((500, 1300), (11500, 1300)), width_mm, depth_mm=101.6,
                                carrier="basket", elevation_mm=2700))  # fmt: skip
    return lay


def _cords(n: int, a="rack:A01", b="rack:A04", count: int = 1, name="C") -> list[Request]:
    return [Request(f"{name}{k:04d}", a, b, CableLine.custom(6.0, count, label="cord"))
            for k in range(n)]  # fmt: skip


def _count(passes: list) -> object:
    """``assign``'s own pass, counted in ``passes``."""
    own = ASSIGN._negotiate

    def negotiate(*a):
        passes.append(1)
        return own(*a)

    return negotiate


def test_one_tray_too_small_is_proven_and_not_negotiated(monkeypatch):
    rounds: list = []
    monkeypatch.setattr(ASSIGN, "_negotiate", _count(rounds))
    lay = _row()
    done = assign(build(lay), lay, _cords(200))
    left = sum(p.route is None for p in done.placed)
    # 6 mm cords are 28.27 mm2 each; 50 % of 4 x 4 in is 5,161 mm2: 182 of them
    [b] = done.bottlenecks
    assert (b.pathways, b.cable, b.need, b.holds, b.short) == (("Tray",), "cord", 200, 182, 18)
    assert left == 18 and rounds == []


def test_a_bundle_fills_a_run_only_in_whole_bundles(monkeypatch):
    rounds: list = []
    monkeypatch.setattr(ASSIGN, "_negotiate", _count(rounds))
    lay = _row()
    done = assign(build(lay), lay, _cords(5, count=50))  # three bundles of 50 fit, not 182 cords
    assert sum(p.route is None for p in done.placed) == 2
    assert [(b.need, b.holds) for b in done.bottlenecks] == [(250, 182)] and rounds == []


def test_cables_that_all_fit_have_no_bottleneck():
    lay = _row()
    assert assign(build(lay), lay, _cords(100)).bottlenecks == ()


def test_cables_over_different_stretches_are_not_added_up():
    # A01-A02 and A03-A04 share no stretch between cabinets, but a run's fill counts every cable
    # in it, so all of them need the one run: the engine counts runs, and so does the proof
    lay = _row()
    reqs = _cords(120, "rack:A01", "rack:A02") + _cords(120, "rack:A03", "rack:A04", name="D")
    done = assign(build(lay), lay, reqs)
    left = sum(p.route is None for p in done.placed)
    assert sum(b.short for b in done.bottlenecks) == left


def test_two_ways_round_are_counted_together():
    lay = _two_ways(101.6)
    done = assign(build(lay), lay, _cords(1200, "rack:A01", "rack:A02"), iterations=0)
    [b] = done.bottlenecks
    left = sum(p.route is None for p in done.placed)
    assert len(b.keys) == 2 and b.need == 1200 and b.short == left > 0


@pytest.mark.parametrize("seed", range(8))
def test_never_more_than_the_exact_model_leaves_out(seed):
    pytest.importorskip("ortools", reason="the exact extra (OR-Tools) is not installed")
    from ictdesign.routing.exact import solve

    rng = random.Random(seed)
    lay = _two_ways(rng.choice((101.6, 152.4)))
    g = build(lay)
    racks = sorted(g.racks)
    reqs = []
    for k in range(10):
        a, b = rng.sample(racks, 2)
        line = CableLine.custom(rng.choice((6.0, 9.0)), rng.choice((20, 40, 60)))
        reqs.append(Request(f"R{k}", a, b, line))
    done = assign(g, lay, reqs, congestion_factor=0)
    exact = solve(g, lay, reqs, max_deterministic_s=10)
    left = sum(p.request.cable.count for p in exact.assignment.placed if p.route is None)
    assert sum(b.short for b in done.bottlenecks) <= left


def test_a_plan_splits_only_what_can_still_find_room():
    lay = _row()
    part = "mpo12-smf"
    need = Demand((Bundle("rack:A01", "rack:A04", part, 700, ("x",), None),
                   Bundle("rack:A02", "rack:A04", part, 700, ("y",), None),
                   Bundle("rack:A03", "rack:A04", part, 700, ("z",), None)), ())  # fmt: skip
    got = plan(build(lay), lay, need, splits=12)
    left = sum(n for _, n, _ in got.unplaced)
    [b] = got.assignment.bottlenecks
    assert left == b.short  # every cord the tray holds is in
    assert len(got.assignment.placed) <= 3 + got.split  # one more piece a round, not all doubled
