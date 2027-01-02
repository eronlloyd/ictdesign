"""Stepping through a new edition of a standard (new_edition, #744)."""

import doctest

import pytest

from ictdesign import new_edition
from ictdesign.data import DataError
from ictdesign.distill import unready
from ictdesign.new_edition import Step, carry, read_steps, step_csv
from ictdesign.provisions import Provision, dumps, loads

OLD = loads("""
[document]
slug = "inv-100"
name = "An invented standard"
edition = "2019"
release = 3
source = "Written for this test"

[[provision]]
point = "aisles"
clause = "5"
kind = "information"
summary = "Aisles"
status = "validated"
source = "Invented 2019, 5"

[[provision]]
point = "aisles/width"
clause = "5.1"
page = "12"
kind = "requirement"
summary = "Aisles wide enough to pass"
status = "validated"
validated_by = "A. Kim"
source = "Invented 2019, 5.1"

[[provision.value]]
name = "width_mm"
op = ">="
value = 1300
when = "raised_floor"
stated = "1.3 m"
status = "validated"
validated_by = "A. Kim"

[[provision.value]]
name = "width_mm"
op = ">="
value = 1200
when = "not raised_floor"
stated = "1.2 m"
status = "validated"
validated_by = "A. Kim"

[[provision]]
point = "ramps"
clause = "6"
kind = "requirement"
summary = "Ramps"
source = "Invented, 6"

[[provision]]
point = "ramps/landing"
clause = "6.1"
kind = "requirement"
summary = "A landing at the top"
source = "Invented, 6.1"
""")


def _carry(*steps, **kw):
    return carry(OLD, "2024", steps, source="Written for this test too", **kw)


def test_a_row_with_no_step_is_carried_but_not_trusted():
    d = _carry()
    assert [p.point for p in d.left] == [p.point for p in OLD] and not d.done
    assert d.document.id == "inv-100:2024" and d.document.release == 0
    width = d.document["aisles/width"]
    assert width.status == "proposed" and {v.status for v in width.values} == {"proposed"}
    assert "Carried over from the 2019 edition" in width.note
    assert {p.source for p in unready(d.document)} == {p.id for p in d.document}


def test_a_copy_by_a_person_is_validated_with_its_new_clause():
    d = _carry(Step("aisles/width", "copy", changes={"clause": "7.1"}, by="R. Lee"))
    p = d.document["aisles/width"]
    assert (p.clause, p.page, p.status, p.validated_by) == ("7.1", "", "validated", "R. Lee")
    assert p.source == "Invented 2024, 5.1"
    assert {(v.status, v.validated_by) for v in p.values} == {("validated", "R. Lee")}
    assert [q.point for q in d.copied] == ["aisles/width"]


def test_a_copy_nobody_signed_stays_proposed():
    p = _carry(Step("aisles/width", "copy")).document["aisles/width"]
    assert p.status == "proposed" and {v.status for v in p.values} == {"proposed"}


def test_one_of_two_values_changes_and_the_other_goes_with_its_provision():
    change = Step("aisles/width", "change", "width_mm", "raised_floor", {"value": 1400},
                  "Wider over a raised floor.")  # fmt: skip
    d = _carry(Step("aisles/width", "copy", by="R. Lee"), change)
    wide, slab = d.document["aisles/width"].values
    assert (wide.value, wide.stated, wide.status) == (1400, "", "proposed")
    assert wide.note == "Wider over a raised floor."
    assert (slab.value, slab.stated, slab.status) == (1200, "1.2 m", "validated")
    assert [q.point for q in d.changed] == ["aisles/width"] and not d.copied


def test_a_step_for_a_value_does_not_stand_in_for_its_provision():
    gone = Step("aisles/width", "remove", "width_mm", "raised_floor")
    d = _carry(gone)
    assert "aisles/width" in [p.point for p in d.left]
    assert [v.value for v in d.document["aisles/width"].values] == [1200]


