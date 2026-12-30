"""Splices, expansion joints, gaps and site-made turns, and what goes with them: the shapes of the
fittings between two lengths of tray, a tray through a rated opening, and a riser hung on rods."""

import doctest
import importlib.util
import math
from pathlib import Path

import pytest

from ictdesign.draw import Group, Polygon, Rect
from ictdesign.ifc.model import ifc_model
from ictdesign.pathways import joints as module
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import (
    SPLICE_CLEAR_MM,
    check_supports,
    check_waterfalls,
    components,
)
from ictdesign.pathways.drops import Sleeve
from ictdesign.pathways.firestop import RatedBarrier, penetrations
from ictdesign.pathways.joints import (
    JointError,
    check_joints,
    growth_mm,
    joint_kinds,
    joints,
    longest_run_m,
)
from ictdesign.pathways.moves import check_moves
from ictdesign.pathways.review import route
from ictdesign.pathways.trapezes import check_trapezes, tributaries_mm
from ictdesign.spaces.floor import Floor, Layout, Pathway, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type

LADDER, BASKET = "generic:ladder-12x4", "generic:basket-12x4"


def hall(*ways, size=(20000, 8000), ceiling_mm=3600):
    lay = Layout(Floor("Hall", rect(0, 0, *size), ceiling_mm=ceiling_mm))
    lay.pathways += ways
    return lay


def tray(name, *points, product=LADDER, z=2700, **kw):
    return Pathway(name, points, 304.8, z, product=product, **kw)


def kinds(lay, **kw):
    out: dict[str, int] = {}
    for j in joints(lay, **kw):
        out[j.kind] = out.get(j.kind, 0) + 1
    return out


def test_the_examples_run():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


def test_growth_by_hand():
    # 1 in over 260 ft at 25 °F: 25.4 mm over 79.248 m at 13.889 °C.
    assert growth_mm("aluminum", 79.248, 25 * 5 / 9) == pytest.approx(25.4)
    assert growth_mm("aluminum", 100, 14) / growth_mm("black-steel", 100, 14) == pytest.approx(
        512 / 260
    )
    assert longest_run_m("aluminum", 28) == pytest.approx(longest_run_m("aluminum", 14) / 2)
    with pytest.raises(JointError, match="fiberglass"):
        growth_mm("fiberglass", 10)
    with pytest.raises(JointError, match="more than 0"):
        longest_run_m("aluminum", 0)


def test_a_ladder_is_spliced_at_every_section_and_fitting():
    # Two runs of 12 ft sections: 5 m and 4 m less the bend, and the bend's two mouths.
    lay = hall(tray("A", (500, 1000), (5500, 1000), (5500, 5000)))
    found = joints(lay)
    assert kinds(lay) == {"splice": 3}
    bend = next(c for c in components(lay) if c.kind == "bend")
    mouths = {j.at[:2] for j in found if j.refs == (bend.key,)}
    assert mouths == {(5500 - bend.reach_mm, 1000), (5500, 1000 + bend.reach_mm)}


def test_a_basket_turned_on_site_takes_a_jumper():
    lay = hall(tray("A", (500, 1000), (3000, 1000), (3000, 3000), product=BASKET))
    [turn] = [j for j in joints(lay) if j.kind == "site-turn"]
    assert turn.jumpers == 1 and turn.at[:2] == (3000, 1000)


def test_a_hotter_place_takes_more_expansion_splices():
    lay = hall(tray("A", (500, 1000), (99500, 1000)), size=(100000, 3000))
    assert kinds(lay)["expansion"] == 1
    assert kinds(lay, change_c=50)["expansion"] == math.ceil(99 / longest_run_m("aluminum", 50)) - 1
    [p] = check_joints(lay)
    assert p.kind == "tray-expansion" and "32 mm" in p.message


def test_a_gap_is_between_two_trays_that_face_each_other():
    a = tray("A", (500, 1000), (4000, 1000))
    assert "gap" in kinds(hall(a, tray("B", (4600, 1000), (8000, 1000))))
    assert "gap" not in kinds(hall(a, tray("B", (4000, 1000), (8000, 1000))))  # spliced
    assert "gap" not in kinds(hall(a, tray("B", (500, 1800), (4000, 1800))))  # side by side
    assert "gap" not in kinds(hall(a, tray("B", (6000, 1000), (8000, 1000))))  # too far
    power = tray("B", (4600, 1000), (8000, 1000), service="power")
    assert "gap" not in kinds(hall(a, power))


def test_a_gap_is_marked_where_it_is():
    lay = hall(tray("A", (500, 1000), (4000, 1000)), tray("B", (4600, 1000), (8000, 1000)))
    [issue] = route(lay, ["A", "B"]).review()
    assert (issue.problem.kind, issue.shape, issue.at) == ("tray-gap", "point", (4300, 1000, 2700))


