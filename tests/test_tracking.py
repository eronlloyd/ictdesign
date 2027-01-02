"""Tracked items: a history that is only added to, links that know when their subject changed, and
findings raised once."""

import csv
import io
import typing
from dataclasses import replace
from pathlib import Path

import pytest

from ictdesign import package, provisions, serialize, versions
from ictdesign.design import Design, DeviceRef, RackRef
from ictdesign.design_validation import validate
from ictdesign.draw import Drawing, Rect
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.markups import design as markups
from ictdesign.spaces import placing
from ictdesign.spaces.bonding import Busbar
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, Space, rect
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
from ictdesign.tracking import (
    STATUSES,
    Event,
    Item,
    Link,
    Status,
    Subjects,
    Tracker,
    TrackingError,
    add,
    check,
    file_link,
    mark,
    record,
    schedule,
    subjects,
    sync,
)

DAY = {"on": "2027-01-12", "by": "A. Sample"}
RULE = """
[document]
slug = "owner"
name = "Owner's standard"
edition = "2026"
authority = "owner"
source = "Owner's standard"

[[provision]]
point = "two-racks"
kind = "requirement"
summary = "Each telecom room has two racks"
check = "audit: count rack per telecommunications-room >= 2"
source = "Section 1"
"""


def rack(name: str, x_mm: float) -> PlacedRack:
    cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"), name=name)
    cabinet.devices.append(Device(device_type("switch-48-1u"), 40, name=f"SW-{name}"))
    return PlacedRack(cabinet, x_mm=x_mm, y_mm=1000)


def room(*racks: PlacedRack, busbar: bool = False) -> Layout:
    layout = Layout(Floor("L1", rect(0, 0, 9000, 6000)))
    layout.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4000)))
    layout.racks.extend(racks)
    if busbar:
        layout.bonding.append(Busbar("SBB-1", 5800, 200, role="SBB", space="TR-1"))
    return layout


def by_rule(t: Tracker, rule: str) -> list[Item]:
    return [i for i in t.items if i.origin and i.origin.rule.endswith(rule)]


# --- the record ----------------------------------------------------------------------------------


def test_what_an_item_says_is_what_its_history_says():
    t = add(Tracker(), "Ask", owner="B", due="2027-01-19", **DAY)
    t = record(t, 1, on="2027-01-13", by="B", status="waiting", owner="C")
    t = record(t, 1, on="2027-01-14T09:30:00Z", by="C", due="", title="Ask again")
    item = t[1]
    assert (item.title, item.status, item.owner, item.due) == ("Ask again", "waiting", "C", "")
    assert [e.on[:10] for e in item.log] == ["2027-01-12", "2027-01-13", "2027-01-14"]
    assert item.log[1].title is None  # an event has only what changed


def test_an_edit_leaves_the_tracker_it_was_given_alone():
    first = add(Tracker(), "Ask", **DAY)
    record(first, 1, status="closed", **DAY)
    assert first[1].open and len(first[1].log) == 1


def test_the_statuses_are_those_of_a_markup():
    assert typing.get_args(Status) == typing.get_args(markups.Status) == STATUSES


@pytest.mark.parametrize(
    ("what", "why"),
    [
        ({"on": "12 January"}, "is a date such as"),
        ({"on": "20270112"}, "is a date such as"),
        ({"due": "2027-02-30"}, "is a date such as"),
        ({"due": "2027-01-15T09:00"}, "is a date such as"),
        ({"by": " "}, "who did it"),
        ({"title": ""}, "one line"),
        ({"title": "a\nb"}, "one line"),
        ({"kind": "wish"}, "not a kind of item"),
    ],
)
def test_what_can_not_be_is_refused(what, why):
    given = {"title": "Ask", **DAY, **what}
    with pytest.raises(TrackingError, match=why):
        add(Tracker(), given.pop("title"), **given)


def test_evidence_is_a_file():
    with pytest.raises(TrackingError, match="Evidence is a file"):
        Event(**DAY, evidence=(Link("part", "rack:R1"),))


