"""Recreating a room from a bare sheet: the Revit-style generator, the signature match, the
scale, the clearance test and the score (#717)."""

import io
import random
from dataclasses import replace

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from ictdesign.markups import read_markups, read_part_map
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.takeoff import (
    Detection,
    Example,
    SignatureDetector,
    TakeoffError,
    clearance,
    markup,
    read_sheet,
    recreate,
    revit_sheet,
    score,
    strip,
)
from ictdesign.takeoff.elevations import rack_heights
from ictdesign.takeoff.page import Label, Segment, Sheet
from ictdesign.takeoff.recreate import _filled_room, _Notes
from ictdesign.takeoff.revit import PROBLEMS, RevitSheetError
from ictdesign.takeoff.scale import Evidence, evidence, length_mm, settle
from ictdesign.takeoff.trays import find_trays, repeats


def takeoff(s, **kw):
    return recreate(s.pdf, [Example("rack", s.example)], **kw)


def draw_on(s, *lines, width_mm=0.25) -> bytes:
    """The sheet with more lines drawn on it (mm, upright; the page must not be turned)."""
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(s.pdf)))
    page = w.pages[0]
    pt, high = 72 / 25.4, float(page.mediabox.height)
    ops = "".join(f"{a * pt:.3f} {high - b * pt:.3f} m {c * pt:.3f} {high - d * pt:.3f} l S\n"
                  for a, b, c, d in lines)  # fmt: skip
    data = page.get_contents().get_data() + f"\nq 0 G {width_mm * pt:.4f} w\n{ops}Q\n".encode()
    stream = DecodedStreamObject()
    stream.set_data(data)
    page[NameObject("/Contents")] = w._add_object(stream)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


# --- the synthetic sheet -----------------------------------------------------------------------


def test_the_same_seed_gives_the_same_sheet():
    a, b = revit_sheet(11), revit_sheet(11)
    assert a.pdf == b.pdf and a.part_map == b.part_map
    assert revit_sheet(12).pdf != a.pdf


def test_the_sheet_says_nothing_about_its_objects_and_credits_its_maker():
    s = revit_sheet(4)
    assert read_part_map(s.pdf) is None
    reader = PdfReader(io.BytesIO(s.pdf))
    assert "/OCProperties" not in reader.trailer["/Root"]
    assert b"BDC" not in reader.pages[0].get_contents().get_data()
    assert reader.metadata["/Creator"] == "ictdesign.dev"
    words = " ".join(w.text for w in read_sheet(s.pdf).words)
    assert "As indicated" in words and "CC BY 4.0" in words
    assert "CC BY 4.0" in s.notice and "ictdesign.dev" in s.notice


def test_planted_problems_are_in_the_answer():
    for plant in ((), *((p,) for p in PROBLEMS)):
        s = revit_sheet(2, problems=plant)
        assert s.planted == plant
        missed = [c for c in clearance.clear(s.layout) if c.outcome == "missed"]
        assert bool(missed) == bool(plant)
        assert not s.layout.check()


@pytest.mark.parametrize("kw", [{"problems": ("fire",)}, {"problems": ("front", "blocked")},
                                {"rotate": 45}, {"text": "shx"}, {"print_scale": 0}])  # fmt: skip
def test_a_sheet_it_cannot_make_is_refused(kw):
    with pytest.raises(RevitSheetError):
        revit_sheet(1, **kw)


# --- the takeoff against the answer ------------------------------------------------------------


@pytest.mark.parametrize("seed", range(12))
def test_every_object_of_a_sheet_comes_back(seed):
    s = revit_sheet(seed)
    r = score(takeoff(s), s)
    assert r.perfect, r
    assert r.position_error_mm <= 5 and r.outcomes_unknown == r.false_met == 0


@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
def test_a_turned_page_gives_the_same_room(rotate):
    s = revit_sheet(5, rotate=rotate)
    t = takeoff(s)
    assert score(t, s).perfect
    assert [r.facing for r in t.layout.racks] == [r.facing for r in s.layout.racks]


