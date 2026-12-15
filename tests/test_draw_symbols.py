"""Symbols drawn as stacks of layers (draw.symbols, #540 step 1)."""

import doctest

import pytest

from ictdesign.draw import (
    Circle,
    Drawing,
    Hatch,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    to_svg,
)
from ictdesign.draw import symbols as sym
from ictdesign.draw.lower import GroupOp, PathOp, lower
from ictdesign.draw.symbols import SimpleFill, SimpleLine, SymbolError
from ictdesign.geometry import plan
from ictdesign.geometry.plan import offset_curve

TRAY = (SimpleLine("#6b5a17", 4.2), SimpleLine("#f3d36b", 3.4),
        SimpleLine("#6b5a17", 0.25, pattern=(3, 1, 0.5, 1)))  # fmt: skip
ROOM = (SimpleFill("#fff5f5"), SimpleLine("#c53030", 1.4, offset=-0.7), SimpleLine("#111", 0.4))


def drawing(*items, **styles) -> Drawing:
    return Drawing(view=(0, 0, 100, 60), styles=styles).add(*items)


def test_doctests():
    assert doctest.testmod(sym).failed == 0
    assert doctest.testmod(plan).failed == 0


# --- offsets --------------------------------------------------------------------------------


def test_offset_hand_calculation():
    # East 10 then south 10, 2 to the left of travel: north of the first leg, east of the
    # second, meeting at the miter (12, -2); 2 to the right: (8, 2).
    assert offset_curve([(0, 0), (10, 0), (10, 10)], 2) == [(0, -2), (12, -2), (12, 10)]
    assert offset_curve([(0, 0), (10, 0), (10, 10)], -2) == [(0, 2), (8, 2), (8, 10)]


def test_offset_closed_is_outward_whichever_way_it_winds():
    cw = [(0, 0), (10, 0), (10, 5), (0, 5)]
    ccw = cw[::-1]
    grown = [(-1, -1), (11, -1), (11, 6), (-1, 6)]
    assert offset_curve(cw, 1, closed=True) == grown
    assert sorted(offset_curve(ccw, 1, closed=True)) == sorted(grown)
    assert offset_curve(cw + [cw[0]], 1, closed=True) == grown  # a repeated first point


def test_offset_bevels_a_sharp_turn():
    # Turning back on itself at 170 degrees: a miter would reach far past the corner.
    out = offset_curve([(0, 0), (10, 0), (0, 1)], 1)
    assert len(out) == 4
    assert all(abs(x) < 12 for x, _ in out)


def test_offset_of_nothing():
    assert offset_curve([(0, 0), (0, 0)], 1) == [(0, 0)]
    assert offset_curve([(0, 0), (5, 0)], 0) == [(0, 0), (5, 0)]


# --- lowering -------------------------------------------------------------------------------


def parts(d: Drawing) -> tuple:
    (group,) = lower(d, layers=False)
    assert isinstance(group, GroupOp)
    assert group.kind == "shape"
    return group.items


def test_layers_draw_bottom_to_top():
    d = drawing(Polyline(((0, 0), (40, 0)), style="tray"), tray=Style(symbol=TRAY))
    ops = parts(d)
    assert [(op.stroke, op.width, op.dash, op.role) for op in ops] == [
        ("#6b5a17", 4.2, (), "symbol"),
        ("#f3d36b", 3.4, (), "symbol"),
        ("#6b5a17", 0.25, (3, 1, 0.5, 1), "symbol"),
    ]
    assert all(op.fill is None for op in ops)  # a line has nothing to fill


def test_line_offsets_go_left_of_travel():
    rails = (SimpleLine(offset=2), SimpleLine(offset=-2))
    d = drawing(Polyline(((0, 10), (40, 10)), style="rails"), rails=Style(symbol=rails))
    left, right = parts(d)
    assert left.segments == (("M", 0, 8), ("L", 40, 8))
    assert right.segments == (("M", 0, 12), ("L", 40, 12))


def test_closed_shape_fill_inner_stroke_and_outline():
    d = drawing(Rect(10, 10, 40, 20, style="room"), room=Style(symbol=ROOM))
    fill, inner, outline = parts(d)
    assert (fill.fill, fill.stroke) == ("#fff5f5", None)
    assert fill.element == ("rect", 10, 10, 40, 20, 0.0)  # unmoved: still a rect for SVG
    assert inner.segments[0] == ("M", 10.7, 10.7)
    assert (inner.fill, inner.stroke, inner.width) == (None, "#c53030", 1.4)
    assert outline.element == ("rect", 10, 10, 40, 20, 0.0)


def test_a_circle_moved_stays_a_circle():
    d = drawing(Circle(50, 30, 6, style="room"), room=Style(symbol=ROOM))
    _, inner, outline = parts(d)
    assert inner.element == ("circle", 50, 30, 5.3)
    assert outline.element == ("circle", 50, 30, 6)


def test_hatch_meta_title_and_arrow_stay():
    meta = Meta.of("R1", "room")
    d = drawing(Polygon(((0, 0), (30, 0), (30, 20)), style="room", meta=meta, title="Room"),
                Line(0, 40, 50, 40, style="lead", arrow="end"),
                room=Style(symbol=ROOM, hatch=Hatch("ANSI31", 0.5)),
                lead=Style(symbol=(SimpleLine("#c53030", 0.5),)))  # fmt: skip
    room, lead = lower(d, layers=False)
    assert (room.meta, room.title) == (meta, "Room")
    assert [op.role for op in room.items][-1] == "hatch"
    assert [op.role for op in lead.items] == ["symbol", "arrow"]
    assert lead.items[-1].fill == "#c53030"


