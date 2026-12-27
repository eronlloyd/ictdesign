"""The AI rack sheets (#925): interconnects, link faults, busbar and liquid loop."""

import doctest

import pytest

from ictdesign.refsheets import (
    ai_interconnects_sheet,
    link_faults,
    rack_power_cooling,
    sheet,
)

SLUGS = ("ai-interconnects", "link-fault-guide", "busbar-and-liquid-loop")


@pytest.mark.parametrize("module", [ai_interconnects_sheet, link_faults, rack_power_cooling])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format(slug):
    s = sheet(slug)
    assert {f: s.check(f) for f in s.formats} == {f: [] for f in s.formats}


def test_every_cause_is_on_the_fault_sheet():
    down, errors = (link_faults.cause_rows(s) for s in ("down", "errors"))
    assert len(down) + len(errors) == len(link_faults.lh.causes())


def test_currents_by_hand():
    # 120 kW: over √3 × 415 V is 167 A, and over 46 V is 2609 A.
    row = rack_power_cooling.current_rows()[3]
    assert row[2] == "167 A" and row[3] == "2,609 A"
