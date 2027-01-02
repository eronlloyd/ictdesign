"""The takeoff of synthetic sheets drawn the way a technology sheet is often drafted in AutoCAD:
solid walls with a lining, an alcove, symmetric racks with an arrow, clearance zones, equipment
on the walls and trays on a plan of their own (#1242)."""

import io

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("reportlab")

from ictdesign.takeoff import (
    Example,
    TakeoffError,
    autocad_sheet,
    recreate,
    score,
)
from ictdesign.takeoff.page import Segment, read_sheet
from ictdesign.takeoff.recreate import (
    _filled_room,
    _hatching,
    _Notes,
)
from ictdesign.takeoff.revit import RevitSheetError


def takeoff(s):
    return recreate(s.pdf, [Example("rack", s.example, facing=s.layout.racks[0].facing)])


def test_the_same_seed_gives_the_same_sheet():
    one, two = autocad_sheet(3), autocad_sheet(3)
    assert one.pdf == two.pdf
    assert one.part_map.to_dict() == two.part_map.to_dict()
    assert autocad_sheet(4).pdf != one.pdf


def test_the_sheet_credits_its_maker_and_says_it_is_made_up():
    from pypdf import PdfReader

    s = autocad_sheet(3)
    reader = PdfReader(io.BytesIO(s.pdf))
    text = reader.pages[0].extract_text()
    assert reader.metadata.producer == "ictdesign.dev"
    assert s.notice in text
    assert "ynthetic" in text or "YNTHETIC" in text
    assert not reader.pages[0].get("/Annots")


def test_planted_problems_are_in_the_answer():
    from ictdesign.takeoff.clearance import DEFAULT, clear

    for problem in ("front", "rear"):
        s = autocad_sheet(1, problems=(problem,))
        assert s.planted == (problem,)
        missed = {c.side for c in clear(s.layout, DEFAULT) if c.outcome == "missed"}
        assert missed == {problem}


@pytest.mark.parametrize("kw", [{"problems": ("blocked",)}, {"rotate": 45}, {"text": "script"},
                                {"print_scale": 0}])  # fmt: skip
def test_a_sheet_it_cannot_make_is_refused(kw):
    with pytest.raises(RevitSheetError):
        autocad_sheet(0, **kw)


@pytest.mark.parametrize("seed", range(14))  # every turn of the room, both units, every problem
def test_every_object_of_a_sheet_comes_back(seed):
    s = autocad_sheet(seed)
    t = takeoff(s)
    got = score(t, s)
    assert got.perfect, got
    # The zones' dashes, the arrows and the wall equipment are all explained.
    # A door open into the room stays unexplained, so a clearance that it sweeps is unknown.
    assert (t.unexplained == ()) is (s.openings[0].swing == "out")
    assert not any("no rungs" in n for n in t.notes)


@pytest.mark.parametrize("kw", [{"rotate": 180}, {"rotate": 90}, {"print_scale": 0.5},
                                ])  # fmt: skip
def test_a_turned_or_half_size_print_reads_the_same(kw):
    s = autocad_sheet(3, **kw)
    got = score(takeoff(s), s)
    assert (got.racks_found, got.racks_wrong, got.objects_wrong) == (got.racks, 0, 0)
    # At half size the busbar is a mere 0.6 mm deep on paper, too thin to tell from a wall's line.
    assert got.objects_found == got.objects - ("print_scale" in kw)
    assert got.facings_right == got.racks
    assert got.false_met == 0
    assert got.door_right


def test_lettering_as_shapes_needs_the_scale_to_be_given():
    # The racks are made to measure and no text can be read, so nothing gives the scale.
    s = autocad_sheet(3, text="outlines")
    with pytest.raises(TakeoffError, match="Pass ratio="):
        takeoff(s)
    t = recreate(s.pdf, [Example("rack", s.example, facing="west")], ratio=s.ratio)
    got = score(t, s)
    assert (got.racks_found, got.facings_right, got.false_met) == (got.racks, got.racks, 0)


def test_a_door_is_right_whichever_corner_the_walls_are_numbered_from():
    # Seed 5's room is turned, so its outline starts at another corner than the takeoff's.
    s = autocad_sheet(5)
    t = takeoff(s)
    assert t.openings[0].wall != s.openings[0].wall
    assert score(t, s).door_right


def test_a_symmetric_rack_without_its_arrow_keeps_an_unsure_front(monkeypatch):
    from ictdesign.takeoff import autocad

    line = autocad._Plot.line

    def no_arrows(self, a, b, *rest, **kw):
        if 1 < abs(a[0] - b[0]) < 2 and 1 < abs(a[1] - b[1]) < 2:
            return
        line(self, a, b, *rest, **kw)

    monkeypatch.setattr(autocad._Plot, "line", no_arrows)
    t = takeoff(autocad_sheet(3))
    assert all(d.ambiguous for d in t.detections if d.kind == "rack")
    assert any("looks the same turned round" in n for n in t.notes)


def strokes(*lines) -> list[Segment]:
    return [Segment(a, b, 0.15, "#737373") for a, b in lines]


def test_evenly_spaced_slopes_are_hatching_and_an_arrow_or_a_cross_is_not():
    # A hatch every 1.1 mm up a narrow strip; its last line is cut short by the strip's corner.
    hatch = strokes(*(((0, n * 1.1), (1, n * 1.1 + 1)) for n in range(8)), ((0, 8.8), (0.4, 9.2)))
    assert _hatching(hatch) == set(hatch)
    arrow = strokes(((10, 0), (12, 2)), ((12, 2), (10, 4)))
    cross = strokes(((20, 0), (25, 5)), ((20, 5), (25, 0)))
    assert _hatching([*hatch, *arrow, *cross]) == set(hatch)
    assert _hatching(hatch[:5]) == set()  # too few lines to be sure


@pytest.mark.parametrize("swing", ["in", "out"])
def test_an_open_door_s_leaf_is_not_taken_for_a_wall(swing):
    s = next(a for a in map(autocad_sheet, range(20)) if a.openings[0].swing == swing)
    t = takeoff(s)
    assert [o.swing for o in t.openings] == [swing]
    assert score(t, s).perfect


def test_an_arrowhead_that_points_at_a_wall_is_no_part_of_it():
    from dataclasses import replace

    s = autocad_sheet(3)
    sheet = read_sheet(s.pdf)
    racks = [d for d in takeoff(s).detections if d.kind == "rack"]
    room = _filled_room(sheet, racks, _Notes.of(sheet))
    low = max(y for _, y in room)
    x = min(p[0] for p in room) + 12
    head = ((x - 0.5, low - 3), (x + 0.5, low - 3), (x, low))
    sheet = replace(sheet, solids=(*sheet.solids, head))
    assert _filled_room(sheet, racks, _Notes.of(sheet)) == room