def test_numbers_and_statuses_that_are_not_there_are_refused():
    t = add(Tracker(), "Ask", **DAY)
    with pytest.raises(TrackingError, match="no item 2"):
        record(t, 2, **DAY)
    with pytest.raises(TrackingError, match="not a status"):
        record(t, 1, status="shut", **DAY)
    with pytest.raises(TrackingError, match="Two items"):
        Tracker((t[1], t[1]))
    with pytest.raises(TrackingError, match="a title and a status"):
        Item(1, (Event(**DAY),))


@pytest.mark.parametrize(
    ("status", "day", "late"),
    [
        ("open", "2027-01-15", False),  # on the day itself
        ("open", "2027-01-16", True),
        ("waiting", "2027-01-16T08:00:00Z", True),
        ("done", "2027-01-16", False),
        ("closed", "2027-01-16", False),
    ],
)
def test_an_item_is_overdue_from_the_day_after(status, day, late):
    t = record(add(Tracker(), "Ask", due="2027-01-15", **DAY), 1, status=status, **DAY)
    assert t[1].overdue(day) is late


def test_it_is_kept_in_the_package_and_left_out_of_validation(tmp_path):
    layout = room(rack("R1", 1000))
    t = add(Tracker(), "Ask", [("part", "rack:R1")], subjects(layout), **DAY)
    p = package.package("L1", layout, t)
    package.save(p, tmp_path / "l1.ict")
    assert package.load(tmp_path / "l1.ict").only("tracker") == t
    assert validate(p).unchecked == ()
    assert subjects(p).marks["part"] == subjects(layout).marks["part"]


def test_a_damaged_record_is_refused():
    data = serialize.to_dict(add(Tracker(), "Ask", **DAY))
    data["items"][0]["log"][0]["status"] = "shut"
    with pytest.raises(serialize.SerializationError, match=r"items\[0\].log\[0\].status"):
        serialize.from_dict(data)


def test_versions_say_what_happened_to_the_items():
    one = add(Tracker(), "Ask", **DAY)
    two = add(record(one, 1, status="closed", **DAY), "And this", **DAY)
    old, new = package.package("x", one), package.package("x", two)
    assert [c.message for c in versions.diff(old, new)] == [
        "Item 1 is closed.",
        "Item 2 is added: “And this”",
    ]
    noted = package.package("x", record(one, 1, note="Called", **DAY))
    assert "history is different" in versions.diff(old, noted)[0].message
    assert versions.diff(old, old) == []


# --- what a link can point at --------------------------------------------------------------------


def changed(a: Layout, b: Layout) -> set[str]:
    x, y = (subjects(s).marks["part"] for s in (a, b))
    return {k for k in x.keys() | y.keys() if x.get(k) != y.get(k)}


def test_only_what_changed_has_another_mark():
    was = room(rack("R1", 1000), rack("R2", 2000), busbar=True)
    assert {"space:TR-1", "rack:R1", "device:SW-R1", "busbar:SBB-1"} <= set(
        subjects(was).marks["part"]
    )
    assert changed(was, was.copy()) == set()
    moved = was.copy()
    moved.racks[1] = replace(moved.racks[1], x_mm=2001)
    assert changed(was, moved) == {"rack:R2"}
    filled = was.copy()  # a device more is no change to the rack
    filled.racks[0].rack.devices.append(Device(device_type("switch-48-1u"), 30, name="SW-9"))
    assert changed(was, filled) == {"device:SW-9"}


