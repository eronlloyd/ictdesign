"""Rules per cable, facts on the layout (R9 of #605): each request's own listing and
segregation class, barriers and plenums read from the layout, rule rows that say whether
they were validated, and every data row a route reads in its stamp."""

import dataclasses

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import Request, Rules, assign, build
from ictdesign.routing import graph as graph_module
from ictdesign.routing.catalog import fixture
from ictdesign.routing.rules import rule_rows, unvalidated
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type


def pathways(route):
    return sorted({e.pathway for e in route.edges if e.pathway})


def test_each_cable_is_judged_by_its_own_listing():
    f = fixture("S7")  # a plenum over the north side of a loop
    lay = f.layout
    lay.plenums.append(f.rules["plenums"][0])  # the plenum as a fact of the layout
    g = build(lay)
    reqs = [Request("Plenum rated", f.a, f.b, CableLine.of("cat6a", 1), listing="cmp"),
            Request("Riser rated", f.a, f.b, CableLine.of("cat6a", 1), listing="cmr")]  # fmt: skip
    a = assign(g, lay, reqs)
    cmp_, cmr = a.route("Plenum rated"), a.route("Riser rated")
    assert "North" in pathways(cmp_)  # the short way, through the plenum
    assert "North" not in pathways(cmr)  # round it
    assert cmp_.cost.length_mm < cmr.cost.length_mm


def test_barriers_and_plenums_come_from_the_layout():
    from ictdesign.pathways.drops import Sleeve
    from ictdesign.pathways.firestop import RatedBarrier

    f = fixture("S7")
    lay = f.layout
    assert Rules(lay).plenums == ()
    lay.plenums.append(f.rules["plenums"][0])
    assert Rules(lay).plenums == (f.rules["plenums"][0],)
    lay.barriers.append(RatedBarrier("Wall W1", ((4000, 0), (4000, 4000)), 2.0))
    lay.pathway_items.append(Sleeve("S-1", 4000, 735, diameter_mm=103.0))
    (wall,) = Rules(lay).barriers
    assert (wall.name, wall.rating_h, wall.sleeves) == ("Wall W1", 2.0, ((4000, 735),))
    given = Rules(lay, barriers=(), plenums=())
    assert given.barriers == (wall,)  # empty means "the layout's"


def two_trays(divider=False):
    lay = Layout(Floor("Room", rect(0, 0, 12000, 6000), ceiling_mm=3600))
    cab = rack_type("generic-cabinet-42u-600x1070")
    for name, x in (("A", 1200), ("B", 10200)):
        lay.place(Rack(cab, name=name), x, 1465)
    lay.pathways += [Pathway("Front", ((500, 1750), (11500, 1750)), 304.8, 2400,
                             product="generic:ladder-12x4", divider=divider),
                     Pathway("Back", ((500, 2250), (11500, 2250)), 304.8, 2400,
                             product="generic:ladder-12x4", divider=divider)]  # fmt: skip
    return lay


def test_segregation_classes_keep_to_their_own_tray():
    lay = two_trays()
    g = build(lay)
    line = CableLine.of("cat6a", 1)
    reqs = [Request("Security 1", "rack:A", "rack:B", line, segregation="security"),
            Request("Security 2", "rack:A", "rack:B", line, segregation="security"),
            Request("Data 1", "rack:A", "rack:B", line, segregation="data"),
            Request("Unclassed", "rack:A", "rack:B", line)]  # fmt: skip
    a = assign(g, lay, reqs)
    sec = {tuple(pathways(a.route(n))) for n in ("Security 1", "Security 2")}
    data = tuple(pathways(a.route("Data 1")))
    assert len(sec) == 1 and data not in sec  # each class on its own tray
    assert a.route("Unclassed") is not None  # a cable with no class goes anywhere


def test_a_divider_lets_two_classes_share():
    lay = two_trays(divider=True)
    g = build(lay)
    line = CableLine.of("cat6a", 1)
    reqs = [Request("Security", "rack:A", "rack:B", line, segregation="security"),
            Request("Data", "rack:A", "rack:B", line, segregation="data")]  # fmt: skip
    a = assign(g, lay, reqs, congestion_factor=0)  # nothing to spread them apart
    assert pathways(a.route("Security")) == pathways(a.route("Data"))


def test_a_third_class_with_no_tray_left_names_segregation():
    lay = two_trays()
    g = build(lay)
    line = CableLine.of("cat6a", 1)
    reqs = [Request(c, "rack:A", "rack:B", line, segregation=c) for c in ("a", "b", "c")]
    a = assign(g, lay, reqs)
    (left,) = [p for p in a.placed if p.route is None]
    assert left.conflict == ("segregation",)


@pytest.mark.skipif(not __import__("importlib.util").util.find_spec("ortools"),
                    reason="the exact extra is not installed")  # fmt: skip
def test_the_exact_model_keeps_segregation_too():
    from ictdesign.routing.exact import solve

    lay = two_trays()
    g = build(lay)
    line = CableLine.of("cat6a", 1)
    reqs = [Request(c, "rack:A", "rack:B", line, segregation=c) for c in ("a", "b", "c")]
    x = solve(g, lay, reqs)
    assert sum(p.route is not None for p in x.assignment.placed) == 2


def test_rule_rows_name_their_edition_and_validation():
    rows = rule_rows()
    assert all(r["edition"] and "validated_by" in r for r in rows.values())
    assert unvalidated() == [s for s, r in rows.items() if not r["validated_by"]]
    assert "segregation" in rows and rows["segregation"]["kind"] == "hard"


def test_data_rows_are_in_every_stamp(monkeypatch):
    f = fixture("G1")
    before = build(f.layout).stamp
    graph_module.data_stamp.cache_clear()
    monkeypatch.setattr(graph_module, "data_stamp", lambda: "a changed row")
    assert build(f.layout).stamp != before
    assert "bend_radius" in graph_module.DATA_FILES and "routing_rules" in graph_module.DATA_FILES


def test_layout_facts_are_in_the_inputs():
    from ictdesign.routing.rules import Plenum

    f = fixture("G1")
    before = graph_module.inputs(f.layout)
    lay = dataclasses.replace(f.layout, plenums=[Plenum("P", rect(0, 0, 100, 100), 0, 10)])
    assert graph_module.inputs(lay) != before
