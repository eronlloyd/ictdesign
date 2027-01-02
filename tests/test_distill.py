"""Structured values in provisions, the provisions record, and the distillation checks and
review (#744)."""

import json
from dataclasses import replace

import pytest

from ictdesign import distill, provisions
from ictdesign.data import DataError
from ictdesign.distill import apply_review, read_source, review_csv, review_rows, verify
from ictdesign.provisions import (
    FORMAT,
    Value,
    check,
    document,
    documents,
    dumps,
    from_dict,
    loads,
    unit_of,
)
from ictdesign.spaces.clearances import working_space

# A sample standard written for these tests, in our own words: never a real document's text.
TEXT = """\
# 7 Rooms
## 7.1 Aisles
7.1.1 An aisle shall be not less than 1.2 m (4 ft) wide. Where the room has a raised floor
the minimum is 1.5 m (5 ft).
7.1.2 A row should not exceed 14 m (46 ft) in length.
7.1.3 A door may open 90-degree or more.
Table 7-1 Depth by class
Class | m | ft
I | 10.9 | 13.0
II | 1.2 | 4.0
Notes: 1. older rooms may keep 0.7 m (2.5 ft).
7.2 Power
7.2.1 Where the load exceeds 10 kW the room shall have two feeds.
"""

DRAFT = """
format = "ictdesign.provisions"
schema = 1

[document]
slug = "sample"
name = "A sample standard"
edition = "1"
source = "Written for the tests"

[[provision]]
point = "aisle"
clause = "7.1.1"
kind = "requirement"
summary = "Aisles wide enough, wider over a raised floor"
extracted_by = "agent"
source = "Sample 7.1.1"

[[provision.value]]
name = "width_mm"
op = ">="
value = 1200
when = "not raised_floor"
stated = "1.2 m (4 ft)"

[[provision.value]]
name = "width_mm"
op = ">="
value = 1500
when = "raised_floor"
stated = "1.5 m (5 ft)"

[[provision]]
point = "row"
clause = "7.1.2"
kind = "recommendation"
summary = "Rows kept short"
source = "Sample 7.1.2"

[[provision.value]]
name = "row_length_mm"
op = "<="
value = 14000
stated = "14 m (46 ft)"

[[provision]]
point = "door"
clause = "7.1.3"
kind = "permission"
summary = "Doors open at least a right angle"
source = "Sample 7.1.3"

[[provision.value]]
name = "door_opening_deg"
op = ">="
value = 90
stated = "90-degree"

[[provision]]
point = "depth"
clause = "Table 7-1"
kind = "requirement"
summary = "Depth by class"
source = "Sample Table 7-1"

[[provision.value]]
name = "depth_mm"
op = ">="
value = 1200
when = "class = 'II'"
stated = "1.2 m (4.0 ft)"

[[provision]]
point = "feeds"
clause = "7.2.1"
kind = "requirement"
summary = "Two feeds for a heavy load"
applies_when = "load_kw > 10"
source = "Sample 7.2.1"

[[provision.value]]
name = "load_kw"
op = ">"
value = 10
role = "threshold"
stated = "10 kW"
"""


@pytest.fixture
def doc():
    return loads(DRAFT)


@pytest.fixture
def src():
    return read_source(TEXT)


def kinds(problems):
    return sorted(p.kind for p in problems)


def with_value(doc, point, i, **changes):
    p = doc[point]
    vals = list(p.values)
    vals[i] = replace(vals[i], **changes)
    return replace(doc, provisions=tuple(replace(q, values=tuple(vals)) if q is p else q
                                         for q in doc.provisions))  # fmt: skip


# The format


def test_values_read_with_their_fields(doc):
    v = doc["aisle"].values[1]
    assert (v.name, v.op, v.value, v.when, v.unit, v.status) == (
        "width_mm",
        ">=",
        1500,
        "raised_floor",
        "mm",
        "proposed",
    )
    assert doc["aisle"].extracted_by == "agent"
    assert doc["feeds"].values[0].role == "threshold"


