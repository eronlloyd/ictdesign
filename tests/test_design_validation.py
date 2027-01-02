"""One validation of a whole design: checks and checklists together, and nothing passed that isn't
known."""

import csv
import io
import json
from dataclasses import replace

import pytest

from ictdesign import package, provisions, serialize, versions
from ictdesign.audit import AuditError
from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.design import Design, add_rack
from ictdesign.design_validation import OUTCOMES, ValidationError, validate
from ictdesign.spaces import placing
from ictdesign.spaces.bonding import Bond, Busbar
from ictdesign.spaces.floor import Floor, Layout, PlacedRack, Space, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.review import review

HEAD = """
[document]
slug = "owner"
name = "Owner's standard"
edition = "2026"
authority = "owner"
source = "Owner's standard"
"""


def rule(point: str, check: str, kind: str = "requirement", more: str = "") -> str:
    return (f'''
[[provision]]
point = "{point}"
kind = "{kind}"
summary = "Rule {point}"
check = "{check}"
source = "Section 1"
{more}
''')  # fmt: skip


def floor(busbar: bool = True) -> Layout:
    layout = Layout(Floor("L1", rect(0, 0, 9000, 6000)))
    layout.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 4000, 3000)))
    cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A1")
    layout.racks.append(PlacedRack(cabinet, x_mm=1000, y_mm=1000))
    if busbar:
        layout.bonding.append(Busbar("SBB-1", 3800, 200, role="SBB"))
        layout.bonding.append(Bond("B-1", "rbc", "SBB-1", "A1"))
    return layout


