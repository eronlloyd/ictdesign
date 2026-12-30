"""Fiber raceway's own brackets, slack sections and the tubes from its exits (#1081)."""

import math
from dataclasses import replace

import pytest

from ictdesign.ifc import ifc_model
from ictdesign.pathways import tray_supports
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import components, rods
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.raceway_parts import order_list
from ictdesign.pathways.raceways import (
    RacewayError,
    check,
    slack_loop_m,
    slack_section,
    tube_fit,
    tube_length_ft,
)
from ictdesign.pathways.underfloor import (
    bracket_loads,
    check_brackets,
    check_underfloor,
    on_posts,
    underfloor_plan,
)
from ictdesign.spaces.floor import Floor, Grid, Layout, Pathway, PlacedRack, rect
from ictdesign.spaces.floor_move import moved
from ictdesign.spaces.hall import top_mm
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import RaisedFloor

WIDE = {"2x2": 50.8, "4x4": 101.6, "6x4": 152.4, "12x4": 304.8, "24x4": 609.6}


def run(size="6x4", y=1000, x=(500, 6500), z=2500, **kw):
    made = f"generic:raceway-{size}"
    return Pathway("FR", ((x[0], y), (x[1], y)), WIDE[size], z, product=made, **kw)


def hall(*ways, racks=(), ceiling_mm=3200):
    lay = Layout(Floor("Hall", rect(0, 0, 8000, 6000), ceiling_mm=ceiling_mm))
    lay.pathways += ways
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    for i, (x, y) in enumerate(racks, 1):
        lay.racks.append(PlacedRack(Rack(cabinet, name=f"R{i}"), x, y))
    return lay


def held(lay):
    return [c for c in components(lay) if c.kind == "support" and c.pathway == "FR"]


# --- brackets ------------------------------------------------------------------------------


def test_the_rod_is_beside_the_raceway_and_away_from_its_exits():
    # the racks are south of the run, so its exits face south and the rods stand north of it
    lay = hall(run(held_by="rod-bracket"), racks=((1000, 1100), (3000, 1100)))
    for way in (lay.pathways[0], lay.pathways[0].reversed()):
        lay.pathways[0] = way
        spots = [q for c in held(lay) for q in rods(c)]
        assert len(spots) == len(held(lay)) >= 4
        assert all(y == pytest.approx(1000 - 4.96 * 25.4) for _, y in spots)  # 126 mm


@pytest.mark.parametrize(("slug", "over"), [("c-bracket", 304.8), ("c-bracket-low", 203.2)])
def test_a_c_brackets_rod_stops_over_the_raceway(slug, over):
    lay = hall(run(held_by=slug))
    c = held(lay)[0]
    (spot, low) = tray_supports.rod_at(c)
    assert spot == c.points[0][:2] and low == pytest.approx(2500 + over)
    [rod_m] = [n for n, unit, part, *_ in bom(lay) if part.startswith("generic:rod")]
    assert rod_m == pytest.approx(len(held(lay)) * (700 - over) / 1000, abs=0.01)


def test_a_c_bracket_needs_room_under_the_ceiling():
    lay = hall(run(held_by="c-bracket"), ceiling_mm=2750)
    assert {c.mount for c in held(lay)} == {"trapeze"}
    assert tray_supports.check(lay)[0].kind == "support-room"
    lay.pathways[0] = replace(lay.pathways[0], held_by="c-bracket-low")
    assert {c.mount for c in held(lay)} == {"c-bracket-low"}


def test_a_ladder_rack_holds_what_is_right_over_it():
    runway = Pathway("LR", ((500, 1000), (4000, 1000)), 304.8, 2400, carrier="runway", depth_mm=38)
    lay = hall(run(z=2448, held_by="ladder-rack-bracket"), runway)
    mounts = [c.mount for c in sorted(held(lay), key=lambda c: c.points[0][0])]
    assert mounts[:3] == ["ladder-rack-bracket"] * 3 and mounts[-1] == "trapeze"
    lay.pathways[0] = run(x=(500, 4000), z=2600, held_by="ladder-rack-bracket")
    first = tray_supports.check(lay)[0]
    assert first.kind == "support-runway"
    assert "2448 mm" in first.message.replace(",", "")


