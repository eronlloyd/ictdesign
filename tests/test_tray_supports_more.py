"""Wire ropes, C-brackets, cabinet tops, pedestal clamps and rooftop bases, and the supports under
wide fittings (#1084)."""

import math
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw.svg import svg_file
from ictdesign.ifc import ifc_model
from ictdesign.ifc.view import model_view
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import Component, check_supports, components, rods
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.elevation import route_elevation
from ictdesign.pathways.fitting_supports import fitting_rule, needs_support, without_support
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.pathways.trapezes import carried_mm, check_trapezes, tributaries_mm
from ictdesign.pathways.tray_supports import cabinet_under, check, rod_at, spacing_m, support
from ictdesign.pathways.underfloor import bracket_loads, brackets, check_brackets, on_posts
from ictdesign.planning.floor.pods import PodTrays
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.floor import Floor, Grid, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import RaisedFloor
from ictdesign.units import in_to_mm, lb_to_kg


def sized(tray: str) -> dict:
    """A catalog tray, or one of that size."""
    carrier, size = tray.split("-")
    wide, deep = (in_to_mm(int(v)) for v in size.split("x"))
    made = {} if tray in SMALL else {"product": f"generic:{tray}"}
    return {"carrier": carrier, "width_mm": wide, "depth_mm": deep} | made


SMALL = ("basket-8x4", "basket-12x2", "basket-18x2", "basket-4x2", "ladder-36x4")


def laid(held_by="", *, z=2600.0, tray="basket-12x4", ceiling_mm=3600, points=None, **kw) -> Layout:
    layout = Layout(Floor("TR", rect(0, 0, 6000, 6000), ceiling_mm=ceiling_mm))
    layout.pathways.append(Pathway("T1", points or ((500, 1000), (5500, 1000)), elevation_mm=z,
                                   held_by=held_by, **sized(tray), **kw))  # fmt: skip
    return layout


def held(layout) -> list[Component]:
    return [c for c in components(layout) if c.kind == "support"]


def kinds(problems) -> list[str]:
    return [p.kind for p in problems]


def parts(layout) -> dict[str, float]:
    return {part: n for n, _, part, *_ in bom(layout)}


def ifc_kinds(layout) -> set[str]:
    model = ifc_model(layout, detail="fine")
    assert model_view(model).items
    return {e.name for e in model.elements}


# --- wire ropes ---


def test_a_wire_rope_support_hangs_from_two_ropes_that_share_its_load():
    lay = laid("wire-rope")
    (first, *_) = held(lay)
    (ax, ay), (bx, by) = rods(first)
    assert first.mount == "wire-rope" and (ax, ay + 400) != (bx, by)
    assert math.dist((ax, ay), (bx, by)) > first.width_mm  # both sides of the tray
    got = parts(lay)
    n = len(held(lay))
    assert got["generic:wire-rope-clamp-3-32"] == 2 * n
    assert got["generic:wire-rope-3-32"] == pytest.approx(2 * n * 1.0)
    assert not any("rod" in k or "beam-clamp" in k for k in got)


def test_wire_ropes_hold_what_their_clamps_do():
    assert spacing_m("wire-rope", 300, 75) == pytest.approx(lb_to_kg(300) / 75)
    (bad,) = check(laid("wire-rope"), kg_per_m={"T1": 300})
    assert bad.kind == "support-load" and bad.is_error
    assert kinds(check(laid("wire-rope", tray="ladder-36x4"))) == ["support-width"]


# --- C-brackets ---


def test_a_basket_c_bracket_hangs_from_one_rod_over_the_tray():
    lay = laid("basket-c-bracket")
    (first, *_) = held(lay)
    at, low = rod_at(first)
    assert at == pytest.approx(first.points[0][:2]) and low == pytest.approx(2600 + in_to_mm(8.6))
    (said,) = check(lay)
    assert said.kind == "support-unrated" and not said.is_error
    assert kinds(check(laid("basket-c-bracket", tray="ladder-12x4"))) == ["support-carrier"]


def test_a_c_bracket_is_fixed_to_a_low_ceiling_with_no_rod():
    lay = laid("basket-c-bracket", z=2600, ceiling_mm=2600 + in_to_mm(8.6))
    assert {c.mount for c in held(lay)} == {"basket-c-bracket"} and not rods(held(lay)[0])
    lower = laid("basket-c-bracket", z=2600, ceiling_mm=2700)
    assert {c.mount for c in held(lower)} == {"trapeze"} and "support-room" in kinds(check(lower))


# --- cabinet tops ---


def row(z: float, racks: int = 9) -> Layout:
    lay = laid("cabinet-top", z=z)
    kind = rack_type("generic-cabinet-42u-600x1070")
    for i in range(racks):
        lay.place(Rack(kind, f"R{i + 1}"), 400 + i * 600, 500)
    return lay


