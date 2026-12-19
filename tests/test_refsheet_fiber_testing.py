"""The fiber testing sheets (#417): each value is the model's."""

import doctest

import pytest

from ictdesign.optical import testing
from ictdesign.refsheets import fiber_testing, sheet

SLUGS = ("otdr-event-signatures", "tier1-testing", "end-face-zones")


def test_module_doctests():
    assert doctest.testmod(fiber_testing).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format_and_is_listed_under_testing(slug):
    s = sheet(slug)
    assert s.category == "Testing and OTDR"
    assert all(not s.check(f) for f in s.formats)


def test_every_planted_event_is_found_on_the_trace():
    t = fiber_testing.signature_traces()
    found = sorted(round(e.position_m or 0) for e in t.events)
    for _, e, _ in fiber_testing.SIGNATURES:
        at = fiber_testing.LENGTH_M if e is None else e.position_m
        assert any(abs(f - at) < 5 for f in found), at


def test_the_gainer_averages_by_hand():
    # (-0.06 + 0.18) / 2 = 0.06 dB.
    assert testing.bidirectional_loss_db(fiber_testing.GAINER_DB, fiber_testing.LOSER_DB) == (
        pytest.approx(0.06)
    )


def test_limits_drop_one_end_connection_per_method():
    rows = sheet("tier1-testing").table().rows
    one, two, three = (r["limit_1310_db"] for r in rows)
    each = testing.loss_limit(fiber_testing.tier1_channel(), 1310).end_connection_db
    assert one - two == pytest.approx(each) and two - three == pytest.approx(each)
    channel = testing.loss_limit(fiber_testing.tier1_channel(), 1310).channel_db
    assert three == pytest.approx(channel, abs=1e-3)


def test_zones_are_the_inspection_data():
    rows = sheet("end-face-zones").table().rows
    assert len(rows) == sum(len(c.zones) for c in testing.criteria())
    core = testing.criteria("sm-pc-35").zone("A")
    row = next(r for r in rows if r["id"] == "sm-pc-35-a")
    assert (row["inner_um"], row["outer_um"]) == (core.inner_um, core.outer_um)
