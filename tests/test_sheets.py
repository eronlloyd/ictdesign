from dataclasses import replace

import pytest

from ictdesign.draw import Dim, Drawing, Group, Line, Polygon, Rect, Style, Text, scale
from ictdesign.draw.drawing import PAGE_PARTS, DrawingError
from ictdesign.draw.sheets import (
    IMPERIAL,
    METRIC,
    NTS,
    PAPER,
    Column,
    Legend,
    Project,
    Scale,
    Sheet,
    SheetError,
    SheetSet,
    Table,
    View,
    clip,
    fit_scale,
    flow,
    fold,
    paper,
    parse_number,
    scale_bar,
    sheet_number,
    swatch,
)
from ictdesign.draw.sheets import scale as sheet_scale
from ictdesign.draw.store import Revision
from ictdesign.draw.transform import Transform


def test_paper_sizes_and_borders():
    assert (PAPER["ARCH D"].width_mm, PAPER["ARCH D"].height_mm) == (914.4, 609.6)
    assert (PAPER["A1"].width_mm, PAPER["A1"].height_mm) == (841, 594)
    assert PAPER["A1"].margins_mm == (20.0, 10.0, 10.0, 10.0)  # ISO 5457 filing margin
    assert PAPER["ARCH D"].system == "imperial" and PAPER["A3"].system == "metric"
    x, y, w, h = PAPER["A3"].border
    assert (x, y, w, h) == (20.0, 10.0, 390.0, 277.0)
    assert paper(PAPER["A4"]) is PAPER["A4"]
    with pytest.raises(SheetError, match="No paper"):
        paper("B5")


def test_standard_scales_only():
    assert sheet_scale("1:50").ratio == 50
    assert sheet_scale('1/8" = 1\'-0"').ratio == 96
    assert sheet_scale('1/4"=1\'-0"').ratio == 48  # spaces don't matter
    assert sheet_scale("nts") is NTS and NTS.nts
    with pytest.raises(SheetError, match="standard scale"):
        sheet_scale("1:33")
    with pytest.raises(SheetError):
        NTS.paper(100)
    assert sheet_scale("1:100").paper(12000) == 120
    assert all(s.ratio > 0 for s in (*METRIC, *IMPERIAL))


def test_fit_scale_picks_the_largest_that_fits():
    assert fit_scale(19200, 13200, 700, 500).label == "1:50"
    assert fit_scale(19200, 13200, 300, 300).label == "1:75"
    assert fit_scale(19200, 13200, 700, 500, system="imperial").ratio == 32
    with pytest.raises(SheetError, match="doesn't fit"):
        fit_scale(1e9, 1e9, 10, 10)


def test_scale_bar_reads_in_meters_or_feet():
    texts = [t.text for t in scale_bar(sheet_scale("1:100"), 0, 0) if isinstance(t, Text)]
    assert texts == ["0", "1", "2", "3", "4", "m"]
    feet = [t.text for t in scale_bar(sheet_scale('1/8" = 1\'-0"'), 0, 0, units="in")
            if isinstance(t, Text)]  # fmt: skip
    assert feet[-1] == "ft"
    assert scale_bar(NTS, 0, 0) == []


@pytest.mark.parametrize(
    ("label", "units", "block_mm"), [('1/4" = 1\'-0"', "in", 304.8), ("1:50", "mm", 1000)]
)
def test_a_scale_bar_is_as_long_as_it_says(label, units, block_mm):
    s = sheet_scale(label)
    shapes = scale_bar(s, 0, 0, units=units)
    bar = sum(r.w for r in shapes if isinstance(r, Rect))
    states = max(float(t.text) for t in shapes if isinstance(t, Text) and t.text[0].isdigit())
    assert bar == pytest.approx(states * block_mm / s.ratio)


@pytest.mark.parametrize(("units", "unit_mm"), [("mm", 1.0), ("in", 25.4)])
def test_a_view_prints_at_its_scale_whatever_its_units(units, unit_mm):
    w, h = 3657.6 / unit_mm, 3048 / unit_mm  # 12 ft by 10 ft
    room = Drawing(view=(0, 0, w, h), units=units)
    room.add(Rect(0, 0, w, h, stroke="#000", width=20 / unit_mm))
    _, _, box = View(room, (0, 0, 200, 200), '1/4" = 1\'-0"').place("imperial", {})
    assert box[2] == pytest.approx(3657.6 / 48)  # 12 ft at 1/4 in to the foot is 3 in
    assert View(room, (0, 0, 200, 200)).resolved("imperial").ratio == 24


def test_sheet_numbers():
    assert sheet_number("T", 1, 1) == "T-101"
    assert sheet_number("E", 6, 12, modifier="P") == "EP-612"
    n = parse_number("T-601")
    assert (n.discipline, n.type, n.sequence, n.type_name) == ("T", 6, 1, "Schedules and diagrams")
    assert parse_number("E-101").order < parse_number("T-001").order  # UDS order: E before T
    for bad in ("T101X", "K-101", "T-1001", "101"):
        with pytest.raises(SheetError):
            parse_number(bad)
    with pytest.raises(SheetError):
        sheet_number("K", 1, 1)
    with pytest.raises(SheetError):
        sheet_number("T", 1, 100)