def test_a_basket_lies_on_the_cabinets_under_it():
    top = 2600 - cabinet_under(row(2600), (1000, 1000), 2600)[1]
    lay = row(top + 20)
    assert {c.mount for c in held(lay)} == {"cabinet-top"}
    assert all(c.points[0][2] - c.points[1][2] == pytest.approx(20) for c in held(lay))
    assert kinds(check(lay)) == ["support-unrated"]
    assert parts(lay)["generic:cabinet-top-12"] == 2 * len(held(lay))


def test_a_tray_too_high_over_the_cabinets_or_past_them_has_trapezes():
    top = 2600 - cabinet_under(row(2600), (1000, 1000), 2600)[1]
    assert kinds(check(row(top + 100))) == ["support-cabinet"]
    short = row(top + 20, racks=3)
    assert {c.mount for c in held(short)} == {"cabinet-top", "trapeze"}
    assert "support-cabinet" in kinds(check(short))
    assert cabinet_under(short, (5000, 1000), 2600) is None
    assert cabinet_under(short, (1000, 1000), 500) is None  # a tray lower than the cabinet's top


# --- rooftop bases ---


def test_a_rooftop_base_stands_on_the_floor():
    lay = laid("roof-base", z=in_to_mm(5.6), tray="ladder-24x4")
    assert {c.mount for c in held(lay)} == {"roof-base"} and check(lay) == []
    assert all(c.points[1][2] == 0 for c in held(lay)) and not rods(held(lay)[0])
    assert parts(lay)["generic:roof-base-28"] == len(held(lay))
    (bad,) = check(laid("roof-base", z=500, tray="ladder-24x4"))
    assert bad.kind == "support-roof" and "142 mm" in bad.message


def test_a_high_base_holds_less():
    assert spacing_m("roof-base-high", 600, 100) < spacing_m("roof-base", 600, 100)


# --- pedestals ---


def under(held_by="post-clamp", *, y=1000.0, tray="basket-12x2") -> tuple:
    floor = RaisedFloor(rect(0, 0, 6096, 6096), Grid(pitch_mm=609.6), height_mm=600)
    lay = Layout(Floor("Hall", rect(0, 0, 6096, 6096)))
    lay.pathways.append(Pathway("U", ((700, y), (5400, y)), elevation_mm=-400,
                                kind="underfloor", held_by=held_by, **sized(tray)))  # fmt: skip
    return floor, lay


def near(floor) -> float:
    """A place for a 12 in tray beside a row of pedestals."""
    return sorted({p.y_mm for p in floor.pedestals})[2] + 200


def test_a_tray_is_clamped_to_the_pedestals_beside_it():
    floor, _ = under()
    floor, lay = under(y=near(floor))
    got = [c for c in on_posts(floor, lay) if c.kind == "support"]
    assert {c.mount for c in got} == {"post-clamp"}
    loads, _ = bracket_loads(floor, lay, brackets(floor, components(lay),
                                                  held_by={"U": "post-clamp"}))  # fmt: skip
    assert {b.bracket for b in loads} == {"post-clamp"} and check_brackets(loads) == []
    assert loads[0].most_kn == pytest.approx(lb_to_kg(450) * 9.80665 / 1000)
    (bad,) = check_brackets([replace(loads[0], load_kn=5.0)])
    assert bad.kind == "bracket" and "B409UF" in bad.source


# --- what they have in common ---


@pytest.mark.parametrize(("slug", "z"), [("wire-rope", 2600), ("basket-c-bracket", 2600),
                                     ("roof-base", in_to_mm(5.6))])  # fmt: skip
def test_they_are_drawn_and_modeled(slug, z):
    lay = laid(slug, z=z)
    assert support(slug).name in {c.type.name for c in _occurrences(lay)}
    assert svg_file(pathway_plan(lay))
    want = {"wire-rope": "Wire rope", "basket-c-bracket": "Threaded rod", "roof-base": "Bracket"}
    assert want[slug] in ifc_kinds(lay)


@pytest.mark.parametrize("slug", ["wire-rope", "basket-c-bracket"])
def test_a_route_in_elevation_shows_what_holds_its_tray(slug):
    lay = laid(slug)
    for name, x in (("A", 900), ("B", 4500)):
        lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=name), x, 465)
    plan = route_cables(lay, [Cable("C", "A", "B", CableLine.of("cat6a", 24))])
    drawn = [i for i in route_elevation(lay, plan, "C").items
             if ":support:" in (getattr(i, "title", "") or "")]  # fmt: skip
    assert drawn


def _occurrences(lay):
    from ictdesign.pathways.assemblies import occurrences

    return occurrences(lay)


def test_row_trays_take_only_what_hangs_in_the_open():
    assert PodTrays(held_by="wire-rope").held_by == "wire-rope"
    with pytest.raises(RuleError):
        PodTrays(held_by="roof-base")


# --- wide fittings ---

ELBOW = ((500, 500), (5500, 500), (5500, 5500))


def under_fittings(lay) -> list[Component]:
    return [c for c in held(lay) if c.key.startswith("fitting:")]


