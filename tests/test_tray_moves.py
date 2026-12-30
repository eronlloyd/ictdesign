"""Trays that climb at a slope, moves round an obstacle, risers, finishes and what is fitted along
a tray."""

import doctest
import math
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.ifc.model import ifc_model
from ictdesign.pathways import moves
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import (
    ALONG,
    ComponentError,
    accessories,
    check_fittings,
    check_supports,
    components,
    fill,
    fitting_kinds,
    material_of,
    vertical_outline,
)
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.moves import MoveError, check_moves, go_around, go_over, go_under
from ictdesign.pathways.tray import LoadInput
from ictdesign.routing.graph import build
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect

LADDER = "generic:ladder-12x4"
RADIUS, DEPTH = 304.8, 101.6


def room(*ways, keepouts=(), size=(9000, 6000), ceiling_mm=4000.0):
    lay = Layout(Floor("Room", rect(0, 0, *size), ceiling_mm=ceiling_mm, keepouts=list(keepouts)))
    lay.pathways += ways
    return lay


def climb(climb_deg=45.0, rise=850.0, product=LADDER, **kw):
    return room(
        Pathway("Low", ((300, 3000), (4000, 3000)), product=product, elevation_mm=2100,
                climb_deg=climb_deg, **kw),
        Pathway("High", ((4000, 3000), (8000, 3000)), product=product, elevation_mm=2100 + rise,
                **kw),
    )  # fmt: skip


def one(lay, kind):
    [c] = [c for c in components(lay) if c.kind == kind]
    return c


def test_the_examples_run():
    r = doctest.testmod(moves)
    assert r.attempted and not r.failed


# --- a slope between two levels ------------------------------------------------------------------


@pytest.mark.parametrize("angle", [30, 45, 60])
def test_a_slope_by_hand(angle):
    lay = climb(angle)
    riser, top, low = (one(lay, k) for k in ("riser", "vertical-outside-bend",
                                             "vertical-inside-bend"))  # fmt: skip
    a = math.radians(angle)
    reach = (RADIUS + DEPTH / 2) * math.tan(a / 2)
    assert riser.length_mm == pytest.approx(850 / math.sin(a) - 2 * reach, abs=0.01)
    assert top.points[0][0] - low.points[0][0] == pytest.approx(850 / math.tan(a), abs=0.01)
    (x0, _, z0), (x1, _, z1) = riser.points
    assert math.degrees(math.atan2(z1 - z0, x1 - x0)) == pytest.approx(angle, abs=0.01)
    assert (top.angle_deg, low.angle_deg) == (angle, angle)
    assert not check_fittings(lay) and not check_moves(lay) and not check_supports(lay)


def test_every_piece_of_a_slope_meets_the_next():
    lay = climb(45)
    low = one(lay, "vertical-inside-bend")
    riser = one(lay, "riser")
    ring = vertical_outline(low)[0]
    half = len(ring) // 2
    end = [(ring[half - 1][i] + ring[half][i]) / 2 for i in (0, 1)]  # the middle of its far mouth
    assert low.points[0][0] - end[0] == pytest.approx(riser.points[0][0], abs=0.01)
    assert low.points[0][2] + end[1] == pytest.approx(riser.points[0][2], abs=0.01)
    runs = [c for c in components(lay) if c.kind == "segment" and c.pathway == "Low"]
    assert runs[-1].points[1][0] == pytest.approx(low.points[0][0] - low.reach_mm, abs=0.01)


def test_with_no_slope_asked_for_it_goes_straight_up():
    lay = climb(None)
    assert one(lay, "riser").angle_deg == 90
    assert one(lay, "vertical-inside-bend").points[0][:2] == (4000, 3000)


def test_a_route_climbs_the_slope():
    g = build(climb(45))
    ends = [e for e in g.edges if e.kind == "fitting"]
    assert {(e.turn_deg, e.plane) for e in ends} == {(45, "vertical")}
    [up] = [e for e in g.edges if e.kind == "riser"]
    assert up.length_mm == pytest.approx(one(climb(45), "riser").length_mm, abs=1)
    assert len(g.nodes) - len(g.edges) == 1  # in one piece from end to end


def test_the_parts_list_names_the_angle():
    names = [x[3] for x in bom(climb(30))]
    assert f"Vertical inside bend 30°, {LADDER}" in names


def test_a_slope_is_drawn_in_plan_and_in_the_model():
    lay = climb(45, product="generic:basket-12x4")
    assert any(getattr(i, "text", "") == "UP 45°" for i in pathway_plan(lay).items)
    m = ifc_model(lay, detail="fine")
    [riser] = [e for e in m.elements if e.key.startswith("riser:") and e.ports]
    assert {g.kind for g in riser.geometry} == {"disk"}
    joined = {frozenset(k.rsplit(":port:", 1)[0] for k in pair) for pair in m.connections}
    assert sum(riser.key in pair for pair in joined) == 2


