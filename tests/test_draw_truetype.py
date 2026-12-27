"""Reading the bundled fonts, and the small fonts SVG files carry (``draw.truetype``)."""

import base64
import io
import re

import pytest

from ictdesign.draw import Drawing, Text, pdf, svg_file, svg_frames, to_svg
from ictdesign.draw import text as draw_text
from ictdesign.draw.truetype import Font, FontError, font

FILES = (draw_text.FONT_FILE, draw_text.MATH_FILE, draw_text.SYMBOL_FILE)
CHARS = "Rack 12 é µΩ⌀√ᾱ𝑉𝑃✗½"


@pytest.mark.parametrize("file", FILES)
def test_a_subset_draws_its_characters_as_the_whole_font_does(file):
    ttlib = pytest.importorskip("fontTools.ttLib")
    pens = pytest.importorskip("fontTools.pens.recordingPen")
    whole = ttlib.TTFont(file)
    small = ttlib.TTFont(
        io.BytesIO(font(file).subset(CHARS, "Small", "A notice")), checkChecksums=2
    )
    a, b = whole.getBestCmap(), small.getBestCmap()
    assert set(b) == {ord(c) for c in CHARS} & set(a)
    for ch in b:
        drawn = []
        for f, cmap in ((whole, a), (small, b)):
            pen = pens.DecomposingRecordingPen(f.getGlyphSet())
            f.getGlyphSet()[cmap[ch]].draw(pen)
            drawn.append((pen.value, f["hmtx"][cmap[ch]]))
        assert drawn[0] == drawn[1], chr(ch)
    assert small["name"].getDebugName(1) == "Small" and small["name"].getDebugName(0) == "A notice"
    assert "GPOS" not in small and "kern" not in small  # so it is as wide as text_width says


def test_the_same_characters_give_the_same_font():
    f = font(draw_text.FONT_FILE)
    assert f.subset("abc", "Small") == f.subset("cabba", "Small")


def test_ink_and_outlines_match_the_font():
    ttlib = pytest.importorskip("fontTools.ttLib")
    f, whole = font(draw_text.MATH_FILE), ttlib.TTFont(draw_text.MATH_FILE)
    for ch in "√(S":
        g = whole["glyf"][whole.getBestCmap()[ord(ch)]]
        assert f.ink(ch) == (g.xMin, g.yMin, g.xMax, g.yMax)
        points = [p for c in f.outline(f.glyphs[ord(ch)]) for p in c]
        ys = [y for _, y in points]
        assert min(ys) == pytest.approx(g.yMin, abs=2) and max(ys) == pytest.approx(g.yMax, abs=2)
    assert f.outline(f.glyphs[ord(" ")]) == []


def test_what_cant_be_read_is_an_error(tmp_path):
    f = font(draw_text.FONT_FILE)
    with pytest.raises(FontError):
        f.outline(99_999)
    with pytest.raises(FontError):
        f.outline(f.glyphs[ord("é")])  # an e and an accent
    empty = tmp_path / "none.ttf"
    empty.write_bytes(b"\0\1\0\0" + b"\0" * 8)
    with pytest.raises(FontError):
        Font(empty)


def _families(svg: str) -> dict[str, set[str]]:
    """Each embedded font's name and the characters it holds."""
    ttlib = pytest.importorskip("fontTools.ttLib")
    found = re.findall(r"font-family:'([^']+)';src:url\(data:font/ttf;base64,([^)]+)\)", svg)
    return {name: {chr(c) for c in ttlib.TTFont(io.BytesIO(base64.b64decode(data))).getBestCmap()}
            for name, data in found}  # fmt: skip


def test_an_svg_file_carries_the_characters_it_uses_and_no_others():
    d = Drawing().add(Text(0, 0, "⌀ 25\nab", 3), Text(0, 9, "𝑉", 3, face="math"),
                      Text(0, 19, "✗", 3)).fit(2)  # fmt: skip
    assert _families(svg_file(d).decode()) == {
        "ictdesign Sans": set(" 25ab"), "ictdesign Math": set("⌀𝑉"), "ictdesign Symbols": {"✗"}
    }  # fmt: skip
    assert "@font-face" not in svg_file(d, fonts=False).decode()
    assert "@font-face" not in to_svg(d) and "@font-face" in to_svg(d, fonts=True)
    assert "@font-face" not in svg_file(Drawing()).decode()


def test_animated_frames_share_one_embedded_font():
    frames = [Drawing(view=(0, 0, 9, 9)).add(Text(4, 4, t, 3)) for t in ("a", "b")]
    assert _families(svg_frames(frames).decode()) == {"ictdesign Sans": {"a", "b"}}


def test_a_label_in_two_fonts_is_as_wide_as_measured_in_png_and_pdf():
    pytest.importorskip("reportlab")
    d = Drawing().add(Text(0, 0, "⌀ 25 ✗ ok", 3, anchor="end"))
    op = next(iter(draw_ops(d)))
    pieces = pdf._strings(op)
    assert [p[1] for p in pieces] == ["⌀", " 25 ", "✗", " ok"]
    assert pieces[0][2] == pytest.approx(-draw_text.text_width("⌀ 25 ✗ ok", 3))
    assert all(p[4] == "start" for p in pieces)


def draw_ops(d: Drawing):
    from ictdesign.draw.lower import TextOp, leaves, lower

    return (op for op, *_ in leaves(lower(d)) if isinstance(op, TextOp))
