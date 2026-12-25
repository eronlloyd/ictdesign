"""Choosing a GPU cluster's cables by reach and power (cabling.interconnects)."""

import pytest

from ictdesign.cabling import interconnects as ic
from ictdesign.cabling.interconnects import InterconnectError, interconnect, options


def test_reach_keeps_a_tenth_in_hand():
    # 2 m passive copper is planned to 1.8 m, and not a centimeter more.
    assert interconnect("dac-400g").planned_m == 1.8
    assert options(1.8, 400)[0].slug == "dac-400g"
    assert options(1.81, 400)[0].slug == "acc-400g"
    assert [i.slug for i in options(450, 800)] == ["dr4-800g", "fr4-800g"]
    assert options(1801, 800) == []


def test_the_least_power_comes_first():
    for gbps in (400, 800):
        watts = [i.end_w for i in options(1, gbps)]
        assert watts == sorted(watts)


def test_every_kind_is_sane():
    for i in ic.interconnects().values():
        assert i.reach_m > 0 and i.end_w > 0 and i.use and i.media in ("copper", "fiber")
        if i.bend_mm is not None and i.far_bend_mm is not None:
            assert i.far_bend_mm <= i.bend_mm


def test_a_links_power_is_half_of_each_end():
    assert interconnect("sr4-400g").link_w == 17


def test_cords_as_tray_lines():
    line = ic.cord("mpo12-cord").line(100)
    assert line.weight_total_kg_per_m == pytest.approx(0.9)
    assert line.area_total_mm2 == pytest.approx(706.858, abs=1e-3)
    assert ic.cord("cat6-oob").line(1).weight_kg_per_m == 0.061


def test_errors():
    for call in (lambda: interconnect("x"), lambda: ic.cord("x"), lambda: options(0, 400),
                 lambda: options(1, 100)):  # fmt: skip
        with pytest.raises(InterconnectError):
            call()
