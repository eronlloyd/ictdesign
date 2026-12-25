"""The list of editions and a design's pins to them, on an invented standard (#298, #639)."""

from dataclasses import replace
from datetime import date

import pytest

from ictdesign import api, design, provisions, serialize
from ictdesign.data import DataError
from ictdesign.references import Basis, check, load, loads, pin, pinned, references

HALL = design.add_rack(design.Design("Hall"), "A", "generic-4-post-42u")
LIST = """
[[reference]]
slug = "inv-100"
title = "An invented standard"
publisher = "Nobody"
access = "restricted"
last_checked = "2026-12-01"
review_by = "2027-06-01"
source = "test"

[[reference.edition]]
edition = "2029"
status = "announced"
source = "test"

[[reference.edition]]
edition = "2024"
status = "current"
published = "2024-05"
source = "test"

[[reference.edition]]
edition = "2019"
status = "superseded"
published = "2019"
source = "test"

[[reference.edition]]
edition = "2011"
status = "withdrawn"
source = "test"
"""


def rows(edition, width_mm, release=1, slug="inv-100"):
    return provisions.loads(f"""
[document]
slug = "{slug}"
name = "An invented standard"
edition = "{edition}"
release = {release}
source = "test"

[[provision]]
point = "aisle-width"
clause = "5.1"
kind = "requirement"
summary = "Aisles wide enough"
source = "test"

[[provision.value]]
name = "width_mm"
op = ">="
value = {width_mm}
stated = "{width_mm} mm"
""")


OLD, NEW = rows("2019", 1300), rows("2024", 1700)
KNOWN = loads(LIST)


def look(*basis, docs=(OLD, NEW)):
    return [(p.kind, p.severity) for p in check(basis, docs, KNOWN)]


def test_the_list_reads(tmp_path):
    ref = KNOWN["inv-100"]
    assert ref.current.edition == "2024" and ref.get("2019").status == "superseded"
    assert list(KNOWN) == ["inv-100"] and len(KNOWN) == 1 and "x" not in KNOWN
    path = tmp_path / "references.toml"
    path.write_text(LIST, encoding="utf-8")
    assert load(path) == KNOWN


def test_what_is_due_for_a_look():
    assert KNOWN.due(date(2027, 5, 31)) == []
    assert [r.slug for r in KNOWN.due(date(2027, 6, 1))] == ["inv-100"]


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('status = "announced"', 'status = "current"', "more than one current"),
        ('edition = "2011"', 'edition = "2019"', "given twice"),
        ('edition = "2011"', "edition = 2011", 'text, as "2011"'),
        ('"withdrawn"', '"gone"', "status is one of"),
        ('"restricted"', '"secret"', "access is one of"),
        ('"2024-05"', '"2024-13"', "published is YYYY"),
        ('"2027-06-01"', '"2027-06"', "review_by is a day"),
        ('publisher = "Nobody"', "", "no publisher"),
        ('title = "An', 'titel = "x"\ntitle = "An', "unknown key “titel”"),
        ("[[reference]]", "[other]\nx = 1\n[[reference]]", "unknown table"),
        ("[[reference]]", "[[reference]", "not TOML"),
    ],
)
def test_the_list_refuses_faults(old, new, message):
    with pytest.raises(DataError, match=message):
        loads(LIST.replace(old, new, 1))


def test_every_library_document_is_a_listed_edition():
    for slug in provisions.documents():
        for edition in provisions.editions(slug):
            assert references()[slug].get(edition), (slug, edition)


def test_a_pin_keeps_a_design_on_its_edition():
    old = pin("inv-100", "2019", reason="named in the contract", documents=[OLD, NEW],
              editions=KNOWN)  # fmt: skip
    new = pin("inv-100", documents=[OLD, NEW], editions=KNOWN)
    assert (old.edition, new.edition) == ("2019", "2024")
    limits = [pinned([b], [OLD, NEW])[0].limit("aisle-width", "width_mm") for b in (old, new)]
    assert [v.value for v in limits] == [1300, 1700]
    assert limits[0].meets(1500) and not limits[1].meets(1500)
    assert look(old) == look(new) == []


def test_a_pin_takes_the_newest_release():
    docs = [rows("2024", 1700, 10), rows("2024", 1600, 9)]
    assert pin("inv-100", documents=docs, editions=KNOWN).release == 10


def test_a_pin_to_an_edition_with_no_rows_names_it_only():
    assert pin("inv-100", "2019", documents=[NEW], editions=KNOWN) == Basis("inv-100", "2019")