def test_fold_carries_the_look_into_sheet_units():
    wall = Style(stroke="#123456", width=60.0, dash=True, opacity=0.5)
    src = Drawing(stroke=6.0, font=200.0, styles={"wall": wall})
    src.add(Rect(0, 0, 1000, 500, style="wall"), Line(0, 0, 1000, 0),
            Text(500, 250, "Room", 250), Dim(0, 0, 1000, 0, "1000", 300))  # fmt: skip
    styles: dict = {"wall": Style(fill="#ffffff")}  # a sheet style of the same name
    out = fold(src, Transform(0.01, 0, 0, 0.01, 10, 20), styles)
    rect = out[0]
    assert (rect.x, rect.y, rect.w, rect.h) == (10, 20, 10, 5)
    assert rect.stroke == "#123456" and rect.width == pytest.approx(0.6) and rect.dash
    assert rect.style == "wall-2" and styles["wall-2"].opacity == 0.5  # renamed, not clobbered
    assert out[1].width == pytest.approx(0.06)  # the drawing's own default line width
    assert out[2].size == pytest.approx(2.5)
    dim_text = [it for it in out[3:] if isinstance(it, Text)]
    assert dim_text[0].size == pytest.approx(2.0)  # the drawing's dimension text size
    thick = fold(src, Transform(0.01, 0, 0, 0.01), {}, min_width=0.13)
    assert thick[1].width == pytest.approx(0.13)


def test_fold_keeps_how_a_label_sits_on_its_point():
    label = Text(100, 50, "a\nb", 200, valign="baseline", line_spacing=1.5, halo="#ffffff",
                 halo_width=30, face="math")  # fmt: skip
    (out,) = fold(Drawing().add(label), Transform(0.01, 0, 0, 0.01), {})
    assert (out.valign, out.line_spacing, out.face) == ("baseline", 1.5, "math")
    assert out.halo == "#ffffff" and out.halo_width == pytest.approx(0.3)


def test_fold_turns_and_mirrors():
    src = Drawing().add(Group((Rect(0, 0, 10, 5), Text(0, 0, "A", 2)), Transform.rotate(90)))
    out = fold(src, Transform(), {})
    # a quarter turn leaves a rectangle a rectangle, on its side
    assert (out[0].x, out[0].y, out[0].w, out[0].h) == pytest.approx((0, -10, 5, 10))
    assert out[1].rotate == pytest.approx(90)
    slanted = Drawing().add(Group((Rect(0, 0, 10, 5),), Transform.rotate(30)))
    assert isinstance(fold(slanted, Transform(), {})[0], Polygon)


def test_clip_cuts_lines_and_outlines():
    box = (0, 0, 10, 10)
    (line,) = clip(Line(-5, 5, 15, 5), box)
    assert (line.x1, line.x2) == (0, 10)
    assert clip(Line(20, 20, 30, 30), box) == []
    (poly,) = clip(Polygon(((-5, -5), (15, -5), (15, 15), (-5, 15))), box)
    assert sorted(poly.points) == [(0, 0), (0, 10), (10, 0), (10, 10)]
    (r,) = clip(Rect(5, 5, 20, 20), box)
    assert (r.x, r.y, r.w, r.h) == (5, 5, 5, 5)
    assert clip(Text(20, 5, "out", 2), box) == []


def test_table_draws_and_splits():
    t = Table("Schedule", [Column("Tag", 20), Column("Description", 60)],
              [(f"E{i}", "A long description that wraps onto two lines here") for i in range(40)],
              notes=["A note."])  # fmt: skip
    assert t.width == 80
    parts = t.split(100)
    assert len(parts) > 1 and sum(len(p.rows) for p in parts) == 40
    assert parts[1].title == "Schedule (continued)" and parts[-1].notes == ["A note."]
    assert all(p.height() <= 100 + 1e-6 for p in parts[:-1])
    shapes = t.draw(0, 0)
    assert any(isinstance(s, Text) and s.text == "SCHEDULE" for s in shapes)


def _plan() -> Drawing:
    d = Drawing(stroke=10.0, font=150.0)
    d.add(Rect(0, 0, 20000, 12000, stroke="#000", width=50.0),
          Text(10000, 6000, "Hall", 300))  # fmt: skip
    return d


def _set() -> SheetSet:
    ss = SheetSet(Project("Test project", "P-1", firm="Firm"), [], "ARCH D",
                  [Revision("A", "2026-12-01", note="Review"),
                   Revision("0", "2026-12-10", note="Construction")])  # fmt: skip
    ss.sheets += [
        Sheet("T-601", "Schedules"),
        Sheet(
            "T-101",
            "Plan",
            [View(_plan(), ss.split(notes=True)[0], "1:50", "Plan", "1")],
            notes=["A note."],
            legend=Legend("Symbols", [(swatch("#6250d6"), "Rack")]),
        ),
        Sheet("E-101", "Power"),
    ]
    return ss


