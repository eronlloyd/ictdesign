"""Fiber raceway: sizes, exits, fittings, parts and its model (#1081)."""

import collections

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.ifc import ifc_model, site_from_ifc, write_ifc
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import ComponentError, components
from ictdesign.pathways.raceways import (
    RacewayError,
    check,
    exit_for,
    exit_share,
    fill_pct,
    rating,
    size_for,
    size_of,
    sizes,
)
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.units import ft_to_m

CORD = "generic:raceway-12x4"


def cords(count, od_mm=2.0):
    return CableLine.custom(od_mm, count, label="Cord")


def hall(product=CORD, fitted=(), points=((900, 1500), (6500, 1500), (6500, 3700), (900, 3700))):
    layout = Layout(Floor("Hall", rect(0, 0, 8000, 5000), ceiling_mm=3500))
    for row, y in (("A", 1200), ("B", 3400)):
        for i in range(4):
            rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name=f"{row}{i + 1:02}")
            layout.racks.append(PlacedRack(rack, 1000 + i * 700, y))
    layout.pathways.append(
        Pathway("FR-1", points, product=product, elevation_mm=2500, fitted=fitted)
    )
    return layout


def test_fill_by_hand():
    # 1,200 cords of 2 mm take 1,200 x 3.1416 = 3,770 mm2 of 101.6 x 152.4 = 15,484 mm2.
    assert fill_pct("generic:raceway-6x4", [cords(1200)]) == pytest.approx(100 * 3769.9 / 15483.8,
                                                                           abs=0.01)  # fmt: skip


@pytest.mark.parametrize(
    ("count", "slug"), [(600, "raceway-6x2"), (800, "raceway-4x4"), (1201, "raceway-6x4"),
                        (2400, "raceway-12x4"), (4900, "raceway-24x4")]
)  # fmt: skip
def test_the_smallest_size_that_keeps_to_a_quarter(count, slug):
    assert size_for([cords(count)]).slug == slug


def test_too_many_cords_for_any_size():
    with pytest.raises(RacewayError, match="Run two"):
        size_for([cords(5000)])
    assert size_for([cords(5000)], most_pct=55).slug == "raceway-12x4"


def test_exits_by_the_makers_counts():
    assert exit_share("side-exit-2", [cords(350)]) == 1
    assert exit_share("side-exit-2", [cords(75, 2.4)]) == 0.5  # over 2 mm: the 3 mm count
    assert exit_share("side-exit-4", [cords(1, 6.0)]) == pytest.approx(4 / 300)  # by area
    assert exit_for([cords(350)]) == ("side-exit-2", 1)
    assert exit_for([cords(351)]) == ("side-exit-4", 1)
    assert exit_for([cords(1400)]) == ("side-exit-4", 2)
    assert exit_for([cords(1401)]) == ("side-exit-4", 3)
    with pytest.raises(RacewayError):
        exit_share("cover", [cords(1)])


def test_a_load_makers_give_and_one_in_proportion():
    five = ft_to_m(5)
    assert rating(304.8, 101.6, five).rating_kg_per_m == pytest.approx(14.2 * 1.48816, rel=1e-4)
    # 24 x 4 in: twice the 12 x 4's section at the least load per area that is published.
    assert rating(609.6, 101.6, five).rating_kg_per_m == pytest.approx(28.4 * 1.48816, rel=1e-4)
    assert "in proportion" in rating(152.4, 50.8, five).rating_basis


def test_its_pieces():
    parts = components(hall())
    count = collections.Counter(c.kind for c in parts)
    assert count["bend"] == 2
    assert count["waterfall"] == 8
    assert all(c.length_mm <= 1829 for c in parts if c.kind == "segment")
    exits = [c for c in parts if c.kind == "waterfall"]
    assert {(c.fitted, c.width_mm) for c in exits} == {(("side-exit-2",), 50.8)}
    assert all(c.radius_mm == 50.8 for c in parts if c.kind == "bend")
    big = [c for c in components(hall(fitted=("side-exit-4",))) if c.kind == "waterfall"]
    assert {c.width_mm for c in big} == {101.6}


def test_an_exit_is_for_a_raceway_only():
    with pytest.raises(ComponentError, match="not made for"):
        components(hall("generic:ladder-12x4", ("side-exit-2",)))


