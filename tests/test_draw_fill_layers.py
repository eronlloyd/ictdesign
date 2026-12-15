"""Line and point pattern, gradient and shapeburst fills (draw.symbols, #540 step 3)."""

import io
import math

import pytest

from ictdesign.draw import Drawing, Polygon, Polyline, Rect, Style
from ictdesign.draw.lower import lower
from ictdesign.draw.store import dumps, loads
from ictdesign.draw.styles import StyleSheet, dumps_style, loads_style
from ictdesign.draw.symbols import (
    GradientFill,
    LinePatternFill,
    Pieces,
    PointPatternFill,
    ShapeburstFill,
    SimpleFill,
    SymbolError,
    scale_symbol,
    symbol_parts,
)
from ictdesign.geometry.plan import inside

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
ELL = [(0.0, 0.0), (30.0, 0.0), (30.0, 10.0), (10.0, 10.0), (10.0, 30.0), (0.0, 30.0)]


def runs(layer, points=SQUARE) -> Pieces:
    ((_, pieces),) = symbol_parts((layer,), list(points), True)
    assert isinstance(pieces, Pieces)
    return pieces


def bands(layer, points=SQUARE) -> list:
    out = symbol_parts((layer,), list(points), True)
    assert all(isinstance(fill, SimpleFill) for fill, _ in out)
    return out


# --- line patterns --------------------------------------------------------------------------


def test_level_lines_hand_calculation():
    # Spacing 2.5 from the origin, moved 1.25: lines at y 1.25, 3.75, 6.25 and 8.75, each
    # running wall to wall, 10 long.
    got = runs(LinePatternFill(spacing=2.5, angle=0, shift=1.25)).runs
    assert [pts for pts, _ in got] == [((0, y), (10, y)) for y in (1.25, 3.75, 6.25, 8.75)]
    assert not any(closed for _, closed in got)


def test_upright_lines_turn_counterclockwise():
    # At 90 degrees the lines run up the page, 4 apart from the origin and moved 2: x = 2 and
    # 6 (x = 10 is the wall itself).
    got = runs(LinePatternFill(spacing=4, angle=90, shift=2)).runs
    assert [pts for pts, _ in got] == [((2, 10), (2, 0)), ((6, 10), (6, 0))]


def test_lines_stop_at_a_notch():
    # On the L, the line at y = 15 crosses only the 10 wide leg; y = 5 crosses all 30.
    got = runs(LinePatternFill(spacing=10, angle=0, shift=5), ELL).runs
    assert [pts for pts, _ in got] == [((0, 5), (30, 5)), ((0, 15), (10, 15)),
                                       ((0, 25), (10, 25))]  # fmt: skip


def test_diagonal_lines_cover_the_area():
    # Lines 1 apart fill a shape's area with about area / spacing of line.
    got = runs(LinePatternFill(spacing=1, angle=45), ELL).runs
    total = sum(math.dist(*pts) for pts, _ in got)
    assert total == pytest.approx(500, rel=0.03)  # the L is 500 in area
    for pts, _ in got:
        assert all(inside(p, ELL) for p in pts)


def test_neighbors_line_up():
    a = runs(LinePatternFill(spacing=3, angle=0), [(0, 0), (10, 0), (10, 10), (0, 10)])
    b = runs(LinePatternFill(spacing=3, angle=0), [(10, 0), (20, 0), (20, 10), (10, 10)])
    assert [p[0][1] for p, _ in a.runs] == [p[0][1] for p, _ in b.runs]


# --- point patterns -------------------------------------------------------------------------


def test_whole_markers_only():
    # A grid 5 apart from the origin meets the square at 0, 5 and 10 each way; only the
    # middle one has room for a marker 1 across.
    got = runs(PointPatternFill("square", 1, spacing=5)).runs
    assert got == ((((4.5, 4.5), (5.5, 4.5), (5.5, 5.5), (4.5, 5.5)), True),)


def test_grid_spacing_and_stagger():
    plain = runs(PointPatternFill("circle", 0.5, spacing=2), SQUARE).runs
    assert len(plain) == 4 * 4  # 2, 4, 6, 8 each way
    tall = runs(PointPatternFill("circle", 0.5, spacing=2, spacing_y=5), SQUARE).runs
    assert len(tall) == 4  # rows at 5 only
    staggered = runs(PointPatternFill("circle", 0.5, spacing=2, stagger=True), SQUARE).runs
    assert len(staggered) == 4 * 2 + 5 * 2  # odd rows move 1 over: 1, 3, 5, 7, 9


def test_open_markers_are_strokes():
    got = runs(PointPatternFill("cross", 1, spacing=5)).runs
    assert got and not got[0][1]


# --- gradients and shapebursts -----------------------------------------------------------------


