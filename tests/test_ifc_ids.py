"""IDS files (``ifc.ids``), and models checked against them (``ifc.ids_check``).

buildingSMART's own cases are run by ``scripts/ids_cases.py``; these are ours, and run offline.
"""

from dataclasses import replace

import pytest

from ictdesign.ifc.bcf import dumps_bcf, loads_bcf
from ictdesign.ifc.ids import (
    Attribute,
    Classification,
    Entity,
    Ids,
    IdsError,
    Material,
    PartOf,
    Property,
    Restriction,
    Specification,
    check,
    dumps_ids,
    loads_ids,
    pattern,  # fmt: skip
    read_ids,
    write_ids,
)

SPACES = (Entity("IFCSPACE"),)
FULL = Ids(
    "Telecom", (
        Specification(
            "All facets", SPACES,
            (Entity("IFCSPACE", Restriction(enumeration=("SPACE", "PARKING"))),
             Attribute("Name", Restriction(patterns=("TR-[0-9]+",), note="As the scheme has it")),
             Classification("Uniclass", "SL_90"),
             Property("Pset_SpaceCommon", "IsExternal", "IFCBOOLEAN", "false"),
             Property("Qto_SpaceBaseQuantities", "Height", "IFCLENGTHMEASURE",
                      Restriction("xs:double", min_inclusive="2.4", max_exclusive="6")),
             Material("concrete"),
             PartOf(Entity("IFCBUILDINGSTOREY"), "IFCRELAGGREGATES")),
            identifier="T-01", description="Why", instructions="How",
        ),
        Specification("No proxies", (Entity("IFCBUILDINGELEMENTPROXY"),), occurs="prohibited"),
    ),
    copyright="Owner", version="2", description="For all rooms", author="owner@example.com",
    date="2027-01-04", purpose="Handover", milestone="Design",
)  # fmt: skip


def test_a_file_is_the_same_when_it_is_read_again(tmp_path):
    write_ids(FULL, tmp_path / "a.ids")
    assert read_ids(tmp_path / "a.ids") == FULL
    assert dumps_ids(FULL) == dumps_ids(loads_ids(dumps_ids(FULL)))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ((b"<ids:title>", b"<ids:t>"), "XML"),
        ((b"<ids:ids", b"<!DOCTYPE a><ids:ids"), "document type"),
        ((b"<ids:info>", b"<ids:info><ids:extra/>"), "extra"),
    ],
)
def test_a_bad_file_says_so(change, why):
    data = dumps_ids(FULL)
    if change[0] not in data:  # written with the namespace as the default one
        change = tuple(c.replace(b"ids:", b"") for c in change)
    assert change[0] in data
    with pytest.raises(IdsError, match=why):
        loads_ids(data.replace(*change, 1))


@pytest.mark.parametrize(
    ("asked", "fits", "not_"),
    [
        ("TR-[0-9]{2}", "TR-01", "TR-011"),
        (r"\i\c*", "a1", "1a"),
        ("^a$", "^a$", "a"),
        (r"\d+/\w", "12/a", "12-a"),
    ],
)
def test_patterns_are_xml_schemas(asked, fits, not_):
    assert pattern(asked).fullmatch(fits)
    assert not pattern(asked).fullmatch(not_)


@pytest.mark.parametrize("asked", ["[a-z-[aeiou]]+", r"\p{Lu}+", "a("])
def test_a_pattern_that_cannot_be_read_says_so(asked):
    with pytest.raises(IdsError):
        pattern(asked)


def _one(*requirements, applies=SPACES, **more):
    return Ids("T", (Specification("S", applies, requirements, **more),))


@pytest.mark.parametrize(
    ("ids", "why"),
    [
        (Ids("T"), "no specifications"),
        (_one(applies=()), "no kind of element"),
        (_one(Attribute("Name"), occurs="prohibited"), "prohibited"),
        (_one(ifc_versions=("IFC5",)), "no version IFC5"),
        (_one(applies=(Entity("IfcSpace"),)), "in capitals"),
        (replace(FULL, author="me"), "email"),
        (replace(FULL, date="soon"), "2027-01-31"),
    ],
)
def test_what_is_wrong_with_a_file(ids, why):
    assert any(why in p.message for p in check(ids, schemas=False))