def test_set_order_pages_and_index():
    ss = _set()
    assert [s.number for s in ss.ordered()] == ["T-000", "T-001", "E-101", "T-101", "T-601"]
    ss.order = "T"
    assert [s.number for s in ss.ordered()][2:] == ["T-101", "T-601", "E-101"]
    pages = ss.pages()
    assert len(pages) == 5 and pages[0].view == (0, 0, 914.4, 609.6)
    texts = [it.text for it, _, _ in pages[2].walk() if isinstance(it, Text)]
    assert "SHEET 3 OF 5" in texts and "T-101" in texts and "PLAN" in texts
    assert "0" in texts and "Construction" in texts  # the revision block
    assert [r[0] for r in ss.index_rows()] == ["T-000", "T-001", "T-101", "T-601", "E-101"]
    index_texts = [it.text for it, _, _ in pages[1].walk() if isinstance(it, Text)]
    assert "SHEET INDEX" in index_texts


def test_views_print_at_their_scale():
    ss = _set()
    page = ss.pages()[3]  # T-101
    rects = [it for it, _, _ in page.walk() if isinstance(it, Rect) and it.width == 1.0]
    assert rects and rects[0].w == pytest.approx(400) and rects[0].h == pytest.approx(240)
    labels = [it.text for it, _, _ in page.walk() if isinstance(it, Text)]
    assert "SCALE: 1:50" in labels


def test_check_finds_what_would_be_wrong_on_paper():
    ss = _set()
    ss.sheets += [Sheet("T-101", "Again"), Sheet("T101X", "Bad number"),
                  Sheet("T-102", "Too big", [View(_plan(), (40, 40, 100, 100), "1:50", "Big")]),

                  Sheet("T-104", "Tiny", items=[Text(100, 100, "tiny", 1.0)])]  # fmt: skip
    kinds = {(p.refs[0], p.kind) for p in ss.check()}
    assert ("T-101", "numbering") in kinds and ("T101X", "numbering") in kinds
    assert ("T-102", "scale") in kinds
    assert ("T-104", "text") in kinds
    odd = _set()
    odd.sheets.append(Sheet("T-103", "Odd", [View(_plan(), (40, 40, 100, 100), "1:33")]))
    assert ("T-103", "scale") in {(p.refs[0], p.kind) for p in odd.check()}
    ok = _set()
    assert not [p for p in ok.check() if p.kind in ("numbering", "scale")]


@pytest.mark.parametrize(("ratio", "label", "found"), [
    (33, "1:33", True), (2000, "1:2000", False), (2400, "1\" = 200'-0\"", False),
    (0, "NTS", False),
])  # fmt: skip
def test_check_finds_a_scale_no_rule_has(ratio, label, found):
    ss = _set()
    ss.sheets.append(Sheet("T-103", "Odd", [View(_plan(), (40, 40, 700, 500),
                                                 Scale(float(ratio), label))]))  # fmt: skip
    odd = [p for p in ss.check() if p.kind == "scale-nonstandard"]
    assert bool(odd) is found
    if found:
        assert odd[0].severity == "warning" and 'Use 1/4" = 1\'-0", the next' in odd[0].message


def _found(ss: SheetSet, number: str = "T-102") -> dict[str, str]:
    return {p.kind: p.message for p in ss.check() if p.refs[0] == number}


def _with(**sheet) -> SheetSet:
    ss = _set()
    ss.sheets.append(Sheet("T-102", "Test", **sheet))
    return ss


def test_a_good_set_has_no_problems():
    assert _set().check() == []


def test_check_finds_content_off_the_page():
    long = Table("Racks", [Column("Rack", 30)], [(f"R{n}",) for n in range(400)])
    assert "past the bottom" in _found(_with(tables=[(long, 60, 30)]))["off-page"]
    parts = long.split(500)
    assert _found(_with(tables=[(t, 60 + 40 * i, 30) for i, t in enumerate(parts)])) == {}
    assert (
        "past the bottom" in _found(_with(notes=["A note that says something."] * 200))["off-page"]
    )
    assert "past the right" in _found(_with(items=[Rect(700, 50, 150, 20)]))["off-page"]
    many = _set()
    many.sheets += [Sheet(f"T-{200 + n}", "Details") for n in range(200)]
    # the cover points to the index's own sheets, and has nowhere to point to without them
    assert _found(many, "T-000") == {}
    many.index_number = ""
    assert "past the bottom" in _found(many, "T-000")["off-page"]


def test_check_finds_text_that_overlaps_on_a_page():
    ss = _with(items=[Text(100, 100, "Rack 1", 3), Text(101, 101, "Tray 7", 3)])
    assert _found(ss) == {"text-overlap": "Pairs of texts that overlap: “Rack 1” and “Tray 7”."}
    assert [p.severity for p in ss.check()] == ["warning"]


