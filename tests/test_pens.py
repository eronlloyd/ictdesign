import pytest

from ictdesign.draw import Drawing, Line, Rect, Text, standard_layers
from ictdesign.draw.pens import PenError, PenTable, repen
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View, pen_table


def test_standard_table_is_the_iso_series():
    pens = PenTable.standard()
    assert pens.widths == (0.13, 0.18, 0.25, 0.35, 0.5, 0.7, 1.0, 1.4, 2.0)
    for a, b in zip(pens.widths, pens.widths[1:], strict=False):
        assert b / a == pytest.approx(2**0.5, rel=0.05)
    assert pens.for_layer("spaces") == 0.5 and pens.for_layer("spaces/walls") == 0.5
    assert pens.for_layer("cabling/labels") == 0.18  # an annotation sublayer: annotation's pen
    assert pens.for_layer("site") is None


def test_snap_takes_the_nearest_pen_at_or_above():
    pens = PenTable({"a": 0.25, "b": 0.5})
    assert pens.snap(0.1) == 0.25 and pens.snap(0.25) == 0.25 and pens.snap(0.26) == 0.5
    assert pens.snap(3.0) == 0.5
    assert pens.on_table(0.5) and not pens.on_table(0.3)


def test_a_table_names_only_its_own_pens():
    with pytest.raises(PenError, match="doesn't have"):
        PenTable({"a": 0.25}, {"spaces": "b"})
    with pytest.raises(PenError, match="above zero"):
        PenTable({"a": 0.0})
    with pytest.raises(PenError, match="at least one"):
        PenTable({})
    with pytest.raises(PenError, match="No pen"):
        PenTable({"a": 0.25}).width("b")


def test_repen_keeps_print_widths_through_scaled_groups():
    from ictdesign.draw import Group
    from ictdesign.draw.transform import Transform

    d = Drawing(layers=standard_layers(), stroke=0.25)
    g = Group((Line(0, 0, 10, 0, width=0.1, stroke="#000", layer="equipment"),),
              transform=Transform.scale(2.0))  # fmt: skip
    (out,) = repen([g], d, PenTable.standard())
    assert out.items[0].width == pytest.approx(0.35 / 2)
    (snapped,) = repen([g], d, PenTable.standard(), by_layer=False)
    assert snapped.items[0].width == pytest.approx(0.25 / 2)


def _set(pens):
    plan = Drawing(layers=standard_layers()).add(
        Rect(0, 0, 19200, 13200, stroke="#000", width=50.0, layer="spaces"),
        Line(2300, 3200, 9000, 3200, stroke="#000", width=5.0, layer="cabling"),
        Text(9600, 6600, "Hall", 400, layer="labels"),
    )
    ss = SheetSet(Project("Example", stamps=()), [], cover=False, index_number="", pens=pens)
    ss.sheets.append(Sheet("T-101", "Plan", [View(plan, ss.split(notes=True)[0], "1:50")]))
    return ss


def _widths(page, layer=None):
    out = set()
    for it, t, lay in page.walk():
        if isinstance(it, (Line, Rect)) and (layer is None or lay == layer):
            s = page.style(it)
            if s.stroke:
                out.add(round((s.width if s.width is not None else page.stroke)
                              * t.scale_factor, 4))  # fmt: skip
    return out


def test_a_set_prints_its_views_in_their_layers_pens_and_snaps_the_rest():
    ss = _set(PenTable.standard())
    (page,) = ss.pages()
    assert _widths(page, "spaces") == {0.5} and _widths(page, "cabling") == {0.25}
    assert _widths(page) <= set(PenTable.standard().widths)
    assert ss.check() == []
    (plain,) = _set(None).pages()
    assert _widths(plain, "cabling") == {0.13}  # 5 mm at 1:50 is 0.1, raised to min_line_mm


def test_check_reports_lines_off_the_table():
    ss = _set(PenTable.standard())
    page = _set(None).pages()[0]  # drawn without the table, checked against it
    page.add(Line(0, 0, 10, 10, stroke="#000", width=0.3))
    (p,) = [p for p in ss.check([page]) if p.kind == "pens"]
    assert "on no pen" in p.message


def test_pen_table_prints_each_pen_and_its_layers():
    t = pen_table(PenTable.standard())
    assert t.rows[0][:2] == ("Extra fine", "0.13")
    assert ("Wide", "0.5", "spaces") in t.rows
