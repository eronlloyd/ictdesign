"""Blown fiber: microducts for indoors, paths through couplers, their checks, parts and drawings."""

import math
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import FillError
from ictdesign.draw import Circle, Text
from ictdesign.pathways import microtrench
from ictdesign.pathways.blown_fiber import (
    Blown,
    BlownFiberError,
    Join,
    Network,
    Stop,
    Tube,
    bom,
    check,
    hardware,
    path,
    paths,
    schedule,
    spares,
)
from ictdesign.pathways.blown_fiber_views import diagram, section, sections
from ictdesign.pathways.microducts import INDOOR, MICRODUCTS, ROUND, Product, check_jetting
from ictdesign.pathways.tube_shapes import extent, outline, places, tube_look
from ictdesign.routing import build
from ictdesign.routing.search import shortest
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type


def tubes(ways=1, jacket="riser", size="8.5-6"):
    return Product.make("md" if ways == 1 else "fp", ways, microduct=size, jacket=jacket)


YARD = Tube("OSP", tubes(4, "hdpe"), "Building A", "Entrance", 240, space="outdoor")
TRUNK = Tube("T1", tubes(7), "Entrance", "TR-1", 60, space="riser", turns_deg=180)
DROP = Tube("T2", tubes(), "TR-1", "A01", 25)
INTO = Join("Entrance", ("OSP", 1), ("T1", 1), "gas-block")
ON = Join("TR-1", ("T1", 1), ("T2", 1))
F1 = Blown("F-01", 3.9, "Building A", "A01", ("T1", 1), 24)
NET = Network((YARD, TRUNK, DROP), (INTO, ON), (F1,))


def kinds(net):
    return [p.kind for p in check(net)]


def test_an_indoor_tube_cable_carries_its_published_figures():
    spec = tubes(7, "plenum").spec  # 1.06 in, 0.229 lb/ft, 15 and 24 in, 1,057 lb
    assert spec.od_mm == pytest.approx(1.06 * 25.4)
    assert spec.weight_kg_per_m == pytest.approx(0.229 * 0.45359237 / 0.3048)
    assert spec.bend_supported_mm == pytest.approx(15 * 25.4)
    assert spec.bend_unsupported_mm == pytest.approx(24 * 25.4)
    assert spec.swps_n == pytest.approx(1057 * 4.4482216152605)
    assert len(INDOOR) == 27


def test_a_tube_cable_is_a_cable_line_with_the_weight_of_its_fiber():
    line = tubes(7, "plenum").line(3, cable_kg_per_m=0.02)
    assert (line.count, line.od_mm) == (3, pytest.approx(26.924))
    assert line.weight_kg_per_m == pytest.approx(0.229 * 0.45359237 / 0.3048 + 0.02)
    assert line.min_bend_radius_mm == pytest.approx(609.6)
    assert Product.make("md", microduct="10-8").line().weight_kg_per_m is None


@pytest.mark.parametrize("give", [("fp", 5, "riser"), ("flat", 2, "riser"), ("fp", 7, "paper")])
def test_only_tube_cables_on_file_are_offered(give):
    kind, ways, jacket = give
    with pytest.raises(FillError):
        Product.make(kind, ways, microduct="8.5-6", jacket=jacket)


def test_the_trench_module_keeps_the_names_it_had():
    assert microtrench.Product is Product
    assert microtrench.MICRODUCTS is MICRODUCTS
    assert ROUND[(8, "16-12")].od_mm == pytest.approx(2.98 * 25.4)


def test_jetting_goes_by_diameter():
    found = check_jetting(3.9, "8.5-6")
    assert found.ratio == pytest.approx(0.65)
    assert [check_jetting(d, "8.5-6").status for d in (2.0, 3.0, 4.5, 4.6)] == [
        "low", "ok", "ok", "high"]  # fmt: skip
    with pytest.raises(FillError):
        check_jetting(3.9, "9-7")


@pytest.mark.parametrize("start", [("OSP", 1), ("T1", 1), ("T2", 1)])
def test_a_path_is_the_same_from_any_of_its_microducts(start):
    found = path(NET, start)
    assert found.places == ("Building A", "Entrance", "TR-1", "A01")
    assert found.label == "OSP:1 > T1:1 > T2:1"
    assert (found.length_m, found.turns_deg) == (325.0, 180)
    assert found.joins == (INTO, ON)