def test_unit_of():
    assert unit_of("depth_mm") == "mm"
    assert unit_of("load_kg_per_m2") == "kg_per_m2"
    assert unit_of("opening_deg") == "deg"
    assert unit_of("depth") == unit_of("mm") == ""


def test_bad_value_rows_list_every_fault():
    bad = DRAFT.replace('name = "row_length_mm"', 'name = "row_length"').replace(
        'op = "<="', 'op = "=<"').replace('value = 90', 'value = "90 +"')  # fmt: skip
    bad += '\nstatus = "validated"\n'
    with pytest.raises(DataError) as e:
        loads(bad)
    msg = str(e.value)
    for part in ("ends in no unit", "op is one of", "value can't be read",
                 "validated but doesn't say by whom"):  # fmt: skip
        assert part in msg


def test_header_is_checked():
    with pytest.raises(DataError, match="not a provisions file"):
        loads(DRAFT.replace('format = "ictdesign.provisions"', 'format = "ictdesign.rack"'))
    with pytest.raises(DataError, match="schema 2"):
        loads(DRAFT.replace("schema = 1", "schema = 2"))
    # a file without a header still reads, as schema 1
    assert loads(DRAFT.replace('format = "ictdesign.provisions"\nschema = 1\n', "")) == loads(DRAFT)


@pytest.mark.parametrize("slug", documents())
def test_library_documents_round_trip(slug):
    d = document(slug)
    data = d.to_dict()
    assert (data["format"], data["schema"]) == (FORMAT, 1)
    assert from_dict(json.loads(json.dumps(data))) == d
    assert loads(dumps(d)) == d


def test_limit_picks_the_row_that_applies(doc):
    assert doc.limit("aisle", "width_mm", {"raised_floor": True}).value == 1500
    assert doc.limit("aisle", "width_mm", {"raised_floor": False}).value == 1200
    with pytest.raises(DataError, match="but none"):
        doc.limit("depth", "depth_mm", {"class": "I"})
    with pytest.raises(DataError, match="but none"):  # a threshold is never a limit
        doc.limit("feeds", "load_kw", {})


def test_overlapping_rows_are_refused(doc):
    with pytest.raises(DataError, match="but none"):
        doc.limit("aisle", "width_mm", {})  # the context lacks the field both rows test
    with pytest.raises(DataError, match="but 2"):
        with_value(doc, "aisle", 0, when="").limit("aisle", "width_mm", {"raised_floor": True})
    assert len(doc.values("aisle", "width_mm")) == 2


def test_expressions_and_meets():
    v = Value("width_mm", ">=", "max(762, equipment_width_mm)")
    assert v.limit({"equipment_width_mm": 900}) == 900
    assert v.limit({}) is None  # the field it needs is unknown
    assert v.meets(800, {"equipment_width_mm": 700}) is True
    assert v.meets(800, {"equipment_width_mm": 900}) is False
    assert v.meets(None, {"equipment_width_mm": 900}) is None
    assert Value("length_mm", "<=", 14000).meets(14000) is True


# Checking by machine


def test_source_splits_at_designations(src):
    # "# 7 Rooms" is a heading text, not a designation: a bare number could be a list item
    assert src.clauses() == ["", "7.1", "7.1.1", "7.1.2", "7.1.3", "Table 7-1", "7.2", "7.2.1"]
    assert "14 m" in src.text("7.1")
    assert "14 m" not in src.text("7.1.1")
    assert not src.has("7.1.4")


def test_a_clean_draft_leaves_only_what_it_left_out(doc, src):
    found = verify(doc, src)
    assert kinds(found) == ["unclaimed"]
    assert "“0.7 m”" in found[0].message  # the note's value, which no row states


def test_two_units_that_disagree_are_flagged(doc, src):
    bad = with_value(doc, "depth", 0, stated="0.7 m (2.5 ft)", value=700, when="old")
    assert "dual" in kinds(verify(bad, src))


