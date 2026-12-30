"""``draw.revise``: a set issued again, with what changed clouded."""

from dataclasses import replace

import pytest

from ictdesign.draw import Dim, Drawing, Group, Rect, Text
from ictdesign.draw.diff import CLOUD, ChangeCloud, compare, draw_clouds
from ictdesign.draw.keynotes import Keynote, KeynoteRef, KeynoteRegister
from ictdesign.draw.revise import revise
from ictdesign.draw.sheets import Column, Project, Sheet, SheetError, SheetSet, Table, View
from ictdesign.draw.store import Revision

A, B = Revision("A", "2026-12-01"), Revision("B", "2026-12-30", note="Racks")
BOX = (30, 30, 260, 210)


def rack(name, x_mm):
    return Group((Rect(x_mm, 2400, 600, 1200, fill="#cfe3ff"),
                  Text(x_mm + 300, 3000, name, 160)), title=name)  # fmt: skip


def plan(**racks):
    d = Drawing(units="mm").add(Rect(0, 0, 9000, 6000, stroke="#000", width=50.0),
                                Dim(0, 6000, 9000, 6000, "9000 mm", -700, size=160))  # fmt: skip
    return d.add(*(rack(n, x) for n, x in racks.items()))


def room_set(*more, units="", revisions=(), sheet=None, **racks):
    view = View(plan(**racks), BOX, "1:50", "Racks", "1")
    room = View(plan(), BOX, "1:50", "Room", "1")
    first = replace(Sheet("T-101", "Racks", [view]), **(sheet or {}))
    return SheetSet(Project("Room"), [first, Sheet("T-102", "Room", [room]), *more], "A3",
                    list(revisions), units=units)  # fmt: skip


def page(ss, number):
    return ss.pages()[[s.number for s in ss.ordered()].index(number)]


def clouds(d):
    return [i for i in d.items if isinstance(i, Group) and i.meta.kind == CLOUD]


def words(d):
    return [i.text for i, _, _ in d.walk() if isinstance(i, Text)]


def test_the_plan_is_as_it_is_with_a_cloud_round_each_change():
    now = room_set(R1=1200, R2=6000)
    got = revise(room_set(revisions=[A], R1=1200), now, B)
    marked, plain = page(got.set, "T-101"), page(now, "T-101")
    (cloud,) = clouds(marked)
    assert cloud.title == "Added: R2"
    assert [i.text for i in cloud.items if isinstance(i, Text)] == ["B"]
    # nothing else on the plan has changed: every shape of it is there in its own colors
    view = got.set.sheets[0].views[0]
    assert view.drawing is now.sheets[0].views[0].drawing
    assert not clouds(plain)
    assert got.set.check() == []


def test_a_sheet_lists_only_the_revisions_that_changed_it():
    first = revise(room_set(revisions=[A], R1=1200), room_set(R1=1200, R2=6000), B)
    assert [s.revisions for s in first.set.sheets] == [("A", "B"), ("A",)]
    assert {r[0]: r[2] for r in first.set.index_rows()}["T-102"] == "A"
    # the next issue starts from this one, and its clouds make way for the new ones
    again = revise(first.set, room_set(R1=1200, R2=6000, R3=7000), Revision("C"))
    assert [s.revisions for s in again.set.sheets] == [("A", "B", "C"), ("A",)]
    assert [c.title for c in clouds(page(again.set, "T-101"))] == ["Added: R3"]
    assert [r.name for r in again.set.revisions] == ["A", "B", "C"]


def test_the_same_set_has_no_changes():
    got = revise(room_set(revisions=[A], R1=1200), room_set(R1=1200), B)
    assert got.summary() == "No changes."
    assert [s.revisions for s in got.set.sheets] == [("A",), ("A",)]


@pytest.mark.parametrize(("units", "text"), [("ft-in", "29'-6 5/16\""), ("mm", "9000 mm")])
def test_dimensions_stay_dimensions_in_the_sets_units(units, text):
    got = revise(room_set(units=units, revisions=[A]), room_set(units=units, R1=1200), B)
    assert any(isinstance(i, Dim) for i in got.set.sheets[0].views[0].drawing.items)
    assert text in words(page(got.set, "T-101"))


def test_a_removed_and_a_moved_part_are_clouded_where_they_were():
    got = revise(room_set(revisions=[A], R1=1200, R2=6000), room_set(R1=3600), B)
    titles = {c.title for c in got.set.sheets[0].views[0].changes}
    assert titles == {"Moved: R1", "Removed: R2"}
    assert len(got.set.sheets[0].views[0].changes) == 3


def test_new_and_removed_sheets_and_views():
    old = room_set(Sheet("T-501", "Details"), revisions=[A])
    detail = View(plan(), (300, 30, 60, 60), "1:200", "Detail", "2")
    now = room_set(Sheet("T-601", "Schedules"))
    now.sheets[0].views.append(detail)
    got = revise(old, now, B)
    assert (got.added, got.removed) == (("T-601",), ("T-501",))
    assert got.set.sheets[-1].revisions == ("B",)
    assert got.changed == {"T-101": ("Detail: new view",)}
    assert [c.title for c in got.set.sheets[0].views[1].changes] == ["New view"]
    assert got.summary().splitlines() == [
        "T-101: Detail: new view", "T-601: new sheet", "T-501: removed"]  # fmt: skip
    back = revise(replace(now, revisions=[A]), old, B)
    assert back.changed == {"T-101": ("Detail: removed",)}


