"""How full the cables leave the fittings and waterfalls they pass (routing.fitting_fill)."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.fitting_fill import check, fitting_fills
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type


def _hall(trays, racks, **tray):
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000), ceiling_mm=3500))
    for name, pts, width in trays:
        lay.pathways.append(Pathway(name, pts, width, 2700, depth_mm=100, **tray))
    for name, x, y in racks:
        cab = Rack(rack_type("generic-cabinet-42u-600x1070"))
        lay.place(cab, x, y).facility_id = name
    return lay


def _done(lay, *wanted):
    lines = [Request(f"{a}-{b}", f"rack:{a}", f"rack:{b}", CableLine("trunk", 10, n))
             for a, b, n in wanted]  # fmt: skip
    done = assign(build(lay), lay, lines)
    assert all(p.route for p in done.placed)
    return done


_EAST = ("East", ((500, 4500), (8500, 4500)), 300)
_SOUTH = ("South", ((4500, 500), (4500, 8500)), 300)
_CROSS = [("W", 700, 4000), ("E", 7700, 4000), ("N", 4200, 700), ("S", 4200, 7200)]


def _kind(fills, kind):
    return [f for f in fills if f.kind == kind]


def test_a_bend_is_as_full_as_its_runs():
    lay = _hall([("L", ((500, 1000), (7000, 1000), (7000, 8000)), 300)],
                [("A", 700, 500), ("B", 6700, 7000)])  # fmt: skip
    done = _done(lay, ("A", "B", 100))
    (bend,) = _kind(fitting_fills(done, lay), "bend")
    # 100 cables of 10 mm: 100 x 78.54 mm2 over 300 x 100 mm
    assert bend.fill_pct == pytest.approx(26.18, abs=0.01)
    assert {f.fill_pct for f in done.fills} == {bend.fill_pct}
    assert not check(done, lay)


def test_a_cross_adds_the_ways_that_pass_over_each_other():
    lay = _hall([_EAST, _SOUTH], _CROSS)
    done = _done(lay, ("W", "E", 150), ("N", "S", 120))
    (cross,) = _kind(fitting_fills(done, lay), "cross")
    assert cross.fill_pct == pytest.approx(270 * 78.54 / 30_000 * 100, abs=0.01)
    assert cross.cables == ("N-S", "W-E") or cross.cables == ("W-E", "N-S")
    assert cross.over and all(f.fill_pct <= f.limit_pct for f in done.fills)
    (p,) = check(done, lay)
    assert (p.kind, p.warning, p.refs) == ("fitting-fill", True, (cross.key, "East", "South"))
    assert "70.7 % full, over its 50 % limit" in p.message
    assert not check(done, lay, fill_limit_pct=80)


def test_ways_that_part_at_a_tee_share_only_the_mouth_they_share():
    tee = ("South", ((4500, 4500), (4500, 8500)), 300)
    lay = _hall([_EAST, tee], [_CROSS[0], _CROSS[1], _CROSS[3]])
    done = _done(lay, ("W", "E", 90), ("W", "S", 60))
    (t,) = _kind(fitting_fills(done, lay), "tee")
    fullest = max(f.fill_pct for f in done.fills)
    assert t.fill_pct == pytest.approx(fullest, abs=0.01)  # both pass the west mouth, none else
    assert not t.over


def test_a_riser_is_measured_as_a_run():
    lay = _hall([("High", ((500, 1000), (4500, 1000)), 300)], [("A", 700, 500), ("B", 7200, 500)])
    lay.pathways.append(Pathway("Low", ((4500, 1000), (8500, 1000)), 300, 2400, depth_mm=100))
    done = _done(lay, ("A", "B", 100))
    (riser,) = _kind(fitting_fills(done, lay), "riser")
    assert riser.fill_pct == pytest.approx(26.18, abs=0.01)
    assert riser.depth_mm is None


def test_a_waterfall_is_measured_by_how_deep_its_cables_pile():
    lay = _hall([_EAST], _CROSS[:2])
    done = _done(lay, ("W", "E", 150))
    falls = _kind(fitting_fills(done, lay), "waterfall")
    assert len(falls) == 2
    for f in falls:
        assert f.fill_pct is None and f.limit_pct is None and f.cables == ("W-E",)
        # 150 x 78.54 mm2 at 60% packing over a 300 mm lip
        assert f.depth_mm == pytest.approx(65.4, abs=0.1) and not f.over


def test_conduits_have_no_fitting_fill():
    lay = _hall([("C", ((500, 1000), (7000, 1000), (7000, 8000)), 103)],
                [("A", 700, 500), ("B", 6700, 7000)], carrier="conduit")  # fmt: skip
    done = assign(build(lay), lay, [Request("x", "rack:A", "rack:B", CableLine("t", 10, 2))])
    assert not [f for f in fitting_fills(done, lay) if f.kind != "waterfall"]
