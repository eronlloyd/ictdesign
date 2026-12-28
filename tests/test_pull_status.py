"""The status of the sections of conduit between pull points, and the styles that read it."""

from dataclasses import replace

import pytest

from ictdesign.draw.styles import apply_style
from ictdesign.ifc import ifc_model
from ictdesign.ifc.model import element_record, surface
from ictdesign.pathways import systems
from ictdesign.pathways.components import components
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.drops import PullBox, pull_runs
from ictdesign.pathways.moves import go_over
from ictdesign.pathways.pull_status import pull_data, pull_style, pulls
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect


def hall(service="telecom", box=True):
    duct = Keepout("Duct", rect(3000, 0, 700, 3000), "duct", 2550, 2900)
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3900, keepouts=[duct]))
    way = ((500, 1500), (8000, 1500), (8000, 5500))
    lay.pathways += go_over(
        Pathway("C-3", way, 55.8, 2700, product="conduit:emt-53", service=service), duct
    )
    if box:
        lay.pathway_items.append(PullBox("PB-1", 6500, 1500, "C-3 after Duct"))
    return lay


def test_the_limit_is_the_rules():
    assert [(p.bends_deg, p.status) for p in pulls(hall())] == [(180, "ok"), (90, "ok")]
    (one,) = pulls(hall(box=False))
    assert (one.bends_deg, one.max_bends_deg, one.status) == (270, 180, "too-many-bends")
    (one,) = pulls(hall("power", box=False))
    assert (one.max_bends_deg, one.max_length_m, one.status) == (360, None, "ok")


def test_a_long_straight_section_is_too_long():
    lay = Layout(Floor("Hall", rect(0, 0, 40000, 3000)))
    lay.pathways.append(Pathway("C", ((0, 500), (31000, 500)), 55.8, product="conduit:emt-53"))
    assert [p.status for p in pulls(lay)] == ["too-long"]


@pytest.mark.parametrize("box", [True, False])
def test_the_sections_are_those_of_pull_runs(box):
    lay = hall(box=box)
    ((run, sections),) = pull_runs(lay)
    found = pulls(lay)
    assert [(p.start, p.end, p.length_m, p.bends_deg) for p in found] == sections
    assert {p.run for p in found} == {run}


def test_every_piece_is_in_its_own_section():
    lay = hall()
    parts = components(lay)
    of = pull_data(lay, parts)
    pipes = [c for c in parts if c.carrier == "conduit" and "support" not in c.kind]
    assert pipes and {c.key for c in pipes} == set(of)
    for c in pipes:
        xs = [p[0] for p in c.points]
        ys = [p[1] for p in c.points]
        assert max(xs) <= 6500 or min(xs) >= 6500  # none runs on through the box
        first = max(xs) <= 6500 and max(ys) <= 1500
        assert (of[c.key].end == "PB-1") == first


def test_a_pathway_drawn_the_other_way_keeps_its_stretches():
    lay = hall()
    lay.pathways = [
        replace(w, points=w.points[::-1]) if w.name == "C-3 after Duct" else w for w in lay.pathways
    ]
    of = pull_data(lay, parts := components(lay))
    turn = next(c for c in parts if c.kind == "bend")
    assert (of[turn.key].bends_deg, "PB-1" in (of[turn.key].start, of[turn.key].end)) == (90, True)
    assert sorted(p.bends_deg for p in pulls(lay)) == [90, 180]


def test_a_style_flags_it_on_the_plan_and_in_the_model():
    lay = hall()
    sheet = pull_style(over_deg=90)
    model = ifc_model(lay, detail="fine")
    types = {t.key: t for t in model.types}
    red = plain = 0
    for e in model.elements:
        record = element_record(e, types)
        if "pull_status" not in record:
            continue
        flagged = surface(record, sheet) != surface(record)
        assert flagged == (record["pull_bends_deg"] == "180")
        red, plain = red + flagged, plain + (not flagged)
    assert red and plain
    plan = apply_style(pathway_plan(lay), sheet)
    marked = [i for i in plan.items if str(getattr(i, "style", "")).startswith("pulls")]
    assert marked and all(dict(i.meta.data)["pull_bends_deg"] == "180" for i in marked)
    usual = apply_style(pathway_plan(lay), pull_style())
    assert not [i for i in usual.items if str(getattr(i, "style", "")).startswith("pulls")]


def test_a_system_lists_its_own():
    lay = hall()
    lay.pathways.append(
        Pathway("Other", ((500, 5000), (4000, 5000)), 55.8, product="conduit:emt-53")
    )
    run = systems.create(lay, "Backbone 3", connected_to="C-3")
    assert [(p.start, p.end) for p in run.pulls()] == [
        ("C-3 start", "PB-1"),
        ("PB-1", "C-3 after Duct end"),
    ]


def test_a_layout_of_tray_has_none():
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000)))
    lay.pathways.append(Pathway("T", ((500, 500), (4000, 500)), 300))
    assert pulls(lay) == () and pull_data(lay, components(lay)) == {}


def test_the_bends_of_a_cable():
    from ictdesign.routing import RoutingError, build, shortest
    from ictdesign.routing.catalog import fixture

    f = fixture("G4")
    r = shortest(build(f.layout), f.a, f.b, bend_radius_mm=30)
    assert r.total_bend_deg() == 450 == sum(b.turn_deg for b in r.bends())
    turn = r.bends()[2]
    pts = [p[:2] for p in r.points()]
    before, after = pts[2], pts[-3]
    inside = r.bends(before, after)
    assert turn in inside and r.bends(after, before) == inside
    assert (
        r.total_bend_deg(before, after) + r.total_bend_deg(end=before) + r.total_bend_deg(after)
        == r.total_bend_deg()
    )
    with pytest.raises(RoutingError, match="doesn't pass"):
        r.bends((1e6, 1e6))


def test_a_routed_cable_judges_its_bends_and_marks_the_tight_ones():
    from ictdesign.cabling.cables import CableLine
    from ictdesign.draw import Drawing
    from ictdesign.pathways.bends import TIGHT, mark
    from ictdesign.pathways.routing import Cable, RoutingError, route_cables
    from ictdesign.routing.catalog import fixture

    f = fixture("G4")
    a, b = 0, 1
    lines = {
        "plain": CableLine.custom(14.0, 1),
        "own": CableLine.custom(14.0, 1, min_bend_radius_mm=140),
    }
    plan = route_cables(f.layout, [Cable(n, a, b, line) for n, line in lines.items()])
    plain, own = plan.cable("plain"), plan.cable("own")
    assert plain.total_bend_deg() == 450
    assert {p.risk for p in plain.bend_points()} == {"unknown"}
    at_ten = [p.risk for p in plain.bend_points(od_multiple=10)]
    assert at_ten == [p.risk for p in own.bend_points()] and at_ten.count("tight") == 2
    assert [p.kind for p in plan.problems if "own" in p.refs].count("bend-radius") == 2
    d = mark(Drawing(), plain.bend_points(od_multiple=10))
    assert sum(getattr(i, "fill", "") == TIGHT for i in d.items) == 2
    with pytest.raises(RoutingError, match="doesn't pass"):
        plain.bend_points((1e6, 1e6))
