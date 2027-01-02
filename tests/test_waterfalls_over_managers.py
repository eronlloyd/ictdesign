"""Waterfalls land over a rack's vertical cable managers, and cables are routed into them (#761)."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.components import check_waterfalls, components
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.routing import build, shortest
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.fitting_fill import fitting_fills
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type, with_managers

BARE = rack_type("generic-cabinet-42u-600x1070")


def row(kind, *, facing="south", tray_y=1535.0):
    """Two cabinets, 1000 to 1600 and 4000 to 4600 across and 1000 to 2070 deep, under a tray."""
    lay = Layout(Floor("Room", rect(0, 0, 8000, 5000), ceiling_mm=4000))
    for name, x in (("A1", 1000), ("A2", 4000)):
        lay.place(Rack(kind, name=name), x, 1000, facing=facing)
    lay.pathways.append(
        Pathway("Row", ((500, tray_y), (7500, tray_y)), 609.6, 2700, depth_mm=152.4,
                carrier="basket"))  # fmt: skip
    return lay


def falls(lay, rack="A1"):
    return [c for c in components(lay) if c.kind == "waterfall" and c.mount == f"rack:{rack}"]


def test_a_waterfall_lands_over_each_manager():
    lay = row(with_managers(BARE, 100, 200, inset_mm=50))
    left, right = falls(lay)
    # each over its own manager: 1000 to 1100 and 1500 to 1600
    assert (left.points[0][0], right.points[0][0]) == (1050, 1550)
    assert left.width_mm == right.width_mm == 100
    assert left.points[0][1] == pytest.approx(1535 + 304.8)  # the tray's front edge
    assert left.key == "waterfall:A1:Row/front left manager"
    assert check_waterfalls(lay) == []  # the lip is 130 mm behind the face, and over the managers
    assert [p.kind for p in check_waterfalls(row(BARE))] == ["waterfall-front"] * 2


def test_a_narrow_managers_waterfall_stays_over_its_own_rack():
    left, right = falls(row(with_managers(BARE, 58.7, 200, inset_mm=50)))
    assert left.width_mm == 100  # the narrowest waterfall there is
    assert (left.points[0][0], right.points[0][0]) == (1050, 1550)


def test_managers_outside_the_rack_get_theirs_outside_it():
    lay = row(with_managers(BARE, 150, 200, outside=True, inset_mm=50))
    assert [c.points[0][0] for c in falls(lay)] == [925, 1675]
    graph = build(lay)
    ends = {e.points[-1][0] for e in graph.edges_at("rack:A1") for _ in "x"}
    ends |= {e.points[0][0] for e in graph.edges_at("rack:A1")}
    assert {925, 1675} <= ends  # the cables come down over the managers, not over the rack


@pytest.mark.parametrize(
    "kind",
    [
        with_managers(BARE, 100, 200, face="rear"),  # behind the lip
        with_managers(BARE, 100, 40),  # in front of it
    ],
)
def test_managers_the_tray_does_not_reach_leave_one_waterfall(kind):
    [only] = falls(row(kind))
    assert only.key == "waterfall:A1:Row" and only.points[0][0] == 1300


def test_a_rack_that_faces_the_other_way_has_its_left_on_the_other_side():
    left, right = falls(row(with_managers(BARE, 100, 200, inset_mm=50), facing="north"))
    assert (left.points[0][0], right.points[0][0]) == (1550, 1050)


def test_routes_end_at_the_nearer_manager():
    lay = row(with_managers(BARE, 100, 200, inset_mm=50))
    r = shortest(build(lay), "rack:A1", "rack:A2")
    lips = [n for e in r.edges for n in (e.a, e.b) if n.endswith("/lip")]
    assert {n.rpartition("/")[0].rpartition("/")[0] for n in lips} == {
        "rack:A1@Row/front right manager",
        "rack:A2@Row/front left manager",
    }
    bare = shortest(build(row(BARE)), "rack:A1", "rack:A2")
    assert r.length_mm == bare.length_mm - 500  # 250 mm less at each rack


def test_a_racks_waterfalls_share_its_cables_evenly():
    """Two over their managers carry half the cables each. With the same width, they would lie
    half as deep as over one."""
    cords = CableLine.custom(3.0, 1000)
    lay = row(with_managers(BARE, 100, 200, inset_mm=50))
    done = assign(build(lay), lay, [Request("C", "rack:A1", "rack:A2", cords)])
    two = [f for f in fitting_fills(done, lay) if f.kind == "waterfall"]
    assert len(two) == 4 and len({f.depth_mm for f in two}) == 1
    bare = row(BARE)
    done = assign(build(bare), bare, [Request("C", "rack:A1", "rack:A2", cords)])
    one = [f for f in fitting_fills(done, bare) if f.kind == "waterfall"]
    assert [c.width_mm for c in falls(bare)] == [300]
    assert two[0].depth_mm / 2 * 100 == pytest.approx(one[0].depth_mm / 2 * 300 / 2, rel=0.01)


def test_a_cable_lists_the_waterfalls_over_its_racks_managers():
    lay = row(with_managers(BARE, 100, 200, inset_mm=50))
    plan = route_cables(lay, [Cable("C1", "A1", "A2", CableLine.of("cat6a", 24))])
    assert plan.cable("C1").waterfalls == tuple(
        f"waterfall:{rack}:Row/front {side} manager"
        for rack in ("A1", "A2")
        for side in ("left", "right")
    )