def test_lettering_as_shapes_leaves_the_racks_and_their_scale():
    s = revit_sheet(6, text="outlines")
    assert not read_sheet(s.pdf).words
    t = takeoff(s)
    r = score(t, s)
    assert r.racks_found == r.racks and r.racks_wrong == 0 and r.names_right == 0
    assert t.calibration.basis == "object" and t.calibration.ratio == pytest.approx(s.ratio)
    assert [p.kind for p in t.calibration.problems] == ["scale"]


def test_a_half_size_print_is_measured_and_its_scale_text_is_reported():
    s = revit_sheet(3, print_scale=0.5)
    t = takeoff(s)
    assert t.calibration.ratio == pytest.approx(s.ratio, rel=0.002)
    [p] = t.calibration.problems
    assert "printed at 50% of its size" in p.message and p.severity == "warning"
    assert score(t, s).racks_found == len(s.layout.racks)


def test_the_example_can_be_a_rack_of_the_plan_instead_of_the_legend():
    s = revit_sheet(3)
    part = next(p for p in s.part_map.pages[0].parts if p.id == s.layout.racks[0].rack.name)
    found = takeoff(s).names[part.id]
    t = recreate(s.pdf, [Example("rack", part.box_mm, found.facing)])
    assert score(t, s).perfect


def test_an_object_with_a_racks_footprint_is_not_a_rack():
    seen = 0
    for seed in range(12):
        s = revit_sheet(seed)
        ups = [p for p in s.part_map.pages[0].parts if p.kind == "ups" and "legend" not in p.id]
        t = takeoff(s)
        for p in ups:
            seen += 1
            near = [d for d in t.detections if d.box_mm == pytest.approx(p.box_mm, abs=1)]
            assert [d.kind == "rack" for d in near] == [False]
    assert seen


def test_our_own_sheet_with_everything_stripped_agrees_with_its_part_map():
    from ictdesign.draw.sheets import Project, SheetSet, View
    from ictdesign.draw.sheets import Sheet as Page
    from ictdesign.spaces.floor import floor_plan

    s = revit_sheet(3)
    made = SheetSet(Project("Test"), [], "ARCH D", cover=False, index_number="")
    made.sheets.append(Page("T-1", "Plan", [View(floor_plan(s.layout), made.split()[0], "1:25",
                                                 "Plan", "1")]))  # fmt: skip
    pdf = made.pdf()
    parts = {p.id: p for p in read_part_map(pdf).pages[0].parts}
    bare = strip(pdf)
    assert read_part_map(bare) is None
    for word in (b"ictdesign-parts", b"PieceInfo", b"/OCG", b"/Title"):
        assert word not in bare
    name, part = next((k, p) for k, p in parts.items() if "A02" in k)
    assert name
    t = recreate(bare, [Example("rack", part.box_mm, "south")])
    assert len(t.layout.racks) == len(s.layout.racks)
    outcomes = {(c.rack, c.side): c.outcome for c in t.clearances()}
    assert outcomes == {(c.rack, c.side): c.outcome for c in clearance.clear(s.layout)}


def test_the_marked_sheet_carries_every_finding():
    s = revit_sheet(3)
    t = takeoff(s)
    marks = read_markups(markup(s.pdf, t))
    kinds = [m.subject for m in marks]
    assert kinds.count("Detected") == len(t.detections) + len(t.trays)
    assert kinds.count("Clearance") == sum(c.outcome != "met" for c in t.clearances())
    assert kinds.count("Takeoff") == 1


# --- what it must not claim --------------------------------------------------------------------