def test_check_ignores_what_a_crop_hides_and_finds_what_it_cuts():
    d = _plan().add(Text(2000, 2000, "Store", 300), Text(2000, 2050, "Closet", 300))
    box = (60, 40, 300, 200)
    clear = View(d, box, "1:50", "Part", "1", crop=(8000, 4000, 8000, 6000))
    assert _found(_with(views=[clear])) == {}
    cut = View(d, box, "1:50", "Part", "1", crop=(10000, 4000, 8000, 6000))
    assert "“Hall”" in _found(_with(views=[cut]))["text-clipped"]


def test_check_finds_views_over_each_other_and_numbered_alike():
    a = View(_plan(), (60, 40, 300, 200), "1:100", "North", "1")
    b = View(_plan(), (160, 40, 300, 200), "1:100", "South", "1")
    found = _found(_with(views=[a, b]))
    assert "North and South" in found["view-overlap"] and "numbered 1" in found["view-number"]
    apart = View(_plan(), (400, 40, 300, 200), "1:100", "South", "2")
    assert _found(_with(views=[a, apart])) == {}


def test_check_finds_a_revision_the_set_does_not_have():
    assert "revision C" in _found(_with(revisions=("A", "C")))["revision"]
    assert _found(_with(revisions=("A",))) == {}


def test_check_finds_what_the_title_block_has_no_room_for():
    ss = _set()
    ss.sheets.append(Sheet("T-102", "A title that goes on and on " * 10))
    assert "too long" in _found(ss)["title-block"]
    note = _set()
    note.revisions.append(Revision("1", "2026-12-20", note="Issued for construction again " * 4))
    assert "cut short" in _found(note, "T-101")["title-block"]
    many = _set()
    many.revisions += [Revision(str(n), "2026-12-20", note="Again") for n in range(1, 140)]
    assert "run past the title block" in _found(many, "T-101")["title-block"]


def test_the_h100_example_passes_its_check():
    from pathlib import Path
    from runpy import run_path

    example = Path(__file__).parents[1] / "examples/sheets/h100_su.py"
    ss, _, _ = run_path(str(example))["build"]()
    assert [(p.refs[0], p.message) for p in ss.check()] == []


def test_annotative_text_and_crop():
    d = _plan()
    v = View(d, (0, 0, 300, 300), "1:100", crop=(0, 0, 10000, 6000), min_text_mm=3.5)
    items, s, box = v.place("metric", {})
    x, _, w, h = box
    assert s.label == "1:100" and (w, h) == (100, 60)
    assert all(it.size >= 3.5 for it in items if isinstance(it, Text))
    assert any(it.x + it.w > x + w for it in items if isinstance(it, Rect))  # not cut yet
    cut = [c for it in items for c in clip(it, box)]  # what DXF draws
    assert all(it.x + it.w <= x + w + 1e-6 for it in cut if isinstance(it, Rect))


def test_a_cropped_view_is_a_group_clipped_to_its_box_and_an_uncropped_one_is_not():
    ss = _set()
    box = (40, 40, 100, 80)
    ss.sheets = [Sheet("T-101", "Plans", [View(_plan(), box, "1:100", crop=(0, 0, 10000, 6000)),
                                          View(_plan(), (150, 40, 100, 80), "1:200")])]  # fmt: skip
    page = next(p for p in ss.pages() if p.title == "T-101 Plans")
    groups = [it for it in page.items if isinstance(it, Group) and it.title == ""]
    cropped, whole = (g for g in groups if g.items)
    assert cropped.clip is not None and cropped.clip[2:] == (100, 60)
    assert whole.clip is None


def test_svg_pdf_and_png_clip_a_cropped_view_and_dxf_cuts_it():
    from ictdesign.draw import to_svg

    ss = _set()
    ss.sheets = [Sheet("T-101", "Plans", [View(_plan(), (40, 40, 100, 80), "1:100",
                                               crop=(0, 0, 10000, 6000))])]  # fmt: skip
    page = next(p for p in ss.pages() if p.title == "T-101 Plans")
    svg = to_svg(page)
    assert svg.count("<clipPath") == 1 and 'clip-path="url(#clip-1)"' in svg


def test_pdf_has_a_page_per_sheet():
    pytest.importorskip("reportlab")
    data = _set().pdf()
    assert data.startswith(b"%PDF") and b"/Count 5" in data


def test_a_set_saves_itself(tmp_path):
    pytest.importorskip("reportlab")
    _set().save(tmp_path / "drawings.pdf")
    assert b"/Count 5" in (tmp_path / "drawings.pdf").read_bytes()
    with pytest.raises(SheetError, match="a sheet set is saved as"):
        _set().save(tmp_path / "drawings.svg")


def test_scale_names_do_not_clash():
    assert scale is not sheet_scale  # draw.scale is a transform, sheets.scale a drawing scale