@pytest.mark.parametrize("size", ["2x2", "24x4"])
def test_brackets_no_one_makes_give_trapezes(size):
    lay = hall(run(size, held_by="rod-bracket"))
    assert {c.mount for c in held(lay)} == {"trapeze"}
    assert [p.kind for p in tray_supports.check(lay)] == ["support-width"]


def test_an_unrated_bracket_is_a_warning_and_is_never_chosen():
    [found] = tray_supports.check(hall(run(held_by="rod-bracket")))
    assert (found.kind, found.severity) == ("support-unrated", "warning")
    assert tray_supports.spacing_m("rod-bracket", 152.4, 10) == pytest.approx(1.524)
    with pytest.raises(Exception, match="No rod support holds"):
        tray_supports.choose("rod", 152.4, 1)


def test_brackets_are_ordered_by_number():
    numbers = {line.slug: line.number for line in order_list(
        hall(run("12x4", held_by="rod-bracket")), "fiberguide")}  # fmt: skip
    assert numbers["12x4-rod-bracket"] == "FGS-HNTR-F-5/8"
    assert "bracket" not in numbers
    parts = [part for _, _, part, *_ in bom(hall(run("12x4", held_by="rod-bracket")))]
    assert "generic:rod-5-8" in parts


def test_a_raised_floors_pedestals_hold_a_raceway():
    floor = RaisedFloor(rect(0, 0, 3600, 2400), Grid(pitch_mm=600), height_mm=600)
    way = run(y=860, x=(0, 3600), z=-250, kind="underfloor", held_by="post-bracket")
    lay = hall(way)
    assert {c.mount for c in held(lay)} == {"stand"}  # it doesn't know the floor
    on = [c for c in on_posts(floor, lay) if c.kind == "support"]
    assert [c.points[1] for c in on] == [(600.0 * n, 600.0, -250) for n in range(7)]
    loads, _ = bracket_loads(floor, lay)
    # by hand: 7.1 lb/ft of cords is 10.566 kg/m, and 25 kg/m2 over 152.4 mm is 3.81 kg/m
    kn_per_m = 14.376 * 9.80665 / 1000
    # a beam over six equal spans: 1.134 spans on the second post, 1.019 on the middle one, and
    # never less than halfway to the next post
    spans = (0.5, 1.134, 1, 1.019, 1, 1.134, 0.5)
    assert [b.load_kn for b in loads] == pytest.approx(
        [0.6 * n * kn_per_m for n in spans], abs=2e-3
    )
    assert [p.kind for p in check_brackets(loads)] == ["bracket-unrated"]
    assert check_underfloor(floor, [way]) == []
    [line] = [x for x in order_list(lay, "fiberguide", raised_floor=floor) if "post" in x.slug]
    assert (line.quantity, line.number) == (7, "FGS-HUFB-A")
    keys = [e.key for e in ifc_model(lay, raised_floor=floor).elements]
    assert sum(k.endswith(":bracket") for k in keys) == 7
    assert "post-bracket" in str(underfloor_plan(floor, lay).items)


def test_a_raceway_out_of_reach_of_the_pedestals_keeps_its_stands():
    floor = RaisedFloor(rect(0, 0, 3600, 2400), Grid(pitch_mm=600), height_mm=600)
    way = run(y=900, x=(0, 3600), z=-250, kind="underfloor", held_by="post-bracket")
    assert {c.mount for c in on_posts(floor, hall(way)) if c.kind == "support"} == {"stand"}
    [found] = check_underfloor(floor, [way])
    assert found.kind == "underfloor-reach" and "295 mm" in found.message
    wide = run("12x4", y=900, x=(0, 3600), z=-250, kind="underfloor", held_by="post-bracket")
    assert "No post-bracket is made" in check_underfloor(floor, [wide])[0].message


# --- slack ---------------------------------------------------------------------------------


def sections(lay):
    return [(c.points[0][0], c.points[1][0], len(c.spools))
            for c in components(lay) if c.kind == "segment"]  # fmt: skip