def test_lines_nothing_explains_in_front_of_a_rack_make_its_clearance_unknown():
    s = revit_sheet(1, problems=(), rotate=0)
    before = takeoff(s)
    c = next(c for c in before.clearances() if c.side == "front")
    assert c.outcome == "met"
    d = before.names[c.rack]
    x, y, w, h = d.box_mm
    ax, ay = {"south": (x + w / 2, y + h + 12), "north": (x + w / 2, y - 12),
              "east": (x + w + 12, y + h / 2), "west": (x - 12, y + h / 2)}[d.facing]  # fmt: skip
    pdf = draw_on(s, (ax - 5, ay - 4, ax + 6, ay + 5), (ax - 5, ay + 4, ax + 6, ay - 5))
    after = recreate(pdf, [Example("rack", s.example)])
    now = next(n for n in after.clearances() if (n.rack, n.side) == (c.rack, "front"))
    assert (now.outcome, now.against) == ("unknown", "lines it can't explain")
    assert any(c.rack in p.message for p in after.problems())


def test_a_sheet_with_lines_missing_never_reports_a_missed_clearance_as_met(monkeypatch):
    import sys

    module = sys.modules["ictdesign.takeoff.revit"]
    write = module._write

    def lossy(plot, *args, **kw):
        rng = random.Random(1)
        plot.strokes = [x for x in plot.strokes if rng.random() > 0.03]
        return write(plot, *args, **kw)

    monkeypatch.setattr(module, "_write", lossy)
    done = 0
    for seed in range(10):
        s = revit_sheet(seed)
        try:
            r = score(takeoff(s), s)
        except TakeoffError:
            continue
        done += 1
        assert r.racks_wrong == 0 and r.false_met == 0, seed
    assert done >= 8


def test_findings_on_detections_are_warnings():
    s = revit_sheet(3, problems=("front",))
    found = takeoff(s).problems()
    assert found and {p.severity for p in found} == {"warning"}
    assert {p.severity for p in clearance.problems(clearance.clear(s.layout))} == {"error"}


def test_a_page_it_cannot_read_is_refused():
    s = revit_sheet(3)
    w = PdfWriter()
    w.add_blank_page(600, 400)
    out = io.BytesIO()
    w.write(out)
    with pytest.raises(TakeoffError, match="no linework"):
        recreate(out.getvalue(), [Example("rack", s.example)])
    with pytest.raises(TakeoffError, match="lines in it"):
        recreate(s.pdf, [Example("rack", (1, 1, 0.5, 0.5))])
    with pytest.raises(TakeoffError, match="Give an example"):
        recreate(s.pdf)
    with pytest.raises(TakeoffError, match="faces"):
        recreate(s.pdf, [Example("rack", s.example, "up")])


def test_another_detector_can_stand_in():
    s = revit_sheet(3)

    class Fixed:
        def detect(self, sheet: Sheet) -> list[Detection]:
            found = SignatureDetector([Example("rack", s.example)]).detect(sheet)
            return [d for d in found if d.name != s.layout.racks[0].rack.name]

    t = recreate(s.pdf, detector=Fixed())
    assert len(t.layout.racks) == len(s.layout.racks) - 1


# --- trays -------------------------------------------------------------------------------------


def dashes(x0, y0, x1, y1, dash=2.0, gap=1.0):
    """A dashed line square to the page, a stroke a dash."""
    length = max(abs(x1 - x0), abs(y1 - y0))
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    out, at = [], 0.0
    while at < length:
        end = min(at + dash, length)
        out.append((x0 + ux * at, y0 + uy * at, x0 + ux * end, y0 + uy * end))
        at += dash + gap
    return out


def bare(*lines) -> Sheet:
    return Sheet((400, 300), tuple(Segment((a, b), (c, d), 0.25, "#000000")
                                   for a, b, c, d in lines), (), ())  # fmt: skip


def ladder(x, y, length, wide, pitch):
    """A level tray: rails at ``y`` and ``y + wide``, solid rungs every ``pitch``."""
    rungs = [(x + i * pitch, y, x + i * pitch, y + wide) for i in range(1, int(length / pitch))]
    return [*dashes(x, y, x + length, y), *dashes(x, y + wide, x + length, y + wide), *rungs]


ROOM = (0, 0, 400, 300)