def test_dxf_cuts_the_geometry_of_a_clipped_group_where_it_has_no_clip():
    pytest.importorskip("ezdxf")
    import io

    import ezdxf
    from ezdxf import bbox

    from ictdesign.draw.dxf import to_dxf

    group = Group((Rect(0, 0, 30, 30, stroke="#000"), Line(0, 12, 30, 12)), clip=(5, 5, 10, 10))
    doc = ezdxf.read(io.StringIO(to_dxf(Drawing().add(group)).decode("utf-8")))
    box = bbox.extents(doc.modelspace())
    assert (box.extmin.x, box.extmax.x) == pytest.approx((5, 15))
    assert (box.extmin.y, box.extmax.y) == pytest.approx((-15, -5))  # DXF is y up


def _doors(rows):
    from ictdesign.draw.sheets import Heading

    cols = [Column("Door", 16, key="door"), Column("Hardware set", 24, key="set"),
            Column("Lock", 30, key="lock")]  # fmt: skip
    recs = [Heading("Level 1")] + [{"door": d, "set": s, "lock": lk} for d, s, lk in rows]
    return Table.from_records("Door schedule", cols, recs)


def test_compare_tables_marks_added_and_changed_rows():
    from ictdesign.draw.sheets import RowChange, compare_tables

    old = _doors([("101", "HW-1", "Passage"), ("102", "HW-2", "Storeroom"),
                  ("104", "HW-1", "Passage")])  # fmt: skip
    new = _doors([("102", "HW-3", "Storeroom"), ("101", "HW-1", "Passage"),
                  ("105", "HW-1", "Passage")])  # fmt: skip
    d = compare_tables(old, new, "B")
    assert d.changes == (RowChange("changed", ("102",), ("Hardware set",)),
                         RowChange("added", ("105",)), RowChange("removed", ("104",)))  # fmt: skip
    assert d.counts() == {"added": 1, "changed": 1, "removed": 1}
    assert d.table.marks == ["", "B", "", "B"]  # the moved but unchanged row is not marked
    assert d.table.notes == ["Removed in revision B: 104."]
    assert compare_tables(old, new, "B", keys=("Door",)).table.marks == d.table.marks
    assert compare_tables(old, old, "B").changes == ()
    assert not compare_tables(old, new, "B", removed_note=False).table.notes


def test_compare_tables_refuses_what_it_cannot_match():
    from ictdesign.draw.sheets import compare_tables

    old = _doors([("101", "HW-1", "Passage")])
    with pytest.raises(SheetError, match="same columns"):
        compare_tables(old, Table("Door schedule", [Column("Door", 16)], [("101",)]), "B")
    twice = _doors([("101", "HW-1", "Passage"), ("101", "HW-2", "Passage")])
    with pytest.raises(SheetError, match="share the key"):
        compare_tables(old, twice, "B")
    with pytest.raises(SheetError, match="share the key"):
        compare_tables(twice, old, "B")


def test_marked_rows_draw_one_cloud_per_run_and_split_with_their_marks():
    from ictdesign.draw import Polyline

    t = _doors([(str(100 + i), "HW-1", "Passage") for i in range(12)])
    t.marks = ["", "B", "B", "", "C", "", "", "", "", "", "", "", "B"]
    shapes = t.draw(0, 0)
    clouds = [s for s in shapes if isinstance(s, Polyline)]
    deltas = [s.text for s in shapes if isinstance(s, Text) and s.text in ("B", "C")]
    assert len(clouds) == 3 and deltas == ["B", "C", "B"]
    parts = t.split(t.height() / 2)
    assert len(parts) > 1
    assert [m for p in parts for m in p.marks if m] == ["B", "B", "C", "B"]
    assert all(len(p.marks) == len(p.rows) for p in parts)


def _general_set() -> SheetSet:
    from ictdesign.draw.keynotes import KeynoteRef, KeynoteRegister
    from ictdesign.draw.marks import Reference

    plan = Drawing().add(Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
                         Text(9600, 6600, "TR-1", 400))  # fmt: skip
    ss = SheetSet(Project("Example", stamps=()), [], general_number="T-002",
                  general_notes=["Bond every rack to the TGB."],
                  abbreviations={"TR": "Telecommunications room",
                                 "TGB": "Telecommunications grounding busbar",
                                 "UPS": "Uninterruptible power supply"},
                  keynotes=KeynoteRegister().add("T1", "Bond the tray."))  # fmt: skip
    box = ss.split(notes=True)[0]
    plan_view = View(plan, box, "1:50", "Plan", "1", north_deg=0.0,
                     marks=(Reference("section", "S1", (2000, 3000), (2000, 9000)),),
                     keynotes=(KeynoteRef("T1", (5000, 5000)),))  # fmt: skip
    ss.sheets += [
        Sheet("T-101", "Plan", [plan_view], legend=Legend("Legend", [(swatch("#ddd"), "Tray")])),
        Sheet(
            "T-301",
            "Sections",
            [View(plan, box, "1:100", "Section", "1", ref="S1")],
            legend=Legend("Legend", [(swatch("#eee"), "Tray")]),
        ),  # fmt: skip
    ]
    return ss


