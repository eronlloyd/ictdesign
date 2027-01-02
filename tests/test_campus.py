"""The rules of a campus's outside plant (spaces.campus, #763)."""

import copy
import json

import pytest

from ictdesign import serialize
from ictdesign.draw import legibility
from ictdesign.spaces import campus
from ictdesign.spaces.campus import Campus, CampusError, check, laterals
from ictdesign.spaces.site import SiteError, SiteYard
from ictdesign.spaces.site_plan import site_plan


def _record() -> dict:
    return json.loads(campus.example_text())


def _named(rows: list[dict], name: str) -> dict:
    return next(r for r in rows if r["name"] == name)


def _move_duct(rec: dict, name: str, points: list) -> None:
    _named(rec["ducts"], name)["points"] = points


def _move_vault(rec: dict, name: str, x_mm: float, y_mm: float) -> None:
    _named(rec["vaults"], name).update(x_mm=x_mm, y_mm=y_mm)


def _kinds(rec: dict, **limits) -> list[tuple[str, tuple[str, ...]]]:
    return [(p.kind, p.refs) for p in check(Campus.from_dict(rec).site(), **limits)]


def test_the_example_campus_passes_every_check():
    site = campus.example().site()
    assert site.check() == []
    d = site_plan(site)
    assert [*legibility.check(d), *legibility.check_marks(d), *legibility.check_layers(d)] == []


def test_a_campus_has_three_zero_vaults():
    rec = _record()
    rec["zero_vaults"] = ["ZV-1", "ZV-2"]
    assert _kinds(rec) == [("zero-vaults", ("ZV-1", "ZV-2"))]
    assert _kinds(rec, zero_vaults=2) == []
    rec["zero_vaults"] = []
    [p] = check(Campus.from_dict(rec).site())
    assert p.severity == "warning" and "no zero vaults" in p.message


@pytest.mark.parametrize(("y_mm", "ok"), [(-8_000, True), (-30_000, False), (5_000, False)])
def test_a_zero_vault_stands_in_a_street(y_mm, ok):
    # North Rd runs along y = -12 m; -30 m is past its right of way, and 5 m is on the campus.
    rec = _record()
    _move_vault(rec, "ZV-1", 350_000, y_mm)
    _move_duct(rec, "Z-1", [[350_000, y_mm], [350_000, 50_000]])
    assert _kinds(rec) == ([] if ok else [("zero-vault-place", ("ZV-1",))])


def test_a_zero_vault_and_its_ducts_may_lie_past_the_boundary():
    rec = _record()
    assert "boundary" not in {p.kind for p in Campus.from_dict(rec).site().check()}
    rec["zero_vaults"].remove("ZV-3")
    outside = {p.refs for p in Campus.from_dict(rec).site().check() if p.kind == "boundary"}
    assert outside == {("ZV-3",), ("Z-3",)}


@pytest.mark.parametrize(("gap_mm", "ok"), [(19_999, False), (20_000, True), (20_001, True)])
def test_laterals_stay_apart_over_their_whole_length(gap_mm, ok):
    # L-2 keeps its entrance 34 m from L-1's and dips toward it halfway.
    rec = _record()
    y = 138_000 + gap_mm
    _move_duct(rec, "L-2", [[120_000, 172_000], [90_000, y], [80_000, y], [50_000, 172_000]])
    assert _kinds(rec) == ([] if ok else [("lateral-spacing", ("L-1", "L-2"))])


def test_two_laterals_from_one_vault_are_one_way_in():
    rec = _record()
    _named(rec["ducts"], "L-2")["b"] = "MH-17"
    _move_duct(rec, "L-2", [[120_000, 172_000], [50_000, 138_000]])
    assert ("lateral-shared", ("L-1", "L-2")) in _kinds(rec)


def test_a_building_has_two_laterals():
    rec = _record()
    rec["ducts"] = [d for d in rec["ducts"] if d["name"] not in ("L-2", "L-3", "L-4")]
    assert _kinds(rec) == [("lateral-count", ("DC-1",))]
    assert _kinds(rec, laterals_each=1) == []