@pytest.mark.parametrize(("changes", "kind"), [
    ({"value": 12000}, "conversion"),  # a typo in the value
    ({"value": 47.2}, "conversion"),  # the value in inches, named mm
    ({"value": 1300, "stated": "1.3 m (4 ft)"}, "stated"),  # both wrong
    ({"clause": "7.9"}, "clause"),
    ({"stated": "1.2 m2"}, "unit"),
    ({"op": "<="}, "op"),
])  # fmt: skip
def test_seeded_errors_are_caught(doc, src, changes, kind):
    base = {p.message for p in verify(doc, src)}
    new = [p for p in verify(with_value(doc, "aisle", 0, **changes), src)
           if p.message not in base]  # fmt: skip
    assert kind in kinds(new)


def test_a_footnote_marker_glued_to_a_number_is_flagged(doc, src):
    bad = with_value(doc, "depth", 0, stated="0.9 m (3.0 ft)", value=900)
    assert "footnote" in kinds(verify(bad, src))


def test_a_quoted_summary_is_flagged(doc, src):
    p = doc["row"]
    bad = replace(doc, provisions=tuple(
        replace(q, summary="A row should not exceed 14 m in length") if q is p else q
        for q in doc.provisions))  # fmt: skip
    assert "quote" in kinds(verify(bad, src, quote_words=6))
    assert "quote" not in kinds(verify(doc, src, quote_words=6))


def test_a_kind_the_verbs_dont_bear_is_flagged(doc, src):
    p = doc["row"]
    bad = replace(doc, provisions=tuple(replace(q, kind="requirement") if q is p else q
                                        for q in doc.provisions))  # fmt: skip
    assert "kind" in kinds(verify(bad, src))


def test_a_threshold_must_be_in_applies_when(doc, src):
    bad = with_value(doc, "feeds", 0, value=20, stated="20 kW")
    assert "threshold" in kinds(verify(bad, src))


def test_a_left_out_value_shows_as_unclaimed(doc, src):
    p = doc["aisle"]
    bad = replace(doc, provisions=tuple(replace(q, values=q.values[:1]) if q is p else q
                                        for q in doc.provisions))  # fmt: skip
    assert any("1.5 m" in x.message for x in verify(bad, src) if x.kind == "unclaimed")


def test_uncited_lists_each_clause_no_row_cites(doc):
    src = read_source("""\
The owner shall approve every change.
# 7 Rooms
## 7.1 Aisles
7.1.1 An aisle shall be wide.
7.1.1(a) Doors must
open outward.
7.1.4 A door may not
open into an aisle.
**7.2** Power
7.2.5 Two feeds are required.
7.2.2 Provide a label at each panel.
7.2.3 A panel should face the door, and shall be locked.
Table 7-9 Sizes
Class | m
7.1.1 An aisle shall be lit.
""")
    assert distill.uncited(doc, src) == {
        "": "shall", "7.1.1(a)": "must", "7.1.4": "may not", "7.2.5": "are required", "7.2.2": "",
        "7.2.3": "should", "Table 7-9": "", "7.1.1#2": "shall"}  # fmt: skip


def test_a_clause_only_a_value_cites_is_cited(doc, src):
    assert "Table 7-1" not in distill.uncited(doc, src)


def test_stated_mm():
    assert [round(x) for x, _, _ in distill.stated_mm("762 mm (30 in.)")] == [762, 762]
    assert distill.stated_mm("90-degree") == [(90.0, "angle", "degree")]
    assert distill.stated_mm("$600\\ mm^2$")[0][1] == "area"


# Review


def test_review_sheet_has_a_line_per_value(doc):
    rows = review_rows(doc)
    assert len(rows) == 6
    assert rows[0]["extracted_by"] == "agent"  # from the provision when the value has none
    assert review_csv(doc).count("\n") == 7