# --- moves ---------------------------------------------------------------------------------------

DUCT = Keepout("Duct", rect(4000, 0, 600, 6000), "duct", 2500, 2900)
TRAY = Pathway("T", ((500, 3000), (8500, 3000)), product=LADDER, elevation_mm=2600)


def gap(lay, k):
    """The least gap between the trays' pieces and a keepout, by boxes."""
    x0, x1 = min(p[0] for p in k.outline), max(p[0] for p in k.outline)
    y0, y1 = min(p[1] for p in k.outline), max(p[1] for p in k.outline)
    best = math.inf
    for c in components(lay):
        if c.kind != "segment":
            continue
        (ax, ay, z), (bx, by, _) = c.points
        for i in range(101):
            x, y = ax + (bx - ax) * i / 100, ay + (by - ay) * i / 100
            if ay == by:
                d = (max(x0 - x, x - x1, 0), max(y0 - y - 152.4, y - 152.4 - y1, 0),
                     max(k.z_min_mm - z - DEPTH, z - k.z_max_mm, 0))  # fmt: skip
                best = min(best, math.hypot(*d))
    return best


@pytest.mark.parametrize("angle", [30, 45, 60, 90])
def test_over_a_duct_and_down_again(angle):
    lay = room(*go_over(TRAY, DUCT, climb_deg=angle, ceiling_mm=4000), keepouts=[DUCT])
    assert not check_moves(lay) and not check_fittings(lay)
    assert gap(lay, DUCT) >= moves.CLEAR_MM - 0.1
    assert sum(c.kind == "vertical-outside-bend" for c in components(lay)) == 2


def test_under_a_beam():
    beam = Keepout("Beam", rect(4000, 0, 300, 6000), "beam", 2650, 3600)
    lay = room(*go_under(TRAY, beam), keepouts=[beam])
    assert gap(lay, beam) >= moves.CLEAR_MM - 0.1
    with pytest.raises(MoveError, match="above the floor"):
        go_under(TRAY, replace(beam, z_min_mm=2200))


@pytest.mark.parametrize("angle", [30, 45, 60, 90])
@pytest.mark.parametrize("side", ["left", "right"])
def test_around_a_column(angle, side):
    column = Keepout("C", rect(4000, 2800, 400, 400), "column", 0, 4000)
    way = go_around(TRAY, column, turn_deg=angle, side=side)
    lay = room(way, keepouts=[column])
    assert not check_moves(lay) and not check_fittings(lay)
    assert gap(lay, column) >= moves.CLEAR_MM - 0.1
    middle = way.points[2][1]
    assert middle < 3000 if side == "left" else middle > 3000


def test_no_room_for_a_move_is_told():
    short = replace(TRAY, points=((3500, 3000), (8500, 3000)))
    with pytest.raises(MoveError, match="too short"):
        go_over(short, DUCT)
    with pytest.raises(MoveError, match="more height"):
        go_over(TRAY, DUCT, ceiling_mm=3200)
    with pytest.raises(MoveError, match="does not pass"):
        go_around(TRAY, Keepout("C", rect(4000, 100, 400, 400)))
    with pytest.raises(MoveError, match="30, 45, 60, 90"):
        go_over(TRAY, DUCT, climb_deg=50)


# --- what can't be built -------------------------------------------------------------------------


def test_an_odd_angle_is_told_but_not_on_a_basket():
    points = ((500, 500), (4000, 500), (7000, 2760))
    assert [p.kind for p in check_moves(room(Pathway("T", points, product=LADDER)))] == [
        "tray-angle"
    ]
    assert not check_moves(room(Pathway("T", points, product="generic:basket-12x4")))


def test_a_riser_cannot_twist():
    lay = room(Pathway("Low", ((500, 3000), (4000, 3000)), product=LADDER, elevation_mm=2100),
               Pathway("High", ((4000, 3000), (4000, 500)), product=LADDER,
                       elevation_mm=3200, climb_deg=45))  # fmt: skip
    assert {p.kind for p in check_moves(lay)} == {"tray-twist", "tray-slope"}


def test_levels_too_close_are_told():
    assert "tray-short" in {p.kind for p in check_moves(climb(60, rise=300))}
    assert not check_moves(climb(30, rise=300))
    # With no angle asked for, the steepest offset that fits is taken.
    assert one(climb(None, rise=300), "riser").angle_deg == 45
    assert "tray-short" in {p.kind for p in check_moves(climb(None, rise=60))}


