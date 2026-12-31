"""Turned views, sheets on their own paper, and plans split over sheets."""

import math
import re
from dataclasses import replace

import pytest

from ictdesign.draw import Dim, Drawing, Group, Meta, Rect, Text
from ictdesign.draw.marks import MatchLine, Reference
from ictdesign.draw.revise import revise
from ictdesign.draw.sheets import Project, Sheet, SheetError, SheetSet, View
from ictdesign.draw.split import split_plan
from ictdesign.draw.store import Revision

BOX = (30, 30, 260, 210)


def plan(w=9000.0, h=6000.0, unit="mm"):
    return Drawing(units=unit).add(
        Rect(0, 0, w, h, stroke="#000", width=50.0),
        Text(1500, 1000, "Rack 1", 300, title="label"),
        Rect(1000, 2000, 600, 1200, fill="#cfe3ff", meta=Meta(id="rack-1")))  # fmt: skip


A, B = Revision("A", "2026-12-01"), Revision("B", "2026-12-30")


def sheet_set(sheets, paper="A3", revisions=()):
    """A set of these sheets alone, with no cover or index."""
    return SheetSet(Project("Room"), sheets, paper, list(revisions), cover=False, index_number="")


def one(view, revisions=(), **sheet):
    return sheet_set([Sheet("T-101", "Plan", [view], **sheet)], revisions=revisions)


def paper_mm(page):
    _, _, w, h = page.view
    return round(w), round(h)


def hall(w=60000.0, h=20000.0):
    d = Drawing(units="mm").add(Rect(0, 0, w, h, stroke="#000", width=80.0))
    for x in range(1000, int(w) - 1000, 3000):
        d.add(Text(x + 700, 5000, f"R{x}", 400, title="label"))
    return d


def label(ss, text, n=0):
    page = ss.pages()[n]
    return next((i, t) for i, t, _ in page.walk() if isinstance(i, Text) and i.text == text)


# --- a turned view ---------------------------------------------------------------------------


@pytest.mark.parametrize("turn", [90, 180, 270, -90, 23, 450])
def test_a_turned_view_keeps_its_scale_and_stays_in_its_box(turn):
    view = View(plan(), BOX, "1:100", "Plan", "1", turn_deg=turn)
    t, s, (x, y, w, h) = view.transform("metric")
    a, b = t.apply(0, 0), t.apply(9000, 0)
    assert math.dist(a, b) == pytest.approx(90)
    # counterclockwise as seen on the page
    assert math.degrees(math.atan2(a[1] - b[1], b[0] - a[0])) % 360 == pytest.approx(turn % 360)
    assert s.label == "1:100"
    for corner in ((0, 0), (9000, 0), (9000, 6000), (0, 6000)):
        px, py = t.apply(*corner)
        assert x - 0.01 <= px <= x + w + 0.01 and y - 0.01 <= py <= y + h + 0.01
    assert one(view).check() == []


@pytest.mark.parametrize(("turn", "reads"), [(0, 0), (90, 90), (180, 0), (270, 90), (23, 23),
                                             (200, 20)])  # fmt: skip
def test_no_text_is_upside_down(turn, reads):
    view = View(plan(), BOX, "1:100", "Plan", "1", turn_deg=turn)
    text, _ = label(one(view), "Rack 1")
    assert text.rotate % 360 == pytest.approx(reads)