def test_pin_refuses_an_edition_nobody_knows():
    with pytest.raises(DataError, match="those listed: 2029, 2024, 2019, 2011"):
        pin("inv-100", "1999", documents=[], editions=KNOWN)
    with pytest.raises(DataError, match="name the edition"):
        pin("inv-200", documents=[], editions=KNOWN)


def test_a_projects_own_standard_needs_no_list():
    own = rows("A", 1500, slug="owner-std")
    b = pin("owner-std", "a", documents=[own], editions=KNOWN)
    assert b.edition == "A" and look(b, docs=[own]) == []


def test_check_finds_what_needs_a_look():
    b = pin("inv-100", documents=[OLD, NEW], editions=KNOWN)
    old = pin("inv-100", "2019", documents=[OLD], editions=KNOWN)
    assert look(old) == [("superseded", "warning")]
    assert look(replace(old, reason=" ")) == [("superseded", "warning")]
    assert look(b, b) == [("twice", "warning")]
    assert look(replace(b, fingerprint="sha256:0")) == [("changed", "error")]
    assert look(replace(b, release=7)) == [("release", "error")]
    assert look(b, docs=[NEW, rows("2024", 1700, 2)]) == [("release", "warning")]
    assert look(Basis("inv-100", "2024")) == [("unpinned", "warning")]
    assert look(b, docs=[OLD]) == [("provisions", "warning")]
    assert look(b, docs=[]) == [("provisions", "warning")]
    assert look(Basis("inv-100", "2029"), docs=[OLD])[0] == ("announced", "warning")
    assert look(Basis("inv-100", "2011"), docs=[OLD])[0] == ("withdrawn", "warning")
    assert look(Basis("inv-100", "1999"), docs=[OLD])[0] == ("edition", "warning")
    assert look(Basis("inv-200", "1"), docs=[OLD])[0] == ("edition", "warning")
    [p] = check([old], [OLD], KNOWN)
    assert (p.refs, p.source) == (("basis[0]",), "inv-100:2019")


def test_pinned_refuses_rows_that_changed():
    b = pin("inv-100", documents=[NEW], editions=KNOWN)
    with pytest.raises(DataError, match="changed since"):
        pinned([b], [rows("2024", 1800)])
    with pytest.raises(DataError, match="no provisions for inv-100:2024 release 1"):
        pinned([b], [OLD])


def test_a_design_carries_its_basis():
    d = design.add_basis(HALL, "tia-569")
    d = design.add_basis(d, pin("inv-100", documents=[NEW], editions=KNOWN))
    assert d.revision == 4 and [b.id for b in d.basis] == ["tia-569:e", "inv-100:2024"]
    assert serialize.loads(serialize.dumps(d)) == d
    [p] = design.check(d)  # the library doesn't know the invented standard
    assert (p.kind, p.path, p.severity) == ("edition", "basis[1]", "warning")
    d = design.remove_basis(d, "inv-100")
    assert design.check(d) == []
    with pytest.raises(design.DesignError, match="already pinned to tia-569:e"):
        design.add_basis(d, "tia-569", edition="D")
    with pytest.raises(design.DesignError, match="No edition"):
        design.add_basis(d, "tia-758", edition="Z")
    with pytest.raises(design.DesignError, match="own edition"):
        design.add_basis(d, d.basis[0], reason="x")
    with pytest.raises(design.DesignError, match="no pin"):
        design.remove_basis(d, "nesc")


def test_a_design_without_a_basis_saves_as_before():
    assert "basis" not in serialize.to_dict(design.Design("Hall"))


def test_a_basis_problem_comes_with_the_others():
    d = design.add_basis(design.Design("Hall"), "nfpa-70", edition="2023")
    d = replace(d, racks=(design.RackRef("A", "no-such-rack"),))
    found = design.check(d)
    assert [p.severity for p in found] == ["error", "warning"]


def test_agents_pin_through_the_api():
    edit = {"op": "add-basis", "reference": "nfpa-70", "edition": "2023", "reason": "adopted"}
    r = api.design_edit(serialize.to_dict(HALL), [edit])
    assert r["ok"] and r["design"]["basis"][0]["edition"] == "2023"
    r = api.design_edit(r["design"], [{"op": "remove-basis", "reference": "nfpa-70"}])
    assert r["ok"] and "basis" not in r["design"]
    r = api.design_edit(None, [{"op": "add-basis", "reference": "nope"}])
    assert r["problems"][0]["kind"] == "edit"