def test_apply_review_counts_and_writes_back(doc):
    lines = review_csv(doc).splitlines()
    filled = [lines[0]]
    for i, line in enumerate(lines[1:]):
        cells = line.split(",")
        cells[9] = "ok" if i != 2 else "wrong"
        if i == 2:
            cells[10], cells[11] = "value", "15000"
        filled.append(",".join(cells))
    filled.append("sample:1/aisle,depth_mm,,,,7.1.1,,,,missing,,,a value the draft missed")
    r = apply_review(doc, "\n".join(filled) + "\n", reviewer="Reviewer")
    assert (r.right, r.wrong, r.missing) == (5, 1, 1)
    assert r.errors == {"value": 1}
    assert round(r.error_rate, 3) == round(2 / 7, 3)
    row = r.document["row"].values[0]
    assert (row.value, row.status, row.validated_by) == (15000.0, "validated", "Reviewer")
    assert all(v.status == "validated" for p in r.document for v in p.values)
    assert loads(dumps(r.document)) == r.document
    assert "error rate 29%" in str(r)


def test_apply_review_refuses_a_bad_verdict(doc):
    sheet = review_csv(doc).replace(",agent,,", ",agent,maybe,", 1)
    with pytest.raises(DataError, match="ok, wrong or missing"):
        apply_review(doc, sheet, reviewer="R")


# The sample distilled with the process: 29 CFR 1910.303(g)


def test_osha_sample_is_clean_and_proposed():
    d = document("osha-1910-303")
    assert check(d) == []
    values = [v for p in d for v in p.values]
    assert len(values) == 21
    assert all(v.status == "proposed" and v.extracted_by == "agent" for v in values)


@pytest.mark.parametrize(("volts", "condition", "built", "want"), [
    (120, "A", "2020-01-01", 900), (120, "C", "1975-01-01", 900),
    (120, "B", "1975-01-01", 700), (277, "B", "2020-01-01", 1000),
    (277, "C", "2020-01-01", 1200), (277, "A", "1980-01-01", 700),
])  # fmt: skip
def test_osha_depth_by_voltage_condition_and_date(volts, condition, built, want):
    ctx = {"voltage_to_ground_v": volts, "condition": condition, "built": built}
    assert document("osha-1910-303").limit("working-space/depth", "depth_mm", ctx).value == want


def test_osha_values_agree_with_the_nec_rows_where_both_give_one():
    """A cross-check against an independent source: the library's NEC 110.26 working space
    rows. Depth and width agree; NEC states headroom as 2.0 m where OSHA states 1.98 m."""
    d = document("osha-1910-303")
    for volts in (120, 277):
        for n, cond in ((1, "A"), (2, "B"), (3, "C")):
            ctx = {"voltage_to_ground_v": volts, "condition": cond, "built": "2020-01-01"}
            assert d.limit("working-space/depth", "depth_mm", ctx).value == (
                working_space(volts, n).front_mm
            )
        assert (
            d.limit("working-space/width", "width_mm").limit({"equipment_width_mm": 0})
            == working_space(volts).width_mm
        )
    head = d.limit("working-space/height", "headroom_mm", {"built": "2020-01-01"})
    assert head.limit({"equipment_height_mm": 0}) == 1980 != working_space(120).height_mm


# Repeated clause numbers

TWICE = """
5.1 Aisles
5.1.1 An aisle shall be at least 1.3 m wide.
5.1.2 A row should not exceed 11 m.
5.1.1 A ramp shall be at least 1.9 m wide.
5.1.1.1 Its landing shall be at least 2.1 m long.
Table 5-1 Clear depth
A 0.7 m
Table 5-1 (continued)
B 0.8 m
"""


def _ramp(clause, stated="1.9 m", value=1900):
    return loads(f"""
[document]
slug = "sample"
name = "A sample standard"
edition = "1"
source = "test"

[[provision]]
point = "ramp"
clause = "{clause}"
page = "12"
kind = "requirement"
summary = "Ramps wide enough"
source = "test"

[[provision.value]]
name = "width_mm"
op = ">="
value = {value}
stated = "{stated}"
""")