def test_a_fill_skips_a_line():
    # One symbol can serve lines and areas alike: its fill layers draw nothing on a line.
    look = Style(symbol=(SimpleFill("#eee"), SimpleLine("#111", 0.5)))
    d = drawing(Polyline(((0, 0), (10, 0)), style="s"), s=look)
    assert [op.stroke for op in parts(d)] == ["#111"]


def test_bad_layers():
    with pytest.raises(SymbolError, match="pairs of dash and gap"):
        SimpleLine(pattern=(1, 2, 3))
    with pytest.raises(SymbolError, match="Opacity"):
        SimpleFill(opacity=2)
    d = drawing(Line(0, 0, 1, 1, style="x"), x=Style(symbol=(Style(),)))
    with pytest.raises(SymbolError, match="made of symbol layers"):
        lower(d)


def test_text_ignores_a_symbol():
    d = drawing(Text(10, 10, "A", 3, style="x"), x=Style(symbol=TRAY))
    (op,) = lower(d, layers=False)
    assert op.text == "A"


def test_a_hidden_symbolized_shape_is_left_out_or_kept_hidden():
    d = drawing(Polyline(((0, 0), (40, 0)), style="t"), t=Style(symbol=TRAY, visible=False))
    assert lower(d, layers=False) == ()
    (group,) = lower(d, layers=False, hidden=True)
    assert all(op.hidden for op in group.items)


def test_a_state_can_change_the_symbol():
    lit = (SimpleLine("#2f855a", 2.0),)
    d = drawing(Polyline(((0, 0), (40, 0)), style="t", meta=Meta.of("T", state="up")),
                t=Style(symbol=TRAY), **{"t:up": Style(symbol=lit)})  # fmt: skip
    (op,) = parts(d)
    assert op.stroke == "#2f855a"


def test_style_pattern_on_a_plain_line():
    d = drawing(Line(0, 0, 40, 0, style="dd"),
                dd=Style(pattern=(6, 2, 1, 2), linetype="CENTER", dash=True))  # fmt: skip
    (op,) = lower(d, layers=False)
    assert isinstance(op, PathOp)
    assert op.dash == (6, 2, 1, 2)  # wins over linetype and dash
    assert 'stroke-dasharray="6 2 1 2"' in to_svg(d)


# --- outputs --------------------------------------------------------------------------------


def sample() -> Drawing:
    return drawing(
        Polyline(((8, 30), (28, 30), (40, 16), (62, 16)), style="tray"),
        Polygon(((70, 8), (95, 8), (95, 38), (70, 38)), style="room"),
        Circle(50, 48, 6, style="room"),
        tray=Style(symbol=TRAY), room=Style(symbol=ROOM),
    )  # fmt: skip


def test_svg_writes_each_layer():
    svg = to_svg(sample())
    assert svg.count('stroke="#6b5a17"') == 2
    assert 'stroke-dasharray="3 1 0.5 1"' in svg
    assert '<circle cx="50" cy="48" r="5.3" fill="none" stroke="#c53030"' in svg


def test_png_and_pdf_draw_it():
    pytest.importorskip("PIL")
    pytest.importorskip("reportlab")
    from ictdesign.draw.pdf import pdf_file
    from ictdesign.draw.png import to_image

    img = to_image(sample(), dpi=100)
    x, y = round(20 / 25.4 * 100), round(31.2 / 25.4 * 100)  # on the tray's pale band
    assert img.getpixel((x, y))[:3] == (0xF3, 0xD3, 0x6B)
    assert pdf_file(sample()).startswith(b"%PDF")


def test_dxf_writes_an_entity_per_layer():
    ezdxf = pytest.importorskip("ezdxf")
    import io

    from ictdesign.draw.dxf import to_dxf

    doc = ezdxf.read(io.StringIO(to_dxf(sample()).decode()))
    found = [(e.dxftype(), e.dxf.get("linetype"), e.dxf.const_width if e.dxftype() ==
              "LWPOLYLINE" else None) for e in doc.modelspace()]  # fmt: skip
    assert found[:3] == [("LWPOLYLINE", None, 4.2), ("LWPOLYLINE", None, 3.4),
                         ("LWPOLYLINE", "ICTD-1", 0.25)]  # fmt: skip
    assert [t for t, *_ in found[3:6]] == ["HATCH", "LWPOLYLINE", "LWPOLYLINE"]
    pattern = doc.linetypes.get("ICTD-1").pattern_tags.tags
    assert [round(v, 6) for c, v in pattern if c == 49] == [3, -1, 0.5, -1]


def test_store_round_trip():
    from ictdesign.draw.store import dumps, loads

    d = sample()
    back = loads(dumps(d)).drawing
    assert back.styles == d.styles
    assert to_svg(back) == to_svg(d)


def test_sheet_view_scales_the_symbol():
    from ictdesign.draw.sheets import fold
    from ictdesign.draw.transform import Transform

    styles: dict[str, Style] = {}
    fold(sample(), Transform(0.5, 0, 0, 0.5, 0, 0), styles)
    assert styles["tray"].symbol[0].width == pytest.approx(2.1)
    assert styles["tray"].symbol[2].pattern == (1.5, 0.5, 0.25, 0.5)
    assert styles["room"].symbol[1].offset == pytest.approx(-0.35)


def test_diff_sees_a_symbol_change():
    from ictdesign.draw.diff import compare

    old = sample()
    new = sample()
    new.styles["tray"] = Style(symbol=TRAY[:2])
    assert not compare(old, old).changes
    assert compare(old, new).changes
