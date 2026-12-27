"""Bit error rates, error correction and the fault diagnosis (network.linkhealth)."""

import math

import pytest

from ictdesign.network import linkhealth as lh
from ictdesign.network.linkhealth import LinkHealthError, Reading, diagnose, fec


def kinds(**reading) -> list[str]:
    return [p.kind for p in diagnose(Reading(**reading))]


def test_proof_time_by_hand():
    # The "rule of three": 95 % sure after 3 errors' worth of clean bits, 2.996 to be exact.
    assert lh.clean_seconds(1e-12, 1000) == pytest.approx(2.9957, abs=1e-4)
    assert lh.clean_seconds(1e-12, 400, confidence_pct=99) == pytest.approx(11.513, abs=1e-3)
    assert lh.expected_errors(1e-12, 1000, 3) == pytest.approx(3)


def test_codes_correct_what_the_standard_says():
    assert (fec("rs-528").corrects, fec("rs-544").corrects) == (7, 15)
    assert fec("rs-544").overhead_pct == 5.84


@pytest.mark.parametrize("slug", ["rs-528", "rs-544"])
def test_codeword_loss_matches_the_exact_binomial(slug):
    code = fec(slug)
    ber = 5e-3
    p = 1 - (1 - ber) ** 10
    kept = math.fsum(math.comb(code.n, i) * p**i * (1 - p) ** (code.n - i)
                     for i in range(code.corrects + 1))  # fmt: skip
    assert code.codeword_loss(ber) == pytest.approx(1 - kept, rel=1e-6)


def test_codeword_loss_limits():
    code = fec("rs-544")
    assert code.codeword_loss(0) == 0 and code.codeword_loss(1) == 1
    rates = [code.codeword_loss(10.0**-e) for e in (6, 5, 4, 3, 2, 1)]
    assert rates == sorted(rates) and rates[-1] == pytest.approx(1)
    # At 1e-4 random errors a codeword is lost less than once in 1e15.
    assert rates[2] < 1e-15


def test_a_healthy_link_has_nothing_to_check():
    assert kinds(up=True) == []
    assert kinds(up=True, tx_mw=0.8, rx_mw=0.6, ber=1e-12, case_c=70, gbps=(400, 400)) == []


@pytest.mark.parametrize(("reading", "want"), [
    ({"up": False, "enabled": False}, ["admin-down"]),
    ({"up": False, "module_seen": False}, ["no-module"]),
    ({"up": False, "gbps": (400, 200)}, ["speed"]),
    ({"up": False, "fec": ("rs-544", "off")}, ["fec"]),
    ({"up": False, "tx_mw": 0.0001, "rx_mw": 0.5}, ["laser-off"]),
    ({"up": False, "tx_mw": 0.9, "rx_mw": 0.0001}, ["no-light"]),
    ({"up": True, "rx_mw": 0.02}, ["dirty"]),
    ({"up": True, "ber": 1e-9}, ["dirty", "bend", "worn"]),
    ({"up": True, "ber": 1e-9, "optical": False}, ["bend", "worn"]),
    ({"up": True, "case_c": 71}, ["hot"]),
    ({"up": False}, ["no-module", "speed", "fec", "laser-off", "no-light", "worn"]),
    ({"up": False, "optical": False}, ["no-module", "speed", "fec", "worn"]),
])  # fmt: skip
def test_each_reading_points_to_its_cause(reading, want):
    assert kinds(**reading) == want


def test_severity_and_a_tighter_rate():
    assert {p.severity for p in diagnose(Reading(up=True, rx_mw=0.02))} == {"warning"}
    assert {p.severity for p in diagnose(Reading(up=True, ber=1e-9))} == {"error"}
    assert diagnose(Reading(up=True, ber=1e-13)) == []
    assert diagnose(Reading(up=True, ber=1e-13), ber=lh.max_ber("factory"))


def test_errors():
    for call in (lambda: fec("x"), lambda: lh.max_ber("x"), lambda: lh.clean_seconds(0, 400),
                 lambda: lh.clean_seconds(1e-12, 0), lambda: lh.expected_errors(2, 1, 1),
                 lambda: fec("rs-544").codeword_loss(-1)):  # fmt: skip
        with pytest.raises(LinkHealthError):
            call()
