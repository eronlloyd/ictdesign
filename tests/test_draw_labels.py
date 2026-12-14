"""Label halos, backgrounds, shadows and labels along lines (#540 step 4)."""

import doctest
import io

import pytest

from ictdesign.draw import (
    Drawing,
    Meta,
    Rect,
    Style,
    Text,
    TextBackground,
    TextShadow,
    text_width,
    to_svg,
)
from ictdesign.draw import labels as lb
from ictdesign.draw.labels import LabelError, scale_label, text_along
from ictdesign.draw.lower import PathOp, TextOp, lower
from ictdesign.draw.store import dumps, loads
from ictdesign.draw.styles import StyleFileError, StyleSheet, apply_style, dumps_style, loads_style
from ictdesign.errors import ICTDesignError


def test_doctests():
    assert doctest.testmod(lb).failed == 0


def ops(*items, **styles) -> list:
    return lower(Drawing(view=(0, 0, 100, 60), styles=styles).add(*items), layers=False)


# --- halos ----------------------------------------------------------------------------------


def test_a_style_gives_every_label_a_halo():
    (op,) = ops(Text(10, 10, "A", 4, style="h"), h=Style(halo="#fff", halo_width=0.6))
    assert (op.halo, op.halo_width) == ("#fff", 0.6)
    (op,) = ops(Text(10, 10, "A", 4, style="h"), h=Style(halo="#fff"))
    assert op.halo_width == 0.5  # an eighth of the size
    # The label's own halo wins, with its own width (or its default).
    (op,) = ops(Text(10, 10, "A", 4, style="h", halo="#000"), h=Style(halo="#fff", halo_width=2))
    assert (op.halo, op.halo_width) == ("#000", 0.5)


# --- backgrounds and shadows ----------------------------------------------------------------


def corners_box(op: TextOp, pad: float) -> tuple:
    xs, ys = zip(*op.corners(), strict=True)
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def bounds(path: PathOp) -> tuple:
    pts = [(s[1], s[2]) for s in path.segments if s[0] in ("M", "L")]
    xs, ys = zip(*pts, strict=True)
    return (min(xs), min(ys), max(xs), max(ys))


def test_a_rect_background_is_the_text_box_padded():
    bg = TextBackground("rect", "#eee", "#111", 0.25, padding=1.5)
    back, op = ops(Text(20, 20, "RACK A04", 4, style="b"), b=Style(background=bg))
    assert (back.role, back.fill, back.stroke, back.width) == ("background", "#eee", "#111", 0.25)
    assert bounds(back) == pytest.approx(corners_box(op, 1.5))
    # Hand check across: 'RACK A04' centered on x = 20, padded 1.5 each side.
    w = text_width("RACK A04", 4)
    assert bounds(back)[0] == pytest.approx(20 - w / 2 - 1.5)
    # The default padding is a quarter of the size.
    back, op = ops(Text(20, 20, "X", 8, style="b"), b=Style(background=TextBackground()))
    assert bounds(back) == pytest.approx(corners_box(op, 2.0))
    assert back.width == 0  # no stroke given: none drawn


def test_round_and_ellipse_backgrounds():
    pill, op = ops(Text(20, 20, "48F", 4, style="b"), b=Style(background=TextBackground("round")))
    assert bounds(pill) == pytest.approx(corners_box(op, 1.0), abs=1e-9)
    oval, op = ops(Text(20, 20, "MDF", 4, style="b"),
                   b=Style(background=TextBackground("ellipse")))  # fmt: skip
    x0, y0, x1, y1 = corners_box(op, 1.0)
    ox0, oy0, ox1, oy1 = bounds(oval)
    # Through the padded box's corners: it reaches past the box by a factor of root 2.
    assert (ox1 - ox0) == pytest.approx((x1 - x0) * 2**0.5, rel=0.01)
    assert (oy1 - oy0) == pytest.approx((y1 - y0) * 2**0.5, rel=0.02)


def test_a_background_turns_with_its_text():
    back, op = ops(Text(20, 20, "TURNED", 4, rotate=90, style="b"),
                   b=Style(background=TextBackground(padding=0)))  # fmt: skip
    _, y0, _, y1 = bounds(back)
    assert (y1 - y0) == pytest.approx(text_width("TURNED", 4))  # it runs up the page now
    assert bounds(back) == pytest.approx(corners_box(op, 0.0))


def test_shadows():
    look = Style(background=TextBackground(padding=1), shadow=TextShadow("#999", 0.5, 0.75))
    shadow, back, op = ops(Text(20, 20, "A", 4, style="s"), s=look)
    assert (shadow.role, shadow.fill) == ("shadow", "#999")
    b, s = bounds(back), bounds(shadow)
    assert (s[0] - b[0], s[1] - b[1]) == pytest.approx((0.5, 0.75))
    # With no background, the letters themselves, moved a tenth of the size by default.
    copy, op = ops(Text(20, 20, "A", 4, style="s", halo="#fff"), s=Style(shadow=TextShadow()))
    assert isinstance(copy, TextOp)
    assert (copy.x - op.x, copy.y - op.y, copy.color, copy.halo) == pytest.approx(
        (0.4, 0.4, "#a0aec0", ""))  # fmt: skip