def test_the_racks_of_a_design_and_the_items_of_a_room_plan_are_parts():
    design = Design("TR-1", racks=(RackRef("R1", "generic-2-post-45u", devices=(
        DeviceRef("switch-48-1u", 40, name="SW-1"), DeviceRef("switch-48-1u", 39))),))  # fmt: skip
    plan = placing.from_text(
        "room TR-1, 12 ft x 10 ft\n"
        "rack R1, generic-2-post-45u, facing south\n"
        "  rear 24 in from north wall\n  left 30 in from west wall\n"
        "rack R2, generic-2-post-45u, facing south\n"
        "  rear aligned with R1 rear\n  left 6 in from R1 right"
    )
    assert set(subjects(design).marks["part"]) == {"rack:R1", "device:SW-1"}
    assert set(subjects(plan).marks["part"]) == {"rack:R1", "rack:R2"}
    # R2 is placed from R1, so both move
    r1 = plan.items[0]
    later = replace(plan, items=(replace(r1, at=(r1.at[0], replace(r1.at[1], distance_mm=900))),
                                 *plan.items[1:]))  # fmt: skip
    was, now = (subjects(p).marks["part"] for p in (plan, later))
    assert {k for k in was if was[k] != now[k]} == {"rack:R1", "rack:R2"}
    # a rack in two records is one part, and changes with either
    both = subjects(package.package("TR-1", design, plan)).marks["part"]
    assert both["rack:R1"] not in (was["rack:R1"], subjects(design).marks["part"]["rack:R1"])


def test_markups_and_files_of_a_package():
    note = markups.DesignMarkup(4, "dot", ((0, 0),), comment="Here?")
    p = replace(package.package("x", markups.DesignMarkups((note,))), files={"a.txt": b"a"})
    here = subjects(p)
    assert set(here.marks["markup"]) == {"4"}
    assert here.marks["file"] == {"a.txt": mark(b"a")} and mark(b"a") != mark("a")
    # the copies that versions keep are not files of the design
    assert set(subjects(versions.save(p, "First")).marks["file"]) == {"a.txt"}


def test_a_sheet_changes_with_its_views_and_not_with_its_tables():
    def drawn(width: float, *tables) -> str:
        d = Drawing((0, 0, 100, 100), [Rect(0, 0, width, 10)])
        s = Sheet("T-201", "Plan", [View(d, (20, 20, 100, 100), "NTS")], tables=list(tables))
        return subjects(room(), sheets=SheetSet(Project("x"), [s])).marks["sheet"]["T-201"]

    t = add(Tracker(), "Ask", **DAY)
    assert drawn(50) == drawn(50, (schedule(t.items), 20, 130)) != drawn(60)


def test_a_link_to_what_is_not_there_is_refused_and_says_what_is():
    here = subjects(room(rack("R1", 1000)))
    with pytest.raises(TrackingError, match="Did you mean rack:R1"):
        add(Tracker(), "Ask", [("part", "rack:R11")], here, **DAY)
    with pytest.raises(TrackingError, match="no sheets here"):
        add(Tracker(), "Ask", [("sheet", "T-201")], here, **DAY)
    with pytest.raises(TrackingError, match="not a kind of link"):
        add(Tracker(), "Ask", [("drawing", "T-201")], here, **DAY)
    with pytest.raises(TrackingError, match="give it subjects"):
        add(Tracker(), "Ask", [("part", "rack:R1")], **DAY)


# --- what has changed ----------------------------------------------------------------------------


def test_a_closed_item_is_reported_when_its_subject_changes_until_it_is_closed_again():
    was, now = room(rack("R1", 1000)), room(rack("R1", 1300))
    t = add(Tracker(), "Ask", [("part", "rack:R1")], subjects(was), **DAY)
    assert check(t, subjects(now)) == []  # still open: nothing was settled
    t = record(t, 1, subjects(was), status="closed", **DAY)
    assert check(t, subjects(was)) == []
    (p,) = check(t, subjects(now))
    assert (p.kind, p.refs, p.severity) == ("item-changed", ("item:1", "rack:R1"), "warning")
    (p,) = check(t, subjects(room()))
    assert p.kind == "item-changed" and p.message.endswith("rack:R1 is gone.")
    t = record(t, 1, subjects(now), status="closed", **DAY)
    assert check(t, subjects(now)) == []


def test_taking_the_part_out_can_be_what_settles_an_item():
    t = add(Tracker(), "Ask", [("part", "rack:R1")], subjects(room(rack("R1", 1000))), **DAY)
    (p,) = check(t, subjects(room()))
    assert p.kind == "link-gone"
    t = record(t, 1, subjects(room()), status="closed", **DAY)
    assert check(t, subjects(room())) == []
    (p,) = check(t, subjects(room(rack("R1", 1000))))
    assert p.message.endswith("rack:R1 is back.")