# --- risers --------------------------------------------------------------------------------------


HOLE = rect(3700, 100, 600, 600)


def two_floors(hole=HOLE, y=400, upstairs_mm=6900):
    slab = Keepout("Level 2 slab", rect(0, 0, 9000, 6000), "slab", 4000, 4200,
                   openings=(hole,) if hole else ())  # fmt: skip
    return room(
        Pathway("Level 1", ((500, y), (4000, y)), product=LADDER, elevation_mm=2700),
        Pathway("Level 2", ((4000, y), (8000, y)), product=LADDER, elevation_mm=upstairs_mm),
        keepouts=[slab],
    )


def test_a_riser_by_a_wall_is_fixed_to_it():
    lay = two_floors()
    assert not check_moves(lay) and not check_supports(lay)
    fixed = [c for c in components(lay) if c.kind == "riser-support"]
    assert len(fixed) >= 2
    assert all(c.points[1][1] == 0 for c in fixed)  # the wall at y = 0
    heights = [c.points[0][2] for c in fixed]
    assert max(b - a for a, b in pairwise(heights)) <= (fixed[0].product.span_m * 1000 + 1)
    assert "Wall strut for a riser, with its anchors" in [x[3] for x in bom(lay)]


def test_a_tray_upstairs_hangs_from_the_next_floor_up():
    tops = {c.pathway: c.points[0][2] for c in components(two_floors()) if c.kind == "support"}
    assert tops == {"Level 1": 4000, "Level 2": 8200}


def test_a_slab_needs_an_opening_the_tray_fits():
    assert {p.kind for p in check_moves(two_floors(hole=None))} == {"tray-slab"}
    assert {p.kind for p in check_moves(two_floors(hole=rect(3900, 300, 200, 200)))} == {
        "tray-slab"
    }


def test_a_riser_with_no_wall_is_told():
    lay = two_floors(hole=rect(3700, 2700, 600, 600), y=3000, upstairs_mm=7400)
    assert {p.kind for p in check_moves(lay)} == {"tray-riser-support"}


def test_the_model_shows_the_hole_and_the_struts():
    m = ifc_model(two_floors(), detail="fine")
    [slab] = [e for e in (*m.spaces, *m.elements) if e.name == "Level 2 slab"]
    assert slab.style == "structure" and any(holes for _, holes in slab.geometry[0].faces)
    assert any(e.name.startswith("Wall support") for e in m.elements)


# --- finishes and what is fitted -----------------------------------------------------------------


def test_trays_are_aluminum_or_black():
    usual = {p: material_of(components(climb(product=p))[0].product).label
             for p in (LADDER, "generic:solid-12x4", "generic:basket-12x4")}  # fmt: skip
    assert list(usual.values()) == ["Aluminum", "Aluminum", "Black powder-coated steel"]
    black = climb(finish="black-steel")
    assert material_of(components(black)[0].product).label == "Black powder-coated steel"
    looks = {e.style for e in ifc_model(black, detail="fine").elements if e.ports}
    assert looks == {"tray-black-steel"}
    with pytest.raises(ComponentError, match="not a finish"):
        components(climb(finish="pink"))


@pytest.mark.parametrize("slug", [s for s, r in accessories().items() if r["on"] in ALONG])
def test_what_is_fitted_goes_on_every_piece(slug):
    lay = climb(45, fitted=(slug,))
    plain = climb(45)
    lay.pathways.append(Pathway("Side", ((300, 500), (3000, 500), (3000, 2000)), product=LADDER,
                                fitted=(slug,)))  # fmt: skip
    pieces = {c.kind for c in components(lay) if c.fitted}
    assert pieces == {"segment", "bend", "riser", "vertical-inside-bend", "vertical-outside-bend"}
    meters = sum(x[0] for x in bom(lay) if x[2] == f"generic:ladder-12x4-{slug}-straight")
    length = sum(c.length_mm for c in components(lay)) / 1000
    assert meters == pytest.approx(length * (2 if slug == "side-panels" else 1), abs=0.01)
    more = {e.key: len(e.geometry) for e in ifc_model(lay).elements if e.ports}
    less = {e.key: len(e.geometry) for e in ifc_model(plain).elements if e.ports}
    assert all(more[k] > n for k, n in less.items())


def test_a_solid_bottom_lowers_the_fill_allowed():
    from ictdesign.cabling.cables import CableLine

    lines = [CableLine.of("cat6a", 50)]
    run = next(c for c in components(climb()) if c.kind == "segment")
    lined = next(c for c in components(climb(fitted=("solid-bottom",))) if c.kind == "segment")
    assert fill(run, lines, standard="nec").limit_pct == 50
    assert fill(lined, lines, standard="nec").limit_pct == 40