def test_bad_backgrounds():
    with pytest.raises(ICTDesignError, match="one of rect, round, ellipse"):
        TextBackground("star")
    with pytest.raises(ICTDesignError, match="padding can't be negative"):
        TextBackground(padding=-1)


def test_outputs_draw_them():
    pytest.importorskip("PIL")
    ezdxf = pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf
    from ictdesign.draw.png import to_image

    look = Style(background=TextBackground("round", "#2b6cb0", "#111"), shadow=TextShadow())
    d = Drawing(view=(0, 0, 60, 30), styles={"tag": look})
    d.add(Text(30, 15, "PANEL 1", 4, style="tag", meta=Meta.of("P1", "panel")))
    svg = to_svg(d)
    assert svg.count('fill="#2b6cb0"') == 1 and svg.count('data-id="P1"') == 1
    assert to_image(d, dpi=50).size[0] > 0
    doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
    kinds = [e.dxftype() for e in doc.modelspace()]
    assert kinds.count("HATCH") == 2  # the shadow and the background
    assert kinds.count("LWPOLYLINE") == 1  # the background's outline
    assert kinds.count("TEXT") == 1


# --- style files, the store and scaling ------------------------------------------------------


LOOK = Style(color="#1a202c", halo="#ffffff", halo_width=0.4,
             background=TextBackground("ellipse", "#f0fff4", "#2f855a", 0.3, padding=1),
             shadow=TextShadow("#4a5568", 0.3))  # fmt: skip


def test_style_files_and_the_store_carry_them():
    sheet = StyleSheet("labels", {"tag": LOOK})
    text = dumps_style(sheet)
    assert "[styles.tag.background]" in text or "background = {" in text
    assert loads_style(text) == sheet
    d = Drawing(styles={"tag": LOOK}).add(Text(0, 0, "A", 3, style="tag"))
    assert loads(dumps(d)).drawing == d
    with pytest.raises(StyleFileError, match="unknown key 'radius'"):
        loads_style('[style]\nname = "x"\n[styles.t]\nbackground = { radius = 2 }\n')
    with pytest.raises(StyleFileError, match="background: A text background is one of"):
        loads_style('[style]\nname = "x"\n[styles.t]\nbackground = { shape = "star" }\n')


def test_scaled_with_a_view_and_in_line_widths():
    s = scale_label(LOOK, 2)
    assert (s.halo_width, s.background.padding, s.background.width) == (0.8, 2, 0.6)
    assert (s.shadow.dx, s.shadow.dy) == (0.6, None)  # None stays a share of the size
    sheet = StyleSheet("t", {"tag": Style(halo="#fff", halo_width=0.5)}, units="stroke")
    out = apply_style(Drawing(stroke=6.0).add(Rect(0, 0, 1, 1)), sheet)
    assert out.styles["tag"].halo_width == 3.0


# --- labels along lines ---------------------------------------------------------------------


def test_letters_along_a_straight_line_hand_calculation():
    g = text_along([(0, 0), (100, 0)], "AB", 10, distance=0)
    a, b = g.items
    wa, wb = text_width("A", 10), text_width("B", 10)
    start = (100 - wa - wb) / 2  # centered on the line
    assert (a.x, b.x) == pytest.approx((start + wa / 2, start + wa + wb / 2))
    assert (a.y, a.rotate, a.valign, a.anchor) == (0, 0, "baseline", "middle")
    lifted = text_along([(0, 0), (100, 0)], "AB", 10)
    assert lifted.items[0].y == pytest.approx(-2)  # a fifth of the size up off the line


def test_letters_turn_round_a_bend():
    g = text_along([(0, 0), (10, 0), (10, 40)], "CABLE", 4, align="end", distance=0)
    # All on the leg down the page; the line runs left to right overall, so it reads along it.
    assert [round(t.rotate) for t in g.items] == [270] * 5
    g = text_along([(0, 0), (6, 0), (6, -40)], "CABLE", 4, align="start", distance=0)
    angles = [round(t.rotate) for t in g.items]
    assert angles[0] == 0 and angles[-1] == 90  # round the corner and up the page


def test_upright_and_alignment():
    left = text_along([(100, 0), (0, 0)], "AB", 10, distance=0)
    assert [t.text for t in left.items] == ["A", "B"]
    assert left.items[0].x < left.items[1].x and left.items[0].rotate == 0
    flipped = text_along([(100, 0), (0, 0)], "AB", 10, distance=0, upright=False)
    assert flipped.items[0].rotate == 180
    start = text_along([(0, 0), (100, 0)], "A B", 10, align="start", start=5, distance=0)
    assert [t.text for t in start.items] == ["A", "B"]  # the space takes room, draws nothing
    assert start.items[0].x == pytest.approx(5 + text_width("A", 10) / 2)


def test_label_errors():
    with pytest.raises(LabelError, match="the line is only"):
        text_along([(0, 0), (5, 0)], "TOO LONG", 4)
    with pytest.raises(LabelError, match="align is one of"):
        text_along([(0, 0), (50, 0)], "A", 4, align="left")
    with pytest.raises(LabelError, match="runs off the line"):
        text_along([(0, 0), (50, 0)], "A", 4, align="start", start=49)
    with pytest.raises(LabelError, match="one line"):
        text_along([(0, 0), (50, 0)], "A\nB", 4)
