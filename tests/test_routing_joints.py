"""Routing through tray joints: the joints between straight sections are no place for a
cable to turn, however close a rack sits to one (found routing a data hall, #757)."""

import pytest

from ictdesign import routing
from ictdesign.cabling.cables import CableLine
from ictdesign.routing.assign import _count
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")


def _row(start_mm: float, *racks: tuple[str, float]) -> Layout:
    """One 24 x 6 in basket from ``start_mm`` to 14,100 mm over a row of cabinets (name,
    left edge), so its joints, every section from the start, land where ``start_mm`` puts
    them."""
    lay = Layout(Floor("row", rect(0, 0, 16000, 3000), ceiling_mm=4200))
    for name, x in racks:
        lay.place(Rack(CAB, name=name), x, 1000)
    lay.pathways.append(Pathway("T", ((start_mm, 1535), (14100, 1535)), 609.6,
                                depth_mm=152.4, carrier="basket"))  # fmt: skip
    return lay


def _joints(g, pathway: str) -> list[int]:
    return sorted(n.at[0] for n in g.nodes.values() if n.pathway == pathway
                  and n.kind == "joint")  # fmt: skip


@pytest.mark.parametrize("start_mm", [1050.0, 1200.0])
def test_a_joint_at_a_sweeps_start_leaves_no_kink(start_mm):
    # from 1,200 mm a joint falls at 7,194 mm, 1 mm short of where rack A's sweep starts
    # (7,195): the sweep snapped to it once ended 1 mm short of the lip, a square kink
    lay = _row(start_mm, ("A", 7200.0), ("B", 6600.0))
    g = routing.build(lay)
    assert (7194 in _joints(g, "T")) == (start_mm == 1200.0)
    there = routing.shortest(g, "rack:A", "rack:B", bend_radius_mm=30)
    assert there.length_mm < 2600


def test_a_joint_beside_a_rack_doesnt_cut_its_sweep():
    # a joint 4 mm from rack N's center once left the cable coming the other way 4 mm to
    # sweep in: a 4 mm bend no cable keeps
    start = 8404 - 2 * 2997.0  # sections of 2,997 mm
    lay = _row(start, ("N", 8100.0), ("R", 8700.0))
    g = routing.build(lay)
    assert any(abs(j - 8404) <= 1 for j in _joints(g, "T"))
    sweeps = [e for e in g.edges if e.kind == "drop" and e.plane == "plan" and "rack:N@" in e.b]
    assert min(e.radius_mm for e in sweeps) >= 290
    routing.shortest(g, "rack:N", "rack:R", bend_radius_mm=30)


def test_the_cables_in_a_run_are_counted_by_kind():
    lines = [CableLine.of("cat6a", 72), CableLine.of("cat6a", 3), CableLine.of("cat6", 1)]
    got = dict(_count(lines))
    assert got[CableLine.of("cat6a", 1).label, CableLine.of("cat6a", 1).od_mm] == 75
    assert sum(got.values()) == 76
