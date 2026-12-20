"""Marker, hash and arrow lines (draw.symbols, #540 step 2)."""

import io

import pytest

from ictdesign.draw import Drawing, Polygon, Polyline, Style, to_svg
from ictdesign.draw.lower import lower
from ictdesign.draw.styles import StyleSheet, dumps_style, loads_style
from ictdesign.draw.symbols import (
    ArrowLine,
    HashLine,
    MarkerLine,
    Pieces,
    SimpleLine,
    SymbolError,
    marker_outline,
    markers,
    scale_symbol,
    symbol_parts,
)
from ictdesign.geometry.plan import line_length, line_substring, point_along

L = [(0.0, 0.0), (30.0, 0.0), (30.0, 40.0)]  # 30 east, then 40 down the page: 70 long


def runs(layer, points=L, closed=False) -> Pieces:
    ((_, pieces),) = symbol_parts((layer,), list(points), closed)
    assert isinstance(pieces, Pieces)
    return pieces


def centers(pieces: Pieces) -> list[tuple[float, float]]:
    out = []
    for pts, _ in pieces.runs:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append((round((min(xs) + max(xs)) / 2, 6), round((min(ys) + max(ys)) / 2, 6)))
    return out


# --- geometry -------------------------------------------------------------------------------


def test_along_a_line_hand_calculation():
    assert line_length(L) == 70
    assert point_along(L, 10) == ((10, 0), 0)
    assert point_along(L, 50) == ((30, 20), 90)  # 20 down the second leg, heading down
    assert point_along(L, -5) == ((0, 0), 0)
    assert point_along(L, 99) == ((30, 40), 90)
    assert line_substring(L, 25, 35) == [(25, 0), (30, 0), (30, 5)]
    assert line_substring(L, 40, 40) == []


# --- markers --------------------------------------------------------------------------------


def test_markers_every_interval_from_half_an_interval():
    # Interval 20 on a 70 line: at 10, 30, 50 and 70 (half an interval in, then every 20).
    assert centers(runs(MarkerLine("square", 2, interval=20))) == [
        (10, 0), (30, 0), (30, 20), (30, 40)]  # fmt: skip
    assert len(runs(MarkerLine("square", 2, interval=20, start=0)).runs) == 4  # 0, 20, 40, 60


def test_markers_on_vertices_and_ends_and_center():
    assert centers(runs(MarkerLine("square", 2, placement="vertices"))) == [
        (0, 0), (30, 0), (30, 40)]  # fmt: skip
    assert centers(runs(MarkerLine("square", 2, placement="first"))) == [(0, 0)]
    assert centers(runs(MarkerLine("square", 2, placement="last"))) == [(30, 40)]
    assert centers(runs(MarkerLine("square", 2, placement="center"))) == [(30, 5)]


def test_markers_turn_with_the_line():
    # A triangle points along the line: right on the first leg, down the page on the second.
    first, second = runs(MarkerLine("triangle", 2, interval=40)).runs  # at 20 and 60
    assert first[0][0] == (21, 0)  # its tip, 1 ahead of (20, 0)
    assert second[0][0] == (30, 31)  # its tip, 1 below (30, 30)
    fixed = runs(MarkerLine("triangle", 2, interval=40, rotate=False)).runs[1]
    assert fixed[0][0] == (31, 30)


def test_marker_outline_and_names():
    assert "chevron" in markers()
    pts, closed = marker_outline("diamond", 0, 0, 2, 0)
    assert closed and pts == [(0, -1), (1, 0), (0, 1), (-1, 0)]
    assert marker_outline("cross", 0, 0, 2)[1] is False
    with pytest.raises(SymbolError, match="No marker 'star'"):
        MarkerLine("star")
    with pytest.raises(SymbolError, match="placement is one of"):
        MarkerLine(placement="random")
    with pytest.raises(SymbolError, match="interval must be more than 0"):
        MarkerLine(interval=0)


# --- hashes ---------------------------------------------------------------------------------


def test_hashes_square_across_hand_calculation():
    first = runs(HashLine(4, interval=20)).runs[0]
    assert first == (((10, -2), (10, 2)), False)  # at 10, 2 each side
    right = runs(HashLine(4, interval=20, side="right")).runs[0]
    assert right[0] == ((10, 0), (10, 4))  # right of a line heading east is down the page
    left = runs(HashLine(4, interval=20, side="left")).runs[2]
    assert left[0] == ((34, 20), (30, 20))  # heading down, left is east