def fitting(lay) -> Component:
    return next(c for c in components(lay) if c.kind in ("bend", "tee", "cross"))


def tee(tray: str, **kw) -> Layout:
    lay = laid(tray=tray, points=((500, 1000), (5500, 1000)), **kw)
    lay.pathways.append(Pathway("T2", ((3000, 1000), (3000, 5500)), elevation_mm=2600,
                                **sized(tray), **kw))  # fmt: skip
    return lay


def test_a_wide_basket_bend_is_held_in_its_middle():
    lay = laid(points=ELBOW)
    (one,) = under_fittings(lay)
    bend = fitting(lay)
    # on the centerline of the turn, by hand: R + W/2 from the center the bend sweeps round
    r = bend.radius_mm + bend.width_mm / 2
    center = (5500 - r, 500 + r)
    assert math.dist(one.points[0][:2], center) == pytest.approx(r, abs=0.5)
    assert abs(one.arms[0][0]) == pytest.approx(abs(one.arms[0][1]))
    assert under_fittings(laid(points=ELBOW, tray="basket-8x4")) == []
    assert check_supports(lay) == []


def test_a_basket_tee_is_held_on_the_diagonal_from_18_in():
    (one,) = under_fittings(tee("basket-18x4"))
    assert one.width_mm > math.sqrt(2) * in_to_mm(18) - 1
    assert under_fittings(tee("basket-12x4")) == [] and under_fittings(tee("basket-18x2")) == []


def test_its_rods_are_clear_of_the_tray():
    from ictdesign.geometry.plan import inside
    from ictdesign.pathways.components import fitting_outline

    for lay in (laid(points=ELBOW), tee("basket-18x4"), tee("ladder-24x4", bend_radius_mm=610)):
        outline, _ = fitting_outline(fitting(lay))
        made = under_fittings(lay)
        assert made and not any(inside(q, outline) for c in made for q in rods(c))


def test_rail_trays_need_one_only_on_a_long_radius():
    assert under_fittings(laid(points=ELBOW, tray="ladder-24x4", bend_radius_mm=305)) == []
    assert len(under_fittings(laid(points=ELBOW, tray="ladder-24x4", bend_radius_mm=610))) == 1
    cross = laid(tray="ladder-24x4", points=((500, 3000), (5500, 3000)), bend_radius_mm=610)
    cross.pathways.append(Pathway("T2", ((3000, 500), (3000, 5500)), elevation_mm=2600,
                                  bend_radius_mm=610, **sized("ladder-24x4")))  # fmt: skip
    two = under_fittings(cross)
    assert [c.key[-1] for c in two] == ["1", "2"]


def test_a_support_under_a_fitting_takes_it_out_to_its_mouths():
    lay = laid(points=ELBOW)
    got = components(lay)
    (one,) = under_fittings(lay)
    assert carried_mm(got)[one.key] == pytest.approx(2 * fitting(lay).reach_mm, abs=0.2)
    whole = math.dist(*ELBOW[:2]) + math.dist(*ELBOW[1:])
    assert sum(tributaries_mm(got).values()) == pytest.approx(whole, abs=1)
    assert any(one.key in t.frame.name for t, _ in check_trapezes(lay))


def test_something_in_the_way_leaves_it_out_and_is_said():
    lay = laid(points=ELBOW)
    (one,) = under_fittings(lay)
    x, y = rods(one)[0]
    lay.pathways.append(Pathway("Over", ((x, 300), (x, y + 400)), elevation_mm=3000,
                                **sized("basket-4x2")))  # fmt: skip
    assert [c.key for c in under_fittings(lay)] == []
    (missing,) = without_support(lay, components(lay))
    assert missing.kind == "bend"
    assert "support-wide-fitting" in kinds(check_supports(lay))


def test_runs_of_wide_basket_are_held_nearer_their_fittings():
    wide, narrow = fitting(laid(points=ELBOW, tray="basket-24x4")), fitting(laid(points=ELBOW))
    assert fitting_rule(wide)["within_in"] == 18 and fitting_rule(narrow)["within_in"] == 24
    lay = laid(points=ELBOW, tray="basket-24x4")
    reach = fitting(lay).reach_mm
    got = [replace(c, points=tuple((5500 - reach - 550, *p[1:]) for p in c.points))
           if c.kind == "support" and c.points[0][1] == 500 and c.points[0][0] > 4000 else c
           for c in components(lay)]  # fmt: skip
    assert "support-fitting" in kinds(check_supports(lay, got))


def test_only_flat_open_trays_need_one():
    assert not needs_support(held(laid())[0])
    assert under_fittings(laid("cabinet-top", points=ELBOW)) == []
    rope = laid("wire-rope", points=ELBOW)
    assert {c.mount for c in under_fittings(rope)} == {"wire-rope"}
    roof = laid("roof-base", points=ELBOW, z=in_to_mm(5.6))
    assert {c.mount for c in under_fittings(roof)} == {"roof-base"}
