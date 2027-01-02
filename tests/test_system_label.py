"""One label on a whole pathway system or a whole cable (#1220)."""

from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.label_rules import LabelRule, label
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view, projection
from ictdesign.pathways import systems as ps
from ictdesign.pathways.bends import COLOR, TIGHT, BendError
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.drops import PullBox
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.spaces.attributes import attributes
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


def test_a_rule_labels_a_system_and_says_how():
    lay, run = _run()
    rule = LabelRule("run", "name || ' ' || total_bend_deg || '° ' || pull_status", repeat=2000)
    plan = pathway_plan(lay)
    added = run.label(pathway_plan(lay), rule).items[len(plan.items) :]
    said = [t.text for t in added if isinstance(t, Text)]
    assert said == ["Backbone 270° too-many-bends"] * len(said) and len(said) > 1
    once = run.label(pathway_plan(lay), replace(rule, repeat=None))
    assert len([t for t in once.items if isinstance(t, Text) and t.text in said]) == 1


def test_a_system_that_branches_has_no_bends_to_say_by_rule():
    lay, run = _run()
    lay.pathways.append(Pathway("C-2", ((2000, 1000), (2000, 4000)), 55.8, 2700,
                                product="conduit:emt-53"))  # fmt: skip
    run.add("C-2")
    rule = LabelRule("run", "name || ' ' || coalesce(total_bend_deg, 'branches')")
    assert run.label(pathway_plan(lay), rule).items[-1].text == "Backbone branches"


def test_the_plan_labels_every_system_by_one_rule():
    lay, _ = _run()
    table = attributes(lay)
    assert table["pathway:C-1"]["total_bend_deg"] == 270
    assert table["pathway:C-1:1"]["system_length_m"] == 10.5
    rule = LabelRule("system", "system || ': ' || system_bend_deg || '°'", per="system")
    texts = [t.text for t in label(pathway_plan(lay), [rule], table).items if isinstance(t, Text)]
    assert texts.count("Backbone: 270°") == 1


def test_a_rule_labels_a_cable_on_a_plan_and_in_3d():
    room = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    room.place(Rack(cabinet, name="A1"), 1800, 1330)
    room.place(Rack(cabinet, name="B1"), 7200, 4800)
    room.pathways.append(Pathway("Tray", ((1200, 1865), (7000, 1865), (7000, 5600)), 304.8,
                                 product="generic:ladder-12x4"))  # fmt: skip
    cable = route_cables(room, [Cable("OSP", "A1", "B1", CableLine.custom(14.0, 1))]).cable("OSP")
    rule = LabelRule("cable", "name || ' ' || bend_risk || ' ' || total_bend_deg")
    assert cable.label(pathway_plan(room), rule).items[-1].text == "OSP unknown 450"
    view = model_view(ifc_model(room), labels=False)
    there = cable.label(view, rule, project=projection(plan=True))
    assert there.items[-1].text == "OSP unknown 450"
