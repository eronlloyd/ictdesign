"""The bonding and grounding riser sheet (#417): a worked TIA-607 design, checked."""

import doctest

from ictdesign.refsheets import bonding_riser, sheet
from ictdesign.spaces.bonding import area_kcmil, tbb_size


def test_module_doctests():
    assert doctest.testmod(bonding_riser).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_pathways_and_spaces():
    s = sheet("bonding-riser")
    assert s.category == "Pathways and spaces"
    assert all(not s.check(f) for f in s.formats)


def test_the_worked_building_passes_its_check():
    assert bonding_riser.report().problems == ()


def test_each_tbb_is_sized_by_its_length_and_nothing_gets_smaller_toward_earth():
    b, r = bonding_riser.building(), bonding_riser.report()
    for t in b.backbones:
        assert r.tbb_sizes[t.name] == tbb_size(t.length_m)
    largest = max(area_kcmil(s) for s in r.tbb_sizes.values())
    assert area_kcmil(r.tbc_size) >= largest and area_kcmil(r.bbc_size) >= largest


def test_the_table_shows_what_the_check_sized():
    rows = {a: c for a, _, c in bonding_riser.size_rows()}
    r = bonding_riser.report()
    assert rows["TBC"] == r.tbc_size and rows["BBC"] == r.bbc_size