def test_text_that_is_turned_over_stays_where_it_was():
    from ictdesign.draw.drawing import shape_bounds
    from ictdesign.draw.transform import IDENTITY

    view = View(plan(), BOX, "1:100", "Plan", "1", turn_deg=180)
    text, _ = label(one(view), "Rack 1")
    t, _, _ = view.transform("metric")
    source = next(i for i in view.drawing.items if isinstance(i, Text))
    b = shape_bounds(source, IDENTITY, source.size)
    at = t.apply((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    placed = shape_bounds(text, IDENTITY, text.size)
    assert ((placed[0] + placed[2]) / 2, (placed[1] + placed[3]) / 2) == pytest.approx(at, abs=0.1)


def test_a_quarter_turn_makes_a_long_plan_fit():
    long = plan(20000.0, 5000.0)
    tall = (30, 30, 60, 230)
    assert one(View(long, tall, "1:100", "Plan", "1")).check()
    assert one(View(long, tall, "1:100", "Plan", "1", turn_deg=90)).check() == []


def test_a_turned_view_crops_the_part_it_names():
    crop = (0, 0, 4500, 6000)
    view = View(plan(), BOX, "1:100", "Plan", "1", crop=crop, turn_deg=90)
    _, _, (_, _, w, h) = view.transform("metric")
    assert (w, h) == pytest.approx((60, 45))


def test_marks_and_the_north_arrow_turn_with_the_view():
    from ictdesign.draw.marks import north_arrow

    mark = Reference("elevation", "S", (4000, 3000), look_deg=0)
    other = Sheet("T-501", "Section", [View(plan(), BOX, "1:100", "Section", "1", ref="S")])

    def page(turn):
        v = View(plan(), BOX, "1:100", "Plan", "1", marks=(mark,), north_deg=10, turn_deg=turn)
        ss = sheet_set([Sheet("T-101", "Plan", [v]), other], "A3")
        assert ss.check() == []
        return ss.pages()[0]

    assert "1" in [i.text for i, _, _ in page(90).walk() if isinstance(i, Text)]
    x, y = BOX[0] + BOX[2] - 10, BOX[1] + 12
    placed = list(page(90).items)
    assert all(shape in placed for shape in north_arrow(x, y, 100))


def test_the_part_map_finds_a_part_of_a_turned_view():
    ss = one(View(plan(), BOX, "1:100", "Plan", "1", turn_deg=90))
    t = ss.sheets[0].views[0].transform("metric")[0]
    (view,) = ss.part_map().pages[0].views
    assert view.transform == pytest.approx((t.a, t.b, t.c, t.d, t.e, t.f))


def test_a_view_turned_since_the_last_issue_is_a_change():
    view = View(plan(), BOX, "1:100", "Plan", "1")
    got = revise(one(view, [A]), one(replace(view, turn_deg=90)), B)
    assert "turn" in got.summary()


# --- a sheet on its own paper ----------------------------------------------------------------


def mixed():
    small = View(plan(), BOX, "1:100", "Plan", "1")
    big = View(plan(20000.0, 15000.0), (30, 30, 600, 500), "1:50", "Hall", "1")
    return sheet_set([Sheet("T-101", "Plan", [small]),
                                      Sheet("T-102", "Hall", [big], paper="A1")], "A3")  # fmt: skip


def test_each_sheet_is_drawn_on_its_own_paper():
    ss = mixed()
    assert ss.check() == []
    assert [paper_mm(p) for p in ss.pages()] == [(420, 297), (841, 594)]
    text, _ = label(ss, "T-102", 1)
    assert text.x > 600  # the title block is at the edge of the larger sheet


def test_the_pdf_has_pages_of_each_size(tmp_path):
    ss = mixed()
    ss.save(tmp_path / "set.pdf")
    boxes = re.findall(rb"/MediaBox \[([^\]]*)\]", (tmp_path / "set.pdf").read_bytes())
    widths = [round(float(b.split()[2]) * 25.4 / 72) for b in boxes]
    assert widths == [420, 841]


def test_the_index_names_the_paper_only_when_it_differs():
    ss = mixed()
    assert [r[-1] for r in ss.index_rows()] == ["A3", "A1"]
    assert [c.heading for c in ss.index_table().columns][-1] == "Paper"
    same = replace(ss.sheets[1], paper="")
    plain = sheet_set([ss.sheets[0], same], "A1")
    assert "Paper" not in [c.heading for c in plain.index_table().columns]


def test_the_check_uses_the_sheets_own_paper():
    view = View(plan(), (30, 30, 600, 500), "1:50", "Hall", "1")
    assert one(view).check()
    assert one(view, paper="A1").check() == []
    with pytest.raises(SheetError):
        one(view, paper="A99").pages()


def test_paper_changed_since_the_last_issue_is_a_change():
    ss = mixed()
    ss.revisions.append(A)
    now = sheet_set([replace(ss.sheets[0], paper="A2"), ss.sheets[1]])
    assert "Paper: A3 to A2" in revise(ss, now, B).summary()


# --- a plan over several sheets --------------------------------------------------------------


@pytest.mark.parametrize("paper", ["A1", "A3", "ARCH D"])
@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_the_parts_cover_the_plan_and_fit_their_sheets(paper, turn):
    ss = sheet_set([], "A1")
    sheets = split_plan(ss, hall(), "1:100", "Plan", "T-101", paper=paper, turn_deg=turn)
    assert ss.sheets == sheets
    assert ss.check() == []
    area = sum(s.views[0].crop[2] * s.views[0].crop[3] for s in sheets if s.views[0].crop)
    if len(sheets) > 1:
        assert area >= 60000 * 20000
        assert len({paper_mm(p) for p in ss.pages()}) == 1


def test_neighbors_share_a_line_and_name_each_other():
    ss = sheet_set([], "A1")
    sheets = {s.number: s for s in split_plan(ss, hall(90000, 60000), "1:100", "Plan", "T-101")}
    assert len(sheets) > 3
    for s in sheets.values():
        for line in s.views[0].match_lines:
            back = [m for m in sheets[line.target].views[0].match_lines if m.target == s.number]
            assert len(back) == 1
            assert (back[0].at, back[0].to) == (line.at, line.to)
            assert back[0].side != line.side


def test_a_match_lines_words_are_outside_the_part():
    ss = sheet_set([], "A1")
    split_plan(ss, hall(90000, 60000), "1:100", "Plan", "T-101")
    for page, sheet in zip(ss.pages(), ss.ordered(), strict=True):
        view = sheet.views[0]
        x, y, w, h = view.transform(ss.system)[2]
        said = [i for i, _, _ in page.walk()
                if isinstance(i, Text) and i.text.startswith("MATCH LINE")]  # fmt: skip
        assert len(said) == len(view.match_lines)
        for i in said:
            assert not (x < i.x < x + w and y < i.y < y + h)


def test_a_cut_goes_round_labels():
    ss = sheet_set([], "A3")
    d = Drawing(units="mm").add(Rect(0, 0, 40000, 10000, stroke="#000", width=50.0))
    d.add(Text(20000, 5000, "In the middle", 500, anchor="middle"))
    first, *_ = split_plan(ss, d, "1:100", "Plan", "T-101")
    plain = sheet_set([], "A3")
    bare = Drawing(units="mm").add(Rect(0, 0, 40000, 10000, stroke="#000", width=50.0))
    even, *_ = split_plan(plain, bare, "1:100", "Plan", "T-101")
    assert len(ss.sheets) == len(plain.sheets) == 2
    assert sum(even.views[0].crop[::2]) == pytest.approx(20000, abs=100)
    assert abs(first.views[0].crop[2] - 20000) > 1000


def test_a_cut_goes_round_what_a_dimension_reads():
    d = Drawing(units="mm").add(Rect(0, 0, 40000, 10000, stroke="#000", width=50.0),
                                Dim(0, 10000, 40000, 10000, "40 m", -1500, size=400))  # fmt: skip
    ss = sheet_set([], "A3")
    west, _ = split_plan(ss, d, "1:100", "Plan", "T-101")
    assert 400 < abs(west.views[0].crop[2] - 20000) < 4500
    assert "text-clipped" not in {p.kind for p in ss.check()}


def test_a_cut_crosses_a_room_and_does_not_run_along_its_wall():
    rooms = Drawing(units="mm").add(
        *(Rect(x, 0, 20000, 10000, stroke="#000", width=50.0) for x in (0, 20000)))  # fmt: skip
    ss = sheet_set([], "A3")
    west, _ = split_plan(ss, rooms, "1:100", "Plan", "T-101")
    assert 300 < abs(west.views[0].crop[2] - 20000) < 4500


def test_a_cut_goes_between_cabinets():
    row = Drawing(units="mm").add(Rect(0, 0, 40000, 10000, stroke="#000", width=50.0))
    row.add(*(Rect(300 + 700 * n, 4000, 700, 1200, fill="#cfe3ff") for n in range(56)))
    ss = sheet_set([], "A3")
    west, _ = split_plan(ss, row, "1:100", "Plan", "T-101")
    assert (sum(west.views[0].crop[::2]) - 300) % 700 == pytest.approx(0, abs=0.01)


def test_a_part_with_nothing_in_it_has_no_sheet():
    ell = Drawing(units="mm").add(Rect(0, 0, 90000, 9000, fill="#ccc"),
                                  Rect(0, 0, 9000, 90000, fill="#ccc"))  # fmt: skip
    ss = sheet_set([], "A1")
    sheets = split_plan(ss, ell, "1:100", "Plan", "T-101")
    across = len({s.views[0].crop[0] for s in sheets})
    down = len({s.views[0].crop[1] for s in sheets})
    assert len(sheets) == across + down - 1 < across * down
    assert ss.check() == []


def test_a_plan_that_fits_is_one_sheet_with_no_letter():
    ss = sheet_set([], "A1")
    (sheet,) = split_plan(ss, plan(), "1:50", "Plan", "T-101")
    assert (sheet.title, sheet.key_areas, sheet.keyplan) == ("Plan", (), None)
    assert sheet.views[0].match_lines == ()


def test_the_key_plan_shades_the_sheets_part():
    ss = sheet_set([], "A1")
    sheets = split_plan(ss, hall(), "1:50", "Plan", "T-101", turn_deg=90)
    keyplan = sheets[0].keyplan
    ids = [i.meta.id for i in keyplan.items if isinstance(i, Rect)]
    assert [s.key_areas for s in sheets] == [(i,) for i in ids]
    letters = [i for i in keyplan.items if isinstance(i, Text)]
    assert [i.text for i in letters] == list("ABCDEFGH"[: len(sheets)])
    assert {i.rotate for i in letters} == {0}
    # turned as the plan is: the hall is upright, and its west end is at the foot
    assert letters[0].y > letters[-1].y


def test_a_crop_and_an_inch_plan_split_too():
    d = Drawing(units="in").add(Rect(0, 0, 2400, 900, stroke="#000", width=2.0))
    ss = replace(sheet_set([], "ARCH D"), units="ft-in")
    sheets = split_plan(ss, d, '1/4" = 1\'-0"', "Plan", "T-101", crop=(0, 0, 2000, 900))
    assert ss.check() == []
    assert max(s.views[0].crop[0] + s.views[0].crop[2] for s in sheets) == pytest.approx(2000)


def test_the_numbers_follow_the_first_and_stay_in_its_series():
    ss = sheet_set([], "A1")
    with pytest.raises(SheetError, match="series"):
        split_plan(ss, hall(), "1:50", "Plan", "T-199")
    assert ss.sheets == []
    split_plan(ss, hall(), "1:50", "Plan", "T-101")
    with pytest.raises(SheetError, match="already has T-102"):
        split_plan(ss, plan(), "1:50", "Room", "T-102")


@pytest.mark.parametrize(("more", "match"), [
    ({"turn_deg": 30}, "quarter turns"),
    ({"scale": "NTS"}, "at a scale"),
    ({"scale": "1:5"}, "smaller scale"),
    ({"plan": Drawing(units="mm")}, "nothing"),
    ({"crop": (200000, 0, 10, 10)}, "nothing"),
])  # fmt: skip
def test_what_cannot_be_split_says_why(more, match):
    ss = sheet_set([], "A1")
    args = {"plan": hall(), "scale": "1:50"} | more
    with pytest.raises(SheetError, match=match):
        split_plan(ss, args.pop("plan"), args.pop("scale"), "Plan", "T-101", **args)


@pytest.mark.parametrize(("other", "says"), [
    ({"scale": "1:100"}, "at 1:100"), ({"turn_deg": 90}, "turned another way"), ({}, "")
])  # fmt: skip
def test_a_match_line_joins_views_at_one_scale_and_turn(other, says):
    west = View(plan(), BOX, "1:50", "West", "1", crop=(0, 0, 4500, 6000), ref="W",
                match_lines=(MatchLine("E", (4500, 0), (4500, 6000), side="left"),))  # fmt: skip
    east = View(plan(), BOX, "1:50", "East", "1", crop=(4500, 0, 4500, 6000), ref="E")
    ss = SheetSet(
        Project("Room"),
        [Sheet("T-101", "West", [west]), Sheet("T-102", "East", [replace(east, **other)])],
        "A3",
    )
    said = [str(p) for p in ss.check() if "continues" in str(p)]
    assert len(said) == bool(says)
    assert not says or says in said[0]


def test_a_group_keeps_its_parts_when_turned():
    d = plan().add(Group((Text(5000, 3000, "Inside", 200),), title="g"))
    text, _ = label(one(View(d, BOX, "1:100", "Plan", "1", turn_deg=180)), "Inside")
    assert text.rotate % 360 == pytest.approx(0)