def run(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    return main(["validate", *argv], out, err, io.StringIO(stdin)), out.getvalue(), err.getvalue()


@pytest.fixture
def saved(tmp_path):
    path = tmp_path / "l1.ict"
    package.save(package.package("L1", floor()), path)
    return str(path)


def test_something_missing_fails_though_its_check_had_nothing_to_look_at():
    layout = floor(busbar=False)
    assert "bonding" in {s.name for s in review(layout).skipped}
    (error,) = validate(layout).errors
    assert error.rule == "telecom-room:2026/tr/busbar"
    assert error.where == ("TR-1",) and "not TR-1" in error.message
    assert validate(floor()).ok


def test_a_layouts_own_problem_names_its_parts_by_key():
    layout = floor()
    cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A2")
    layout.racks.append(PlacedRack(cabinet, x_mm=1300, y_mm=1000))  # 300 mm into A1
    (overlap,) = [r for r in validate(layout).errors if r.kind == "overlap"]
    assert overlap.where == ("rack:A1", "rack:A2")


def test_every_problem_of_the_review_is_a_result():
    layout = floor()
    layout.racks[0] = replace(layout.racks[0], x_mm=8900)  # off the edge of the floor
    found = validate(layout)
    told = {(r.kind, r.message, r.severity) for r in found.results}
    problems = review(layout).problems
    assert problems
    assert {(p.kind, p.message, p.severity) for p in problems} <= told
    assert not found.ok


def test_each_result_has_one_outcome_and_only_a_failure_has_a_severity():
    found = validate(floor())
    assert {r.outcome for r in found.results} <= set(OUTCOMES)
    assert all(bool(r.severity) == (r.outcome == "failed") for r in found.results)
    assert sum(found.count().values()) == len(found.results)


def test_a_check_that_needs_more_than_the_layout_is_not_run_rather_than_not_applicable():
    by_rule = {r.rule: r for r in validate(floor()).results}
    assert by_rule["deliveries"].outcome == "not-run"
    assert "check_equipment" in by_rule["deliveries"].message
    assert by_rule["outlets"].outcome == "not-applicable"


@pytest.mark.parametrize(("check", "kind", "outcome", "severity"), [
    ("audit: count rack per telecommunications-room >= 1", "requirement", "passed", ""),
    ("audit: count rack per telecommunications-room >= 2", "requirement", "failed", "error"),
    ("audit: count rack per telecommunications-room >= 2", "recommendation", "failed", "warning"),
    ("audit: count busbar per entrance-room >= 1", "requirement", "not-applicable", ""),
    ("audit: every sheet has legend", "requirement", "not-known", ""),
    ("manual", "requirement", "not-known", ""),
])  # fmt: skip
def test_an_owners_rule(check, kind, outcome, severity):
    rules = provisions.loads(HEAD + rule("one", check, kind))
    (found,) = [r for r in validate(floor(), rules=[rules]).results if r.rule == "owner:2026/one"]
    assert (found.outcome, found.severity, found.source) == (outcome, severity, "Section 1")


def test_a_rule_applies_by_what_the_design_is():
    text = rule("one", "audit: count rack >= 5", more="applies_when = \"use = 'hospital'\"")
    rules = [provisions.loads(HEAD + text)]
    assert validate(floor(), rules=rules).ok
    assert not validate(floor(), rules=rules, context={"use": "hospital"}).ok


def test_a_package_is_validated_record_by_record():
    room = placing.from_text("""
        room TR-1, 12 ft x 10 ft
        rack R1, generic-2-post-45u, facing south
          rear 24 in from north wall
          left 30 in from west wall
        """)
    racks = add_rack(Design("TR-1"), "R2", "generic-2-post-45u")
    p = versions.save(package.package("TR-1", room, racks), "First", date="2026-12-30")
    found = validate(p)
    assert {r.rule for r in found.results} == {"room", "design", "package"}
    assert "rack-not-in-room" in {r.kind for r in found.errors}
    assert found.unchecked == ()  # a saved version isn't part of the design as it is
    assert found.name == "TR-1"


def test_what_no_rule_reads_is_named_and_never_passes_alone():
    kind = rack_type("generic-4-post-42u")
    with pytest.raises(ValidationError, match="nothing here to validate"):
        validate(kind)
    p = package.package("Both", floor(), kind)
    (path,) = validate(p).unchecked
    assert "rack-type" in path and path in str(validate(p))


def test_rules_with_no_layout_to_run_on_are_refused():
    rules = [provisions.loads(HEAD + rule("one", "audit: count rack >= 1"))]
    with pytest.raises(ValidationError, match="need a floor layout"):
        validate(add_rack(Design(), "R1", "generic-4-post-42u"), rules=rules)


def test_a_test_that_cannot_be_read_stops_it():
    rules = [provisions.loads(HEAD + rule("one", "audit: racks are nice"))]
    with pytest.raises(AuditError, match="is not an audit test"):
        validate(floor(), rules=rules)


def test_the_command_passes_and_fails_by_exit_code(saved, tmp_path):
    code, out, _ = run(saved)
    assert code == PASS and out.startswith("L1: 0 errors, ")
    broken = tmp_path / "broken.json"
    serialize.save(floor(busbar=False), broken)
    code, out, _ = run(str(broken))
    assert code == FAIL and "tr/busbar" in out
    assert run("-", stdin=broken.read_text())[0] == FAIL


def test_not_known_fails_only_when_strict(saved, tmp_path):
    rules = tmp_path / "owner.toml"
    rules.write_text(HEAD + rule("one", "manual"), encoding="utf-8")
    code, out, _ = run(saved, "--rules", str(rules))
    assert code == PASS and "1 not known" in out.splitlines()[0]
    assert run(saved, "--rules", str(rules), "--strict")[0] == FAIL
    assert run(saved, "--strict")[0] == PASS


def test_json_and_csv_hold_every_result(saved, tmp_path):
    where = tmp_path / "out.csv"
    code, out, _ = run(saved, "--json", "--csv", str(where))
    data = json.loads(out)
    rows = list(csv.DictReader(io.StringIO(where.read_text(encoding="utf-8"))))
    assert code == PASS and data["ok"] is True
    assert [r["rule"] for r in rows] == [r["rule"] for r in data["results"]]
    assert run(saved, "--csv", "-")[1] == where.read_text(encoding="utf-8")


@pytest.mark.parametrize("argv", [
    ("nowhere.ict",), ("nowhere.json",), ("SAVED", "--rules", "nowhere.toml"),
    ("SAVED", "--rules", "BAD"),
])  # fmt: skip
def test_bad_input_is_a_usage_error(argv, saved, tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text("not = [toml", encoding="utf-8")
    code, _, err = run(*({"SAVED": saved, "BAD": str(bad)}.get(a, a) for a in argv))
    assert code == USAGE and err.startswith("ictutils validate: error: ")
