"""The pathway sheets (#417): each value is the model's, checked by hand where it can be."""

import doctest

import pytest

from ictdesign.cabling.cables import CABLE_TYPES
from ictdesign.refsheets import clearances_sheet, conduit_pull, sheet, tray_spans
from ictdesign.spaces import clearances as cl
from ictdesign.units import in_to_mm

SLUGS = ("conduit-pulling", "tray-fill-and-spans", "working-clearances")


@pytest.mark.parametrize("module", [conduit_pull, tray_spans, clearances_sheet])
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format_and_is_listed_under_pathways(slug):
    s = sheet(slug)
    assert s.category == "Pathways and spaces"
    assert all(not s.check(f) for f in s.formats)


def test_the_pull_ends_where_each_profile_starts_the_other():
    rows = conduit_pull.profile_rows()
    assert rows[0][1] == "0 N" and rows[-1][2] == "0 N"
    r = conduit_pull.result()
    assert rows[-1][1] == f"{r.forward_tension_n:.0f} N"
    assert rows[0][2] == f"{r.backward_tension_n:.0f} N"


def test_tray_fill_by_hand():
    # Half a 12 x 4 in tray's area over one Cat 6A cable's cross-section.
    import math

    area = in_to_mm(12) * in_to_mm(4)
    cable = math.pi * (CABLE_TYPES["cat6a"].od_mm / 2) ** 2
    assert tray_spans.most("cat6a", 12, 50) == math.floor(0.5 * area / cable)


def test_a_rating_falls_with_the_square_of_the_span():
    c = tray_spans.rating("12B", 3.6576)
    assert tray_spans.rating("12B", 2 * 3.6576) == pytest.approx(c / 4)
    assert tray_spans.rating("12B", 2.0) == pytest.approx(c)


def test_each_plan_draws_one_zone_per_clearance_side():
    c = cl.clearance("tia-569-rack-access")
    d = clearances_sheet.plan("R", 600, 1070, c, "")
    zones = [i for i in d.items if getattr(i, "dash", None)]
    assert len(zones) == len(cl.zones(600, 1070, c)) == 4