def test_the_tray_comes_back_as_a_pathway_over_the_racks():
    s = revit_sheet(5)
    t = takeoff(s)
    [way] = t.layout.pathways
    # Racks 2000 mm high, 300 mm over them.
    assert (way.width_mm, way.elevation_mm, way.carrier) == (300, 2300, "ladder")
    assert any("300 mm over the tallest rack" in n for n in t.notes)
    assert not t.unexplained  # its last dashes used to be
    [higher] = takeoff(s, tray_above_rack_mm=800).layout.pathways
    assert higher.elevation_mm == 2800 and higher.points == way.points
    assert any("100 mm to the ceiling" in n for n in takeoff(s, tray_above_rack_mm=800).notes)


def test_two_trays_side_by_side_are_two():
    sheet = bare(*ladder(20, 50, 200, 12, 12), *ladder(20, 70, 200, 18, 12))
    found, pairs = find_trays(sheet, ROOM, 25)
    assert [(round(r.box_mm[1]), round(r.width_mm)) for r in found] == [(50, 12), (70, 18)]
    assert not pairs


def test_a_pair_of_dashed_lines_without_rungs_is_not_a_tray():
    duct = [*dashes(20, 50, 220, 50), *dashes(20, 66, 220, 66)]
    found, pairs = find_trays(bare(*duct), ROOM, 25)
    assert not found and [round(r.width_mm) for r in pairs] == [16]
    # Three lines across it at odd places are no rungs either.
    odd = [(x, 50, x, 66) for x in (40, 71, 160)]
    assert not find_trays(bare(*duct, *odd), ROOM, 25)[0]


def test_lines_that_run_on_past_the_rails_are_not_rungs():
    rails = [*dashes(20, 50, 220, 50), *dashes(20, 62, 220, 62)]
    tiles = [(x, 0, x, 300) for x in range(30, 220, 12)]
    assert not find_trays(bare(*rails, *tiles), ROOM, 25)[0]


def test_a_duct_in_the_room_is_noted_and_not_recreated():
    s = revit_sheet(5, rotate=0)
    lines = [*dashes(80, 180, 250, 180), *dashes(80, 192, 250, 192)]
    t = recreate(draw_on(s, *lines), [Example("rack", s.example)])
    assert len(t.layout.pathways) == 1
    assert any("have no rungs" in n for n in t.notes)


@pytest.mark.parametrize("missing", [0.05, 0.1])
def test_a_tray_with_strokes_missing_is_found_and_less_sure(missing):
    rng = random.Random(4)
    whole = ladder(20, 50, 250, 12, 12)
    some = [x for x in whole if rng.random() > missing]
    [one], [two] = (find_trays(bare(*x), ROOM, 25)[0] for x in (whole, some))
    assert one.confidence > 0.95 > two.confidence > 0.6
    assert two.width_mm == pytest.approx(12, abs=0.1) and abs(two.length_mm - 250) < 7


# --- clearance ---------------------------------------------------------------------------------


def room(depth_mm: float) -> Layout:
    layout = Layout(Floor("TR", rect(0, 0, 3000, depth_mm)))
    layout.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 900, 750)
    return layout


def test_front_clearance_by_hand():
    # 2520 deep, less 750 behind the rack and its own 1070, leaves 700 in front.
    front, rear = clearance.clear(room(2520))
    assert (front.clear_mm, front.required_mm, front.outcome) == (700, 900, "missed")
    assert (rear.clear_mm, rear.outcome) == (750, "met")


@pytest.mark.parametrize(("depth_mm", "outcome"), [(2700, "missed"), (2719, "unknown"),
                                                   (2720, "unknown"), (2721, "unknown"),
                                                   (2740, "met")])  # fmt: skip
def test_a_distance_within_the_measurements_error_is_too_close_to_call(depth_mm, outcome):
    front, _ = clearance.clear(room(depth_mm), uncertainty_mm=5)
    assert front.outcome == outcome