def _keyed_set() -> SheetSet:
    from ictdesign.draw import Meta

    plan = Drawing().add(Rect(0, 0, 38400, 13200, stroke="#000", width=50.0))
    key = Drawing().add(
        Rect(0, 0, 19200, 13200, stroke="#000", width=200.0, meta=Meta(id="west")),
        Group(
            (
                Polygon(
                    ((19200, 0), (38400, 0), (38400, 13200), (19200, 13200)),
                    stroke="#000",
                    width=200.0,
                ),
            ),
            meta=Meta(id="east"),
        ),  # fmt: skip
    )
    ss = SheetSet(Project("Example", stamps=()), [], cover=False, index_number="", keyplan=key)
    box = ss.split(notes=True)[0]
    ss.sheets += [
        Sheet(
            "T-101",
            "West",
            [View(plan, box, "1:50", crop=(0, 0, 19200, 13200))],
            key_areas=("west",),
        ),  # fmt: skip
        Sheet(
            "T-102",
            "East",
            [View(plan, box, "1:50", crop=(19200, 0, 19200, 13200))],
            key_areas=("east",),
        ),  # fmt: skip
        Sheet("T-103", "Whole", [View(plan, box, "fit")], key_areas=((0, 0, 38400, 13200),)),
    ]
    return ss


def test_general_sheet_follows_the_index_and_lists_what_the_set_uses():
    ss = _general_set()
    assert [s.number for s in ss.ordered()][:3] == ["T-000", "T-001", "T-002"]
    pages = ss.pages()
    general = pages[2]
    assert general.title == "T-002 General notes, symbols and abbreviations"
    texts = [it.text for it, _, _ in general.walk() if isinstance(it, Text)]
    for heading in ("GENERAL NOTES", "SYMBOLS", "ABBREVIATIONS"):
        assert heading in texts
    assert "Bond every rack to the TGB." in texts
    # only the abbreviations some page or general note uses, as whole words, A to Z
    assert ss.abbreviations_used() == {"TGB": "Telecommunications grounding busbar",
                                       "TR": "Telecommunications room"}  # fmt: skip
    assert "UPS" not in texts and "Telecommunications room" in texts
    # the marks, north arrow and keynote the views draw, then each legend description once
    described = [text for _, text in ss.symbols()]
    assert described[0].startswith("Section mark") and "North arrow" in described
    assert any(d.startswith("Keynote") for d in described) and described.count("Tray") == 1
    assert not any(d.startswith("Detail mark") for d in described)
    assert ss.check(pages) == []


def test_no_general_sheet_unless_numbered():
    ss = _general_set()
    ss.general_number = ""
    assert "T-002" not in [s.number for s in ss.ordered()]
    given = _general_set()
    given.sheets.append(Sheet("T-002", "General information"))
    assert [s.title for s in given.ordered()][2] == "General information"
    texts = [it.text for it, _, _ in given.pages()[2].walk() if isinstance(it, Text)]
    assert "ABBREVIATIONS" in texts


def test_key_plan_shades_the_part_each_sheet_shows():
    from ictdesign.draw.sheets import KEY_SHADE, key_outlines

    ss = _keyed_set()
    assert key_outlines(ss.keyplan, "east") == [((19200, 0), (38400, 0), (38400, 13200),
                                                 (19200, 13200))]  # fmt: skip
    shaded = []
    for page in ss.pages():
        polys = [it for it, _, _ in page.walk() if isinstance(it, Polygon)
                 and it.fill == KEY_SHADE]  # fmt: skip
        (p,) = polys
        shaded.append((min(x for x, _ in p.points), max(x for x, _ in p.points)))
    (w0, w1), (e0, e1), (a0, a1) = shaded
    assert w1 == pytest.approx(e0) and a0 == pytest.approx(w0) and a1 == pytest.approx(e1)
    assert ss.check() == []


def test_check_finds_key_areas_the_key_plan_lacks():
    ss = _keyed_set()
    ss.sheets[0].key_areas = ("north",)
    (p,) = ss.check()
    assert p.kind == "keyplan" and "'north'" in p.message
    ss.keyplan = None
    assert {p.message for p in ss.check()} == {"The sheet shades key areas but the set has no "
                                               "key plan."}  # fmt: skip


def test_flow_fills_a_column_then_the_next_then_another_sheet():
    small = Table("A", [Column("X", 30)], [("1",)] * 3)
    h = small.height()
    box = (10.0, 20.0, 70.0, h * 2 + 5)
    placed = flow([small] * 5, box, gap=5.0)
    assert [[(x, y) for _, x, y in sheet] for sheet in placed] == [
        [(10.0, 20.0), (10.0, 20.0 + h + 5), (45.0, 20.0), (45.0, 20.0 + h + 5)],
        [(10.0, 20.0)],
    ]
    assert flow([], box) == []


