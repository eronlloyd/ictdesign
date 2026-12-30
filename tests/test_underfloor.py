"""Trays under a raised floor: pedestals, depth, crossings, brackets and cable cutouts."""

import random
from dataclasses import replace

import pytest

from ictdesign.draw import Rect, Text
from ictdesign.pathways.components import components
from ictdesign.pathways.detail import counts
from ictdesign.pathways.racking import load_kg_per_m
from ictdesign.pathways.trapezes import rated_kg_per_m
from ictdesign.pathways.underfloor import (
    between_posts,
    bracket_loads,
    brackets,
    check_brackets,
    check_cutouts,
    check_fittings,
    check_stands,
    check_underfloor,
    cutout,
    space,
    underfloor_plan,
    underfloor_section,
    with_cutouts,
)
from ictdesign.spaces.floor import Floor, Grid, Layout, Pathway, Structure, rect
from ictdesign.spaces.hall import SectionLine
from ictdesign.spaces.raised_floor import FloorLoad, RaisedFloor, RaisedFloorError


def room(height_mm=600, **kw):
    return RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600), height_mm=height_mm, **kw)


def run(name, *points, width_mm=300, z=-300, service="telecom", kind="underfloor", depth_mm=100):
    return Pathway(name, points, width_mm, z, kind, service, depth_mm=depth_mm)


def kinds(problems):
    return [p.kind for p in problems]


# --- what is in the way --------------------------------------------------------------------


def test_the_space_under_the_floor():
    # by hand: 600 less 75 of panel and stringer; 600 less a 7/8 in (22.2 mm) post
    room_ = space(room())
    assert (room_.clear_mm, room_.between_mm) == (525, 577.8)


def test_a_run_down_the_middle_of_a_lane_is_clear():
    assert check_underfloor(room(), [run("A", (300, 1500), (5700, 1500))]) == []


def test_a_run_on_a_line_of_posts_names_them():
    found = check_underfloor(room(), [run("A", (900, 1200), (2700, 1200))])
    assert kinds(found) == ["underfloor-post"]
    # the run's box reaches half its width past its ends: x from 750 to 2850
    posts = {p.name for p in room().pedestals if p.y_mm == 1200 and 750 < p.x_mm < 2850}
    assert set(found[0].refs[1:]) == posts
    assert len(posts) == 3


def test_a_run_wider_than_a_lane_is_told_so():
    found = check_underfloor(room(), [run("A", (300, 1500), (5700, 1500), width_mm=570)])
    assert "too wide for the 578 mm between two posts" in found[0].message


@pytest.mark.parametrize(
    ("z", "level"), [(-600, None), (-225, None), (-224, "warning"), (-175, "warning"),
                     (-174, "error"), (-601, "error")])  # fmt: skip
def test_the_depth(z, level):
    found = check_underfloor(room(), [run("A", (300, 1500), (5700, 1500), z=z)])
    assert [p.severity for p in found] == ([level] if level else [])


def test_an_overhead_tray_is_left_out():
    way = run("A", (900, 1200), (2700, 1200), z=2700, kind="overhead")
    assert check_underfloor(room(), [way]) == []
    assert between_posts(room(), [way]) == [way]


def test_runs_cross_only_at_separate_heights():
    a = run("A", (300, 1500), (5700, 1500))
    b = run("B", (2700, 300), (2700, 3300), z=-350)
    assert kinds(check_underfloor(room(), [a, b])) == ["pathway-crossing"]
    assert check_underfloor(room(), [a, replace(b, elevation_mm=-400)]) == []
    # at one height a fitting joins two telecom trays, but never one to a power tray
    flat = replace(b, elevation_mm=-300)
    assert check_underfloor(room(), [a, flat]) == []
    assert kinds(check_underfloor(room(), [a, replace(flat, service="power")])) == [
        "pathway-crossing"
    ]


def test_columns_and_airflow_panels():
    a = run("A", (300, 1500), (5700, 1500))
    floor = room(columns=((2500, 1300, 2900, 1700),))
    assert "underfloor-column" in kinds(check_underfloor(floor, [a]))


@pytest.mark.parametrize(("radius_mm", "found"), [(152.4, []), (400, ["underfloor-fitting"])])
def test_a_fittings_corner_can_reach_a_pedestal(radius_mm, found):
    ways = [run("A", (300, 1500), (2700, 1500), width_mm=450),
            run("B", (2700, 1500), (2700, 3300), width_mm=450)]  # fmt: skip
    ways = [replace(w, bend_radius_mm=radius_mm) for w in ways]
    assert check_underfloor(room(), ways) == []
    assert kinds(check_fittings(room(), components(laid(*ways)))) == found