def test_gradient_bands_hand_calculation():
    got = bands(GradientFill("#000000", "#ffffff", angle=0, steps=2))
    assert [f.fill for f, _ in got] == ["#000000", "#ffffff"]
    # The first band reaches half a band into the second, which covers it: no seam.
    assert got[0][1] == [(0, 0), (7.5, 0), (7.5, 10), (0, 10)]
    assert got[1][1] == [(5, 0), (10, 0), (10, 10), (5, 10)]


def test_gradient_upward():
    got = bands(GradientFill("#000000", "#ffffff", angle=90, steps=4))
    first = [y for _, y in got[0][1]]
    assert min(first) == pytest.approx(10 - 3.75)  # the start color at the bottom
    assert max(first) == pytest.approx(10)
    assert [f.fill for f, _ in got][1:3] == ["#555555", "#aaaaaa"]


def test_shapeburst_hand_calculation():
    # A 10 square reaches its middle 5 in; two bands: the whole square, then 2.5 in.
    got = bands(ShapeburstFill("#000000", "#ffffff", steps=2))
    assert [f.fill for f, _ in got] == ["#000000", "#ffffff"]
    assert got[0][1] == SQUARE
    assert sorted(got[1][1]) == [(2.5, 2.5), (2.5, 7.5), (7.5, 2.5), (7.5, 7.5)]
    near = bands(ShapeburstFill("#000000", "#ffffff", distance=2, steps=2))
    assert sorted(near[1][1]) == [(1, 1), (1, 9), (9, 1), (9, 9)]


def test_shapeburst_on_an_ell():
    got = bands(ShapeburstFill(steps=6), ELL)
    assert len(got) == 6  # the L's legs are 10 wide: it reaches 5 in
    for _, ring in got[1:]:
        assert all(inside(p, ELL) for p in ring)


# --- everywhere else ------------------------------------------------------------------------


def test_fills_skip_lines_and_check_values():
    for layer in (LinePatternFill(), PointPatternFill(), GradientFill(), ShapeburstFill()):
        assert symbol_parts((layer,), [(0, 0), (9, 0)], False) == []
    with pytest.raises(SymbolError, match="spacing must be above zero"):
        LinePatternFill(spacing=0)
    with pytest.raises(SymbolError, match="steps is a whole number"):
        GradientFill(steps=0)
    with pytest.raises(SymbolError, match="A marker is one of"):
        PointPatternFill("star")
    with pytest.raises(SymbolError, match="distance must be above zero"):
        ShapeburstFill(distance=-1)


def test_scaled_with_a_view():
    lp, pp, sb = scale_symbol((LinePatternFill(width=0.2, spacing=2, shift=1),
                               PointPatternFill(size=1, spacing=4, spacing_y=6),
                               ShapeburstFill(distance=8)), 0.5)  # fmt: skip
    assert (lp.width, lp.spacing, lp.shift) == (0.1, 1, 0.5)
    assert (pp.size, pp.spacing, pp.spacing_y) == (0.5, 2, 3)
    assert sb.distance == 4


SYMBOL = (GradientFill("#ebf8ff", "#2b6cb0", steps=4), LinePatternFill("#c53030", 0.2, 3),
          PointPatternFill("diamond", 1, "#2f855a", spacing=4, stagger=True),
          ShapeburstFill("#6b46c1", "#ffffff", 2, 3))  # fmt: skip


def test_style_files_and_store_carry_them():
    sheet = StyleSheet("fills", {"zone": Style(symbol=SYMBOL)})
    text = dumps_style(sheet)
    for kind in ("line-pattern", "point-pattern", "gradient", "shapeburst"):
        assert f'type = "{kind}-fill"' in text
    assert loads_style(text) == sheet
    d = Drawing(styles={"zone": Style(symbol=SYMBOL)}).add(Rect(0, 0, 20, 10, style="zone"))
    assert loads(dumps(d)).drawing == d


def test_outputs_draw_them():
    pytest.importorskip("PIL")
    ezdxf = pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf
    from ictdesign.draw.png import to_image

    d = Drawing(view=(0, 0, 40, 40), styles={"zone": Style(symbol=SYMBOL)})
    d.add(Polygon(tuple(ELL), style="zone"), Polyline(((0, 35), (30, 35)), style="zone"))
    (group, line) = lower(d, layers=False)
    assert len(group.items) == 4 + 1 + 1 + 3  # four bands, the lines, the markers, 3 bands
    assert line.items == ()  # nothing to fill on a line
    assert to_image(d, dpi=50).size[0] > 0
    doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
    kinds = [e.dxftype() for e in doc.modelspace()]
    assert kinds.count("HATCH") >= 4 + 3
    assert kinds.count("LWPOLYLINE") > 10  # the pattern lines