def test_a_lateral_runs_through_the_vaults_that_only_pass_it_on():
    rec = _record()
    rec["vaults"].append({"name": "MH-20", "x_mm": 80_000, "y_mm": 138_000})
    _named(rec["ducts"], "L-1").update(b="MH-20", points=[[120_000, 138_000], [80_000, 138_000]])
    rec["ducts"].append({"name": "L-1B", "a": "MH-17", "b": "MH-20",
                         "points": [[50_000, 138_000], [80_000, 138_000]]})  # fmt: skip
    site = Campus.from_dict(rec).site()
    first = laterals(site, "DC-1")[0]
    assert (first.route, first.vault) == (("L-1", "L-1B"), "MH-17")
    assert first.points == ((120_000, 138_000), (80_000, 138_000), (50_000, 138_000))
    assert check(site) == []
    with pytest.raises(CampusError, match="DC-9"):
        laterals(site, "DC-9")


def test_entrances_keep_to_two_sides_and_off_the_yards_side():
    # DC-1's yard is north of it and its tanks are east: bring L-4 in from the north.
    rec = _record()
    _named(rec["ducts"], "L-4")["b"] = "MH-2"
    _move_duct(rec, "L-4", [[299_000, 120_000], [299_000, 50_000], [200_000, 50_000]])
    found = _kinds(rec)
    assert ("entrance-sides", ("DC-1",)) in found
    assert ("entrance-yard", ("L-4", "DC-1 yard")) in found


@pytest.mark.parametrize(("gap_mm", "ok"), [(1_499, False), (1_500, True), (0, False)])
def test_ducts_keep_clear_of_a_whole_yard(gap_mm, ok):
    rec = _record()
    y = 331_000 + gap_mm  # south of DC-2's yard
    _move_duct(rec, "R-9", [[650_000, 380_000], [560_000, y], [540_000, y], [470_000, 380_000]])
    assert _kinds(rec) == ([] if ok else [("yard-clearance", ("R-9", "DC-2 yard"))])


def test_a_duct_between_two_pads_still_runs_under_the_yard():
    rec = _record()
    _move_duct(rec, "R-9", [[650_000, 380_000], [510_000, 325_000], [470_000, 380_000]])
    [p] = check(Campus.from_dict(rec).site())
    assert p.kind == "yard-clearance" and "runs under DC-2 yard" in p.message


def test_the_two_ways_round_a_ring_share_no_duct():
    rec = _record()
    _named(rec["cables"], "RING-E")["path"].append("R-10")
    assert _kinds(rec) == [("ring-shared", ("RING-E", "RING-W"))]


def test_a_campus_reads_back_as_it_was_written():
    c = campus.example()
    assert serialize.loads(serialize.dumps(c)) == c


@pytest.mark.parametrize(("key", "value", "words"), [
    ("zero_vaults", ["ZV-9"], "no zero vault 'ZV-9'"),
    ("rings", [["RING-E", "RING-X"]], "no ring cable 'RING-X'"),
])  # fmt: skip
def test_a_name_that_is_not_on_the_campus_is_refused(key, value, words):
    rec = copy.deepcopy(_record())
    rec[key] = value
    with pytest.raises(CampusError, match=words):
        Campus.from_dict(rec).site()


def test_a_yard_has_a_known_kind_and_an_area():
    with pytest.raises(SiteError, match="generator-yard, tank-farm"):
        SiteYard("garden", "G", ((0, 0), (1, 0), (1, 1)))
    with pytest.raises(SiteError, match="three points"):
        SiteYard("tank-farm", "T", ((0, 0), (1, 0)))


def test_the_plan_draws_yards_and_streets():
    d = site_plan(campus.example().site())
    words = {getattr(t, "text", "") for t in d.items}
    assert {"DC-1 yard", "North Rd"} <= words
    assert {"spaces/yards", "spaces/streets"} <= {d.layer_of(x) for x in d.items}
