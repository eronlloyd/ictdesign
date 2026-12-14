import doctest

import pytest

from ictdesign.network.wireless import erces as mod
from ictdesign.network.wireless.coverage import coverage
from ictdesign.network.wireless.das import parse, uplink
from ictdesign.network.wireless.erces import (
    ERCESError,
    Installation,
    acceptance_grid,
    check,
    grade,
    profile,
    profiles,
    shares,
)
from ictdesign.network.wireless.placement import PlacedAntenna, Placement
from ictdesign.network.wireless.propagation import free_space_db

FLOOR = ((0, 0), (50000, 0), (50000, 20000), (0, 20000))
IFC = profile("ifc-2021")
NFPA = profile("nfpa-1225-2022")


def site(**changes):
    base = {"battery_h": 12, "donor_isolation_db": 110, "system_gain_db": 80,
            "booster_nema": "4", "battery_nema": "3R", "pathway_level": 2,
            "monitored": frozenset(IFC.monitoring)}  # fmt: skip
    return Installation(**(base | changes))


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_profiles_cite_sections_and_need_validation():
    assert {p.slug for p in profiles()} == {"ifc-2021", "nfpa-1225-2022"}
    for p in profiles():
        assert p.needs_validation and p.source
        assert p.critical_pct >= p.general_pct and p.daq == 3.0 and p.battery_h == 12
    assert NFPA.downlink_dbm is None and NFPA.design_daq == 3.4
    assert IFC.portable_eirp_dbm == 27.0 and IFC.portable_max_dbm == 37.0
    assert IFC.grid_min_m is None and IFC.sector_max_m2 is None  # NFPA's limits only
    assert profile() == IFC
    with pytest.raises(ERCESError):
        profile("ifc-1999")
    with pytest.raises(ERCESError):
        IFC.override(paint="red")


def test_grid_shape_count_and_centers():
    g = acceptance_grid(FLOOR, IFC)
    assert (g.rows, g.cols, len(g.areas)) == (4, 5, 20)
    assert sum(a.area_m2 for a in g.areas) == pytest.approx(1000)
    assert g.areas[-1].center == (45000.0, 17500.0)
    r = acceptance_grid(FLOOR, IFC, retest=True)
    assert len(r.areas) == 40
    with pytest.raises(ERCESError):
        acceptance_grid(FLOOR, NFPA, retest=True)
    with pytest.raises(ERCESError):
        acceptance_grid(((0, 0), (1, 1)), IFC)
    with pytest.raises(ERCESError):
        g.area(99)


def test_grid_on_an_l_shaped_floor():
    ell = ((0, 0), (40000, 0), (40000, 20000), (20000, 20000), (20000, 40000), (0, 40000))
    g = acceptance_grid(ell, IFC)
    assert len(g.areas) < 20  # the areas the floor doesn't reach are left out
    assert sum(a.area_m2 for a in g.areas) == pytest.approx(1200)
    for a in g.areas:
        x, y = a.center
        assert not (x > 20000 and y > 20000)


def test_nfpa_grid_limits_and_sectors():
    small = ((0, 0), (20000, 0), (20000, 10000), (0, 10000))
    assert [p.kind for p in acceptance_grid(small, NFPA).problems] == ["grid"]  # areas < 20 ft
    big = ((0, 0), (200000, 0), (200000, 100000), (0, 100000))  # 20,000 m²: two sectors
    g = acceptance_grid(big, NFPA)
    assert len(g.areas) == 40
    assert [p.kind for p in g.problems] == ["grid"]  # areas > 80 ft
    fits = ((0, 0), (100000, 0), (100000, 40000), (0, 40000))  # 20 × 10 m areas
    assert acceptance_grid(fits, NFPA).problems == ()
    assert [p.kind for p in acceptance_grid(FLOOR, NFPA).problems] == ["grid"]  # 5 m deep


def test_measured_grading_rules():
    g = acceptance_grid(FLOOR, IFC)
    good = dict.fromkeys(range(1, 21), -85.0)
    assert grade(g, good, IFC).passed
    assert grade(g, good | {3: -96.0}, IFC).passed
    assert not grade(g, good | {3: -96.0, 9: -96.0}, IFC).passed
    daq = grade(g, good | {4: (-80.0, 2.5)}, IFC)
    assert daq.failures == (4,) and daq.areas[3].daq == 2.5
    with pytest.raises(ERCESError, match="No reading"):
        grade(g, {1: -80.0}, IFC)


def test_retest_allows_two_failures_that_do_not_touch():
    r = acceptance_grid(FLOOR, IFC, retest=True)
    good = dict.fromkeys(range(1, 41), -85.0)
    a, b = r.area(1), r.area(2)
    assert a.touches(b)
    far = r.areas[-1].index
    assert grade(r, good | {1: -99.0, far: -99.0}, IFC).passed
    assert not grade(r, good | {1: -99.0, 2: -99.0}, IFC).passed
    assert not grade(r, good | {1: -99.0, 10: -99.0, far: -99.0}, IFC).passed