def test_the_parts_list():
    layout = hall(fitted=("cover",))
    got = {slug: n for n, _, slug, *_ in bom(layout)}
    parts = components(layout)
    sections = sum(c.kind == "segment" for c in parts)
    # A junction kit at each arm of the two elbows, and where sections of one of three runs meet.
    assert got["generic:raceway-junction"] == 2 * 2 + sections - 3
    assert got["generic:raceway-12x4-straight"] == sections
    assert got["generic:raceway-12x4-side-exit-2"] == got["generic:raceway-tube-2in-5ft"] == 8
    assert got["generic:raceway-12x4-cover-bend-90"] == 2
    assert not [slug for slug in got if "splice" in slug or "bonding" in slug or "bolt" in slug]


def test_an_elbow_no_one_makes():
    assert not check(hall())
    said = check(hall("generic:raceway-24x4"))
    assert [p.kind for p in said] == ["raceway-fitting"] * 2
    assert "90 degree flat elbow" in said[0].message
    assert "two 45 degree elbows" in said[0].message
    odd = hall(points=((900, 1500), (4500, 1500), (6500, 2655)))  # a turn of 30 degrees
    assert "change the route" in check(odd)[0].message


def test_a_level_change_in_a_size_with_no_elbow_up():
    layout = hall(points=((900, 1500), (5000, 1500)))
    layout.pathways.append(Pathway("FR-2", ((5000, 1500), (5000, 4000)), product=CORD,
                                   elevation_mm=3000))  # fmt: skip
    said = [p.message for p in check(layout)]
    assert len(said) == 1
    assert "elbow that turns up" in said[0]


def test_a_size_no_one_makes():
    layout = hall()
    layout.pathways[0] = Pathway("FR-1", ((900, 1500), (6500, 1500)), 450, 2500, depth_mm=100,
                                 carrier="raceway")  # fmt: skip
    [said] = check(layout)
    assert said.kind == "raceway-size"
    assert said.message.startswith("FR-1 is 450 mm wide and 100 mm deep")


def test_the_hall_planner_says_which_elbows_are_not_made():
    from ictdesign.planning.floor import hall_results

    said = hall_results._first(hall_results.check_raceways(hall("generic:raceway-24x4")))
    assert said[0].endswith("turn in two 45 degree elbows. So for 1 more.")


def test_an_exit_with_too_many_cords():
    lines = [Cable(f"C{i}", "A01", f"B0{i + 1}", cords(144)) for i in range(4)]
    layout = hall()
    plan = route_cables(layout, lines)
    said = [p for p in check(layout, plan) if p.kind == "raceway-exit"]
    assert len(said) == 1
    assert said[0].message.startswith("576 cords leave FR-1 for A01 by one exit of 51 mm, 1.6")
    assert "use 1 of side-exit-4" in said[0].message
    better = hall(fitted=("side-exit-4",))
    assert not check(better, route_cables(better, lines))
    top = max(f.fill_pct for f in plan.segments)
    assert top == pytest.approx(100 * 576 * 3.14159 / (304.8 * 101.6), rel=1e-3)


def test_it_goes_into_the_model_and_comes_back(tmp_path):
    pytest.importorskip("ifcopenshell")
    layout = hall()
    model = ifc_model(layout)
    [first] = [e for e in model.elements if e.key == "pathway:FR-1:1:s1"]
    assert first.predefined == "CABLETRUNKINGSEGMENT"
    assert first.style == "tray-yellow-plastic"
    drop = next(e for e in model.elements if e.key.startswith("waterfall:"))
    assert drop.name.startswith("Exit over ")
    assert len(drop.geometry) == 5  # a hood, its two ends, its spout and the tube down
    top = max(p[2] for g in drop.geometry for p in g.points)
    assert top == pytest.approx(101.6 + 101.6, abs=1)  # the hood: 4 in over the wall
    write_ifc(layout, tmp_path / "hall.ifc")
    read = site_from_ifc(tmp_path / "hall.ifc")
    assert {w.carrier for w in read.pathways} == {"raceway"}


def test_the_routing_engine_measures_it():
    from ictdesign.routing.assign import _TRAYS

    assert _TRAYS["raceway"] == "raceway"


def test_every_size_is_a_product_with_its_fittings():
    for s in sizes():
        assert size_of(s.product) == s
        assert "bend-45" in s.fittings
    with pytest.raises(RacewayError):
        size_of("generic:ladder-12x4")


def test_a_fitting_no_one_makes_names_the_raceways_that_meet():
    layout = hall("generic:raceway-24x4")
    layout.pathways[:] = [
        Pathway("FR-1", ((900, 1500), (6500, 1500)), 600, 2500, product="generic:raceway-24x4"),
        Pathway("FR-2", ((6500, 1500), (6500, 4500)), 600, 2500, product="generic:raceway-24x4"),
    ]
    [said] = check(layout)
    assert said.message.startswith("FR-1, where it meets FR-2, needs a 90 degree flat elbow")