def test_names_are_looked_up_in_the_schemas():
    pytest.importorskip("ifcopenshell")
    assert check(FULL) == []
    assert any("IFCROOM" in p.message for p in check(_one(applies=(Entity("IFCROOM"),))))
    assert any("Nom" in p.message for p in check(_one(Attribute("Nom"))))


@pytest.fixture(scope="module")
def model():
    """Two telecom rooms, 9 and 5 square meters, in a model that is in millimeters."""
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc import to_ifc
    from ictdesign.spaces.floor import Floor, Layout, Space, rect

    lay = Layout(Floor("Level 1", rect(0, 0, 12000, 8000)))
    lay.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000)))
    lay.spaces.append(Space("telecommunications-room", "Closet", rect(9000, 0, 2000, 2500)))
    return to_ifc(lay, issued="2027-01-04")


def _run(model, ids):
    from ictdesign.ifc.ids_check import check_model

    return check_model(model, ids)


AREA = ("Qto_SpaceBaseQuantities", "NetFloorArea", "IFCAREAMEASURE")
HEIGHT = ("Qto_SpaceBaseQuantities", "Height", "IFCLENGTHMEASURE")


@pytest.mark.parametrize(
    ("asked", "failing"),
    [
        (Attribute("Name"), []),
        (Attribute("Name", "TR-1"), ["Closet"]),
        (Attribute("Name", Restriction(patterns=("TR-[0-9]+",))), ["Closet"]),
        (Attribute("Description"), ["TR-1", "Closet"]),
        (Property(*AREA, Restriction("xs:double", min_inclusive="9")), ["Closet"]),
        (Property(*AREA, Restriction("xs:double", min_exclusive="9")), ["TR-1", "Closet"]),
        (Property(*HEIGHT, "3"), []),  # in meters, though the model is in millimeters
        (Property(*HEIGHT, "3000"), ["TR-1", "Closet"]),
        (PartOf(Entity("IFCBUILDINGSTOREY")), []),
        (PartOf(Entity("IFCSYSTEM")), ["TR-1", "Closet"]),
        (Classification("Uniclass"), ["TR-1", "Closet"]),
        (Material(), ["TR-1", "Closet"]),
    ],
)
def test_a_model_is_checked(model, asked, failing):
    (found,) = _run(model, _one(asked)).results
    assert found.applicable == 2
    assert sorted(f.name for f in found.failures) == sorted(failing)


def test_whether_there_must_be_any(model):
    walls = (Entity("IFCWALL"),)
    status = {o: _run(model, _one(applies=walls, occurs=o)).results[0].status
              for o in ("required", "optional", "prohibited")}  # fmt: skip
    assert status == {"required": "fail", "optional": "nothing", "prohibited": "pass"}
    assert _run(model, _one(occurs="prohibited")).results[0].status == "fail"


def test_a_report_in_words_as_data_and_as_problems(model, tmp_path):
    model.write(str(tmp_path / "a.ifc"))
    report = _run(tmp_path / "a.ifc", _one(Attribute("Name", "TR-1")))
    assert not report.passes
    assert "FAIL  S: 1 of 2 elements" in report.text()
    assert "and 1 more" in report.text(limit=0)
    data = report.as_dict()
    assert (data["model"], data["specifications"][0]["failed"]) == ("a.ifc", 1)
    (problem,) = report.problems()
    assert "Closet" in problem.message
    assert problem.is_error


def test_what_fails_goes_out_as_issues(model):
    ids = Ids("Telecom", (
        Specification("Named", SPACES, (Attribute("Name", "TR-1"),), identifier="T-01"),
        Specification("Has walls", (Entity("IFCWALL"),)),
        Specification("Met", SPACES, (Attribute("Name"),)),
    ))  # fmt: skip
    report = _run(model, ids)
    back = loads_bcf(dumps_bcf(report.to_bcf("ana", "2027-01-04T09:00:00+00:00"))).topics
    named, walls = (next(t for t in back if t.title == n) for n in ("Named", "Has walls"))
    assert len(back) == 2
    (failure,) = report.results[0].failures
    assert [c.ifc_guid for c in named.viewpoints[0].selection] == [failure.id]
    assert "Closet" in named.description
    assert not walls.viewpoints
    # The next check gives the same issue, also when the specification was reworded.
    later = replace(ids, specifications=(replace(ids.specifications[0], name="Rooms are named"),))
    again = _run(model, later).to_bcf("bo", "2027-02-01T09:00:00+00:00").topics[0]
    assert again.guid == named.guid
