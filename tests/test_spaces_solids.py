"""A layout as solids (spaces.solids, #225): every kind, in the 3D frame, racks turned right
for all four facings, and Topologic cells built on them."""

import doctest

import pytest

from ictdesign.spaces import solids as solids_module
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, RackGroup, Space, rect
from ictdesign.spaces.hall import Containment
from ictdesign.spaces.racks import Rack, rack_height, rack_type
from ictdesign.spaces.solids import corners, solids

CABINET = "generic-cabinet-42u-600x1070"


def test_doctests():
    assert doctest.testmod(solids_module).failed == 0


@pytest.mark.parametrize("facing", ["north", "south", "east", "west"])
def test_rack_boxes_cover_their_footprint_for_every_facing(facing):
    lay = Layout(Floor("TR", rect(0, 0, 6000, 6000), elevation_mm=3000))
    p = lay.place(Rack(rack_type(CABINET), name="A01"), 1000, 2000, facing=facing)
    (s,) = solids(lay)
    x0, y0, x1, y1 = p.box_mm
    lo, hi = s.bounds
    assert (lo, hi) == ((x0, -y1, 3000.0), (x1, -y0, 5000.0))  # y north, z from the datum
    assert s.size == (600.0, 1070.0, rack_height(p.rack.rack_type).mm)
    # its origin is the front-left corner, and its right runs along the front
    front = {"south": y1, "north": y0, "east": x1, "west": x0}[facing]
    axis = 1 if facing in ("north", "south") else 0
    sign = -1 if axis == 1 else 1
    assert s.origin[axis] == sign * front
    bottom = corners(s)[:4]
    assert bottom[0] == s.origin and bottom[1][axis] == sign * front  # the front-right corner


def test_every_kind_of_solid():
    fl = Floor("DH", rect(0, 0, 12000, 9000), ceiling_mm=4000, elevation_mm=500,
               keepouts=[Keepout("Duct", rect(0, 0, 1000, 500), "duct", 3000, 3600)])  # fmt: skip
    lay = Layout(fl)
    sp = Space("computer-room", "CR", rect(0, 0, 12000, 9000), ceiling_mm=3800)
    lay.spaces.append(sp)
    a, b = RackGroup("a", "Row A"), RackGroup("b", "Row B")
    lay.row([Rack(rack_type(CABINET)) for _ in range(3)], (2000, 2000), facing="south", group=a)
    lay.row([Rack(rack_type(CABINET)) for _ in range(3)], (2000, 4270), facing="north", group=b)
    lay.pathways.append(Pathway("Tray", ((1000, 3170), (5000, 3170), (5000, 8000)),
                                elevation_mm=2700, width_mm=600))  # fmt: skip
    lay.containment.append(Containment("a", "b", "cold"))
    out = solids(lay)
    assert [s.kind for s in out] == ["space", "keepout"] + ["rack"] * 6 + ["pathway"] * 2 + [
        "containment"
    ]
    space, duct = out[0], out[1]
    assert (space.z0, space.z1) == (500.0, 4300.0)  # its own ceiling, from the datum
    assert (duct.z0, duct.z1) == (3500.0, 4100.0)
    run1, run2 = out[8], out[9]
    assert run1.start == (1000.0, -3170.0, 3200.0) and run1.size == (4000.0, 600.0, 100.0)
    assert run2.rotation_deg == 270.0  # south, down the page
    cold = out[10]
    assert cold.z1 == 500.0 + 2000.0 and cold.outline[0] == (2000.0, -3070.0)
    assert len({s.key for s in out}) == len(out)


def test_topologic_cells_sit_in_the_3d_frame():
    from ictdesign.planning.graphs import topologic_cells

    from .test_planning_graphs import fit_layout, plan

    f = fit_layout(plan())
    cells = topologic_cells(f)
    rack = next(c for c in cells if c["dictionary"]["kind"] == "rack")
    p = f.layout.racks[0]
    assert rack["origin"][1] == pytest.approx(-p.box_mm[3] / 1000)  # no longer mirrored