def test_a_slack_section_is_centered_where_it_is_asked_for():
    lay = hall(run(slack_at=((3000, 1000),)))
    assert sections(lay) == [(500, 2085.6, 0), (2085.6, 3914.4, 5), (3914.4, 5743.2, 0),
                             (5743.2, 6500, 0)]  # fmt: skip
    assert check(lay) == []
    made = {line.slug: line.quantity for line in order_list(lay, "fiberguide")}
    assert (made["6x4-slack-section"], made["6x4-straight"], made["6x4-junction"]) == (1, 3, 3)


def test_slack_sections_keep_clear_of_the_ends_and_of_each_other():
    lay = hall(run(slack_at=((600, 1000), (1000, 1000), (6400, 1000))))
    spooled = [s[:2] for s in sections(lay) if s[2]]
    assert spooled == [(500, 2328.8), (2328.8, 4157.6), (4671.2, 6500)]
    assert check(lay) == []


def test_slack_with_no_room_or_not_made_is_an_error():
    short = hall(run(x=(500, 2000), slack_at=((1000, 1000),)))
    assert [p.kind for p in check(short)] == ["raceway-slack"]
    off = hall(run(slack_at=((1000, 1500),)))
    assert "no room" in check(off)[0].message
    assert "not made" in check(hall(run("4x4", slack_at=((3000, 1000),))))[0].message
    whole = hall(run(slack_at=((3000, 1000),)))
    assert "Panduit" in check(whole, maker="fiberrunner")[0].message
    ladder = Pathway("T", ((500, 1000), (6500, 1000)), slack_at=((3000, 1000),))
    assert "not a fiber raceway" in check(hall(ladder))[0].message


def test_a_loop_goes_round_the_spools():
    assert len(slack_section().spools_mm) == 5
    assert slack_loop_m(1) == round(math.pi * 0.089, 2)
    assert slack_loop_m(5) == round(2 * 4 * 0.305 + math.pi * 0.089, 2)
    with pytest.raises(RacewayError, match="1 to 5"):
        slack_loop_m(6)


def test_slack_goes_with_its_raceway():
    lay = hall(run(slack_at=((3000, 1000),)))
    assert moved(lay, (100, 200)).pathways[0].slack_at == ((3100, 1200),)
    assert "spool" in str(pathway_plan(lay).items)


# --- tubes ---------------------------------------------------------------------------------


def exits(lay):
    return [c for c in components(lay) if c.kind == "waterfall"]


def test_a_tube_leads_from_the_exit_to_the_top_of_its_rack():
    lay = hall(run(y=1300), racks=((1000, 900),))
    [out] = exits(lay)
    [tube] = out.tubes
    assert tube[0][2] == pytest.approx(2500 - 50.8)
    assert tube[-1][2] == top_mm(lay.racks[0])
    x0, y0, x1, y1 = lay.racks[0].box_mm
    assert x0 < tube[-1][0] < x1 and y0 < tube[-1][1] < y1


def test_a_4_in_exit_takes_two_tubes_and_a_flare_none():
    one = hall(run(y=1300, fitted=("side-exit-4",)), racks=((1000, 900),))
    [out] = exits(one)
    assert len(out.tubes) == 2 and out.tubes[0][0][0] != out.tubes[1][0][0]
    made = {line.slug: (line.quantity, line.number) for line in order_list(one, "fiberguide")}
    assert made["tube-2in-5ft"] == (2, "FGS-MIDY-5F")
    assert made["4x4-tube-adapter-2"] == (1, "FGS-KT03-ANH")
    assert tube_fit("trumpet-flare", 152.4, 101.6) is None
    assert tube_fit("side-exit-12", 304.8, 101.6) is None


def test_a_high_raceway_takes_a_longer_tube():
    lay = hall(run(y=1300, z=4000), racks=((1000, 900),), ceiling_mm=5000)
    slugs = [part for _, _, part, *_ in bom(lay)]
    assert "generic:raceway-tube-2in-10ft" in slugs  # 1.95 m, over 5 ft
    assert (tube_length_ft(1524), tube_length_ft(1525)) == (5, 10)
    with pytest.raises(RacewayError, match="No tube"):
        tube_length_ft(80_000)


def test_no_tube_goes_up_to_a_rack():
    lay = hall(run(y=1300, z=2000), racks=((1000, 900),))
    assert exits(lay)[0].tubes == ()
    assert not [part for _, _, part, *_ in bom(lay) if "tube" in part]