def test_fiberglass_has_nothing_to_bond():
    lay = hall(
        tray("A", (500, 1000), (4000, 1000), finish="fiberglass"),
        tray("B", (4600, 1000), (8000, 1000), finish="fiberglass"),
    )
    assert joints(lay) == [] and check_joints(lay) == []


def test_every_joint_says_why():
    assert set(joint_kinds()) == {"splice", "expansion", "hinge", "site-turn", "gap",
                                  "building"}  # fmt: skip
    assert all(r["why"] and r["source"] for r in joint_kinds().values())


# --- the fittings between two lengths -------------------------------------------------------------


def test_a_splice_takes_no_tray():
    lay = hall(tray("A", (500, 1000), (3000, 1000)), tray("B", (3000, 1000), (6000, 1000)))
    parts = components(lay)
    assert sum(c.length_mm for c in parts if c.kind == "segment") == pytest.approx(5500)
    [plate] = [c for c in parts if c.kind == "connector"]
    assert plate.reach_mm == 0
    assert any("Splice" in name for _, _, _, name, _ in bom(lay))


def shape(lay, kind):
    model = ifc_model(lay, detail="fine")
    [key] = [c.key for c in components(lay) if c.kind == kind]
    return next(e for e in model.elements if e.key == key).geometry


def test_a_reducer_narrows_and_has_rungs():
    lay = hall(tray("A", (500, 1000), (3000, 1000)), tray("B", (3000, 1000), (6000, 1000)))
    lay.pathways[0] = Pathway("A", ((500, 1000), (3000, 1000)), 609.6, 2700,
                              product="generic:ladder-24x4")  # fmt: skip
    prisms = [g for g in shape(lay, "reducer") if g.kind == "prism"]
    across = sorted(max(y for _, y in g.outline) - min(y for _, y in g.outline) for g in prisms)
    assert across[0] < 200 and 304.8 < across[-1] < 620  # its rails, then its widest rung


def test_a_basket_splits_upward_in_wire():
    lay = hall(tray("A", (500, 2000), (6000, 2000), product=BASKET),
               tray("B", (3000, 2000), (3000, 5000), product=BASKET, z=3400),
               ceiling_mm=4500)  # fmt: skip
    wires = shape(lay, "vertical-tee")
    assert wires and {g.kind for g in wires} == {"disk"}
    xs = [x for g in wires for x, _, _ in g.path]
    assert min(xs) == pytest.approx(-max(xs), abs=1)  # both arms of it


# --- the parts that go in one place ---------------------------------------------------------------


def counted(lay, **kw):
    return {slug.removeprefix("generic:"): n for n, _, slug, _, _ in bom(lay, **kw)}


def test_an_expansion_splice_takes_the_place_of_a_plain_one():
    lay = hall(tray("A", (500, 1000), (99500, 1000)), size=(100000, 3000))
    plain, bonded = counted(lay), counted(lay, bonding=True)
    assert "bonding-jumper" not in plain
    assert bonded["expansion-splice-kit"] == 1 and bonded["bonding-jumper"] == 2
    assert bonded["splice-plate-kit"] == plain["splice-plate-kit"] - 1
    [j] = [j for j in joints(lay) if j.kind == "expansion"]
    sections = (j.at[0] - 500) / (12 * 304.8)
    assert sections == pytest.approx(round(sections))  # where two sections meet
    model = ifc_model(lay, bonding=True)
    assert {j.key, f"{j.key}:plates"} <= {e.key for e in model.elements}
    assert j.key not in {e.key for e in ifc_model(lay).elements}


def test_a_jumper_reaches_both_trays_across_a_gap():
    lay = hall(tray("A", (500, 1000), (4000, 1000)), tray("B", (4600, 1000), (8000, 1000)))
    [e] = [e for e in ifc_model(lay, bonding=True).elements if e.key == "joint:gap:B"]
    path = e.geometry[0].path
    ends = sorted(e.origin[0] + x for x in (path[0][0], path[-1][0]))
    assert ends[0] < 4000 and ends[1] > 4600
    assert min(z for _, _, z in path) < path[0][2] - 50  # it hangs slack


def test_a_blind_end_closes_only_a_free_end():
    fitted = ("blind-end",)
    a = tray("A", (500, 1000), (4000, 1000), fitted=fitted)
    b = tray("B", (4000, 1000), (4000, 5000), fitted=fitted)
    lay = hall(a, b)
    ends = [c for c in components(lay) if c.kind == "blind-end"]
    assert [(c.key, c.points[0][:2], c.arms[0]) for c in ends] == [
        ("blind-end:A:start", (500, 1000), (-1, 0)),
        ("blind-end:B:end", (4000, 5000), (0, 1)),
    ]
    assert counted(lay)["ladder-12x4-blind-end"] == 2


