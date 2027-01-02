import pytest

from ictdesign.draw import Component, Drawing, Group, Line, Meta, Rect, Text, Use
from ictdesign.draw.legibility import check, check_layers, check_marks, clearance
from ictdesign.draw.transform import Transform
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


def _at(symbol, x, y, layer=None):
    return Use(symbol, Transform.translate(x, y), layer=layer)


def _marked(*items):
    d = Drawing(view=(0, 0, 200, 100))
    d.add(*items)
    return [(p.refs[0], p.severity) for p in check_marks(d)]


def test_a_color_or_symbol_needs_a_legend_entry_or_a_label():
    red, far = Rect(10, 10, 20, 10, fill="#d9480f"), Text(150, 80, "Somewhere else", 3)
    assert _marked(red, far) == [("#d9480f", "warning")]
    assert _marked(red, far, Text(20, 24, "Fire pump", 3)) == []  # a label beside it
    assert _marked(red, far, Rect(150, 5, 5, 5, fill="#d9480f", layer="legend")) == []
    sym = Component("camera", (Rect(-2, -2, 4, 4, fill="#ffffff"),), title="Camera")
    assert _marked(_at(sym, 50, 50), far) == [("symbol camera", "warning")]
    assert _marked(_at(sym, 50, 50), _at(sym, 150, 5, "legend"), far) == []


def test_one_labeled_mark_names_every_mark_like_it():
    marks = [Rect(10 + 40 * k, 10, 20, 10, fill="#1f6fb2") for k in range(4)]
    assert _marked(*marks, Text(20, 16, "Rack", 3)) == []


def test_a_label_names_a_mark_only_within_reach():
    d = Drawing(view=(0, 0, 200, 100))
    d.add(Line(0, 50, 200, 50, stroke="#1f6fb2"), Text(100, 40, "Fiber", 2, valign="baseline"))
    assert check_marks(d, reach=6) == []
    assert [p.kind for p in check_marks(d, reach=1)] == ["mark-unnamed"]


def test_a_gray_needs_no_legend_entry():
    assert _marked(Rect(10, 10, 20, 10, fill="#888888", stroke="#000000")) == []
    assert _marked(Rect(10, 10, 20, 10, fill="#e8edf2")) == []  # a tint, read as gray


def test_a_filled_mark_is_known_by_its_fill_and_not_its_outline():
    a = Rect(10, 10, 20, 10, fill="#d9480f", stroke="#1f6fb2")
    assert [c for c, _ in _marked(a)] == ["#d9480f"]


def test_a_cable_on_the_pathway_layer_is_found():
    def found(layer, kind, **kw):
        d = Drawing(view=(0, 0, 100, 40))
        d.add(Line(0, 10, 90, 10, layer=layer, meta=Meta("X-1", kind)))
        return [(p.kind, p.refs) for p in check_layers(d, **kw)]

    assert found("pathways", "cable") == [("part-layer", ("X-1",))]
    assert found("cabling/fiber", "cable") == []
    assert found("cabling-old", "cable") == [("part-layer", ("X-1",))]  # no sublayer of it
    assert found("anything", "a kind of its own") == []
    assert found("plant", "cable", layers={"cable": "plant"}) == []


def test_a_group_s_layer_counts_for_the_part_in_it():
    d = Drawing(view=(0, 0, 100, 40))
    line = Line(0, 10, 90, 10)
    d.add(Group((line,), layer="pathways", meta=Meta("F-1", "cable")))
    d.add(Group((line,), layer="cabling", meta=Meta("F-2", "cable")))
    assert [p.refs for p in check_layers(d)] == [("F-1",)]
