import pytest

from ictdesign.draw import Drawing, Group, Line, Text
from ictdesign.draw.legibility import check, clearance
from ictdesign.refsheets import SHEETS


def _kinds(d):
    return [p.kind for p in check(d)]


def test_two_labels_on_top_of_each_other_overlap():
    d = Drawing(view=(0, 0, 100, 40))
    d.add(Text(20, 10, "Light L-1", 3)).add(Text(22, 11, "Sprinkler S-4", 3))
    [p] = check(d)
    assert (p.kind, set(p.refs), p.severity) == ("text-overlap", {"Light L-1", "Sprinkler S-4"},
                                                 "warning")  # fmt: skip


def test_pieces_of_one_run_of_text_only_touch():
    # An equation set in pieces, each starting where the last one ends: not an overlap.
    d = Drawing(view=(0, 0, 100, 40))
    d.add(Text(10, 10, "P", 4, anchor="start")).add(Text(12.6, 11.2, "R", 2.6, anchor="start"))
    assert _kinds(d) == []


def test_a_turned_label_is_checked_turned():
    # A tall label turned 90 degrees beside a short one: their boxes, unturned, would overlap.
    d = Drawing(view=(0, 0, 100, 100))
    d.add(Text(50, 50, "A long rotated label", 3, rotate=90)).add(Text(56, 50, "B", 3))
    assert _kinds(d) == []


def test_text_that_runs_off_the_view_is_clipped():
    d = Drawing(view=(0, 0, 60, 30))
    d.add(Text(40, 10, "Fiber reach exceeds the budget by 3 dB", 3, anchor="start"))
    [p] = check(d)
    assert p.kind == "text-clipped" and "cut off" in p.message


def test_a_crop_hides_what_is_outside_it_and_cuts_what_is_on_its_edge():
    d = Drawing(view=(0, 0, 100, 60))
    inside, hidden = Text(20, 20, "Row A", 3), Text(80, 20, "Row B", 3)
    off_page, on_edge = Text(300, 20, "Row C", 3), Text(40, 30, "Row D", 3)
    d.add(Group((inside, hidden, off_page), clip=(10, 10, 30, 30)), Text(80, 20, "Note", 3))
    assert check(d) == []  # Row B lies under the note, but nobody sees it
    d.add(Group((on_edge,), clip=(10, 10, 30, 30)))
    [p] = check(d)
    assert (p.kind, p.refs) == ("text-clipped", ("Row D",)) and "crop" in p.message


def test_a_crop_inside_a_crop_shows_only_what_both_do():
    d = Drawing(view=(0, 0, 100, 60))
    inner = Group((Text(20, 20, "Row A", 3), Text(50, 20, "Row B", 3)), clip=(0, 0, 60, 60))
    d.add(Group((inner,), clip=(10, 10, 20, 20)), Text(50, 20, "Note", 3))
    assert check(d) == []


def test_a_legend_over_a_label_is_flagged_and_one_in_an_open_corner_is_not():
    d = Drawing(view=(0, 0, 100, 60))
    d.add(Text(20, 20, "Row A", 3))
    d.add(Line(15, 18, 30, 18, layer="legend")).add(Text(16, 23, "Fiber", 2, anchor="start",
                                                          layer="legend"))  # fmt: skip
    assert _kinds(d) == ["legend-over-content"]
    clear = Drawing(view=(0, 0, 100, 60))
    clear.add(Text(20, 20, "Row A", 3))
    key = "site/legend"
    clear.add(Line(70, 50, 85, 50, layer=key)).add(Text(71, 54, "Fiber", 2, anchor="start",
                                                       layer=key))  # fmt: skip
    assert _kinds(clear) == []


def test_limits_come_from_the_data_and_can_be_set():
    assert 0 < clearance("text-overlap") < 1 and clearance("legend") > 0
    d = Drawing(view=(0, 0, 100, 40))
    d.add(Text(20, 10, "Row A", 3)).add(Text(28, 10, "Row B", 3))  # boxes share a sliver
    assert _kinds(d) == []
    assert [p.kind for p in check(d, text_overlap=0.0)] == ["text-overlap"]


@pytest.mark.parametrize("slug", sorted(SHEETS))
def test_every_reference_sheet_is_legible(slug):
    sheet = SHEETS[slug]()
    for n in range(1, sheet.pages + 1):
        assert check(sheet.page(number=n)) == [], (slug, n)