def test_an_object_ends_the_clear_distance_and_one_beside_the_rack_does_not():
    layout = room(4000)
    layout.floor.keepouts = [Keepout("bench", rect(1500, 2000, 600, 400), "equipment")]
    assert clearance.clear(layout)[0].against == "the wall"
    layout.floor.keepouts = [Keepout("bench", rect(1400, 2000, 600, 400), "equipment")]
    front = clearance.clear(layout)[0]
    assert (front.against, front.clear_mm, front.outcome) == ("bench", 180, "missed")


# --- scale -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "mm"), [("9'-10\"", 2997.2), ("3' - 0 1/2\"", 927.1),
                                          ('6 1/2"', 165.1), ("2500", 2500.0),
                                          ("A101", None)])  # fmt: skip
def test_dimension_text(text, mm):
    assert length_mm(text) == (None if mm is None else pytest.approx(mm))


def test_the_measured_scale_beats_the_stated_one_and_an_odd_dimension_is_named():
    dims = [Evidence("dimension", r, d) for r, d in ((50.02, "a"), (49.98, "b"), (61.0, "c"))]
    cal = settle([Evidence("text", 25.0, "1:25"), *dims])
    assert cal.ratio == pytest.approx(50.02) and cal.basis == "dimension"
    assert ["Dimension c" in p.message for p in cal.problems] == [True, False]
    assert settle([Evidence("text", 50.0, "1:50"), *dims]).ratio == 50.0
    with pytest.raises(TakeoffError, match="Pass ratio="):
        settle([])


def test_two_dimensions_that_disagree_give_a_scale_that_is_unsure():
    # Halfway between 40 and 60 is 50, near neither: it used to stop with a StatisticsError.
    cal = settle([Evidence("dimension", r, d) for r, d in ((40.0, "a"), (60.0, "b"))])
    assert cal.ratio == 50 and cal.spread_share > 0.1 and cal.problems


# --- the signature match -----------------------------------------------------------------------


def symbol(x, y, turns=0, w=6.0, h=10.0):
    """A box with a line across near its front (south) edge, turned by quarter turns."""
    lines = [((0, 0), (w, 0)), ((w, 0), (w, h)), ((w, h), (0, h)), ((0, h), (0, 0)),
             ((0, h - 2), (w, h - 2))]  # fmt: skip

    def at(p):
        px, py = p
        for _ in range(turns):
            px, py = -py, px
        return x + px, y + py

    return [Segment(at(a), at(b), 0.25, "#000000") for a, b in lines]


