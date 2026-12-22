"""Symbol arrays (draw.arrays, #419)."""

from math import hypot

import pytest

from ictdesign.draw import Circle, Component, Drawing, to_svg
from ictdesign.draw.arrays import ArrayError, along, grid, row_letters, rows

DOT = Component("dot", (Circle(0, 0, 10, stroke="#000"),))


def _at(g):
    return [(u.transform.e, u.transform.f) for u in g.items]


def test_grid_places_left_to_right_then_down():
    g = grid(DOT, (100, 200), cols=2, rows=2, dx=50, dy=70, prefix="S", start=10)
    assert _at(g) == [(100, 200), (150, 200), (100, 270), (150, 270)]
    assert [u.meta.id for u in g.items] == ["S10", "S11", "S12", "S13"]
    assert g.meta.kind == "array" and {u.meta.kind for u in g.items} == {"dot"}
    with pytest.raises(ArrayError):
        grid(DOT, (0, 0), cols=0, rows=1, dx=1, dy=1)


def test_one_definition_many_uses_in_svg_and_dxf():
    g = grid(DOT, (0, 0), cols=5, rows=4, dx=30, dy=30)
    svg = to_svg(Drawing().add(g).fit(10))
    assert svg.count('id="c-dot"') == 1 and svg.count("<use") == 20
    pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf

    assert to_dxf(Drawing().add(g)).count(b"\nINSERT") == 20


def test_straight_rows_center_on_the_front_row_with_aisles():
    b = rows(DOT, (0, 0), [3, 4], seat_mm=500, row_mm=900, aisles={1: 1000})
    front, back = _at(b)[:3], _at(b)[3:]
    assert front == [(0, 0), (1500, 0), (2000, 0)]
    # the back row (4 seats, 2000 + 500 long) is centered on the front row's middle
    assert back[0][0] == 1000 - 1250 and back[-1][0] == 1000 + 1250 and back[0][1] == 900
    assert [u.meta.id for u in b.items] == ["A1", "A2", "A3", "B1", "B2", "B3", "B4"]


def test_curved_rows_keep_their_radius_and_face_the_center():
    b = rows(DOT, (0, 0), [5, 7], seat_mm=600, row_mm=1000, radius_mm=8000)
    center = (1200.0, -8000.0)  # above the front row's middle
    for u in b.items:
        r = hypot(u.transform.e - center[0], u.transform.f - center[1])
        assert r == pytest.approx(8000 if u.meta.id[0] == "A" else 9000, abs=0.01)
    a1, a3, a5 = b.items[0], b.items[2], b.items[4]
    assert a3.transform.e == pytest.approx(1200) and a3.transform.b == pytest.approx(0)
    # ends are turned toward the center, mirror images of each other
    assert a1.transform.b == pytest.approx(-a5.transform.b) and a1.transform.b != 0
    # seats along the arc are seat_mm apart (chord just under the arc length)
    chord = hypot(b.items[1].transform.e - a1.transform.e, b.items[1].transform.f - a1.transform.f)
    assert 599 < chord < 600


def test_row_letters_skip_i_and_o_and_go_past_z():
    letters = row_letters(30)
    assert "I" not in letters and "O" not in letters
    assert letters[23] == "Z" and letters[24] == "AA" and len(set(letters)) == 30
    with pytest.raises(ArrayError, match="row names"):
        rows(DOT, (0, 0), [1, 1], seat_mm=1, row_mm=1, letters=["A"])


def test_along_a_path_with_ends_offset_and_turn():
    g = along(DOT, [(0, 0), (1000, 0), (1000, 500)], 400, offset_mm=100, turn=True, prefix="P")
    assert _at(g) == [(100, 0), (500, 0), (900, 0), (1000, 300), (1000, 500)]
    assert [u.meta.id for u in g.items][-1] == "P5"
    up = g.items[3].transform  # on the leg going down the page: turned 90 degrees clockwise
    assert (round(up.a, 6), round(up.b, 6)) == (0.0, 1.0)
    no_end = along(DOT, [(0, 0), (1000, 0)], 400, ends=False)
    assert _at(no_end) == [(0, 0), (400, 0), (800, 0)] and no_end.items[0].meta.id == ""
    with pytest.raises(ArrayError):
        along(DOT, [(0, 0)], 10)
    with pytest.raises(ArrayError):
        along(DOT, [(0, 0), (1, 0)], 0)