def test_a_hinged_splice_makes_the_turn_no_bend_is_made_for():
    turn = ((500, 1000), (3000, 1000), (5000, 1500))  # 14 degrees
    [p] = check_moves(hall(tray("A", *turn)))
    assert p.kind == "tray-angle"
    lay = hall(tray("A", *turn, fitted=("hinged-splice",)))
    assert check_moves(lay) == []
    [hinge] = [c for c in components(lay) if c.kind == "bend"]
    assert hinge.radius_mm == 0 and hinge.fitted == ("hinged-splice",)
    assert hinge.reach_mm == pytest.approx(
        hinge.width_mm / 2 * math.tan(math.radians(hinge.angle_deg / 2)), abs=0.1
    )
    parts = counted(lay)
    assert parts["hinged-splice-kit"] == 1
    assert not any("bend" in name for name in parts)
    assert kinds(lay) == {"hinge": 1}


def test_a_made_angle_keeps_its_bend():
    lay = hall(tray("A", (500, 1000), (3000, 1000), (3000, 3000), fitted=("hinged-splice",)))
    assert "ladder-12x4-bend-90" in counted(lay)


def test_a_bottom_drop_out_is_in_the_middle_of_the_tray():
    way = tray("A", (500, 1000), (4000, 1000), fitted=("bottom-drop-out",))
    lay = hall(way)
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="R1"), 2000, 500)
    [out] = [c for c in components(lay) if c.kind == "waterfall"]
    assert out.points[0][1] == 1000
    assert check_waterfalls(lay) == []
    assert counted(lay)["ladder-12x4-bottom-drop-out"] == 1


# --- through a wall, up in the open, and at an angle ----------------------------------------------


@pytest.mark.parametrize(("width_mm", "what"), [(450, "cable-tray"), (200, "cables")])
def test_a_tray_goes_through_an_opening_larger_than_it(width_mm, what):
    lay = hall(tray("A", (500, 1000), (8000, 1000)))
    lay.barriers.append(RatedBarrier("Wall", ((4000, 0), (4000, 8000)), 2))
    lay.pathway_items.append(
        Sleeve("S-1", 4000, 1000, kind="slot", width_mm=width_mm, depth_mm=250, rated=True)
    )
    assert [p.penetrant for p in penetrations(lay)] == [what]


def test_a_riser_hung_on_rods_loads_its_trapezes():
    lay = hall(
        tray("Low", (500, 4000), (8000, 4000)),
        tray("High", (8000, 4000), (15000, 4000), z=7300),
        ceiling_mm=9000,
    )
    parts = components(lay)
    riser = next(c for c in parts if c.kind == "riser")
    held = [c.key for c in parts if c.kind == "support" and c.key.startswith(riser.key)]
    share = tributaries_mm(parts)
    assert held
    assert all(share[k] == pytest.approx(riser.length_mm / (len(held) + 1), abs=0.1) for k in held)
    assert check_trapezes(lay)


def test_a_run_at_an_angle_is_drawn_at_that_angle():
    lay = hall(tray("A", (500, 1000), (4000, 1000), (6000, 3000)))
    [drawn] = [i for i in floor_plan(lay).items if isinstance(i, Group) and i.title == "A"]
    run = [i for i in drawn.items if isinstance(i, (Polygon, Rect)) and i.title == "A"]
    assert [type(i) for i in run] == [Rect, Polygon]
    long = [math.dist(a, b) for a, b in zip(run[1].points, run[1].points[1:], strict=False)]
    assert min(long) == pytest.approx(304.8, abs=6)  # its width, on the slant


# --- the guide's gallery --------------------------------------------------------------------------


def test_the_gallery_draws_every_fitting():
    path = Path(__file__).parents[1] / "examples" / "guides" / "cable_tray.py"
    spec = importlib.util.spec_from_file_location("cable_tray_figures", path)
    figures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(figures)
    assert figures.gallery("ladder").items  # it raises when it lacks a kind
    kept, figures.MOVES = figures.MOVES, figures.MOVES[:5]
    with pytest.raises(ValueError, match="cross"):
        figures.gallery("ladder")
    figures.MOVES = kept
    assert figures.raceway_gallery().items
    figures.DUCTS = figures.DUCTS[:-1]
    with pytest.raises(ValueError, match="island-tee"):
        figures.raceway_gallery()


# --- a splice and the supports beside it ----------------------------------------------------------


@pytest.mark.parametrize("length_mm", [6000, 14630.4, 25000, 99000])
def test_no_support_stands_on_a_splice(length_mm):
    lay = hall(tray("A", (500, 1000), (500 + length_mm, 1000)), size=(length_mm + 1000, 3000))
    splices = [j.at[0] for j in joints(lay) if j.kind in ("splice", "expansion")]
    held = [c.points[0][0] for c in components(lay) if c.kind == "support"]
    assert splices
    assert min(abs(s - x) for s in splices for x in held) >= SPLICE_CLEAR_MM - 0.1
    assert check_supports(lay) == []