def test_a_turned_split_and_shuffled_copy_is_found_with_its_front():
    copy = symbol(80, 50, turns=1)
    s = copy.pop(1)
    mid = ((s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2)
    copy += [Segment(mid, s.b, 0.25, "#000000"), Segment(s.a, mid, 0.25, "#000000")]
    lines = [*symbol(20, 20), *copy]
    random.Random(0).shuffle(lines)
    found = SignatureDetector([Example("rack", (20, 20, 6, 10))]).detect(
        Sheet((200, 100), tuple(lines), (), ()))  # fmt: skip
    assert {(round(d.box_mm[0]), d.facing) for d in found} == {(20, "south"), (70, "west")}
    assert all(d.confidence > 0.95 for d in found)


def test_a_look_alike_with_more_drawn_in_it_is_less_sure():
    extra = [Segment((80, 20), (86, 30), 0.25, "#000000"), Segment((86, 20), (80, 30), 0.25,
                                                                  "#000000")]  # fmt: skip
    found = SignatureDetector([Example("rack", (20, 20, 6, 10))], min_confidence=0.1).detect(
        Sheet((200, 100), (*symbol(20, 20), *symbol(80, 20), *extra), (), ()))  # fmt: skip
    sure = [max(d.confidence for d in found if round(d.box_mm[0]) == x) for x in (20, 80)]
    assert sure[0] > 0.95 and 0.1 < sure[1] < 0.85


# --- rack heights from an elevation ------------------------------------------------------------


def elevation(wide, high, *, text="1:20", name="A01", foot=True) -> Sheet:
    """A rack's outline ``wide`` by ``high`` mm on paper with its name over it and a scale."""
    x, y = 250, 50
    lines = [(x, y, x + wide, y), (x, y, x, y + high), (x + wide, y, x + wide, y + high)]
    if foot:
        lines.append((x, y + high, x + wide, y + high))
    words = (Label(name, x + wide / 2 - 3, y - 2, 2.4, 0), Label(text, x, y + high + 10, 2.4, 0))
    return replace(bare(*lines), words=words)


PLAN = (0, 0, 200, 300)
RACK = {"A01": (600.0, 1070.0)}


def test_a_rack_s_height_is_read_from_its_front_or_its_side():
    [front] = rack_heights(elevation(30, 110), RACK, PLAN)
    assert (front.height_mm, front.side, front.scale) == (2200, "front", "1:20")
    [side] = rack_heights(elevation(53.5, 110), RACK, PLAN)
    assert (side.height_mm, side.side) == (2200, "side")


@pytest.mark.parametrize(
    "sheet",
    [
        elevation(35, 110),  # neither as wide nor as deep as on the plan
        elevation(30, 110, text="1:25"),  # so at the scale it says
        elevation(30, 110, text="NTS"),
        elevation(30, 110, name="B07"),  # not a rack of this plan
        elevation(30, 110, foot=False),  # open at the floor
        elevation(30, 53.5),  # the same rack on another plan
    ],
    ids=["size", "scale", "nts", "name", "open", "plan"],
)
def test_an_outline_that_does_not_agree_with_the_plan_gives_no_height(sheet):
    assert rack_heights(sheet, RACK, PLAN) == []


def test_a_name_in_a_panel_of_its_own_gives_the_whole_rack_s_height():
    # As on a real AutoCAD sheet: the name is on the base panel, 5 mm high on paper.
    sheet = elevation(30, 110)
    base = bare((250, 155, 280, 155), (250.5, 155, 250.5, 160), (279.5, 155, 279.5, 160))
    name = Label("A01", 262, 158.5, 2.4, 0)
    sheet = replace(sheet, segments=(*sheet.segments, *base.segments), words=(name, sheet.words[1]))
    [read] = rack_heights(sheet, RACK, PLAN)
    assert read.height_mm == 2200


def test_an_outline_round_two_named_racks_is_neither_s():
    one = elevation(30, 55, text="1:20")  # 600 mm wide at 1:20, but both racks are in it
    words = (Label("A01", 254, 48, 2.4, 0), Label("A02", 268, 48, 2.4, 0), one.words[1])
    assert rack_heights(replace(one, words=words), RACK | {"A02": RACK["A01"]}, PLAN) == []


def test_a_thick_tick_plotted_as_a_sliver_is_one_tick():
    # The dimension line runs on past the ticks, whose slivers lean a little off 45 degrees.
    def tick(x):
        a, b, c, d = (x + 1.1, 98.9), (x + 0.9, 98.7), (x - 1.1, 101.1), (x - 0.9, 101.3)
        return [(*p, *q) for p, q in ((a, b), (b, c), (c, d), (d, a))]

    lines = [(98.5, 100, 151.5, 100), *tick(100), *tick(150)]
    sheet = replace(bare(*lines), words=(Label("2500", 122, 99.2, 2.5, 0),))
    [found] = [e for e in evidence(sheet, (90, 90, 80, 30)) if e.kind == "dimension"]
    assert found.ratio == pytest.approx(50, abs=0.05)


def test_a_name_on_the_plan_itself_is_no_elevation():
    assert rack_heights(elevation(30, 110), RACK, (0, 0, 400, 300)) == []


@pytest.mark.parametrize("print_scale", [1.0, 0.5])
def test_the_racks_and_the_tray_take_the_height_the_elevation_shows(monkeypatch, print_scale):
    monkeypatch.setattr("ictdesign.takeoff.revit.ELEVATION_MM", 2200)
    t = takeoff(revit_sheet(5, print_scale=print_scale))
    assert {n: h.height_mm for n, h in t.heights.items()} == {"A01": 2200, "A02": 2200}
    # The four with no elevation have the same footprint.
    assert {r.rack.rack_type.outer_height_mm for r in t.layout.racks} == {2200}
    assert any(n.startswith("No elevation shows A03") for n in t.notes)
    assert t.layout.pathways[0].elevation_mm == 2500
    assert t.quantities()[0].item == "Cabinet, 42U, 600 × 1070 mm, 2200 mm high"


def test_without_an_elevation_the_height_is_the_rack_type_s(monkeypatch):
    monkeypatch.setattr("ictdesign.takeoff.revit._elevation", lambda *a: None)
    t = takeoff(revit_sheet(5))
    assert not t.heights
    assert any(n.startswith("No height was found for A01") for n in t.notes)


# --- a room as an AutoCAD sheet may draw it ----------------------------------------------------


def solid_walled_room(*, arrow=True, overhead=(), rungs=2) -> bytes:
    """A made-up room at 1:50: solid gray walls plotted as triangles, a lining line inside them,
    an alcove 26 mm wide, a door 18 mm wide, two racks that look the same turned round, an arrow
    at the south side of each, and their elevation, whose names the plan doesn't have. With
    ``overhead``, boxes of trays in the room, the room is drawn again 150 mm lower with them in
    solid lines, each rung as ``rungs`` lines."""
    from reportlab.pdfgen.canvas import Canvas

    mm, high = 72 / 25.4, 300
    out = io.BytesIO()
    c = Canvas(out, pagesize=(400 * mm, high * mm), invariant=1)

    def line(x0, y0, x1, y1, width=0.19):
        c.setLineWidth(width * mm)
        c.line(x0 * mm, (high - y0) * mm, x1 * mm, (high - y1) * mm)

    def box(x, y, w, h):
        for a in ((x, y, x + w, y), (x + w, y, x + w, y + h), (x + w, y + h, x, y + h),
                  (x, y + h, x, y)):  # fmt: skip
            line(*a)

    def wall(x, y, w, h):
        c.setFillGray(0.5)
        c.setStrokeGray(0.5)
        c.setLineWidth(0)
        for pts in (((x, y), (x + w, y), (x, y + h)), ((x + w, y), (x + w, y + h), (x, y + h))):
            p = c.beginPath()
            p.moveTo(pts[0][0] * mm, (high - pts[0][1]) * mm)
            for a, b in pts[1:]:
                p.lineTo(a * mm, (high - b) * mm)
            p.close()
            c.drawPath(p, fill=1, stroke=1)
        c.setStrokeGray(0)
        c.setFillGray(0)

    # The inside is 100 by 60 mm from (50, 50); the alcove is 20 mm deep in the north wall.
    for w in ((46, 46, 24, 4), (66, 26, 4, 20), (66, 26, 34, 4), (96, 30, 4, 16),
              (96, 46, 58, 4), (46, 50, 4, 60), (150, 50, 4, 10), (150, 78, 4, 36),
              (46, 110, 104, 4)):  # fmt: skip
        wall(*w)
        if overhead:
            wall(w[0], w[1] + 150, *w[2:])
    for x, y, w, h in overhead:
        y += 150
        box(x, y, w, h)
        for n in range(int(max(w, h) // 6)):
            for at in (3 + 6 * n, 3.5 + 6 * n)[:rungs]:
                if w > h:
                    line(x + at, y, x + at, y + h)
                else:
                    line(x, y + at, x + w, y + at)
    line(50.4, 50, 50.4, 110)
    for x in (80, 100):
        box(x, 75, 10, 8)
        line(x, 77, x + 10, 77)
        line(x, 81, x + 10, 81)
        if arrow:
            line(x + 3.5, 86.5, x + 5, 85)
            line(x + 6.5, 86.5, x + 5, 85)
        box(250 + 3 * (x - 80), 100, 25, 110)
    c.setFont("Helvetica", 7)
    for x, y, text in ((60, 130, "1:50"), (250, 225, "1:20"), (259, 207, "R1"), (319, 207, "R2")):
        c.drawString(x * mm, (high - y) * mm, text)
    c.save()
    return out.getvalue()


SYMMETRIC = Example("rack", (79.8, 74.8, 10.4, 8.4), facing="north")


def test_a_room_with_solid_walls_and_an_alcove_is_recreated():
    t = recreate(solid_walled_room(), [SYMMETRIC])
    xs, ys = zip(*t.layout.floor.outline, strict=True)
    assert (max(xs), max(ys)) == pytest.approx((4980, 4000), abs=30)  # to the lining, and up
    # 99.6 by 60 mm and the alcove's 26 by 20, at 1:50.
    assert t.layout.floor.area_m2 == pytest.approx((99.6 * 60 + 26 * 20) * 0.0025, rel=0.01)
    assert len(t.layout.racks) == 2


def test_the_arrow_beside_a_symmetric_rack_gives_its_front():
    # The example was called north; the arrows say south.
    t = recreate(solid_walled_room(), [SYMMETRIC])
    assert {r.facing for r in t.layout.racks} == {"south"}
    assert not any("is a guess" in n for n in t.notes)
    t = recreate(solid_walled_room(arrow=False), [SYMMETRIC])
    assert sum("is a guess" in n for n in t.notes) == 2


# A run from wall to wall and a branch down from it to the south wall, in paper mm.
RUNWAYS = ((50.4, 56, 99.6, 12), (110, 68, 12, 42))


@pytest.mark.parametrize("rungs", [1, 2])
def test_solid_trays_on_a_plan_of_their_own_are_laid_over_the_floor_plan(rungs):
    t = recreate(solid_walled_room(overhead=RUNWAYS, rungs=rungs), [SYMMETRIC])
    across, down = t.layout.pathways
    # The room's corner is at (50.4, 30) on the paper, at 1:50.
    assert across.points == (pytest.approx((0, 1600), abs=5), pytest.approx((4980, 1600), abs=5))
    assert down.points == (pytest.approx((3280, 1900), abs=5), pytest.approx((3280, 4000), abs=5))
    assert (across.width_mm, down.width_mm) == (600, 600)
    assert [r.rungs for r in t.trays.values()] == [16, 7]
    assert any("another plan of the same room" in n for n in t.notes)


def test_a_room_drawn_once_or_with_nothing_overhead_has_no_trays():
    assert not recreate(solid_walled_room(), [SYMMETRIC]).layout.pathways
    # The second plan is there, and a box without rungs is no tray.
    t = recreate(solid_walled_room(overhead=RUNWAYS, rungs=0), [SYMMETRIC])
    assert not t.layout.pathways


def test_another_plan_of_the_room_is_found_by_its_walls():
    sheet = read_sheet(solid_walled_room(overhead=RUNWAYS))
    [(right, down)] = repeats(sheet, (50, 30, 100, 80))
    assert (right, down) == pytest.approx((0, 150), abs=0.01)
    assert repeats(read_sheet(solid_walled_room()), (50, 30, 100, 80)) == []


def test_an_elevation_with_names_the_plan_does_not_have_still_gives_the_height():
    t = recreate(solid_walled_room(), [SYMMETRIC])
    assert {h.height_mm for h in t.heights.values()} == {2200}
    assert {r.rack.rack_type.outer_height_mm for r in t.layout.racks} == {2200}
    assert any(n.startswith("The plan names no rack") for n in t.notes)


def test_a_gap_in_line_walls_is_refused_and_not_closed_by_furniture():
    # No solid walls here, so long lines in the room must not stand in for a missing wall.
    s = revit_sheet(5)
    sheet = read_sheet(s.pdf)
    racks = [d for d in takeoff(s).detections if d.kind == "rack"]
    assert _filled_room(sheet, racks, _Notes.of(sheet)) is None
