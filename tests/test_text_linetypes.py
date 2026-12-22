"""Line types with text in their gaps: FENCE, DETECTION_ZONE and CLEAR_ZONE (#419)."""

import io

import pytest

from ictdesign.draw import Drawing, Line, Polygon, Polyline, Style, linetype_text
from ictdesign.draw.lower import TextOp, gap_stations, lower
from ictdesign.draw.svg import to_svg


def fence(*items) -> Drawing:
    d = Drawing().add(*items)
    d.styles["fence"] = Style(stroke="#0b0b0b", width=0.5, linetype="FENCE")
    return d


def texts(d: Drawing) -> list[TextOp]:
    found = []

    def walk(ops):
        for op in ops:
            if isinstance(op, TextOp):
                found.append(op)
            walk(getattr(op, "items", ()))

    walk(lower(d))
    return found


def test_the_text_line_types_are_listed_with_their_text():
    assert linetype_text("FENCE") == ("X", 4.0)
    assert linetype_text("detection_zone") == ("DZ", 4.0)
    assert linetype_text("CLEAR_ZONE") == ("CZ", 4.0)
    assert linetype_text("DASHED") is None
    with pytest.raises(ValueError, match="WAVY"):
        linetype_text("WAVY")


def test_text_sits_in_the_middle_of_each_whole_gap():
    # 24 drawn, 8 gap: a repeat of 32; the first gap's middle is 28 along, then every 32
    assert gap_stations([(0, 0), (100, 0)], (24.0, -8.0), 1.0) == [
        (28.0, 0.0, 0.0), (60.0, 0.0, 0.0), (92.0, 0.0, 0.0)]  # fmt: skip
    assert gap_stations([(0, 0), (90, 0)], (24.0, -8.0), 1.0)[-1][0] == 60.0  # 88 to 96 is cut
    assert gap_stations([(0, 0), (10, 0)], (24.0, -8.0), 1.0) == []
    assert gap_stations([(0, 0), (100, 0)], (24.0,), 1.0) == []  # no gap, no text


@pytest.mark.parametrize(("end", "turn"), [((50, 0), 0.0), ((-50, 0), 0.0), ((0, 50), 90.0),
                                           ((0, -50), 90.0), ((50, 50), -45.0)])  # fmt: skip
def test_text_turns_with_the_line_and_stays_upright(end, turn):
    (_, _, got), *_ = gap_stations([(0, 0), end], (24.0, -10.0), 1.0)
    assert got == pytest.approx(turn)


def test_svg_draws_the_letters_along_lines_polylines_and_polygons():
    d = fence(Line(0, 0, 100, 0, style="fence"),
              Polyline(((0, 20), (60, 20), (60, 80)), style="fence"),
              Polygon(((0, 100), (100, 100), (100, 150)), style="fence"))  # fmt: skip
    ops = texts(d)
    line = [op for op in ops if op.y == 0]
    assert [op.x for op in line] == [14.0, 30.0, 46.0, 62.0, 78.0, 94.0]  # 0.5 wide: 16 apart
    assert {(op.text, op.size, op.color) for op in line} == {("X", 2.0, "#0b0b0b")}
    assert any(op.rotate == 90.0 for op in ops if op.x == 60)  # round the polyline's corner
    closing = [op for op in ops if op.y > 100 and op.x < 100]  # the polygon's closing side
    assert closing and all(op.rotate == pytest.approx(-26.565, abs=1e-3) for op in closing)
    assert to_svg(d).count(">X</text>") == len(ops)


def test_a_plain_dashed_line_draws_no_text():
    d = Drawing().add(Line(0, 0, 100, 0, style="d"))
    d.styles["d"] = Style(stroke="#0b0b0b", width=0.5, linetype="DASHED")
    assert texts(d) == []


def test_pdf_draws_the_letters():
    pytest.importorskip("reportlab")
    from reportlab.graphics.shapes import String

    from ictdesign.draw.pdf import to_reportlab

    found = []

    def walk(node):
        if isinstance(node, String):
            found.append(node.text)
        for child in getattr(node, "contents", ()):
            walk(child)

    walk(to_reportlab(fence(Line(0, 0, 100, 0, style="fence")), 200, 200))
    assert found == ["X"] * 6


def test_dxf_writes_a_complex_line_type_with_the_text():
    pytest.importorskip("ezdxf")
    import ezdxf

    from ictdesign.draw.dxf import to_dxf

    d = fence(Line(0, 0, 100, 0, style="fence"))
    doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
    tags = [(t.code, t.value) for t in doc.linetypes.get("FENCE").pattern_tags.tags]
    assert (9, "X") in tags and (46, 4.0) in tags  # the text and its height, in widths
    assert (40, 32.0) in tags  # the repeat's length
    assert [v for c, v in tags if c == 49] == [24.0, -4.0, -4.0]  # a dash, the gap in halves
    (line,) = doc.modelspace().query("LINE")
    assert (line.dxf.linetype, line.dxf.ltscale) == ("FENCE", 0.5)
    assert not doc.modelspace().query("TEXT")  # the text lives in the line type only
