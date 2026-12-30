"""Makers' structural ceiling grids (#1138): their ratings at one safety factor, and loads on them
against hand calculations."""

import doctest

import pytest

from ictdesign.pathways.grids import hung_from
from ictdesign.planning.floor.hall_file import HallCeiling, example, loads
from ictdesign.planning.floor.hall_results import _ceiling
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.supports import makers_grids
from ictdesign.supports.makers_grids import Hung, check_grid, choose, ratings, systems
from ictdesign.supports.strut import SupportError
from ictdesign.units import lb_to_kg

BAY = 1219.2
ROOM = (0, 0, 4 * BAY, 4 * BAY)


def at(slug, along=4, across=4, **kw):
    return next(r for r in ratings(slug, **kw) if (r.along_ft, r.across_ft) == (along, across))


def test_doctests():
    assert doctest.testmod(makers_grids).failed == 0


def test_every_row_says_where_it_is_from():
    assert len(systems()) == 6
    for s in systems():
        assert "needs validation" in s.source
        assert s.safety_on in ("load", "yield", "none")


def test_ratings_at_one_safety_factor():
    # Gordon prints an ultimate load of 69 lb/ft2, so half of it at a factor of 2. Its point load is
    # set by the sag, which stays.
    assert at("gordon-grid-pro").uniform_lb_per_ft2 == 34.5
    assert at("gordon-grid-pro").point_lb == 357
    assert at("gordon-grid-pro", safety_factor=None).uniform_lb_per_ft2 == 69
    # Armstrong takes 1.67 off the load at yield: 75 x 1.67 / 2 = 62.6.
    assert at("armstrong-dynamax").uniform_lb_per_ft2 == 62.6
    # A lower factor never raises what the maker prints.
    low = at("tate-strut", safety_factor=1)
    assert (low.uniform_lb_per_ft2, low.point_lb, low.safety_factor) == (219, 1750, 2)


def test_a_factor_or_a_system_that_cannot_be():
    with pytest.raises(SupportError, match="1 or more"):
        ratings(safety_factor=0.5)
    with pytest.raises(SupportError, match="tate-strut"):
        ratings("tate")


def test_a_spread_load_by_hand():
    # 50 lb/ft2 over 16 ft2 is 800 lb a bay: half of it over two bays uses 50 %.
    two = Hung("Lights", (0, 0, 2 * BAY, BAY), lb_to_kg(800))
    c = check_grid(at("tate-grid"), [two], ROOM)
    assert (c.uniform_pct, c.point_pct, c.hangers) == (50.0, 0, 25)
    # The hanger between the two bays takes a quarter of each, 200 lb, and the grid's own weight:
    # two quarter bays at the room's edge are 7.2 lb, four inside it 0.9 lb/ft2 x 16 ft2 = 14.4 lb.
    assert c.hanger_pct == pytest.approx(100 * (200 + 14.4) / 1200, abs=0.1)


def test_points_within_a_bay_count_as_one():
    grid = at("tate-grid")
    apart = [Hung("A", (100, 600), lb_to_kg(190)), Hung("B", (100 + BAY, 600), lb_to_kg(190))]
    assert check_grid(grid, apart, ROOM).point_pct == 50.0
    near = [apart[0], Hung("B", (100 + BAY / 2, 600), lb_to_kg(200))]
    c = check_grid(grid, near, ROOM)
    assert c.point_pct == pytest.approx(100 * 390 / 380, abs=0.1)
    [said] = c.problems
    assert said.kind == "grid-load" and said.refs == ("tate-grid", "B")
    # Three in a row, a bay between the outer two: only a pair at a time.
    row = [Hung(str(i), (100 + i * BAY * 0.6, 600), 50) for i in range(3)]
    assert check_grid(grid, row, ROOM).point_pct == pytest.approx(
        100 * 100 / lb_to_kg(380), abs=0.1
    )


def test_a_point_and_what_is_spread_there_add_up():
    both = [Hung("P", (600, 600), lb_to_kg(190)), Hung("S", (0, 0, BAY, BAY), lb_to_kg(600))]
    c = check_grid(at("tate-grid"), both, ROOM)
    assert (c.uniform_pct, c.point_pct) == (75.0, 125.0)
    assert [p.kind for p in c.problems] == ["grid-load"]


def test_a_bay_and_a_hanger_that_are_over():
    c = check_grid(at("tate-grid"), [Hung("Roof", ROOM, lb_to_kg(1600 * 16))], ROOM)
    assert [p.kind for p in c.problems] == ["grid-load", "grid-hanger"]
    assert c.uniform_pct == 200.0
    # One maker prints no load for a hanger.
    assert check_grid(at("tate-grid-plus-lec"), [], ROOM).hanger_pct is None


def test_loads_that_cannot_be():
    grid = at("tate-grid")
    with pytest.raises(SupportError, match="not all under"):
        check_grid(grid, [Hung("Out", (-500, 0), 1)], ROOM)
    with pytest.raises(SupportError, match="needs an area"):
        check_grid(grid, [], (0, 0, 0, 100))
    with pytest.raises(SupportError, match="negative"):
        Hung("Up", (0, 0), -1)
    with pytest.raises(SupportError, match="ends before"):
        Hung("Back", (100, 0, 0, 100), 1)


def test_choose_takes_the_fewest_hangers():
    found = choose([Hung("P", (600, 600), 100)], ROOM)
    assert [c.hangers for c in found] == sorted(c.hangers for c in found)
    only = choose([Hung("P", (600, 600), 100)], ROOM, only=["tate-grid"])
    assert [c.rating.system.slug for c in only] == ["tate-grid"]
    assert choose([Hung("P", (600, 600), 5000)], ROOM) == []


def test_a_layouts_trapezes_hang_from_it():
    room = Layout(Floor("R", rect(0, 0, 6000, 4000), ceiling_mm=3600))
    room.pathways.append(Pathway("T1", ((1000, 2000), (5000, 2000)), elevation_mm=2600,
                                 product="generic:ladder-12x4"))  # fmt: skip
    hung = hung_from(room)
    assert len(hung) == 4 and all(h.is_point for h in hung)
    more = hung_from(room, kg_per_m={"T1": 10})
    # 10 kg/m in place of the 25 kg/m2 assumed for the tray itself, over its 4 m
    over = sum(h.kg for h in more) - sum(h.kg for h in hung)
    assert over == pytest.approx(4 * (10 - 25 * 0.3048), abs=0.5)


def test_a_halls_file_asks_for_it():
    text = example_text().replace("# [ceiling]", "[ceiling]").replace("# systems", "systems")
    hall = loads(text)
    assert hall.ceiling == HallCeiling(("tate-strut", "tate-grid"))
    layout = Layout(Floor("R", rect(0, 0, 6000, 4000), ceiling_mm=3600))
    layout.pathways.append(Pathway("T1", ((1000, 2000), (5000, 2000)), elevation_mm=2600,
                                   product="generic:ladder-12x4"))  # fmt: skip
    found = hall.ceilings(layout)
    assert {c.rating.system.slug for c in found} <= {"tate-strut", "tate-grid"}
    assert _ceiling(found)[0].startswith("Tate Strut at 8 x 8 ft holds the trays")
    assert "racking" in _ceiling([])[0]
    assert example().ceilings(layout) == []
    with pytest.raises(RuleError, match="ceiling: No ceiling grid 'tate'"):
        loads(text.replace('"tate-strut"', '"tate"')).ceilings(layout)


def example_text():
    from ictdesign.planning.floor.hall_file import example_texts

    return example_texts()[0]
