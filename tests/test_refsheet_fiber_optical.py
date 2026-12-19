"""The fiber and optical sheets of the second batch (#417): each value is the model's."""

import doctest

import pytest

from ictdesign.cabling.bends import bend_radii
from ictdesign.cabling.splices import check
from ictdesign.optical import components, grid, media
from ictdesign.optical.filters import cascade_passband_ghz
from ictdesign.refsheets import bends, blocks, dispersion, joins_loss, sheet, splice_reading, wdm

SLUGS = ("connector-splice-loss", "wavelength-bands", "dwdm-grids", "dispersion-limits",
         "reading-a-splice-diagram", "bend-radius")  # fmt: skip


@pytest.mark.parametrize("module", [blocks, bends, dispersion, joins_loss, splice_reading, wdm])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format_and_is_listed_under_fiber(slug):
    s = sheet(slug)
    assert s.category == "Fiber and optical"
    assert all(not s.check(f) for f in s.formats)


def test_allowances_and_grades_are_the_components_data():
    rows = sheet("connector-splice-loss").table("allowances").rows
    assert (rows[0]["connection_db"], rows[0]["splice_db"]) == components.loss_allowance(
        "tia-568-3-max"
    )
    grades = sheet("connector-splice-loss").table("grades").rows
    assert [r["max_db"] for r in grades] == [g.max_db for g in components.grades()]
    # 4 mated pairs and 2 splices at the TIA maxima, by hand: 4 × 0.75 + 2 × 0.3 = 3.6 dB.
    assert "3.6 dB at the TIA maxima" in str(joins_loss.joins_loss_drawing().items)


def test_bands_and_cwdm_are_the_grid_s():
    s = sheet("wavelength-bands")
    assert [r["band"] for r in s.table("bands").rows] == list(grid.BANDS)
    assert [r["wavelength_nm"] for r in s.table("cwdm").rows] == list(grid.cwdm_channels())
    assert sum(r["cwdm_channels"] for r in s.table("bands").rows) == grid.CWDM_COUNT


def test_dwdm_counts_and_cascade_match_the_models():
    s = sheet("dwdm-grids")
    for r in s.table("grids").rows:
        assert r["c_band_channels"] == len(grid.fixed_grid(r["spacing_ghz"], "C"))
    # 100 GHz is 0.8 nm at 1550 nm: c / f² × Δf.
    assert s.table("grids").rows[-1]["spacing_nm"] == pytest.approx(0.8, abs=0.01)
    for r in s.table("passband").rows:
        assert r["passband_ghz"] == round(cascade_passband_ghz([wdm.WSS] * r["passes"]), 1)
    assert not any(a.overlaps(b) for i, a in enumerate(wdm.plan_slots())
                   for b in wdm.plan_slots()[i + 1:])  # fmt: skip


def test_cd_reach_by_hand():
    # P1L1-2D2 at 1565 nm: 1600 ps/nm over G.652.D's worst coefficient there.
    from ictdesign.optical.interfaces import interface

    i = interface("p1l1-2d2")
    d = media.fiber("G.652.D").max_dispersion_ps_per_nm_km(1530)
    assert dispersion.cd_reach_km(i) <= 1430 / d + 1e-9


def test_bend_rules_and_classes_are_the_data_s():
    s = sheet("bend-radius")
    osp = s.item("fiber-osp")[1]
    assert osp["installed_mm"] == bend_radii("fiber-osp", 10.5).installed.radius_mm == 105.0
    b3 = [r for r in s.table("macrobend").rows if r["fiber"] == "G.657.B3"]
    assert min(r["radius_mm"] for r in b3) == media.fiber("G.657.B3").min_bend_radius_mm == 5


def test_the_example_closure_checks_clean():
    plan = splice_reading._plan()
    assert check(plan) == []
    assert len(sheet("reading-a-splice-diagram").table().rows) == len(plan.splices) == 13


def test_compose_keeps_blocks_apart():
    a = blocks.paragraph("one two three", 30)
    b = blocks.paragraph("four", 20)
    d = blocks.compose([[a, b], [b]], "t")
    assert d.view[2] == pytest.approx(30 + blocks.GAP_MM + 20)
    assert d.view[3] == pytest.approx(max(a.height, b.height) + blocks.GAP_MM + b.height)