# --- moving a run --------------------------------------------------------------------------


def test_joined_runs_move_together():
    a, b = run("A", (300, 1500), (2400, 1500), z=-200), run("B", (2400, 1500), (2400, 3300), z=-200)
    a, b = between_posts(room(), [a, b])
    assert a.points[-1] == b.points[0]
    assert a.elevation_mm == b.elevation_mm == -225
    assert check_underfloor(room(), [a, b]) == []


def test_a_tee_follows_the_run_it_joins():
    a, b = run("A", (300, 1200), (5700, 1200)), run("B", (2700, 1200), (2700, 3300))
    a, b = between_posts(room(), [a, b])
    assert b.points[0][1] == a.points[0][1] != 1200


def test_a_moved_run_is_always_clear():
    rng = random.Random(7)
    for _ in range(150):
        # ends in the middle of a tile, so that they clear the posts too
        x0, x1 = (300 + 600 * rng.randrange(0, 5), 300 + 600 * rng.randrange(5, 10))
        way = run("A", (x0, y := rng.uniform(100, 3500)), (x1, y), width_mm=rng.uniform(50, 550),
                  z=rng.uniform(-590, -100), depth_mm=rng.choice([50, 100, 150]))  # fmt: skip
        if way.elevation_mm < -600:
            continue
        (moved,) = between_posts(room(), [way])
        assert check_underfloor(room(), [moved]) == [], way
        assert between_posts(room(), [moved]) == [moved]


@pytest.mark.parametrize(
    ("way", "says"),
    [
        (run("A", (300, 1500), (5700, 1500), width_mm=570), "too wide"),
        (run("A", (300, 1500), (5700, 1500), depth_mm=500), "too deep"),
        (run("A", (300, 300), (5700, 1500)), "isn't square"),
    ],
)
def test_a_run_that_cannot_fit(way, says):
    with pytest.raises(RaisedFloorError, match=says):
        between_posts(room(), [way])


# --- brackets ------------------------------------------------------------------------------


def laid(*ways):
    structure = Structure(raised_floor_mm=600, tile_mm=600)
    return Layout(Floor("S", rect(0, 0, 6000, 3600), structure=structure), pathways=list(ways))


def test_the_brackets_carry_the_whole_run():
    way = replace(
        run("A", (300, 1400), (5700, 1400), width_mm=304.8), product="generic:basket-12x4"
    )
    loads, unknown = bracket_loads(room(), laid(way), kg_per_m={"A": 5})
    assert unknown == []
    (tray,) = [c for c in components(laid(way)) if c.kind == "segment"][:1]
    kn_m = (rated_kg_per_m(tray) + 5) * 9.80665 / 1000
    # each pair is checked for the more of its halfway share and its share of a tray that runs on
    assert 5.4 * kn_m < sum(b.load_kn for b in loads) < 5.6 * kn_m
    # each pair holds 0.6 m; the near posts are 200 mm away, so they take two thirds
    assert max(b.load_kn for b in loads) == pytest.approx(0.6 * kn_m * 2 / 3, rel=0.06)


def test_brackets_and_racking_take_one_load():
    way = replace(
        run("A", (300, 1500), (5700, 1500), width_mm=304.8), product="generic:basket-12x4"
    )
    held = [c for c in brackets(room(), components(laid(way))) if c.mount == "bracket"]
    assert [c.points[0][0] for c in held] == [600 * n for n in range(1, 10)]
    assert not [c for c in held if c.mount == "stand"]
    # 25 kg/m2 of our own for the tray over its rated load, as racking.loads_on takes it
    assert load_kg_per_m(held[0]) == pytest.approx(rated_kg_per_m(held[0]) + 25 * 0.3048)


def test_a_heavy_run_is_over_its_brackets():
    layout = laid(replace(run("A", (300, 1500), (5700, 1500)), product="generic:wireway-4x4"))
    loads, (problem,) = bracket_loads(room(), layout)
    assert problem.kind == "load-unknown"
    assert check_brackets(loads) == []
    (found,) = check_brackets(bracket_loads(room(), layout, kg_per_m={"A": 600})[0])
    assert "337 lb" in found.message
    with pytest.raises(RaisedFloorError, match="No bracket"):
        check_brackets([], bracket_slug="nope")
    with pytest.raises(RaisedFloorError, match="No pathway named B"):
        bracket_loads(room(), layout, kg_per_m={"B": 1})
    with pytest.raises(RaisedFloorError, match="no posts"):
        bracket_loads(room(), laid(run("B", (300, 3700), (5700, 3700))))