def test_a_tube_drawn_the_other_way_round_still_joins():
    back = replace(TRUNK, a="TR-1", b="Entrance")
    found = path(Network((YARD, back, DROP), (INTO, ON)), ("OSP", 1))
    assert found.places == ("Building A", "Entrance", "TR-1", "A01")


def test_a_sound_network_has_no_problems_and_counts_its_spares():
    assert check(NET) == []
    assert len(paths(NET)) == 1 + 3 + 6
    assert len(spares(NET)) == 9


def test_a_loop_of_microducts_ends():
    a = Tube("A", tubes(), "X", "Y", 5)
    b = Tube("B", tubes(), "Y", "X", 5)
    ring = Network((a, b), (Join("Y", ("A", 1), ("B", 1)), Join("X", ("B", 1), ("A", 1))))
    assert path(ring, ("A", 1)).ways == (("A", 1), ("B", 1))


def test_each_mistake_is_found():
    assert kinds(replace(NET, joins=(replace(INTO, part="coupler"), ON))) == ["gas-block"]
    assert kinds(replace(NET, joins=(INTO,))) == ["path-broken"]
    assert kinds(replace(NET, cables=(replace(F1, od_mm=5.0),))) == ["jetting-fill"]
    twice = replace(F1, name="F-02", way=("T2", 1))
    assert kinds(replace(NET, cables=(F1, twice))) == ["tube-occupied"]
    again = Join("TR-1", ("T1", 1), ("T3", 1))
    other = Tube("T3", tubes(), "TR-1", "A02", 20)
    assert "tube-joined-twice" in kinds(Network((*NET.tubes, other), (INTO, ON, again)))
    wide = replace(YARD, product=tubes(4, "hdpe", "10-8"))
    assert kinds(replace(NET, tubes=(wide, TRUNK, DROP), cables=())) == ["tube-size"]


def test_the_jacket_goes_by_the_space():
    [p] = check(Network((replace(TRUNK, space="plenum"),)))
    assert p.kind == "tube-jacket"
    assert p.message.endswith("its jacket is riser: use plenum.")
    assert kinds(Network((replace(TRUNK, product=tubes(7, "plenum")),))) == []
    assert kinds(Network((replace(YARD, space="general"),))) == ["tube-jacket"]


def test_a_tight_turn_and_a_long_path_are_found():
    assert kinds(Network((replace(TRUNK, tightest_mm=300),))) == ["tube-bend"]  # 16 in: 406 mm
    assert kinds(Network((replace(TRUNK, tightest_mm=16 * 25.4),))) == []
    long = Network((replace(YARD, length_m=914.4),), (), (Blown("F", 3.9, "Building A", "Entrance",
                                                                 ("OSP", 1)),))  # fmt: skip
    assert check(long) == []  # 3,000 ft
    [p] = check(replace(long, tubes=(replace(YARD, length_m=915),)))
    assert (p.kind, p.severity) == ("blown-length", "warning")


@pytest.mark.parametrize("make", [
    lambda: replace(YARD, length_m=0),
    lambda: replace(YARD, space="attic"),
    lambda: replace(YARD, b="Building A"),
    lambda: replace(YARD, product=Product.make("md", microduct="8.5-6", count=2)),
    lambda: Network((YARD, YARD)),
    lambda: replace(NET, joins=(replace(ON, part="end-cap"),)),
    lambda: replace(NET, joins=(replace(ON, place="Entrance"),)),
    lambda: replace(NET, joins=(replace(ON, b=("T2", 2)),)),
    lambda: replace(NET, cables=(replace(F1, way=("T9", 1)),)),
])  # fmt: skip
def test_what_cannot_be_read_is_refused(make):
    with pytest.raises(BlownFiberError):
        make()


def test_the_schedule_and_parts_count_every_path():
    rows = schedule(NET)
    assert rows[0] == ("OSP:1 > T1:1 > T2:1", "Building A", "A01", 325.0, 180, "F-01", 24)
    assert [r[5] for r in rows[1:]] == ["spare"] * 9
    parts = {slug: (n, unit) for n, unit, slug, _, _ in bom(NET)}
    assert parts["blown-24f-3.9"] == (325, "m")
    assert parts["gas-block-8.5-6"] == parts["coupler-8.5-6"] == (1, "each")
    assert parts["end-cap-8.5-6"] == (18, "each")
    assert parts["fp-riser-7x8.5-6"] == (60, "m")


