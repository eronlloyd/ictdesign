import math

import pytest

from ictdesign.draw import Circle, Drawing, Group, Line, Polygon, Rect, Text
from ictdesign.draw.marks import MarkError, Reference, bubble, draw_reference, north_arrow
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View


def _set(marks=(), **plan_view):
    plan = Drawing(title="Plan").add(Rect(0, 0, 12000, 8000, stroke="#000"))
    sec = Drawing(title="Section").add(Rect(0, 0, 12000, 3000, stroke="#000"))
    det = Drawing(title="Detail").add(Rect(0, 0, 1500, 1500, stroke="#000"))
    return SheetSet(Project("Demo"), [
        Sheet("T-101", "Plan", [View(plan, (40, 40, 600, 450), "1:50", "Floor plan", "1",
                                     marks=tuple(marks), **plan_view)]),
        Sheet("T-301", "Sections", [View(sec, (40, 40, 600, 200), "1:50", "Section A", "3",
                                         ref="S1")]),
        Sheet("T-501", "Details", [View(det, (40, 40, 300, 300), "1:10", "Rack detail", "2",
                                        ref="D1")]),
    ], cover=False, index_number="")  # fmt: skip


def _texts(items):
    out = []
    for it in items:
        if isinstance(it, Group):
            out += _texts(it.items)
        elif isinstance(it, Text):
            out.append(it.text)
    return out


def _groups(items, kind):
    return [it for it in items if isinstance(it, Group) and it.meta.kind == kind]


def test_reference_needs_what_its_kind_draws():
    with pytest.raises(MarkError, match="kind"):
        Reference("plan", "S1", (0, 0))  # type: ignore[arg-type]
    with pytest.raises(MarkError, match="target"):
        Reference("elevation", "", (0, 0))
    with pytest.raises(MarkError, match="both ends"):
        Reference("section", "S1", (0, 0))
    with pytest.raises(MarkError, match="no length"):
        Reference("section", "S1", (5, 5), to=(5, 5))
    with pytest.raises(MarkError, match="radius"):
        Reference("detail", "D1", (0, 0))
    with pytest.raises(MarkError, match="left or right"):
        Reference("section", "S1", (0, 0), to=(1, 0), side="up")  # type: ignore[arg-type]


def test_bubbles_read_the_target_view_and_sheet_from_the_set():
    ss = _set([Reference("section", "S1", at=(2000, 4000), to=(10000, 4000)),
               Reference("detail", "D1", at=(9000, 1500), radius=800)])  # fmt: skip
    assert ss.targets() == {"S1": ("3", "T-301"), "D1": ("2", "T-501")}
    assert ss.check() == []
    page = ss.pages()[0]
    refs = _groups(page.items, "reference")
    assert len(refs) == 3  # a bubble at each end of the section, one for the detail
    assert [_texts(g.items) for g in refs] == [["3", "T-301"], ["3", "T-301"], ["2", "T-501"]]
    assert {g.meta.href for g in refs} == {"#T-301", "#T-501"}
    assert refs[0].title == "Section 3/T-301"


def test_moving_a_view_to_another_sheet_moves_its_bubbles():
    ss = _set([Reference("section", "S1", at=(2000, 4000), to=(10000, 4000))])
    ss.sheets[1].number = "T-302"
    assert ss.targets()["S1"] == ("3", "T-302")
    refs = _groups(ss.pages()[0].items, "reference")
    assert _texts(refs[0].items) == ["3", "T-302"] and refs[0].meta.href == "#T-302"


def test_check_finds_missing_targets_repeated_refs_and_unnumbered_views():
    ss = _set([Reference("elevation", "E9", at=(3000, 6500))])
    (p,) = ss.check()
    assert p.kind == "reference" and p.refs == ("T-101",) and "'E9'" in p.message
    # the bubble still draws, with question marks, so the page shows what is wrong
    (g,) = _groups(ss.pages()[0].items, "reference")
    assert _texts(g.items) == ["?", "?"] and g.meta.href == ""

    ss = _set([Reference("elevation", "S1", at=(3000, 6500))])
    ss.sheets[2].views[0].ref = "S1"  # a second view named S1
    (p,) = ss.check()
    assert "used twice, on T-301 and T-501" in p.message
    assert ss.targets()["S1"] == ("3", "T-301")  # the first in set order wins

    ss = _set([Reference("elevation", "S1", at=(3000, 6500))])
    ss.sheets[1].views[0].number = ""
    (p,) = ss.check()
    assert "no view number" in p.message


def test_marks_print_at_paper_size_whatever_the_scale():
    ref = Reference("detail", "D1", at=(1000, 1000), radius=500)
    for k in (1 / 50, 1 / 100):
        shapes = draw_reference(ref, lambda x, y, k=k: (x * k, y * k), k, "2", "T-501")
        boundary = next(s for s in shapes if isinstance(s, Circle))
        (g,) = [s for s in shapes if isinstance(s, Group)]
        disc = next(s for s in g.items if isinstance(s, Circle))
        assert math.isclose(boundary.r, 500 * k)  # the area enlarged scales with the view
        assert disc.r == 4.5  # the bubble doesn't


