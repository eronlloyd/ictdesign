"""Geometry generator layers (draw.symbols, #540 step 6)."""

import io

import pytest

from ictdesign.draw import Drawing, Polyline, Rect, Style
from ictdesign.draw.lower import lower
from ictdesign.draw.store import dumps, loads
from ictdesign.draw.styles import StyleFileError, StyleSheet, dumps_style, loads_style
from ictdesign.draw.symbols import (
    Generator,
    Pieces,
    SimpleFill,
    SimpleLine,
    SimpleMarker,
    SymbolError,
    scale_symbol,
    symbol_parts,
)

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
RUN = [(0.0, 0.0), (30.0, 0.0), (30.0, 40.0)]  # 70 long
DOT = SimpleMarker("square", 2)
LINE = (SimpleLine(),)


def made(op, points=SQUARE, closed=True, symbol=LINE, **kw) -> list:
    return symbol_parts((Generator(op, symbol, **kw),), list(points), closed)


def centers(pieces: Pieces) -> list:
    out = []
    for pts, _ in pieces.runs:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
    return out


def test_offset_is_a_clearance_zone_hand_calculation():
    ((_, zone),) = made("offset", distance=2)
    ((ring, shut),) = zone.runs
    assert shut and sorted(ring) == [(-2, -2), (-2, 12), (12, -2), (12, 12)]
    ((_, line),) = made("offset", RUN, False, distance=1)
    ((pts, shut),) = line.runs
    assert not shut and pts[0] == (0, -1)  # to the left of the line: up the page


def test_points_hand_calculation():
    ((_, c),) = made("centroid", symbol=(DOT,))
    assert centers(c) == [(5, 5)]
    ((_, mid),) = made("centroid", RUN, False, symbol=(DOT,))
    assert centers(mid) == [(30, 5)]  # 35 along: 30 east then 5 down
    ((_, v),) = made("vertices", RUN, False, symbol=(DOT,))
    assert centers(v) == RUN
    ((_, s),), ((_, e),) = made("start", RUN, False, (DOT,)), made("end", RUN, False, (DOT,))
    assert (centers(s), centers(e)) == ([(0, 0)], [(30, 40)])
    ((_, e),) = made("end", symbol=(DOT,))
    assert centers(e) == [(0, 0)]  # an outline ends where it starts
    ((_, p),) = made("points", RUN, False, (DOT,), distance=20, start=10)
    assert centers(p) == [(10, 0), (30, 0), (30, 20), (30, 40)]


def test_areas_from_any_shape():
    ((fill, hull),) = made("hull", RUN, False, (SimpleFill("#eee"),))
    assert isinstance(fill, SimpleFill)
    ((ring, shut),) = hull.runs
    assert shut and sorted(ring) == [(0, 0), (30, 0), (30, 40)]
    ((_, env),) = made("envelope", RUN, False, distance=1)
    ((ring, shut),) = env.runs
    assert shut and sorted(ring) == [(-1, -1), (-1, 41), (31, -1), (31, 41)]


def test_substring_from_either_end():
    ((_, part),) = made("substring", RUN, False, start=25, end=35)
    assert part.runs == ((((25, 0), (30, 0), (30, 5)), False),)
    ((_, tail),) = made("substring", RUN, False, start=0, end=-60)
    assert tail.runs[0][0] == ((0, 0), (10, 0))


def test_points_take_markers_only_and_lines_skip_fills():
    got = made("vertices", symbol=(SimpleLine(), DOT))
    assert [type(layer) for layer, _ in got] == [SimpleMarker]
    got = made("substring", RUN, False, (SimpleFill(), SimpleLine("#f00")), end=10)
    assert [layer.stroke for layer, _ in got] == ["#f00"]


def test_a_marker_on_a_shape_marks_its_vertices():
    ((_, m),) = symbol_parts((DOT,), list(RUN), False)
    assert centers(m) == RUN


def test_checks():
    with pytest.raises(SymbolError, match="op is one of"):
        Generator("buffer")
    with pytest.raises(SymbolError, match="needs a distance"):
        Generator("points")
    with pytest.raises(SymbolError, match="made of symbol layers"):
        Generator("hull", (Style(),))
    with pytest.raises(SymbolError, match="size must be above zero"):
        SimpleMarker(size=0)


def test_drawn_with_the_shape_and_scaled_look_only():
    cross = SimpleMarker("cross", 2, width=0.2)
    look = Style(symbol=(SimpleFill("#2d3748"),
                         Generator("offset", (SimpleLine("#e53e3e", 0.4),), distance=6),
                         Generator("centroid", (cross,))))  # fmt: skip
    d = Drawing(view=(0, 0, 50, 50), styles={"rack": look}).add(Rect(10, 10, 6, 12, style="rack"))
    (group,) = lower(d, layers=False)
    assert [op.stroke or op.fill for op in group.items] == ["#2d3748", "#e53e3e", "#0b0b0b"]
    (gen,) = scale_symbol((look.symbol[1],), 0.5)
    assert gen.distance == 6 and gen.symbol[0].width == 0.2  # the zone is the shape's own


SYMBOL = (Generator("offset", (SimpleFill("#fff5f5"), SimpleLine("#e53e3e", 0.3)), distance=4),
          Generator("points", (SimpleMarker("diamond", 1.1, "#fff"),), distance=5, start=2.5),
          SimpleMarker("circle", 0.5))  # fmt: skip


def test_style_files_and_the_store_carry_them():
    sheet = StyleSheet("gen", {"rack": Style(symbol=SYMBOL)})
    text = dumps_style(sheet)
    assert 'type = "generator"' in text and 'type = "marker"' in text
    assert loads_style(text) == sheet
    d = Drawing(styles={"rack": Style(symbol=SYMBOL)}).add(Rect(0, 0, 6, 12, style="rack"))
    assert loads(dumps(d)).drawing == d
    bad = '[style]\nname = "x"\n[styles.t]\nsymbol = [{ type = "generator", op = "buffer" }]\n'
    with pytest.raises(StyleFileError, match=r"symbol\[0\]: A generator's op is one of"):
        loads_style(bad)


def test_outputs_draw_them():
    pytest.importorskip("PIL")
    ezdxf = pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf
    from ictdesign.draw.png import to_image

    d = Drawing(view=(0, 0, 60, 60), styles={"g": Style(symbol=SYMBOL)})
    d.add(Rect(10, 10, 10, 20, style="g"), Polyline(((30, 10), (50, 10), (50, 40)), style="g"))
    assert to_image(d, dpi=50).size[0] > 0
    doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
    assert sum(1 for e in doc.modelspace() if e.dxftype() == "HATCH") > 4