def test_a_repeated_clause_is_kept_apart():
    src = read_source(TWICE)
    assert src.repeated() == ["5.1.1", "Table 5-1"]
    assert "1.3 m" in src.text("5.1.1") and "1.9 m" not in src.text("5.1.1")
    assert src.text("5.1.1") == src.text("5.1.1#1")
    # each holds the sub-clauses that follow it, up to the next one of its number
    assert "2.1 m" in src.text("5.1.1#2") and "2.1 m" not in src.text("5.1.1")
    assert src.text("5.1.1#3") == "" and not src.has("5.1.1#3")
    assert "0.8 m" in src.text("Table 5-1#2") and "0.8 m" not in src.text("Table 5-1")
    assert all(x in src.text("5.1") for x in ("1.3 m", "1.9 m", "2.1 m"))


def test_a_third_repeat_counts_on():
    src = read_source("5.1 One\n5.1 Two\n5.1 Three")
    assert src.clauses() == ["5.1", "5.1#2", "5.1#3"]
    assert src.repeated() == ["5.1"]


def test_verify_asks_which_of_a_repeated_clause():
    src = read_source(TWICE)
    kinds = [p.kind for p in verify(_ramp("5.1.1"), src)]
    assert "repeated" in kinds and "stated" in kinds  # 1.9 m is in the other one
    assert verify(_ramp("5.1.1#2"), src) == []
    assert [p.kind for p in verify(_ramp("5.1.1#1", "1.3 m", 1300), src)] == []


def test_the_review_sheet_gives_the_page():
    assert review_rows(_ramp("5.1.1#2"))[0]["page"] == "12"


# Drafting without the text, and releasing


def test_verify_without_the_text_checks_the_rows_themselves():
    assert verify(_ramp("5.1.1")) == []
    [p] = verify(_ramp("5.1.1", value=190))
    assert (p.kind, p.severity) == ("conversion", "error")
    assert [p.kind for p in verify(_ramp("5.1.1", "1.9 kg"))] == ["unit"]
    assert [p.kind for p in verify(_ramp("5.1.1", "1.9 m (9 ft)"))] == ["dual"]
    assert [p.kind for p in verify(_ramp("5.1.1", ""))] == ["stated"]
    assert verify(_ramp("5.1.1", "1.9 m (6 ft 3 in)")) == []


def test_feet_and_inches_together_are_one_length():
    assert distill.stated_value("width_mm", "4 ft 3 in") == 1295.4
    assert distill.stated_value("width_mm", "4 feet, 3 in") == 1219.2  # a list, not one length
    assert [round(n) for n, _, _ in distill.stated_mm("1.3 m (4 ft 3 in)")] == [1300, 1295]
    assert len(distill.stated_mm("3 ft (36 in)")) == 2


@pytest.mark.parametrize(
    ("name", "stated", "value"),
    [("width_mm", "1.9 m (6 ft)", 1900), ("width_mm", "30 in", 762), ("load_kg", "10 lb", 4.535924),
     ("area_m2", "2,000 mm2", 0.002), ("temp_c", "27 °C", 27), ("temp_c", "80 °F", None),
     ("width_mm", "5 kg", None), ("width", "5 m", None), ("width_mm", "", None),
     ("slope_pct", "8 %", 8), ("load_kg_per_m2", "5 kg", None)],
)  # fmt: skip
def test_a_value_is_worked_out_from_what_is_stated(name, stated, value):
    assert distill.stated_value(name, stated) == value


def _reviewed(d):
    return replace(d, provisions=tuple(
        replace(p, status="validated", validated_by="R",
                values=tuple(replace(v, status="validated", validated_by="R") for v in p.values))
        for p in d))  # fmt: skip


def test_a_release_needs_every_row_reviewed_and_right():
    d = _ramp("5.1.1")
    assert [p.kind for p in distill.unready(d)] == ["review"]
    with pytest.raises(DataError, match="not reviewed yet"):
        distill.release(d)
    assert [p.kind for p in distill.unready(_reviewed(_ramp("pending")))] == ["clause"]
    assert [p.kind for p in distill.unready(_reviewed(_ramp("5.1.1", value=19)))] == ["conversion"]
    assert [p.kind for p in distill.unready(replace(d, provisions=()))] == ["empty"]


