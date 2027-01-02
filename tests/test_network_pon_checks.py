import pytest

from ictdesign.network import pon
from ictdesign.network.pon import Odn, PonError, check
from ictdesign.network.pon.checks import KINDS, Problem
from ictdesign.precision import fmt
from ictdesign.problems import Problem as BaseProblem
from ictdesign.problems import as_dict, errors, warnings


def kinds(found):
    return sorted({p.kind for p in found})


def test_clean_odn_passes():
    odn = pon.cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)
    assert check(odn, pon_class="gpon-b-plus") == []
    assert check(odn.graph, pon_class="gpon-b-plus") == []


def test_every_problem_is_the_shared_type_with_a_known_kind():
    odn = pon.cascaded([4, 8], 26000, distribution_m=[800], drop_m=50)
    found = check(odn, pon_class="gpon-b-plus", services=["gpon", "xgs-pon"])
    assert found
    for p in found:
        assert isinstance(p, Problem) and isinstance(p, BaseProblem)
        assert p.kind in KINDS
        assert as_dict(p)["kind"] == p.kind
    assert kinds(found) == ["loss", "reach", "sensitivity", "wavelengths"]


def test_loss_matches_the_budget_by_hand():
    # 26 km feeder: the budget's own maximum loss is over 28 dB, so each ONT is a "loss" error.
    odn = pon.cascaded([4, 8], 26000, distribution_m=[800], drop_m=50)
    b = pon.ont_budgets(odn.graph, pon_class="gpon-b-plus", write=False)["ont-1"]
    [p] = [p for p in check(odn, pon_class="gpon-b-plus") if p.kind == "loss" and
           p.refs == ("ont-1",)]  # fmt: skip
    assert fmt(b.max_loss_db, "loss_db") in p.message
    assert p.source == pon.path_class("gpon-b-plus").source


def test_attenuator_and_overload_follow_the_least_fiber_loss():
    odn = pon.cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)
    found = check(odn, pon_class="xgs-pon-n1")
    assert kinds(found) == ["attenuator", "overload"]
    assert len([p for p in found if p.kind == "attenuator"]) == 32
    assert check(odn, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25) == []


def test_a_path_that_works_without_keeping_the_margin_is_a_warning():
    odn = pon.cascaded([4, 8], 12000, distribution_m=[800], drop_m=50)
    found = check(odn, pon_class="gpon-b-plus")
    assert errors(found) == [] and kinds(found) == ["margin"] and len(found) == 32
    b = pon.ont_budgets(odn.graph, pon_class="gpon-b-plus", write=False)["ont-1"]
    assert b.passes and not b.keeps_margin and 0 < b.spare_db < 3
    assert check(odn, pon_class="gpon-b-plus", margin_db=1) == []


def test_orl_from_the_olt_and_the_onus():
    odn = pon.centralized(32, 3000, distribution_m=400, drop_m=50)
    # Grade 4 (flat, 26 dB) connectors bring the return loss under the class floor.
    found = [p for p in check(odn, pon_class="gpon-b-plus", rl_grade="4") if p.kind == "orl"]
    assert found
    assert {p.refs[0] for p in found} >= {"olt"}


def test_differential_distance():
    odn = Odn()
    odn.splitter("fdh-1", "olt", split="1:4", length_m=1000, kind="fdh")
    odn.ont("near", "fdh-1", length_m=100)
    odn.ont("far", "fdh-1", length_m=21500)
    found = check(odn, pon_class="xgs-pon-e2", differential="dd20")
    [d] = [p for p in found if p.kind == "differential"]
    assert d.refs == ("olt",) and "DD20" in d.message


def test_unused_splitter_is_a_warning():
    odn = Odn()
    odn.splitter("s1", "olt", split="1:2", length_m=2000, kind="cabinet")
    odn.splitter("s2", "s1", split="1:16", length_m=500, kind="terminal")
    odn.splitter("s3", "s1", split="1:16", length_m=500, kind="terminal")
    odn.ont("ont-1", "s2", length_m=50)
    found = check(odn, pon_class="gpon-b-plus")
    assert [(p.kind, p.refs) for p in warnings(found)] == [("unused", ("s3",))]
    assert errors(found) == []


def test_wavelength_clash_and_missing_element():
    odn = pon.centralized(32, 3000, distribution_m=400, drop_m=50)
    found = check(odn, pon_class="gpon-b-plus", services=["gpon", "xgs-pon"])
    clash = [p for p in found if p.kind == "wavelengths" and p.is_error]
    assert clash and "overlaps" in clash[0].message
    ok = check(odn, pon_class="gpon-b-plus", services=["gpon"])
    assert ok == []


def test_root_defaults_to_the_odn_olt():
    odn = Odn("olt-a")
    odn.splitter("fdh-1", "olt-a", split="1:32", length_m=3000, kind="fdh")
    odn.ont("ont-1", "fdh-1", length_m=400)
    assert check(odn, pon_class="gpon-b-plus") == []


def test_unknown_class_raises():
    with pytest.raises(PonError):
        check(pon.centralized(8, 1000), pon_class="gpon-z")