def test_a_tube_cable_is_measured_along_a_route_through_a_tray():
    lay = Layout(Floor("L1", rect(0, 0, 14000, 6000), ceiling_mm=3900))
    lay.pathways.append(Pathway("T-1", ((500, 1500), (13500, 1500)), 304.8, 2700,
                                product="generic:ladder-12x4"))  # fmt: skip
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    for name, x in (("A01", 2500), ("B01", 11500)):
        lay.place(Rack(cabinet, name=name), x, 965, facing="south")
    route = shortest(build(lay), "rack:A01", "rack:B01")
    tube = Tube.along("T1", tubes(7), route)
    assert (tube.a, tube.b) == ("A01", "B01")
    assert tube.length_m == pytest.approx(route.length_mm / 1000)
    assert tube.turns_deg == sum(t[1] for t in route.turns)
    assert "tube-bend" in kinds(Network((tube,)))  # the drop's radius is far under 406 mm


@pytest.mark.parametrize("ways", [2, 3, 4, 7, 8, 10, 12, 19, 24])
def test_tubes_in_a_section_never_overlap(ways):
    size = {8: "16-12", 10: "22-18"}.get(ways, "8.5-6")
    product = Product.make("fp", ways, microduct=size)
    od = product.size_mm[0]
    at = list(places(product).values())
    assert list(places(product)) == list(range(1, ways + 1))
    assert min(math.dist(a, b) for n, a in enumerate(at) for b in at[:n]) == pytest.approx(
        MICRODUCTS[size].od_mm
    )
    reach = max(math.hypot(x, y) for x, y in outline(product))
    assert 2 * reach == pytest.approx(od, rel=0.025)  # the published diameter


def test_a_section_is_drawn_to_scale_in_its_true_shape():
    d = section(tubes(7, "plenum"), cables={2: 3.9})
    radii = sorted({round(c.r, 2) for c in d.items if isinstance(c, Circle)})
    assert radii == [1.95, 3.0, 4.25, 13.46]  # the cable, the bore, the tube and the published size
    wide, tall = extent(tubes(7, "plenum"))
    assert wide > tall > 24  # a rounded hexagon, not a circle
    numbers = {t.text for t in d.items if isinstance(t, Text)}
    assert {"1", "3", "7"} <= numbers and "2" not in numbers
    with pytest.raises(FillError):
        section(Product.make("flex", 2, microduct="18-14"))


def test_the_diagram_draws_every_path_or_only_the_used_ones():
    words = [t.text for t in diagram(NET).items if isinstance(t, Text)]
    assert "F-01, 325 m" in words and sum(w.startswith("Spare") for w in words) == 9
    used = [t.text for t in diagram(NET, spare=False).items if isinstance(t, Text)]
    assert not any(w.startswith("Spare") for w in used)


def test_tube_cables_are_drawn_side_by_side_at_one_scale():
    small = Product.make("fp", 4, microduct="8.5-6", jacket="riser")
    large = Product.make("fp", 24, microduct="8.5-6", jacket="riser")
    across = [i for i in sections([small, large], columns=2).items
              if getattr(i, "style", "") == "across"]  # fmt: skip
    assert [round(2 * c.r, 1) for c in across] == [23.6, 54.1]
    assert across[1].cx - across[0].cx > (23.6 + 54.1) / 2


@pytest.mark.parametrize("jacket", ["riser", "plenum", "lszh"])
def test_the_microducts_of_an_indoor_tube_cable_are_all_one_color(jacket):
    assert len({tube_look(tubes(7, jacket), n) for n in range(1, 8)}) == 1
    code = [tube_look(tubes(24, "hdpe"), n) for n in range(1, 25)]
    assert len(set(code)) == 24  # outdoors, the color code, with a stripe from 13 on


LONG = Tube("R1", tubes(12), "TR", "Floor 3", 20, space="riser", turns_deg=90,
            stops=(Stop("Floor 1", 8), Stop("Floor 2", 14, 90)))  # fmt: skip
UNITS = (Tube("D1", tubes(), "Floor 1", "101", 12), Tube("D2", tubes(), "Floor 2", "201", 11))