def test_releases_count_up_and_need_a_change():
    d = _reviewed(_ramp("5.1.1"))
    first = distill.release(d)
    assert first.release == 1 and first.provisions == d.provisions
    with pytest.raises(DataError, match="Nothing has changed"):
        distill.release(d, first)
    fixed = _reviewed(_ramp("5.1.1", "2.0 m", 2000))
    assert distill.release(fixed, first).release == 2
    with pytest.raises(DataError, match="not an earlier release"):
        distill.release(replace(fixed, edition="2"), first)


# --- cases and what was not checked --------------------------------------------------------------


def _rows(*rows):
    doc = provisions.loads("""
[document]
slug = "inv"
name = "An invented standard"
edition = "1"
source = "Written for this test"

[[provision]]
point = "x"
kind = "requirement"
summary = "x"
source = "x"
""")
    made = tuple(
        provisions.Provision("inv", "1", kind="requirement", source="s", **row) for row in rows
    )
    return replace(doc, provisions=made)


WIDTH = (provisions.Value("width_mm", ">=", 1200, status="validated", validated_by="A"),)
DONE = {"status": "validated", "validated_by": "A", "clause": "4.1"}


def test_a_case_that_disagrees_holds_a_release_back():
    good = provisions.Case({"width_mm": 1200}, "met", "at the limit")
    row = {"point": "aisle", "summary": "Aisles", "values": WIDTH, **DONE}
    assert distill.unready(_rows(row | {"cases": (good,)})) == []
    bad = provisions.Case({"width_mm": 1100}, "met")
    [left] = distill.unready(_rows(row | {"cases": (good, bad)}))
    assert left.kind == "case"
    assert "case 2: expected met, but got missed: width_mm is 1100" in left.message


def test_untried_names_the_kinds_of_case_a_row_lacks():
    row = {"point": "aisle", "summary": "Aisles", "values": WIDTH}
    assert distill.untried(_rows(row)) == {"aisle": ("met", "missed", "at the limit")}
    cases = tuple(
        provisions.Case(g, e)
        for g, e in (
            ({"a": 3, "width_mm": 1200}, "met"),
            ({"a": 3, "width_mm": 9}, "missed"),
            ({"a": 1, "width_mm": 9}, "met"),  # comes out not applicable, so it doesn't count
        )
    )
    row |= {"applies_when": "a > 2", "cases": cases}
    assert distill.untried(_rows(row)) == {"aisle": ("not applicable",)}


def test_unchecked_gives_a_reason_for_each_row():
    doc = _rows(
        {"point": "a", "summary": "a", "values": WIDTH, **DONE},
        {"point": "b", "summary": "b", "clause_type": "judgment", **DONE},
        {"point": "c", "summary": "c", "clause_type": "outside-design", **DONE},
        {"point": "d", "summary": "d", "clause_type": "needs-data", "note": "Slope", **DONE},
        {"point": "e", "summary": "e", "clause_type": "not-a-rule", **DONE},
        {"point": "f", "summary": "f", "check": "manual", "coverage": "covered", **DONE},
        {"point": "g", "summary": "g", "check": "manual", "coverage": "partial", **DONE},
        {"point": "h", "summary": "h", "check": "manual", "coverage": "covered",
         "exceptions": "Small rooms"},
    )  # fmt: skip
    found = [(u.point, u.group) for u in distill.unchecked(doc)]
    assert found == [("a", "check"), ("g", "part"), ("h", "part"), ("d", "input"),
                     ("b", "engineer"), ("c", "outside"), ("h", "review")]  # fmt: skip
    lines = distill.unchecked_csv(doc).splitlines()
    assert lines[0] == "group,id,clause,page,kind,summary,why"
    assert lines[4].endswith("inv:1/d,4.1,,requirement,d,Slope")


@pytest.mark.parametrize("slug", provisions.documents())
def test_the_librarys_own_cases_come_out_as_expected(slug):
    assert [t.says for t in distill.try_cases(provisions.document(slug)) if not t.ok] == []


def test_the_osha_width_row_has_every_kind_of_case():
    assert "working-space/width" not in distill.untried(provisions.document("osha-1910-303"))