def test_hashes_at_an_angle():
    (a, b), _ = runs(HashLine(2, interval=20, angle=45, side="right")).runs[0]
    assert b[0] - a[0] == pytest.approx(2**0.5)
    assert b[1] - a[1] == pytest.approx(2**0.5)


# --- arrows ---------------------------------------------------------------------------------


def test_arrow_outline_hand_calculation():
    straight = [(0, 0), (20, 0)]
    ((pts, closed),) = runs(ArrowLine(2, 4, 6), straight).runs
    assert closed
    # The band 2 wide to the head's base at 16, the head 6 wide to the tip at 20.
    assert pts == ((0, 1), (16, 1), (16, 3), (20, 0), (16, -3), (16, -1), (0, -1))


def test_double_arrow_and_a_short_line():
    ((pts, _),) = runs(ArrowLine(2, 4, 6, double=True), [(0, 0), (20, 0)]).runs
    assert (0, 0) in pts and (20, 0) in pts
    ((head, _),) = runs(ArrowLine(2, 4, 6), [(0, 0), (3, 0)]).runs
    assert head == ((0, -3), (3, 0), (0, 3))  # shorter than its head: the head alone


# --- in drawings ----------------------------------------------------------------------------


def route_drawing(*symbol) -> Drawing:
    d = Drawing(view=(0, 0, 50, 50), styles={"r": Style(symbol=symbol)})
    return d.add(Polyline(tuple(L), style="r"))


def test_lowered_as_one_path_per_layer():
    d = route_drawing(SimpleLine("#2f855a", 0.6), MarkerLine("chevron", 2, "#2f855a", interval=10),
                      HashLine(3, "#111111", 0.2, interval=10))  # fmt: skip
    (group,) = lower(d, layers=False)
    _line, chevrons, hashes = group.items
    assert sum(1 for seg in chevrons.segments if seg[0] == "M") == 7
    assert (chevrons.fill, chevrons.stroke) == ("#2f855a", None)
    assert (hashes.fill, hashes.stroke, hashes.width) == (None, "#111111", 0.2)
    svg = to_svg(d)
    assert svg.count("<path") >= 3


def test_open_markers_are_stroked_in_their_fill_color():
    d = route_drawing(MarkerLine("cross", 2, "#2b6cb0", interval=10))
    (group,) = lower(d, layers=False)
    (op,) = group.items
    assert (op.fill, op.stroke) == (None, "#2b6cb0")


def test_round_a_closed_outline():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    hashes = runs(HashLine(1, interval=5), sq, closed=True)
    assert len(hashes.runs) == 8  # 40 round, every 5 from 2.5


def test_outputs_draw_them():
    pytest.importorskip("PIL")
    ezdxf = pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf
    from ictdesign.draw.png import to_image

    d = route_drawing(MarkerLine("circle", 2, "#c53030", placement="vertices"),
                      HashLine(3, interval=10), ArrowLine(1, 3, 4, "#3b6fb6"))  # fmt: skip
    assert to_image(d, dpi=50).size[0] > 0
    doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
    kinds = [e.dxftype() for e in doc.modelspace()]
    assert kinds.count("HATCH") == 3 + 1  # three circles and the arrow
    assert kinds.count("LWPOLYLINE") == 7  # the hashes


def test_scaled_with_a_view():
    (m, h, a) = scale_symbol((MarkerLine(size=2, interval=10, start=1),
                              HashLine(4, interval=3), ArrowLine(2, 4, 6)), 0.5)  # fmt: skip
    assert (m.size, m.interval, m.start) == (1, 5, 0.5)
    assert (h.length, h.interval) == (2, 1.5)
    assert (a.width, a.head_length, a.head_width) == (1, 2, 3)


def test_style_files_carry_them():
    sheet = StyleSheet("lines", {"route": Style(symbol=(
        MarkerLine("chevron", 2.4, "#2f855a", interval=7), HashLine(4.4, angle=60, side="left"),
        ArrowLine(2, 4, 5, double=True)))})  # fmt: skip
    text = dumps_style(sheet)
    assert 'type = "marker-line"' in text and 'type = "arrow-line"' in text
    assert loads_style(text) == sheet


def test_polygon_takes_markers_on_vertices():
    d = Drawing(styles={"p": Style(symbol=(MarkerLine("circle", 1, placement="vertices"),))})
    d.add(Polygon(((0, 0), (10, 0), (10, 10)), style="p"))
    (group,) = lower(d, layers=False)
    (op,) = group.items
    assert sum(1 for seg in op.segments if seg[0] == "M") == 4  # 3 corners and back to the first