def test_a_microduct_leaves_a_tube_cable_at_a_stop_and_the_rest_go_by():
    net = Network((LONG, *UNITS), (Join("Floor 1", ("R1", 1), ("D1", 1)),
                                   Join("Floor 2", ("R1", 2), ("D2", 1))))  # fmt: skip
    one, two = path(net, ("D1", 1)), path(net, ("R1", 2))
    assert (one.places, one.length_m, one.turns_deg) == (("TR", "Floor 1", "101"), 8 + 12, 0)
    assert (two.places, two.length_m, two.turns_deg) == (("TR", "Floor 2", "201"), 14 + 11, 90)
    whole = path(net, ("R1", 3))
    assert (whole.places, whole.length_m) == (("TR", "Floor 3"), 20)
    assert check(net) == []
    assert len(spares(net)) == 12  # no fiber yet


def test_a_cut_microduct_cant_be_joined_again_further_on():
    net = Network((LONG, *UNITS), (Join("Floor 1", ("R1", 1), ("D1", 1)),
                                   Join("Floor 2", ("R1", 1), ("D2", 1))))  # fmt: skip
    assert kinds(net) == ["tube-cut"]


@pytest.mark.parametrize("stops", [(Stop("X", 25),), (Stop("X", 9), Stop("Y", 5)),
                                   (Stop("TR", 5),), (Stop("X", 5), Stop("X", 9))])  # fmt: skip
def test_stops_are_in_order_and_each_place_is_passed_once(stops):
    with pytest.raises(BlownFiberError):
        replace(LONG, stops=stops)


def test_the_largest_tube_cable_can_be_laid_in_a_tray():
    assert round(Product.make("fp", 24, microduct="8.5-6", jacket="riser").line().od_mm, 1) == 54.1


def _hardware(net=NET, **where):
    return {slug: n for n, _, slug, _, _ in hardware(net, **where)}


def test_a_box_takes_a_connector_for_each_tube_cable_that_goes_in():
    found = _hardware(boxes=["TR-1"], seals=False)
    assert found == {"enclosure-connector-7-way-8.5-6": 1, "enclosure-connector-single-8.5-6": 1}
    # one that goes on through a box takes two there, and one in the box it ends in
    riser = Network((LONG, *UNITS), (Join("Floor 1", ("R1", 1), ("D1", 1)),))
    assert _hardware(riser, boxes=["Floor 1", "Floor 3"], seals=False) == {
        "enclosure-connector-12-way-8.5-6": 3, "enclosure-connector-single-8.5-6": 1}  # fmt: skip


def test_microducts_that_end_at_a_place_take_connectors_or_rows_of_eight():
    # at TR-1, six of the trunk's seven end and one goes on into the drop
    assert _hardware(panels=["TR-1"], seals=False) == {"bulkhead-connector-8.5-6": 6}
    for ways, more in ((7, 0), (12, 1), (19, 2), (24, 2)):
        net = Network((replace(TRUNK, product=tubes(ways)),))
        found = _hardware(net, brackets=["TR-1"])
        assert (found["wall-plate-8.5-6"], found.get("top-bracket-8.5-6", 0)) == (1, more)
    with pytest.raises(BlownFiberError, match="No tube cable reaches TR-9"):
        hardware(NET, boxes=["TR-9"])


def test_hardware_no_maker_lists_says_so():
    larger = Network((replace(YARD, product=tubes(4, "hdpe", "10-8")),))
    [(_, _, _, name, _)] = hardware(larger, boxes=["Entrance"])
    assert name == "Enclosure connector, 4-way, 10/8 mm (none listed: ask the maker)"
    assert _hardware() == {"duct-seal-cable-3.9-mm-8.5-6": 2}


def test_a_transition_coupler_joins_two_sizes_with_a_warning():
    small = Tube("S", tubes(4, "hdpe", "5-3.5"), "Entrance", "Pole", 30, space="outdoor")
    join = Join("Entrance", ("OSP", 1), ("S", 1), "transition-coupler")
    net = Network((YARD, small), (join,))
    assert [(p.kind, p.severity) for p in check(net)] == [("tube-size", "warning")]
    assert [n for n, _, slug, _, _ in bom(net) if slug == "transition-coupler-5-3.5+8.5-6"] == [1]
    plain = replace(net, joins=(replace(join, part="coupler"),))
    assert [(p.kind, p.severity) for p in check(plain)] == [("tube-size", "error")]
    [p] = check(replace(net, tubes=(YARD, replace(small, product=YARD.product))))
    assert "straight coupler" in p.message


def test_a_gas_block_closes_round_the_cables_it_is_listed_for():
    assert kinds(replace(NET, cables=(replace(F1, od_mm=3.2),))) == ["seal-size"]
    assert kinds(replace(NET, cables=(replace(F1, od_mm=3.3),))) == []
