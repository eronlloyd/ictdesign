"""Phase balance and A/B failover of a rack PDU (power.phases), against hand calculations."""

import math

import pytest

from ictdesign.power.circuits import Feed
from ictdesign.power.phases import (
    DELTA,
    WYE,
    Outlet,
    PhaseError,
    Supply,
    assign,
    balance,
    check_banks,
    failover,
)

W415 = Feed("A", voltage_v=415, amperage_a=60, phase="three-phase")
B415 = Feed("B", voltage_v=415, amperage_a=60, phase="three-phase", kind="redundant")
D208 = Feed("A", voltage_v=208, amperage_a=60, phase="three-phase")


def phasor_lines(ab: float, bc: float, ca: float) -> list[float]:
    """The delta line currents by adding complex numbers: an independent check."""
    turn = [complex(math.cos(t), math.sin(t)) for t in (0, -2 * math.pi / 3, 2 * math.pi / 3)]
    i = [x * t for x, t in zip((ab, bc, ca), turn, strict=True)]
    return [abs(i[0] - i[2]), abs(i[1] - i[0]), abs(i[2] - i[1])]


def test_balanced_load_matches_the_three_phase_formula():
    # 30 kW at 415 V: 30000 / (√3 × 415) = 41.74 A on every line, by either wiring.
    for legs in (WYE, DELTA):
        r = balance(W415, [Outlet("all", 30000, legs)])
        assert set(r.line_a.values()) == {41.74}
        assert r.neutral_a == 0
        assert r.imbalance_pct == 0
        assert r.passes and not r.problems


@pytest.mark.parametrize("amps", [(20, 0, 0), (20, 20, 0), (10, 20, 30), (1, 2, 4)])
def test_delta_lines_match_the_phasors(amps):
    outlets = [Outlet(k, a * 208, (k,)) for k, a in zip(DELTA, amps, strict=True)]
    got = balance(D208, outlets).line_a
    assert list(got.values()) == pytest.approx(phasor_lines(*amps), abs=0.006)


def test_neutral_of_a_wye_pdu():
    # One phase loaded: the neutral returns all of it. Two equal phases: the same current.
    volts = 415 / math.sqrt(3)
    one = balance(W415, [Outlet("x", 10 * volts, ("A",))])
    two = balance(W415, [Outlet("x", 10 * volts, ("A",)), Outlet("y", 10 * volts, ("B",))])
    assert one.neutral_a == two.neutral_a == 10


def test_a_line_exactly_at_its_limit_passes_and_a_watt_more_fails():
    volts = 415 / math.sqrt(3)
    assert balance(W415, [Outlet("x", 48 * volts * 3, WYE)]).passes
    r = balance(W415, [Outlet("x", 48 * volts * 3 + 30, WYE)])
    assert [p.kind for p in r.problems] == ["phase over"] * 3


def test_a_rack_inside_its_total_can_still_trip_one_phase():
    # 20 kW is well inside the feed's 34.5 kW, but on one phase it is 83 A.
    r = balance(W415, [Outlet("x", 20000, ("B",))])
    assert r.load_w < W415.available_w
    assert [(p.kind, p.severity) for p in r.problems] == [
        ("phase over", "error"), ("imbalance", "warning")]  # fmt: skip


def test_power_factor_raises_the_current():
    f = Feed("A", voltage_v=415, amperage_a=60, phase="three-phase", power_factor=0.5)
    assert balance(f, [Outlet("x", 6000, WYE)]).line_a["A"] == pytest.approx(16.69, abs=0.01)


def test_failover_finds_what_two_healthy_feeds_hide():
    loads = [Supply(f"n{i}", 14000) for i in range(3)]
    f = failover(W415, B415, assign(loads))
    assert all(r.passes for r in f.normal)  # 29 A a line each
    assert not f.a_down.passes and not f.b_down.passes  # 58 A, over 48 A
    assert {p.refs[0] for p in f.problems} == {"A", "B"}


def test_failover_uses_each_pdus_own_cords():
    # Balanced on A, but every B cord is on one phase: only losing A shows it.
    loads = [Supply(f"n{i}", 5000, (leg,), ("A",)) for i, leg in enumerate(WYE)]
    f = failover(W415, B415, loads)
    assert f.b_down.passes and f.a_down.line_a == {"A": 62.6, "B": 0.0, "C": 0.0}
    assert not f.passes


def test_assign_keeps_named_legs_and_spreads_cords():
    got = assign([Supply("a", 100, ("B",)), Supply("b", 100), Supply("c", 100)])
    assert [s.legs_a for s in got] == [("B",), ("A",), ("C",)]
    three = assign([Supply("a", 9000)], DELTA, cords=3)
    assert three[0].legs_a == three[0].legs_b == DELTA


def test_errors():
    with pytest.raises(PhaseError, match="single-phase"):
        balance(Feed("A", voltage_v=208, amperage_a=30), [])
    with pytest.raises(PhaseError, match="all wye or all delta"):
        balance(W415, [Outlet("a", 1, ("A",)), Outlet("b", 1, ("AB",))])
    with pytest.raises(PhaseError, match="not mixed"):
        Outlet("a", 1, ("A", "AB"))
    with pytest.raises(PhaseError, match="negative"):
        Outlet("a", -1, ("A",))
    with pytest.raises(PhaseError, match="no legs"):
        failover(W415, B415, [Supply("a", 1)])
    with pytest.raises(PhaseError, match="1 to 3"):
        assign([], cords=4)
    assert balance(W415, []).line_a == {"A": 0.0, "B": 0.0, "C": 0.0}


def test_a_bank_trips_before_its_phase():
    # 16 A at 239.6 V (415 / √3) is a 20 A bank's share.
    volts = 415 / math.sqrt(3)
    at = [Outlet("x", 16 * volts, ("A",), "A1")]
    over = [*at, Outlet("y", 20, ("A",), "A1"), Outlet("z", 100, ("B",), "B1")]
    assert check_banks(W415, at, 20) == []
    assert balance(W415, over).passes
    assert [(p.kind, p.refs) for p in check_banks(W415, over, 20)] == [("bank over", ("A", "A1"))]
    # On a delta PDU the bank has the whole line to line voltage.
    assert check_banks(D208, [Outlet("x", 16 * 208, ("AB",), "1")], 20) == []


def test_bank_errors():
    with pytest.raises(PhaseError, match="no bank"):
        check_banks(W415, [Outlet("x", 1, ("A",))], 20)
    with pytest.raises(PhaseError, match="on one leg"):
        check_banks(W415, [Outlet("x", 1, ("A", "B"), "1")], 20)
