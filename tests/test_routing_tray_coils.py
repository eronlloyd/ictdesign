"""Slack coils in a tray (#969): their turns, the fill and height they add, and their drawing."""

import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw.svg import to_svg
from ictdesign.routing.catalog import hall
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.tray_coils import CoilPile, CoilSpot, SlackCoil, coil_piles, coil_views
from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, tray_study

OS2 = CableLine.custom(3.0, 1, label="OS2 cord", min_bend_radius_mm=50)
CORD = TrayAssembly("OS2 cord", OS2, 50.0)
CAT = TrayAssembly("Cat 6A", CableLine.of("cat6a", 1), 12.0)
TRUNK = TrayAssembly("Trunk", CableLine.custom(10.7, 1), 12.0, grip_od_mm=50.8)
FAR = TrayRoute("far", "R000", "R102")


def _study(*loads, **more):
    return tray_study(hall(2, 3), [CORD, CAT, TRUNK], [FAR], loads, **more)


def test_forty_meters_of_3_mm_cord_by_hand():
    """34 strands of 3 mm at 60% make a bundle 3 x sqrt(34 / 0.6) = 22.6 mm thick, so the turns
    average 377.4 mm across: 40,000 / (377.4 pi) = 33.7 of them, cut 68 times by a section."""
    c = SlackCoil(OS2, 40.0, outside_mm=400)
    assert c.bundle_mm == pytest.approx(3 * math.sqrt(34 / 0.6), abs=0.01)
    assert c.turns == pytest.approx(40000 / (math.pi * (400 - 22.583)), abs=0.01)
    assert (c.strands, c.crossings) == (34, 68)
    assert c.area_mm2 == pytest.approx(68 * math.pi / 4 * 9)
    assert c.inside_radius_mm == pytest.approx(200 - 22.583, abs=0.01)


def test_cables_coiled_together_pile_lower_than_apart():
    apart = SlackCoil(OS2, 40.0, 400)
    four = SlackCoil(CableLine.custom(3.0, 4), 40.0, 400)
    assert four.area_mm2 == pytest.approx(4 * apart.area_mm2, rel=0.1)
    assert four.bundle_mm < 2.2 * apart.bundle_mm  # not four times


@pytest.mark.parametrize(
    ("length_m", "more"),
    [(0, {}), (40, {"outside_mm": 0}), (40, {"packing_fraction": 1.2}), (40, {"outside_mm": 40})],
)
def test_coils_that_cannot_be_are_refused(length_m, more):
    with pytest.raises(RoutingError):
        SlackCoil(OS2, length_m, **{"outside_mm": 400, **more})


def test_a_pile_adds_its_coils_to_the_cables_under_it():
    s = _study(Load("OS2 cord", "far", 2), Load("Cat 6A", "far", 60))
    (p,) = coil_piles(s, [CoilSpot("OS2 cord", "far", at_m=2.5, length_m=40, quantity=2,
                                 outside_mm=400)])  # fmt: skip
    row = next(f for f in s.fills() if f.pathway == p.pathway)
    tray = p.width_mm * p.depth_mm
    assert p.before_pct == pytest.approx(row.fill_pct, abs=0.01)
    assert p.fill_pct == pytest.approx(row.fill_pct + 2 * 480.66 / tray * 100, abs=0.01)
    assert p.height_mm == pytest.approx(row.depth_mm + 2 * 22.583, abs=0.1)
    assert p.room_mm == pytest.approx(p.depth_mm - p.height_mm)
    assert {x.label: x.count for x in p.through} == {"Cat 6A": 60, "OS2 cord": 2}


def test_a_coil_holds_what_the_assembly_has_to_spare():
    s = _study(Load("OS2 cord", "far", 1))
    (p,) = coil_piles(s, [CoilSpot("OS2 cord", "far", at_m=2.5)])
    assert p.coils[0][1].length_m == s.lengths()[0]["spare_m"]


def test_a_coil_is_as_wide_as_its_tray_unless_told():
    """In a 609.6 mm tray 22 strands bundle 3 x sqrt(22 / 0.6) = 18.2 mm thick, so the turns
    average 591.4 mm across: 40,000 / (591.4 pi) = 21.5 of them."""
    s = _study(Load("OS2 cord", "far", 1))
    (p,) = coil_piles(s, [CoilSpot("OS2 cord", "far", at_m=2.5, length_m=40)])
    c = p.coils[0][1]
    assert c.outside_mm == p.width_mm
    assert c.turns == pytest.approx(40000 / (math.pi * (p.width_mm - c.bundle_mm)))
    if p.width_mm == pytest.approx(609.6):
        assert c.turns == pytest.approx(21.53, abs=0.01)
    assert not any("wider" in x for x in p.problems)


def test_a_coil_under_the_cables_takes_the_same_room_and_says_what_is_in_the_way():
    s = _study(Load("OS2 cord", "far", 1), Load("Cat 6A", "far", 60))

    def pile(**k):
        return coil_piles(s, [CoilSpot("OS2 cord", "far", at_m=2.5, length_m=40, **k)])[0]

    top, low = pile(), pile(under=True)
    assert (low.fill_pct, low.height_mm, low.count) == (top.fill_pct, top.height_mm, 1)
    assert (top.lifted, top.obstacles) == (0, [])
    assert (low.lifted, low.passing) == (60, 60)  # as wide as the tray: all of them
    assert low.obstacles[0].startswith("All 60 cables passing lie over it")
    assert f"{low.under[0][1].strands} pieces" in low.obstacles[2]
    assert 0 < pile(under=True, outside_mm=200).lifted < 60