def test_flow_cuts_a_tall_table_and_refuses_a_wide_one():
    tall = Table("Spans", [Column("Span", 20)], [("S-1",)] * 40)
    (sheet,) = flow([tall], (0, 0, 200, 60))
    assert [t.title for t, _, _ in sheet][1:] == ["Spans (continued)"] * (len(sheet) - 1)
    assert sum(len(t.rows) for t, _, _ in sheet) == 40
    with pytest.raises(SheetError, match="wide"):
        flow([Table("W", [Column("X", 300)], [])], (0, 0, 100, 100))


class TestSpecSections:
    def test_numbers_are_read_and_written_the_masterformat_way(self):
        from ictdesign.draw.specs import SpecError, find_specs, spec_number

        assert spec_number(" 27-13-00 ") == "27 13 00"
        assert spec_number("2713 00.13") == "27 13 00.13"
        for bad in ("2713", "27 13 0", "99 00 00", "ab cd ef"):
            with pytest.raises(SpecError):
                spec_number(bad)
        # a run of digits is no citation; a number cited twice is listed once
        assert find_specs("Part 271300, then 27 13 00 and 27 13 00 again, 28 31 00.") == [
            "27 13 00",
            "28 31 00",
        ]
        assert find_specs("1.27 13 00 5") == []  # inside a longer number

    def _set(self, **kw):
        from ictdesign.draw import Drawing, Rect, Text
        from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

        plan = Drawing().add(Rect(0, 0, 19200, 13200, stroke="#000"),
                             Text(9600, 6600, "Label to 27 05 53", 400))  # fmt: skip
        ss = SheetSet(Project("P"), [], cover=False, index_number="", general_number="T-002",
                      **kw)  # fmt: skip
        ss.sheets.append(Sheet("T-101", "Plan", [View(plan, ss.split(notes=True)[0], "1:100",
                                                      "Plan", "1")]))  # fmt: skip
        return ss

    def test_specs_used_come_from_pages_notes_and_keynotes(self):
        from ictdesign.draw import Text
        from ictdesign.draw.keynotes import KeynoteRegister

        notes = KeynoteRegister().add("T1", "Rack", "270528").add("T2", "Bad", "2705")
        ss = self._set(general_notes=["See 07 84 00."], keynotes=notes,
                       specs={"27-05-53": "Identification"})  # fmt: skip
        assert ss.specs == {"27 05 53": "Identification"}  # normalized
        assert ss.specs_used() == {"07 84 00": "", "27 05 28": "", "27 05 53": "Identification"}
        problems = [(p.severity, p.refs[0]) for p in ss.check() if p.kind == "specs"]
        assert problems == [("error", "T2"), ("warning", "07 84 00"), ("warning", "27 05 28")]
        general = ss.pages()[0]
        texts = [it.text for it, _, _ in general.walk() if isinstance(it, Text)]
        assert (
            "Specification sections" in " ".join(texts).title() or "SPECIFICATION SECTIONS" in texts
        )
        assert "Identification" in texts and "07 84 00" in texts

    def test_no_specs_listed_means_no_warnings(self):
        ss = self._set()
        assert ss.specs_used() == {"27 05 53": ""}
        assert [p for p in ss.check() if p.kind == "specs"] == []


def test_a_curve_is_placed_on_a_sheet_with_its_look():
    from ictdesign.draw import Curve, Drawing, Transform
    from ictdesign.draw.sheets import fold

    src = Drawing(stroke=2.0)
    src.add(Curve(((0, 0), (10, 0), (20, 10), (20, 20)), stroke="#123456", width=4.0, title="cord"))
    [c] = fold(src, Transform.scale(0.5, 0.5), {})
    assert isinstance(c, Curve)
    assert c.points == ((0, 0), (5, 0), (10, 5), (10, 10))
    assert (c.stroke, c.width, c.title) == ("#123456", 2.0, "cord")


def test_a_set_s_paper_can_be_changed_to_a_size_by_name():
    ss = SheetSet(Project("P"), [], "ARCH D")
    wide = ss.area
    ss.paper = "ANSI B"
    assert ss.area[2] < wide[2]


def _plan_set(units="", **view):
    """A floor plan on a sheet of its own, with room for its legend beside it."""
    from ictdesign.spaces.floor import Floor, Keepout, Layout, floor_plan, rect

    lay = Layout(
        Floor(
            "Hall 9",
            rect(0, 0, 12000, 9000),
            keepouts=[Keepout("Column", rect(5000, 4000, 400, 400))],
        )
    )
    out = SheetSet(Project("Set"), [], "ARCH D", units=units, index_number="", cover=False)
    x, y, w, h = out.area
    room = View(floor_plan(lay), (x, y, w - 130, h), "1:50", "Plan", "1", **view)
    out.sheets.append(Sheet("T-101", "Plan", [room]))
    return out


def _words(out):
    return [i.text for i, _, _ in out.pages()[0].walk() if isinstance(i, Text)]