def test_section_arrows_look_to_the_chosen_side():
    def tip_y(side):
        ref = Reference("section", "S1", at=(0, 100), to=(100, 100), side=side)
        shapes = draw_reference(ref, lambda x, y: (x, y), 1.0, "3", "T-301")
        groups = [g for g in shapes if isinstance(g, Group)]
        arrows = [p for g in groups for p in g.items if isinstance(p, Polygon)]
        return arrows[0].points[1][1]

    assert tip_y("left") < 100 < tip_y("right")  # left of eastward is up the page


def test_elevation_arrow_points_its_look_direction():
    for deg, check in ((0, lambda dx, dy: dx > 0), (90, lambda dx, dy: dy < 0),
                       (270, lambda dx, dy: dy > 0)):  # fmt: skip
        (poly, *_) = bubble(
            0, 0, "1", "T-201", look=(math.cos(math.radians(deg)), -math.sin(math.radians(deg)))
        )
        dx, dy = poly.points[1]
        assert check(dx, dy)
    # no look, no arrow; no link or title, no group
    assert not any(isinstance(s, (Polygon, Group)) for s in bubble(0, 0, "1", "T-201"))
    assert any(isinstance(s, Line) for s in bubble(0, 0, "1", "T-201"))


def test_north_arrow_turns_and_lands_in_the_view_corner():
    (g,) = north_arrow(0, 0)
    tip = next(s for s in g.items if isinstance(s, Polygon)).points[0]
    assert abs(tip[0]) < 1e-9 and tip[1] < 0  # straight up
    (g,) = north_arrow(0, 0, 90)
    tip = next(s for s in g.items if isinstance(s, Polygon)).points[0]
    assert tip[0] < 0 and abs(tip[1]) < 1e-9  # a quarter turn counterclockwise: left
    page = _set(north_deg=15).pages()[0]
    (n,) = _groups(page.items, "north-arrow")
    circle = next(s for s in n.items if isinstance(s, Circle))
    assert (circle.cx, circle.cy) == (40 + 600 - 10, 40 + 12)
    assert not _groups(_set().pages()[0].items, "north-arrow")


def test_marks_write_to_every_output():
    from ictdesign.draw import to_svg

    ss = _set([Reference("section", "S1", at=(2000, 4000), to=(10000, 4000))], north_deg=0)
    svg = to_svg(ss.pages()[0])
    assert 'href="#T-301"' in svg and "T-301" in svg
    pytest.importorskip("reportlab")
    assert ss.pdf().startswith(b"%PDF")


def _halves():
    from ictdesign.draw.marks import MatchLine

    plan = Drawing().add(Rect(0, 0, 38400, 13200, stroke="#000", width=50.0))
    cut = ((19200, 0), (19200, 13200))
    box = (40, 40, 560, 420)
    west = View(plan, box, "1:50", "West", "1", crop=(0, 0, 19200, 13200), ref="W",
                match_lines=(MatchLine("E", *cut, side="left"),))  # fmt: skip
    east = View(plan, box, "1:50", "East", "2", crop=(19200, 0, 19200, 13200), ref="E",
                match_lines=(MatchLine("W", *cut, side="right"),))  # fmt: skip
    return SheetSet(Project("Demo"), [Sheet("T-101", "West", [west]),
                                      Sheet("T-102", "East", [east])],
                    cover=False, index_number="")  # fmt: skip


def test_match_line_needs_a_target_and_a_length():
    from ictdesign.draw.marks import MatchLine

    with pytest.raises(MarkError, match="no length"):
        MatchLine("E", (0, 0), (0, 0))
    with pytest.raises(MarkError, match="ref of the view"):
        MatchLine("", (0, 0), (0, 10))
    with pytest.raises(MarkError, match="left or right"):
        MatchLine("E", (0, 0), (0, 10), side="up")  # type: ignore[arg-type]


def test_match_lines_read_and_link_the_view_that_continues_the_plan():
    ss = _halves()
    west, east = ss.pages()
    (g,) = _groups(west.items, "match-line")
    line, label = g.items
    assert label.text == "MATCH LINE · SEE 2/T-102" and g.meta.href == "#T-102"
    assert west.styles[line.style].linetype == "PHANTOM"
    assert label.x > line.x1 and label.rotate == 90  # beside it, east, reading upward
    (g,) = _groups(east.items, "match-line")
    assert g.items[1].text == "MATCH LINE · SEE 1/T-101" and g.items[1].x < g.items[0].x1
    assert ss.check() == []


def test_check_finds_a_match_line_to_nowhere():
    ss = _halves()
    ss.sheets.pop()
    (p,) = [p for p in ss.check() if p.kind == "reference"]
    assert "Match line on West points to view 'E'" in p.message
    (g,) = _groups(ss.pages()[0].items, "match-line")
    assert g.items[1].text == "MATCH LINE · SEE ?/?"