def test_closing_needs_to_see_what_it_is_about():
    t = add(Tracker(), "Ask", [("part", "rack:R1")], subjects(room(rack("R1", 1000))), **DAY)
    with pytest.raises(TrackingError, match="give subjects"):
        record(t, 1, status="closed", **DAY)
    assert not record(add(Tracker(), "Ask", **DAY), 1, status="closed", **DAY)[1].open


def test_a_kind_that_was_not_looked_at_is_not_reported():
    here = Subjects().adding("spec", {"27 11 00/RK-2": "Keep 1,000 mm clear."})
    t = add(Tracker(), "Ask", [("spec", "27 11 00/RK-2")], here, **DAY)
    t = record(t, 1, here, status="closed", **DAY)
    assert check(t, subjects(room())) == []
    (p,) = check(t, here.adding("spec", {"27 11 00/RK-2": "Keep 1,200 mm clear."}))
    assert "27 11 00/RK-2 has changed since" in p.message
    # closed again without looking at the specification: its old mark stays
    again = record(t, 1, subjects(room()), status="closed", **DAY)
    assert again[1].links == t[1].links


def test_a_renamed_part_can_be_linked_again():
    now = subjects(room(rack("R9", 1000)))
    t = add(Tracker(), "Ask", [("part", "rack:R1")], subjects(room(rack("R1", 1000))), **DAY)
    t = record(t, 1, now, about=[("part", "rack:R9")], **DAY)
    assert check(t, now) == [] and t.about("part", "rack:R1") == []
    assert [i.number for i in t.about("part", "rack:R9")] == [1]


def test_evidence_that_was_changed_is_reported():
    def files(data: bytes) -> Subjects:
        return subjects(replace(package.Package("x"), files={"memo.txt": data}))

    handed_in = [("file", "memo.txt"), file_link("kept elsewhere.pdf", b"x")]
    t = add(Tracker(), "Ask", **DAY)
    t = record(t, 1, files(b"yes"), status="closed", evidence=handed_in, **DAY)
    assert check(t, files(b"yes")) == []
    (p,) = check(t, files(b"no"))
    assert (p.kind, p.refs) == ("evidence-changed", ("item:1", "memo.txt"))


# --- what the checks found -----------------------------------------------------------------------


def synced(t: Tracker, layout: Layout, **more):
    return sync(t, validate(layout), subjects(layout), on="2027-01-12", **more)


def test_a_finding_is_raised_once_and_linked_to_what_it_names():
    layout = room(rack("R1", 1000), rack("R2", 1300))
    first = synced(Tracker(), layout)
    (item,) = by_rule(first.tracker, "floor")
    assert [x.to for x in item.links] == ["rack:R1", "rack:R2"] and item.kind == "finding"
    (item,) = by_rule(first.tracker, "tr/busbar")
    assert [x.to for x in item.links] == ["space:TR-1"]
    # a checklist's failure is an item for each part, so that each is settled by itself
    assert [i.title[-3:] for i in by_rule(first.tracker, "/racks")] == ["R1.", "R2."]
    second = synced(first.tracker, layout)
    assert second.tracker == first.tracker
    assert (second.raised, second.again, second.done) == ((), (), ())


def test_a_finding_that_is_gone_is_done_and_one_that_is_back_is_open_again():
    t = synced(Tracker(), room(rack("R1", 1000))).tracker
    number = by_rule(t, "tr/busbar")[0].number
    fixed = synced(t, room(rack("R1", 1000), busbar=True))
    assert number in fixed.done and fixed.tracker[number].status == "done"
    assert fixed.tracker[number].open  # for a person to close
    back = synced(fixed.tracker, room(rack("R1", 1000)))
    assert back.again == (number,) and back.tracker[number].status == "open"


def test_what_a_person_closed_is_opened_again_and_what_they_declined_is_not():
    layout = room(rack("R1", 1000))
    t = synced(Tracker(), layout).tracker
    number = by_rule(t, "tr/busbar")[0].number
    for status, again in (("closed", (number,)), ("declined", ())):
        settled = record(t, number, subjects(layout), status=status, **DAY)
        assert synced(settled, layout).again == again


