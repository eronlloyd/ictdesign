"""Label placement (draw.labels.place_labels, #540 step 5)."""

import pytest

from ictdesign.draw import Circle, Drawing, Line, Meta, Polyline, Rect, Text
from ictdesign.draw.drawing import text_box
from ictdesign.draw.labels import AROUND, Label, place_labels
from ictdesign.draw.labels import _overlap as overlap


def box(t: Text) -> tuple:
    xs, ys = zip(*text_box(t), strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def test_overlap_by_separating_axes():
    sq = [(0, 0), (2, 0), (2, 2), (0, 2)]
    assert overlap(sq, [(1, 1), (3, 1), (3, 3), (1, 3)])
    assert not overlap(sq, [(2, 0), (4, 0), (4, 2), (2, 2)])  # touching isn't overlapping
    assert overlap(sq, [(-1, 1), (3, 1)])  # a segment across it
    assert not overlap(sq, [(3, -1), (3, 5)])
    diamond = [(3, 0), (4, 1), (3, 2), (2.6, 1)]
    assert overlap(sq, [(1.5, 1), *diamond[1:]])
    assert not overlap(sq, [(2.2, 1), (3, 0), (4, 1), (3, 2)])  # boxes meet, shapes don't


def test_an_open_point_takes_the_first_place_above_right():
    got = place_labels(Drawing(), [Label("A", 2, (10, 10))])
    ((_, t),) = got.placed
    x0, _, _, y1 = box(t)
    assert x0 > 10 and y1 < 10  # above and to the right
    assert got.items == (t,) and got.unplaced == ()


def test_the_order_round_a_point_when_places_are_taken():
    # A wall just above the point takes every place above it: below right comes next.
    d = Drawing().add(Line(0, 9.5, 20, 9.5))
    ((_, t),) = place_labels(d, [Label("A", 2, (10, 10))]).placed
    x0, y0, _, _ = box(t)
    assert x0 > 10 and y0 > 10
    assert AROUND[2] == (1, 1)


def test_labels_keep_off_lines_text_and_each_other():
    d = Drawing().add(Polyline(((0, 20), (40, 20))), Text(20, 14, "EXISTING", 2))
    labels = [Label(f"L{i}", 2, (20, 20)) for i in range(6)]
    got = place_labels(d, labels)
    boxes = [box(t) for _, t in got.placed]
    for i, a in enumerate(boxes):
        assert not (a[1] < 20 < a[3])  # none across the line
        for b in boxes[i + 1 :]:
            assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])
    assert len(got.placed) + len(got.unplaced) == 6


def test_avoided_kinds_are_kept_off_entirely_others_only_at_their_edges():
    room = Rect(0, 0, 60, 40, meta=Meta.of("R1", "room"))
    rack = Rect(20, 15, 20, 10, meta=Meta.of("A1", "rack"))
    d = Drawing().add(room, rack)
    got = place_labels(d, [Label("ROOM 101", 3, ((0, 0), (60, 0), (60, 40), (0, 40)),
                                 area=True)], avoid=("rack",))  # fmt: skip
    ((_, t),) = got.placed
    x0, y0, x1, y1 = box(t)
    assert 0 < x0 and x1 < 60 and 0 < y0 and y1 < 40  # inside the room
    assert not (x0 < 40 and 20 < x1 and y0 < 25 and 15 < y1)  # off the rack
    # The room's middle is the rack's: it moved off it.
    assert (t.x, t.y) != (30, 20)


def test_lines_get_labels_along_them_turned_and_upright():
    d = Drawing().add(Polyline(((0, 0), (0, 50))))
    ((_, t),) = place_labels(d, [Label("RISER", 2, ((0, 0), (0, 50)))]).placed
    assert t.rotate == 90  # reads up the riser
    assert t.y == pytest.approx(25)  # at its middle
    left = place_labels(Drawing(), [Label("TRAY", 2, ((50, 5), (0, 5)), clearance=1)])
    ((_, t),) = left.placed
    assert t.rotate == 0 and t.y < 5  # upright, above it, clear of its half width


def test_priority_wins_the_better_place():
    labels = [Label("LOW", 2, (10, 10)), Label("HIGH", 2, (10, 10), priority=5)]
    got = place_labels(Drawing(), labels)
    assert [lb.text for lb, _ in got.placed] == ["HIGH", "LOW"]
    hi = box(got.placed[0][1])
    assert hi[0] > 10 and hi[3] < 10  # HIGH has above right


def test_callout_when_crowded_and_unplaced_without():
    # A point boxed in by cabinets on both sides and a tray above and below.
    d = Drawing()
    for x in (0, 13):
        d.add(Rect(x, 0, 12, 9, meta=Meta.of(f"C{x}", "cabinet")))
    d.add(Line(-20, -2, 40, -2), Line(-20, 11, 40, 11))
    target = (12.5, 4.5)
    got = place_labels(d, [Label("WAO-06", 2, target, clearance=0.5)], avoid=("cabinet",))
    ((_, t),) = got.placed
    (leader,) = [it for it in got.items if isinstance(it, Line)]
    assert (leader.x1, leader.y1) == target
    assert got.items.index(leader) < got.items.index(t)  # drawn under the text
    none = place_labels(d, [Label("WAO-06", 2, target, callout=False)], avoid=("cabinet",))
    assert none.placed == () and [lb.text for lb in none.unplaced] == ["WAO-06"]


def test_too_big_is_listed_not_forced():
    d = Drawing().add(Rect(0, 0, 10, 10), Circle(5, 5, 4))
    label = Label("A VERY LONG LABEL FOR A SMALL ROOM", 3, ((0, 0), (10, 0), (10, 10), (0, 10)),
                  area=True, callout=False)  # fmt: skip
    got = place_labels(d, [label])
    assert got.unplaced == (label,) and got.items == ()


def test_the_drawing_is_left_alone_and_texts_carry_the_label():
    d = Drawing().add(Line(0, 0, 10, 0))
    before = list(d.items)
    meta = Meta.of("T1", "tray")
    got = place_labels(d, [Label("T1", 2, (5, 0), style="tag", color="#123456", meta=meta)])
    assert d.items == before
    ((_, t),) = got.placed
    assert (t.style, t.color, t.meta, t.size) == ("tag", "#123456", meta, 2)
