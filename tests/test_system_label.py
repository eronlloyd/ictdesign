"""One label on a whole pathway system or a whole cable (#1220)."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.pathways import systems as ps
from ictdesign.pathways.bends import COLOR, TIGHT, BendError
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.drops import PullBox
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

ZIGZAG = ((500, 1000), (4000, 1000), (4000, 3000), (7000, 3000), (7000, 5000))


def _run():
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)))
    lay.pathways.append(Pathway("C-1", ZIGZAG, 55.8, 2700, product="conduit:emt-53"))
    return lay, ps.create(lay, "Backbone", ["C-1"])


def _said(drawing):
    text = drawing.items[-1]
    assert isinstance(text, Text)
    return text.text, drawing.items[-2].fill


def test_the_total_is_the_label():
    lay, run = _run()
    assert _said(run.label(pathway_plan(lay))) == ("Backbone: 270°", TIGHT)


def test_it_is_not_red_once_a_pull_box_brings_every_section_under_the_limit():
    lay, run = _run()
    lay.pathway_items.append(PullBox("PB-1", 5500, 3000, "C-1"))
    assert _said(run.label(pathway_plan(lay))) == ("Backbone: 270°", COLOR)


def test_your_own_text():
    lay, run = _run()
    plan = run.label(pathway_plan(lay), "{bends} bends over {length_m:.1f} m")
    assert _said(plan)[0] == "3 bends over 10.5 m"
    with pytest.raises(ps.SystemError, match="can't say 'weight'"):
        run.label(plan, "{weight}")


def test_a_system_that_branches_can_be_labeled_with_anything_but_its_bends():
    lay, run = _run()
    lay.pathways.append(Pathway("C-2", ((2000, 1000), (2000, 4000)), 55.8, 2700,
                                product="conduit:emt-53"))  # fmt: skip
    run.add("C-2")
    with pytest.raises(BendError, match="branches"):
        run.label(pathway_plan(lay))
    assert _said(run.label(pathway_plan(lay), "{name}"))[0] == "Backbone"


def test_the_label_stays_in_the_view():
    _, run = _run()
    d = run.label(Drawing(view=(3500, 500, 4000, 5000), units="mm"))
    box = d.items[-2]
    assert isinstance(box, Rect)
    assert box.x >= 3500 and box.x + box.w <= 7500


def test_a_cable_is_red_when_a_bend_is_too_tight_for_it():
    room = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    room.place(Rack(cabinet, name="A1"), 1800, 1330)
    room.place(Rack(cabinet, name="B1"), 7200, 4800)
    room.pathways.append(Pathway("Tray", ((1200, 1865), (7000, 1865), (7000, 5600)), 304.8,
                                 product="generic:ladder-12x4"))  # fmt: skip
    line = CableLine.custom(14.0, 1)
    cable = route_cables(room, [Cable("OSP", "A1", "B1", line)]).cable("OSP")
    assert _said(cable.label(pathway_plan(room))) == ("OSP: 450°", COLOR)
    assert _said(cable.label(pathway_plan(room), od_multiple=10)) == ("OSP: 450°", TIGHT)