def test_a_rule_that_was_not_run_settles_nothing():
    layout = room(rack("R1", 1000))
    rule = provisions.loads(RULE)
    here = subjects(layout, rules=[rule])
    t = sync(Tracker(), validate(layout, rules=[rule]), here, on="2027-01-12").tracker
    (item,) = by_rule(t, "two-racks")
    assert ("rule", "owner:2026/two-racks") in {(x.kind, x.to) for x in item.links}
    without = synced(t, layout)  # validated without the owner's rules
    assert without.tracker[item.number].status == "open" and without.done == ()
    two = room(rack("R1", 1000), rack("R2", 2000))
    now = sync(t, validate(two, rules=[rule]), subjects(two, rules=[rule]), on="2027-01-13")
    assert item.number in now.done


def test_a_rule_changes_with_what_it_asks_and_not_with_its_review():
    def seen(text: str) -> str:
        return subjects(room(), rules=[provisions.loads(text)]).marks["rule"][
            "owner:2026/two-racks"
        ]

    assert seen(RULE) == seen(RULE + 'note = "Read again"\n') != seen(RULE.replace(">= 2", ">= 3"))


def test_a_finding_about_something_taken_out_is_done():
    layout = room(rack("R1", 1000))
    layout.pathways.append(Pathway("T-1", ((500, 1500), (5000, 1500)), elevation_mm=2300))
    t = synced(Tracker(), layout).tracker
    (item,) = by_rule(t, "waterfalls")
    assert [x.to for x in item.links] == ["rack:R1"]
    layout.racks.clear()
    assert item.number in synced(t, layout).done


def test_a_finding_in_other_words_is_the_same_item():
    layout = room(rack("R1", 1000))
    layout.pathways.append(Pathway("T-1", ((500, 1500), (5000, 1500)), elevation_mm=2300))
    t = synced(Tracker(), layout).tracker
    (was,) = by_rule(t, "waterfalls")
    layout.pathways[0] = replace(layout.pathways[0], points=((500, 1400), (5000, 1400)))
    after = synced(t, layout)
    (now,) = by_rule(after.tracker, "waterfalls")
    assert now.number == was.number and now.title != was.title and after.raised == ()


def test_warnings_can_be_left_out_without_settling_those_raised():
    layout = room(rack("R1", 1000))
    errors = synced(Tracker(), layout, warnings=False).tracker
    assert by_rule(errors, "tr/busbar") and not by_rule(errors, "/racks")
    both = synced(errors, layout).tracker
    assert by_rule(both, "/racks") and synced(both, layout, warnings=False).done == ()


# --- to read, print and hand over ----------------------------------------------------------------


def test_csv_has_a_row_for_each_item():
    layout = room(rack("R1", 1000))
    t = add(synced(Tracker(), layout).tracker, 'Say "yes", please', [("part", "rack:R1")],
            subjects(layout), due="2027-01-19", note="By phone", **DAY)  # fmt: skip
    rows = list(csv.DictReader(io.StringIO(t.csv())))
    assert len(rows) == len(t.items)
    assert rows[-1]["Item"] == 'Say "yes", please' and rows[-1]["About"] == "part rack:R1"
    assert rows[-1]["Note"] == "By phone" and rows[-1]["Rule"] == ""
    assert all(r["Rule"] for r in rows[:-1])


def test_the_schedule_of_items_fits_a_sheet():
    t = synced(Tracker(), room(rack("R1", 1000), rack("R2", 1300))).tracker
    table = schedule(t.items, item_mm=60)
    sheet = SheetSet(Project("x"), [Sheet("T-601", "Items", tables=[(table, 50, 30)])])
    assert sheet.check() == [] and len(table.rows) == len(t.items)


def test_the_schema_is_served_by_the_docs():
    root = Path(__file__).parent.parent
    served = root / "docs/schemas/tracker-1.schema.json"
    assert served.read_bytes() == serialize.schema_file("tracker").read_bytes()
