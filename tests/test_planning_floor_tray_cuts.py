"""A hall template's trays cut where their density changes (#761)."""

import doctest
import math

import pytest

from ictdesign.draw import Circle, to_svg
from ictdesign.planning.floor import HallError, HallTemplate, deal, lane_share
from ictdesign.planning.floor.tray_cuts import (
    cut_marks,
    cut_table,
    draw_cuts,
    route,
    tray_cuts,
)


@pytest.fixture(scope="module")
def hall():
    return deal(HallTemplate(), "dgx-gb300", 16)


@pytest.fixture(scope="module")
def cuts(hall):
    return tray_cuts(hall, route(hall))


def test_the_cuts_are_where_the_density_changes(cuts):
    why = [c.why for c in cuts]
    assert why == [
        "the backbone at its fullest",
        "the backbone at its emptiest",
        "the network row at its fullest",
        "the network row at half of that",
        "the network row at its last cords",
        "a compute row at its fullest",
        "a compute row at half of that",
        "a compute row at its last cords",
    ]
    assert "".join(c.letter for c in cuts) == "ABCDEFGH"
    by = {c.why: c for c in cuts}
    # past the last rack but one, only the last rack's own cords are left
    assert by["a compute row at its last cords"].cluster == 72


def test_the_cords_of_a_cut_are_those_the_hall_sends_through_it(hall, cuts):
    """Half of the SUs stand on each side of the spine row, so the backbone's fullest stretch, next
    to it, has half of all the leaf-to-spine cords."""
    total = sum(
        k.connectors
        for k in hall.topology.links
        if {hall.topology.device(k.a).tier, hall.topology.device(k.b).tier} == {"leaf", "spine"}
    )
    assert cuts[0].cluster == total / 2


def test_fill_is_the_cords_area_over_the_lane(hall, cuts):
    top = cuts[0]
    fiber = math.pi / 4 * 3.0**2
    wide = 30 * 25.4 * lane_share("dgx-gb300")
    assert top.lanes_mm[0] == pytest.approx(wide)
    assert top.lane_fills_pct[0] == pytest.approx(100 * top.cluster * fiber / (wide * 152.4))
    # lanes are sized by cord area, so they fill alike
    for c in cuts[:-1]:
        assert c.lane_fills_pct[0] == pytest.approx(c.lane_fills_pct[1], rel=0.05)


def test_only_compute_rows_have_out_of_band_cords(cuts):
    assert [bool(c.oob) for c in cuts] == [False] * 5 + [True] * 3


def test_a_hall_with_no_second_lane(hall):
    whole = deal(HallTemplate(lane1_fraction=1), "dgx-h100", 2)
    found = tray_cuts(whole, route(whole))
    assert {c.lane_fills_pct[1] for c in found} == {0.0}
    assert "Lane 2" not in to_svg(draw_cuts(found[:1]))


def test_every_cord_is_drawn_inside_its_lane(cuts):
    c = cuts[-3]
    d = draw_cuts([c])
    cords = [s for s in d.items if isinstance(s, Circle)]
    assert len(cords) == c.cluster + c.frontend + c.oob
    blue = [s for s in cords if s.style == "cluster"]
    assert min(s.cx - s.r for s in blue) >= -1e-6
    assert max(s.cx + s.r for s in blue) <= c.lanes_mm[0] + 1e-6
    assert max(s.cx + s.r for s in cords) <= c.width_mm + 1e-6
    # no two cords of a kind overlap: a sample, each against the next hundred
    for n, a in enumerate(blue[:300]):
        for b in blue[n + 1 : n + 100]:
            assert math.dist((a.cx, a.cy), (b.cx, b.cy)) >= a.r + b.r - 1e-6


def test_cords_over_the_trays_sides_are_red(cuts):
    from dataclasses import replace

    over = replace(cuts[-3], cluster=12_000)
    assert "over" in {s.style for s in draw_cuts([over]).items if isinstance(s, Circle)}


def test_the_table_and_the_marks(cuts):
    rows = cut_table(cuts).rows
    assert rows[0][:4] == ("A", "Backbone 3", "the backbone at its fullest", "4,608")
    marks = cut_marks(cuts)
    assert marks[0].target == "tray-A"
    (x0, y0), (x1, y1) = marks[0].at, marks[0].to  # the backbone runs north to south
    assert y0 == y1 and abs(x1 - x0) == 1800
    assert cut_marks(cuts[5:6])[0].at[0] == cut_marks(cuts[5:6])[0].to[0]


def test_nothing_to_draw_is_refused(cuts):
    with pytest.raises(HallError, match="at least one cut"):
        draw_cuts([])
    with pytest.raises(HallError, match="at least one column"):
        draw_cuts(cuts, columns=0)


def test_module_doctests():
    from ictdesign.planning.floor import rack_managers, tray_cuts

    assert doctest.testmod(tray_cuts).failed == 0
    assert doctest.testmod(rack_managers).failed == 0