def test_cables_lifted_by_hand():
    """40 cords of 10 mm that can only lie one deep fill 400 mm of a 600 mm tray, from 100 mm
    in. A coil 200 mm across in the middle, from 200 to 400 mm, is under those whose centers
    are at 205 to 395 mm: 20 of them."""
    through = (CableLine.custom(10.0, 40, label="Cord"),)
    p = CoilPile((), 600, 100, through, 5.2, 10.0, under=((1, SlackCoil(OS2, 5.0, 200)),))
    assert p.lifted == 20


def test_the_drawing_of_a_buried_coil_numbers_each_obstacle():
    through = (CableLine.of("cat6a", 40, label="Cat 6A"),)
    coil = SlackCoil(OS2, 40.0, 600)
    top = CoilPile(((1, coil),), 600, 100, through, 3.0, 8.0)
    low = CoilPile((), 600, 100, through, 3.0, 8.0, under=((1, coil),))
    svg = to_svg(coil_views(top, low))
    assert "slack coiled on the cables" in svg and "slack coiled under the cables" in svg
    assert "40 cables to lift" in svg and "What stands in the way" in svg
    for n, words in enumerate(low.obstacles, 1):
        assert words in svg
        assert svg.count(f">{n}</text>") == 2  # beside its words, and where it is
    assert "What stands in the way" not in to_svg(coil_views(top))


def test_near_coils_make_one_pile_and_far_ones_two():
    s = _study(Load("OS2 cord", "far", 2))
    tray = next(e for e in s.routes["far"].edges if e.kind == "run" and e.length_mm > 900)
    before = 0
    for e in s.routes["far"].edges:
        if e is tray:
            break
        before += e.length_mm
    at = before / 1000

    def piles(gap):
        return coil_piles(s, [CoilSpot("OS2 cord", "far", at_m=at + x, length_m=40, outside_mm=400)
                              for x in (0.1, 0.1 + gap)])  # fmt: skip

    assert [p.count for p in piles(0.3)] == [2]
    assert [p.count for p in piles(0.5)] == [1, 1]


def test_phases_and_tiers_keep_to_their_own():
    s = _study(Load("OS2 cord", "far", 1), Load("Cat 6A", "far", 60, tier=2, phase=2), tiers=2)
    spots = [CoilSpot("OS2 cord", "far", at_m=2.5, length_m=40),
             CoilSpot("OS2 cord", "far", at_m=2.5, length_m=40, tier=2, phase=2)]  # fmt: skip
    assert [p.tier for p in coil_piles(s, spots, phase=1)] == [1]
    low, high = coil_piles(s, spots)
    assert [x.label for x in low.through] == ["OS2 cord"]
    assert [x.label for x in high.through] == ["Cat 6A"]


def test_problems_name_height_grip_bend_and_width():
    coil = SlackCoil(OS2, 40.0, 400)
    assert CoilPile(((1, coil),), 600, 100).problems == []
    assert "OVER the 100 mm tray's sides" in CoilPile(((5, coil),), 600, 100).problems[0]
    (grip,) = CoilPile(((3, coil),), 600, 100, grip_mm=50.8).problems
    assert grip == "It leaves 32 mm, too little for a 50.8 mm pulling grip to pass."
    (full,) = CoilPile(((1, coil),), 600, 100, before_pct=49.9).problems
    assert "OVER the 50% limit" in full
    small = CoilPile(((1, SlackCoil(OS2, 5.0, outside_mm=90)),), 80, 100).problems
    assert any("it needs 50 mm" in x for x in small)
    assert any("wider than the 80 mm tray" in x for x in small)


def test_a_trunk_still_to_come_needs_room_over_the_pile():
    s = _study(Load("OS2 cord", "far", 1), Load("Trunk", "far", 1, phase=2))
    spot = [CoilSpot("OS2 cord", "far", at_m=2.5, length_m=40, quantity=3, outside_mm=400)]
    assert coil_piles(s, spot, phase=1)[0].grip_mm == 0
    assert coil_piles(s, spot, phase=2)[0].grip_mm == 50.8


def test_spots_that_cannot_be_say_why():
    s = _study(Load("OS2 cord", "far", 1), Load("Cat 6A", "far", 1))

    def at(**k):
        return coil_piles(
            s, [CoilSpot(**{"assembly": "OS2 cord", "route": "far", "at_m": 2.5, **k})]
        )

    for bad, why in (
        ({"assembly": "none"}, "no assembly"),
        ({"tier": 2}, "no tray tier 2"),
        ({"quantity": 0}, "1 or more"),
        ({"at_m": -1}, "0 or more"),
        ({"at_m": 0.0}, "not on a straight tray"),
        ({"at_m": 500}, "not on a straight tray"),
        ({"assembly": "Trunk"}, "nothing to spare"),
    ):
        with pytest.raises(RoutingError, match=why):
            at(**bad)


def test_the_drawing_shows_every_strand_and_a_section_for_each_pile():
    coil = SlackCoil(OS2, 40.0, 400)
    piles = [CoilPile(((n, coil),), 600, 100, (CableLine.of("cat6a", 40, label="Cat 6A"),),
                      3.0, 5.0) for n in (1, 5)]  # fmt: skip
    svg = to_svg(coil_views(*piles))
    assert "Slack coil: 40 m of OS2 cord" in svg
    assert "Section A-A: 1 coil on the cables<" in svg
    assert "Section A-A: 5 coils on the cables<" in svg
    assert svg.count("OS2 cord: 34 strands") == (1 + 2 + 10) * 35  # enlarged, then each cut
    assert "OVER the 100 mm tray" in svg and "Under the 50% limit" in svg
    with pytest.raises(RoutingError):
        coil_views()