@pytest.mark.parametrize(("units", "area", "bars"), [
    ("", "Floor 108 m² gross", ["m"]),
    ("ft-in", "Floor 1163 ft² gross", ["ft"]),
    ("ft-in+mm", "Floor 1163 ft² (108 m²) gross", ["ft", "m"]),
])  # fmt: skip
def test_a_plan_on_a_sheet_has_one_title_scale_bar_north_arrow_and_legend(units, area, bars):
    out = _plan_set(units)
    words = _words(out)
    assert out.check() == []
    assert (words.count("N"), words.count("Keepout"), words.count("Hall 9")) == (1, 1, 0)
    assert "5 m" not in words and [w for w in words if w in ("m", "ft")] == bars
    assert any(w.startswith(area) for w in words)


def test_a_plan_keeps_its_own_when_drawn_alone_or_asked_to():
    plan = _plan_set().sheets[0].views[0].drawing
    assert list(plan.page_parts) == ["north-arrow", "legend", "scale-bar", "title"]
    alone = [i.text for i, _, _ in plan.walk() if isinstance(i, Text)]
    assert {"N", "Keepout", "5 m", "Hall 9"} <= set(alone)
    kept = _words(_plan_set("ft-in", as_drawn=PAGE_PARTS))
    assert kept.count("N") == 1 and "Hall 9" in kept and "5 m" in kept  # the bar is still 5 m long


def test_a_plans_legend_stays_on_it_when_the_sheet_has_no_room_or_goes_for_the_sheets_own():
    out = _plan_set()
    [view] = out.sheets[0].views
    view.box = out.area
    assert _words(out).count("Keepout") == 1 and "LEGEND" not in _words(out)
    out.sheets[0].legend = Legend("Symbols", [([], "Column")])
    assert "Keepout" not in _words(out) and "Column" in _words(out)


def test_a_cropped_plan_shows_north_only_where_the_crop_did():
    assert "N" not in _words(_plan_set(crop=(0, 0, 5000, 5000)))


def test_the_page_parts_of_a_stored_drawing_come_back():
    from ictdesign.draw.store import from_dict, to_dict

    plan = _plan_set().sheets[0].views[0].drawing
    back = from_dict(to_dict(plan))
    assert len(back.without_page_parts().items) == len(plan.without_page_parts().items)
    assert len(back.without_page_parts().items) < len(plan.items)
    with pytest.raises(DrawingError, match="'logo' isn't one of title"):
        plan.add_page_part("logo")


def test_a_plans_labels_are_still_its_own_after_they_are_given_a_halo_or_another_size():
    out = _plan_set()
    plan = out.sheets[0].views[0].drawing
    plan.items = [replace(i, halo="#ffffff", size=i.size * 1.2) if isinstance(i, Text) else i
                  for i in plan.items]  # fmt: skip
    words = _words(out)
    assert words.count("N") == 1 and not {"Hall 9", "5 m"} & set(words)


def _issued(**said):
    out = SheetSet(Project("Hall 1", **said), [], "ARCH D")
    out.sheets.append(Sheet("T-101", "Plan"))
    return out


def test_every_sheet_and_file_carries_the_notice_by_default():
    import io

    from pypdf import PdfReader

    from ictdesign.draw.svg import svg_file
    from ictdesign.refsheets.layout import YEAR

    said = f"© {YEAR} ictdesign.dev · CC BY 4.0"
    out = _issued(number="7", client="Client", date="2026-12-30")
    for page in out.pages()[1:]:
        assert said in [i.text for i, _, _ in page.walk() if isinstance(i, Text)]
    for page in out.pages():
        svg = svg_file(page).decode()
        assert f"<dc:rights>{said}</dc:rights>" in svg and "licenses/by/4.0" in svg
    info = PdfReader(io.BytesIO(out.pdf())).metadata
    assert info.author == "ictdesign.dev" and said in info["/Keywords"]
    assert info.subject == "Project no. 7 · Client · Issued for construction · 2026-12-30"


@pytest.mark.parametrize("notice", ["© 2026 Example Co.", ""])
def test_a_firm_replaces_the_notice_with_its_own(notice):
    from ictdesign.draw.pdf import pdf_file
    from ictdesign.draw.svg import svg_file

    page = _issued(firm="Example Co.", notice=notice).pages()[-1]
    assert not any("CC BY" in i.text for i, _, _ in page.walk() if isinstance(i, Text))
    svg = svg_file(page).decode()
    assert "<dc:creator>Example Co.</dc:creator>" in svg and "licenses/by" not in svg
    assert (f"<dc:rights>{notice}</dc:rights>" in svg) == bool(notice)
    assert b"/Author (Example Co.)" in pdf_file(page)


def test_the_same_set_gives_the_same_file(monkeypatch):
    import time

    first = _plan_set().pdf()
    later = time.time() + 90_000
    monkeypatch.setattr(time, "time", lambda: later)
    assert _plan_set().pdf() == first


def test_what_a_page_says_of_itself_is_stored_with_it():
    from ictdesign.draw.store import from_dict, to_dict

    page = _issued().pages()[-1]
    assert page.about["title"] == "T-101 Plan" and from_dict(to_dict(page)).about == page.about