def test_what_is_not_made_for_a_tray_is_told():
    with pytest.raises(ComponentError, match="not made for"):
        components(climb(product="generic:solid-12x4", fitted=("solid-bottom",)))
    with pytest.raises(ComponentError, match="not an accessory"):
        components(climb(fitted=("lid",)))


def test_every_vertical_bend_has_the_angles_the_moves_use():
    for kind in ("vertical-outside-bend", "vertical-inside-bend"):
        assert fitting_kinds()[kind]["angles_deg"] == [30, 45, 60, 90]


@pytest.mark.parametrize("kind", ["tee", "cross"])
def test_a_baskets_tee_and_cross_are_wire(kind):
    ends = ((4000, 3000), (4000, 5500)) if kind == "tee" else ((4000, 500), (4000, 5500))
    lay = room(Pathway("A", ((500, 3000), (8000, 3000)), product="generic:basket-12x4"),
               Pathway("B", ends, product="generic:basket-12x4"))  # fmt: skip
    [e] = [e for e in ifc_model(lay, detail="fine").elements
           if e.key.startswith("fitting:") and e.ports]  # fmt: skip
    assert {g.kind for g in e.geometry} == {"disk"}


def test_trapezes_stand_as_far_apart_as_the_load_allows():
    from ictdesign.pathways.trapezes import trapeze_spacing

    rating = LoadInput(load_class="12C")
    light = trapeze_spacing(LADDER, 40)
    assert light.max_mm == pytest.approx(3657.6) and "usual support span" in light.governs
    heavy = trapeze_spacing("generic:ladder-24x4", 110, rating=rating)
    # Two rods, each on a 149.7 kg clamp, and the trapeze next to a run's end holds 1.25 times its
    # halfway share: 2 x 149.7 / (110 x 1.25) is 2.18 m, less the strut's weight.
    assert heavy.governs == "the anchors" and heavy.max_mm == pytest.approx(2155, abs=25)
    stacked = trapeze_spacing("generic:ladder-24x4", 110, tiers=2, rating=rating)
    assert stacked.max_mm < heavy.max_mm / 2 + 1
    assert trapeze_spacing("generic:basket-12x4", 60).max_mm == 0  # over its rating at any span
    # The rating falls with the square of the span: a quarter of the load at twice the span.
    far = trapeze_spacing(LADDER, 148.8 / 4, limit_mm=99_000, rating=rating)
    assert dict(far.limits_mm)["the tray's rated load"] == pytest.approx(2 * 3657.6, rel=0.001)
    with pytest.raises(ComponentError):
        trapeze_spacing(LADDER, 0)


def test_a_trapeze_can_be_made_to_suit():
    from ictdesign.pathways.trapezes import TrapezeParts, check_trapezes, trapezes
    from ictdesign.supports.strut import profile, uniform_load_kg

    lay = room(*(Pathway(n, ((500, y), (3500, y)), product="generic:ladder-24x4", elevation_mm=z)
                 for n, y, z in (("A", 1000, 2800), ("B", 1750, 2800), ("C", 1000, 2400),
                                 ("D", 1750, 2400))))  # fmt: skip
    plain = trapezes(lay, share=True)[0]
    assert len(plain.rods) == 2 and plain.frame.members[0].section.material == "steel"
    made = TrapezeParts(tiers=("41x41-12ga-double", "41x41-frp-polyester"), gap_rods=True)
    t = trapezes(lay, share=True, made_of=made)[0]
    assert [m.section.dielectric for m in t.frame.members] == [False, True]
    assert t.frame.members[0].section.double
    # The third rod stands in the 124.8 mm gap between the two trays, clear of both.
    assert len(t.rods) == 3 and sorted(y for _, y in t.rods)[1] == pytest.approx(1375)

    def most(made_of):
        return max(c.used_pct for _, r in check_trapezes(lay, share=True, made_of=made_of)
                   for c in r.checks if c.kind == "bending")  # fmt: skip

    assert most(TrapezeParts(gap_rods=True)) < most(TrapezeParts()) / 2
    # The maker's chart: 860 lb on a 24 in span, and 240 lb sags 0.25 in (span / 144) over 36 in.
    frp = profile("41x41-frp-polyester")
    assert uniform_load_kg(frp, 609.6, sag_ratio=None) == pytest.approx(860 * 0.45359, abs=0.5)
    assert uniform_load_kg(frp, 914.4, sag_ratio=144) == pytest.approx(240 * 0.45359, abs=0.5)