def test_a_view_that_changed_without_its_drawing_is_a_change_with_no_cloud():
    now = room_set()
    now.sheets[1].views[0] = replace(now.sheets[1].views[0], scale="1:100", north_deg=0.0)
    got = revise(room_set(revisions=[A]), now, B)
    assert got.changed == {"T-102": ("Room: north arrow changed", "Room: scale changed")}
    assert not got.set.sheets[1].views[0].changes


def schedule(*rows, title="Racks", notes=(), heads=("Rack", "Load")):
    return Table(title, [Column(h, 30) for h in heads], list(rows), notes=list(notes))


def test_a_schedule_cut_over_two_sheets_is_compared_as_one():
    def two(a, b):
        sheets = [Sheet(n, "Schedules", tables=[(t, 40, 30)])
                  for n, t in (("T-601", a), ("T-602", b))]  # fmt: skip
        return room_set(*sheets, revisions=[A])

    old = two(schedule(("R1", "4"), ("R2", "4")), schedule(("R3", "4"), title="Racks (continued)"))
    # R2 went to the next sheet without a change, and R3 has another load
    rest = schedule(("R2", "4"), ("R3", "6"), title="Racks (continued)")
    now = replace(two(schedule(("R1", "4"), ("R0", "2")), rest), revisions=[])
    got = revise(old, now, B)
    assert got.changed == {"T-601": ("Racks: R0 added",), "T-602": ("Racks: R3 changed",)}
    assert [s.tables[0][0].marks for s in got.set.sheets[2:]] == [["", "B"], ["", "B"]]
    # a row that is gone is named under the schedule, once
    gone = revise(old, replace(two(schedule(("R1", "4")), schedule(("R3", "4"),
                               title="Racks (continued)")), revisions=[]), B)  # fmt: skip
    assert gone.changed == {"T-602": ("Racks: R2 removed",)}
    assert gone.set.sheets[3].tables[0][0].notes == ["Removed in revision B: R2."]


def test_a_schedule_with_other_columns_or_notes():
    def one(t):
        return room_set(Sheet("T-601", "Schedules", tables=[(t, 40, 30)]))

    old = replace(one(schedule(("R1", "4"))), revisions=[A])
    other = revise(old, one(schedule(("R1", "4"), heads=("Rack", "kW"))), B)
    assert other.changed == {"T-601": ("Racks: other columns",)}
    noted = revise(old, one(schedule(("R1", "4"), notes=["In kW."])), B)
    assert noted.changed == {"T-601": ("Racks: notes changed",)}
    renamed = revise(old, one(schedule(("R1", "4"), title="Cabinets")), B)
    assert renamed.changed == {"T-601": ("Cabinets: new schedule", "Racks: removed")}


def test_the_triangles_of_a_schedule_at_the_edge_stay_on_the_sheet():
    def one(*rows):
        ss = room_set(revisions=[A])
        x, y, _, _ = ss.area
        ss.sheets.append(Sheet("T-601", "Schedules", tables=[(schedule(*rows), x, y)]))
        return ss

    got = revise(one(("R1", "4")), replace(one(("R1", "5")), revisions=[]), B)
    assert got.set.check() == []


def test_changed_notes_and_keynotes():
    old = room_set(revisions=[A], sheet={"notes": ["Verify in field."]})
    got = revise(old, room_set(sheet={"notes": ["Verify on site."]}), B)
    assert list(got.changed) == ["T-101"]
    assert clouds(page(got.set, "T-101"))
    assert got.set.check() == []

    def keyed(text):
        ss = room_set(revisions=[A])
        ss.sheets[0].views[0] = replace(ss.sheets[0].views[0],
                                        keynotes=[KeynoteRef("K1", (600, 600))])  # fmt: skip
        return replace(ss, keynotes=KeynoteRegister([Keynote("K1", text)]))

    got = revise(keyed("One"), replace(keyed("Two"), revisions=[]), B)
    assert got.changed == {"T-101": ("Keynotes changed",)}


def test_what_cannot_be_issued():
    with pytest.raises(SheetError, match="has no revision"):
        revise(room_set(), room_set(), B)
    with pytest.raises(SheetError, match="already issued at revision A"):
        revise(room_set(revisions=[A]), room_set(), A)


def test_the_sets_given_stay_as_they_are():
    old, now = room_set(revisions=[A], R1=1200), room_set(R1=2400)
    revise(old, now, B)
    assert now.revisions == []
    assert not now.sheets[0].views[0].changes
    assert now.sheets[0].revisions == old.sheets[0].revisions == ()


def test_clouds_that_would_meet_are_one_and_the_triangle_keeps_clear():
    def at(x, y):
        return x, y

    near = [ChangeCloud((0, 0, 10, 10), "B", "One"), ChangeCloud((11, 0, 20, 10), "B", "Two")]
    (one,) = draw_clouds(near, at)
    assert one.title == "One; Two"
    assert len(draw_clouds([near[0], replace(near[1], revision="C")], at)) == 2
    (free,) = draw_clouds(near[:1], at)
    (moved,) = draw_clouds(near[:1], at, busy=[(-5, -10, 5, -2)])
    where = [next(i for i in g.items if isinstance(i, Text)).x for g in (free, moved)]
    assert where[0] < where[1]
    # outside what shows of a cropped plan there is none
    assert draw_clouds(near, at, within=(50, 50, 90, 90)) == []


def test_the_gray_picture_is_still_there():
    diff = compare(plan(R1=1200), plan(R1=2400))
    assert "MOVED" in " ".join(words(diff.drawing())).upper()