# --- cutouts -------------------------------------------------------------------------------


def test_a_grommets_opening_is_its_makers():
    # by hand: 235 by 171 in the middle of AB02, 600 to 1200 both ways
    assert cutout(room(), "AB02") == (782.5, 814.5, 1017.5, 985.5)
    assert cutout(room(), "AB02", "east") == (1010, 782.5, 1200, 1017.5)
    assert cutout(room(), "AB02", "north")[1] == 600


@pytest.mark.parametrize("side", ["", "north", "south", "east", "west"])
def test_its_places_pass_the_check(side):
    floor = with_cutouts(room(), [cutout(room(), "AB02", side)])
    assert check_cutouts(floor) == []
    assert [t.name for t in floor.tiles if t.cut] == ["AB02"]


def test_what_is_wrong_with_a_cutout():
    one = cutout(room(), "AB02")
    for box, kind in (((620, 800, 800, 900), "cutout-edge"), ((500, 800, 800, 900), "cutout-tile"),
                      ((9000, 0, 9100, 100), "cutout-tile")):  # fmt: skip
        assert kinds(check_cutouts(with_cutouts(room(), [box]))) == [kind]
    assert kinds(check_cutouts(with_cutouts(room(), [one, one]))) == ["cutout-second"]
    with pytest.raises(RaisedFloorError, match="No tile"):
        cutout(room(), "ZZ99")
    with pytest.raises(RaisedFloorError, match="not “up”"):
        cutout(room(), "AB02", "up")


# --- drawing -------------------------------------------------------------------------------


def test_the_plan_rings_only_the_posts_in_the_way():
    way = run("A", (900, 1200), (2700, 1200))
    titles = [getattr(s, "title", "") for s in underfloor_plan(room(), laid(way)).items]
    assert sum(str(t).endswith("in the way") for t in titles) == 3
    (moved,) = between_posts(room(), [way])
    titles = [getattr(s, "title", "") for s in underfloor_plan(room(), laid(moved)).items]
    assert not any(str(t).endswith("in the way") for t in titles)


def test_the_plan_draws_the_trays_as_overhead():
    ways = [run("A", (300, 1500), (2700, 1500)), run("B", (2700, 1500), (2700, 3300))]
    drawn = counts(underfloor_plan(room(), laid(*ways)))
    assert drawn["bend"] == 1
    assert drawn["support"] == sum(c.kind == "support" for c in components(laid(*ways)))


@pytest.mark.parametrize("flip", [False, True])
def test_the_section_is_to_scale(flip):
    ends = [(1500, 0), (1500, 3600)]
    line = SectionLine("A", *(ends[::-1] if flip else ends))
    d = underfloor_section(room(), laid(run("A", (300, 1500), (5700, 1500))), line)
    (tray,) = [s for s in d.items if isinstance(s, Rect) and s.title == "A"]
    assert (tray.x, tray.y, tray.w, tray.h) == (3600 - 1650 if flip else 1350, 200, 300, 100)
    assert "525 mm" in [s.text for s in d.items if isinstance(s, Text)]
    with pytest.raises(RaisedFloorError, match="misses"):
        underfloor_section(room(), laid(), SectionLine("A", (9000, 0), (9000, 900)))


def test_a_racks_name_stays_clear_of_a_cutout():
    rack = FloorLoad("R1", (600, 600, 1200, 1670), 500)
    floor = with_cutouts(room(), [cutout(room(), "AB02")])
    heights = [
        next(
            i.y
            for i in underfloor_plan(f, laid(), [rack]).items
            if isinstance(i, Text) and i.text == "R1"
        )
        for f in (room(), floor)
    ]
    assert heights == [600 + 1070 / 4, 600 + 1070 * 3 / 4]


def test_stands_clear_the_base_plates():
    def stands(way):
        return check_stands(room(), components(laid(way)))

    # 1372 clears the posts of the line at 1200 by 10 mm, but not their 102 mm bases
    near = run("A", (0, 1372), (6000, 1372))
    assert check_underfloor(room(), [near]) == []
    assert "stand-pedestal" in kinds(stands(near))
    (moved,) = between_posts(room(), [near])
    assert moved.points[0][1] == 1200 + 51 + 10 + 150
    assert stands(moved) == []