def test_to_remove_a_provision_removes_those_under_it():
    d = _carry(Step("ramps", "remove"))
    assert [p.point for p in d.removed] == ["ramps", "ramps/landing"]
    assert "ramps/landing" not in d.document
    with pytest.raises(DataError, match="kept under a provision that is removed"):
        _carry(Step("ramps", "remove"), Step("ramps/landing", "copy"))


def test_the_later_of_two_steps_counts():
    d = _carry(Step("ramps/landing", "remove"), Step("ramps/landing", "copy"))
    assert [p.point for p in d.copied] == ["ramps/landing"]


def test_a_provision_only_the_new_edition_has_is_added():
    new = Provision("x", "x", "doors", "requirement", "Doors open outward", "Invented 2024, 9")
    d = _carry(added=[new])
    assert d.document["doors"].id == "inv-100:2024/doors" and len(d.added) == 1
    assert str(d) == "inv-100:2024: 0 copied, 0 changed, 0 removed, 1 added, 4 left"


def test_the_old_edition_is_left_as_it_was():
    before = dumps(OLD)
    _carry(Step("ramps", "remove"), Step("aisles/width", "change", changes={"summary": "New"}))
    assert dumps(OLD) == before


@pytest.mark.parametrize(("step", "words"), [
    (("nope", "copy"), "no provision “nope”"),
    (("aisles/width", "change", "width_mm", "", {"value": 1}), "2 values named width_mm"),
    (("aisles/width", "change", "depth_mm", "", {"value": 1}), "no value depth_mm"),
    (("aisles/width", "change", "width_mm", "raised_floor", {"value": "max("}), "width_mm"),
])  # fmt: skip
def test_a_step_that_fits_no_row_is_refused(step, words):
    with pytest.raises(DataError, match=words):
        _carry(Step(*step))


@pytest.mark.parametrize(("args", "words"), [
    ({"action": "keep"}, "one of copy, change, remove"),
    ({"action": "change"}, "says what changes"),
    ({"action": "copy", "changes": {"summary": "New"}}, "a copy can't set summary"),
    ({"action": "change", "changes": {"status": "validated"}}, "can't set status"),
])  # fmt: skip
def test_a_step_that_says_too_little_or_too_much_is_refused(args, words):
    with pytest.raises(DataError, match=words):
        Step("aisles", **args)


def test_the_new_edition_needs_its_own_name():
    with pytest.raises(DataError, match="give the new one"):
        carry(OLD, "2019", source="x")


def test_the_sheet_holds_the_steps_and_gives_them_back():
    steps = [
        Step("aisles", "copy", changes={"page": "14"}, by="R. Lee"),
        Step("aisles/width", "copy", by="R. Lee"),
        Step("aisles/width", "change", "width_mm", "raised_floor",
             {"value": 1400, "stated": "1.4 m", "clause": "7.1"}, "Wider", "R. Lee"),
        Step("ramps", "remove", why="Moved"),
    ]  # fmt: skip
    sheet = step_csv(OLD, steps)
    assert len(sheet.splitlines()) == 1 + 4 + 2  # the header, the provisions and the values
    assert read_steps(sheet) == steps
    assert read_steps(step_csv(OLD)) == []


def test_a_sheet_with_something_new_and_no_step_is_refused():
    head = "point,name,when,step,new_value\n"
    with pytest.raises(DataError, match="Line 2, aisles/width: something is new"):
        read_steps(head + "aisles/width,width_mm,raised_floor,,1400\n")
    with pytest.raises(DataError, match="Line 2: aisles: the step is one of"):
        read_steps(head + "aisles,,,same,\n")
    with pytest.raises(DataError, match="no column step"):
        read_steps("point,name,when\n")
    with pytest.raises(DataError, match="no column for kind"):
        step_csv(OLD, [Step("aisles", "change", changes={"kind": "requirement"})])


def test_a_finished_draft_reads_back_and_is_ready():
    d = _carry(*(Step(p.point, "copy", by="R. Lee") for p in OLD))
    assert d.done and not [p for p in unready(d.document) if p.kind == "review"]
    assert loads(dumps(d.document)) == d.document


def test_module_examples():
    found = doctest.testmod(new_edition)
    assert found.attempted and not found.failed