def test_nfpa_needs_the_ahj_threshold():
    g = acceptance_grid(FLOOR, NFPA)
    readings = dict.fromkeys(range(1, 21), -85.0)
    with pytest.raises(ERCESError, match="threshold_dbm"):
        grade(g, readings, NFPA)
    assert grade(g, readings, NFPA, threshold_dbm=-95).passed
    assert grade(g, readings, NFPA.override(downlink_dbm=-80)).failures == tuple(range(1, 21))


TREE = parse("BDA 33dBm/4 > coax:1/2:20 > split:2(coax:1/2:10 > ant:ceiling-omni:A1 | "
             "coax:1/2:12 > ant:ceiling-omni:A2)")  # fmt: skip
PLACE = Placement((PlacedAntenna("A1", 12500, 10000), PlacedAntenna("A2", 37500, 10000)))


def test_predicted_grading_reads_the_area_centers():
    cov = coverage(TREE, PLACE, mhz=770, outline=FLOOR, cell_mm=1000)
    g = acceptance_grid(FLOOR, IFC)
    r = grade(g, cov, IFC)
    assert r.basis == "predicted" and r.threshold_dbm == -95.0
    for area, res in zip(g.areas, r.areas, strict=True):
        assert res.dbm == cov.at(*area.center).dbm
        assert res.margin_db == round(res.dbm + 95, 2)
    assert {p.kind for p in r.problems} == {"uplink", "daq"}
    strict = grade(g, cov, IFC, threshold_dbm=-30)
    assert not strict.passed and len(strict.failures) > 1
    faded = grade(g, cov, IFC, reliability=0.95)
    assert all(f.margin_db < m.margin_db for f, m in zip(faded.areas, r.areas, strict=True))


def test_predicted_uplink_grading():
    cov = coverage(TREE, PLACE, mhz=770, outline=FLOOR, portable_dbm=IFC.portable_eirp_dbm,
                   uplink_mhz=800)  # fmt: skip
    g = acceptance_grid(FLOOR, IFC)
    easy = grade(g, cov, IFC.override(uplink_cn_db=10), uplink_bandwidth_hz=12_500)
    assert easy.passed and all(a.uplink_cn_db is not None for a in easy.areas)
    assert "uplink" not in {p.kind for p in easy.problems}
    hard = grade(g, cov, IFC.override(uplink_cn_db=200), uplink_bandwidth_hz=12_500)
    assert len(hard.failures) == 20
    with pytest.raises(ERCESError, match="TSB-88"):
        grade(g, cov, IFC, uplink_bandwidth_hz=12_500)  # no C/N in the profile


def test_shares_against_the_profile():
    lobby = ((10000, 8000), (15000, 8000), (15000, 12000), (10000, 12000))
    cov = coverage(TREE, PLACE, mhz=770, outline=FLOOR, critical=[lobby])
    s = shares(cov, IFC)
    assert s.general == cov.share(-95) and s.critical == cov.share(-95, critical=True)
    assert s.general_ok == (s.general * 100 >= 95)
    no_crit = shares(coverage(TREE, PLACE, mhz=770, outline=FLOOR), IFC, threshold_dbm=-30)
    assert no_crit.critical is None and no_crit.critical_ok is None and not no_crit.general_ok
    with pytest.raises(ERCESError):
        shares(cov, NFPA)


def test_installation_checks():
    assert check(IFC, site()) == []
    kinds = [p.kind for p in check(IFC, site(battery_h=2, donor_isolation_db=90,
                                             booster_nema="3R", battery_nema="1",
                                             pathway_level=1,
                                             monitored=frozenset({"ac-power"})))]  # fmt: skip
    assert kinds == ["battery", "isolation", "enclosure", "enclosure", "pathway", "monitoring"]
    assert check(IFC, site(booster_nema="4X", battery_nema="4")) == []
    with pytest.raises(ERCESError):
        check(IFC, site(booster_nema="9"))
    nfpa = check(NFPA, site())
    assert [p.kind for p in nfpa] == ["monitoring"]
    assert set(nfpa[0].refs) == {"signal-source", "annunciator"}


def test_uplink_overload_from_a_portable_near_an_antenna():
    ul = uplink(TREE, mhz=800, bda_noise_figure_db=0)
    gain = 3  # ceiling-omni at 800 MHz
    worst = max(IFC.portable_max_dbm + gain - free_space_db(1, 800) + a.path_gain_db
                for a in ul.antennas)  # fmt: skip
    over = check(IFC, site(bda_max_input_dbm=worst - 1, uplink_mhz=800), TREE)
    assert [p.kind for p in over] == ["overload"] and f"{worst:.1f} dBm" in over[0].message
    assert check(IFC, site(bda_max_input_dbm=worst + 1, uplink_mhz=800), TREE) == []
    with pytest.raises(ERCESError):
        check(IFC, site(bda_max_input_dbm=0), TREE)


def test_the_errcs_module_is_a_deprecated_alias():
    import importlib
    import sys

    sys.modules.pop("ictdesign.network.wireless.errcs", None)
    with pytest.warns(DeprecationWarning, match="wireless.errcs is deprecated"):
        old = importlib.import_module("ictdesign.network.wireless.errcs")
    assert old.profile("ifc-2021") == IFC and old.ERRCSError is ERCESError
    assert old.acceptance_grid is acceptance_grid
