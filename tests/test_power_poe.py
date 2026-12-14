import math

import pytest

from ictdesign.copper.poe import PoEError, Port, Switch, class_for, power_class, pse_type
from ictdesign.power.poe import budget, conductor_resistance_ohm, port, pse_power_w


def test_types_and_classes():
    assert pse_type(1) is pse_type("Type 1") is pse_type("802.3af type1")
    assert [pse_type(n).min_v for n in (1, 2, 3, 4)] == [44, 50, 50, 52]
    assert [pse_type(n).max_class for n in (1, 2, 3, 4)] == [3, 4, 6, 8]
    assert [power_class(n).pse_w for n in range(9)] == [15.4, 4, 6.7, 14, 30, 45, 60, 75, 90]
    assert not power_class(4).four_pair and power_class(5).four_pair
    with pytest.raises(PoEError, match="not a PSE type"):
        pse_type("Type 5")
    with pytest.raises(PoEError, match="not a power class"):
        power_class(9)


def test_class_for_a_draw():
    assert class_for(3.0).number == 1
    assert class_for(13.0).number == 3
    assert class_for(13.1).number == 4
    assert class_for(71.3).number == 8
    with pytest.raises(PoEError, match="more than Class 8"):
        class_for(80)


def test_eq5_gives_the_class_table_back_over_the_worst_case_channel():
    # Two-pair classes over 12.5 ohm at 50 V; four-pair over 6.25 ohm at the type's voltage.
    for n in (1, 2, 3, 4):
        c = power_class(n)
        assert pse_power_w(c.pd_w, 50, 12.5) == pytest.approx(c.pse_w, abs=0.1), n
    for n, v in ((5, 50), (6, 50), (7, 52), (8, 52)):
        c = power_class(n)
        assert pse_power_w(c.pd_w, v, 6.25) == pytest.approx(c.pse_w, abs=0.1), n
    # Type 1: 12.95 W over 20 ohm from 44 V is the 15.4 W of 802.3af.
    assert pse_power_w(12.95, 44, 20) == pytest.approx(15.4, abs=0.01)
    assert pse_power_w(10, 50, 0) == 10
    with pytest.raises(PoEError, match="cannot reach"):
        pse_power_w(100, 44, 20)


def test_conductor_resistance():
    # NBS Handbook 100 prints 25.67 ohm per 1000 ft for 24 AWG: agree to its four figures.
    assert conductor_resistance_ohm(24, 304.8) == pytest.approx(25.67, rel=2e-4)
    assert conductor_resistance_ohm(24, 100, temperature_c=60) == pytest.approx(
        25.67 / 3.048 * (1 + 0.00393 * 40), rel=2e-4
    )
    with pytest.raises(PoEError, match="No resistance for 41 AWG"):
        conductor_resistance_ohm(41, 10)
    with pytest.raises(PoEError, match="negative"):
        conductor_resistance_ohm(24, -1)


def test_a_two_pair_port():
    r = port(Port("Phone", pd_class=2, length_m=90, cord_m=10), "Type 2")
    assert r.passes and r.pairs == 2
    assert r.channel_ohm == pytest.approx(25.67 / 3.048, abs=0.01)  # 100 m of 24 AWG
    assert r.pse_w == pytest.approx(pse_power_w(6.49, 50, r.channel_ohm), abs=0.01)
    i = r.pse_w / 50
    assert r.current_per_pair_set_a == pytest.approx(i, abs=0.001)
    assert r.cable_loss_w == pytest.approx(r.pse_w - 6.49, abs=0.01)
    assert r.pd_voltage_v == pytest.approx(50 - i * r.channel_ohm, abs=0.01)


def test_four_pair_halves_the_resistance():
    two = port(Port("AP", pd_class=4, four_pair=False), "Type 4")
    four = port(Port("AP", pd_class=4, four_pair=True), "Type 4")
    assert four.pairs == 4 and two.pairs == 2
    assert four.channel_ohm == pytest.approx(two.channel_ohm / 2, abs=0.01)
    assert four.cable_loss_w < two.cable_loss_w


def test_port_failures():
    r = port(Port("Cam", pd_class=5), "Type 2")
    assert r.failures == (
        "A Type 2 PSE assigns classes up to 4, not 5.",
        "Class 5 needs four-pair power; a Type 2 PSE powers two pairs.",
    )
    r = port(Port("AP", pd_class=6, four_pair=False), "Type 4")
    assert "Class 6 needs four-pair power." in r.failures
    r = port(Port("AP", pd_class=4, four_pair=True), "Type 2")
    assert "A Type 2 PSE powers two pairs, not four." in r.failures
    # thin, hot, long cable: more resistance than the type allows and more than the class gives
    r = port(Port("Lamp", pd_class=8, length_m=90, awg=26, cord_m=10, cord_awg=28,
                  temperature_c=60), "Type 4")  # fmt: skip
    assert not r.passes
    assert any("designed for 12.5 ohm" in f for f in r.failures)
    assert any("Class 8 reserves 90.00 W" in f for f in r.failures)
    # a draw no current can deliver
    r = port(Port("Heater", draw_w=70, length_m=90, awg=28, cord_m=10, cord_awg=28,
                  four_pair=False), "Type 4")  # fmt: skip
    assert not r.passes and math.isinf(r.pse_w)


def test_port_inputs():
    with pytest.raises(PoEError, match="power class or a draw"):
        Port("x")
    with pytest.raises(PoEError, match="more than 0 W"):
        Port("x", draw_w=0)
    with pytest.raises(PoEError, match="not a power class"):
        Port("x", pd_class=12)
    p = Port("x", draw_w=20)
    assert p.power_class.number == 4 and p.pd_w == 20
    assert Port("y", pd_class=3).pd_w == 13.0


def test_budget_by_class_and_by_draw():
    sw = Switch("SW1", budget_w=100, pse=4, base_w=50, psu_efficiency=0.8, power_factor=1)
    ports = [Port("A", pd_class=4, priority=2), Port("B", pd_class=4),
             Port("C", pd_class=4, priority=1), Port("D", pd_class=2)]  # fmt: skip
    b = budget(sw, ports)
    assert b.demand_w == 96.7
    assert b.passes and b.headroom_w == 3.3
    assert b.ac_input_w == pytest.approx((96.7 + 50) / 0.8, abs=0.01)
    assert b.ups_va == b.ac_input_w
    assert b.heat_btu_per_h == pytest.approx((b.ac_input_w - 96.7) * 3.412142, abs=0.1)
    d = budget(sw, ports, method="draw")
    assert d.demand_w < b.demand_w


def test_budget_denies_lowest_priority_last_port_first():
    sw = Switch("SW1", budget_w=65)
    ports = [Port("A", pd_class=4, priority=2), Port("B", pd_class=4),
             Port("C", pd_class=4, priority=1), Port("D", pd_class=2)]  # fmt: skip
    b = budget(sw, ports)
    assert b.denied == ("D", "B")
    assert not b.passes
    assert b.failures[-1].startswith("PoE demand is 96.7 W against a 65 W budget")
    # only the power within budget reaches the supply
    assert b.ac_input_w == pytest.approx(65 / 0.9, abs=0.01)


def test_budget_inputs():
    with pytest.raises(PoEError, match="not a method"):
        budget(Switch("s", 100), [Port("a", pd_class=1)], method="lldp")
    with pytest.raises(PoEError, match="its own name"):
        budget(Switch("s", 100), [Port("a", pd_class=1), Port("a", pd_class=1)])
    with pytest.raises(PoEError, match="negative"):
        Switch("s", -1)
    with pytest.raises(PoEError, match="between 0 and 1"):
        Switch("s", 100, psu_efficiency=1.2)
    with pytest.raises(PoEError, match="not a PSE type"):
        Switch("s", 100, pse="Type 9")
    b = budget(Switch("s", 100, pse=2), [Port("cam", pd_class=5)])
    assert b.failures == (
        "cam: A Type 2 PSE assigns classes up to 4, not 5.",
        "cam: Class 5 needs four-pair power; a Type 2 PSE powers two pairs.",
    )


# --- bundles ------------------------------------------------------------------------------------

from ictdesign.data import rows  # noqa: E402 (grouped with the bundle tests)
from ictdesign.power.poe import (  # noqa: E402 (grouped with the bundle tests)
    bundle,
    derated_horizontal_m,
    installation,
    max_bundle,
    nec_ampacity_a,
    nec_applies,
)


def test_nec_table():
    assert nec_ampacity_a(24, 1) == 2.0
    assert nec_ampacity_a(24, 7, rating_c=75) == 1.4
    assert nec_ampacity_a(23, 100, rating_c=90) == 0.6
    assert nec_ampacity_a(22, 61) == 0.6
    assert nec_ampacity_a(26, 92) == 0  # not allowed
    assert nec_ampacity_a(24, 193) == 0
    assert nec_ampacity_a(24, 50, half_conductors=True) == 0.7  # 0.5 x 1.4
    with pytest.raises(PoEError, match="rated 60, 75 or 90"):
        nec_ampacity_a(24, 10, rating_c=70)
    with pytest.raises(PoEError, match="covers 22, 23, 24, 26"):
        nec_ampacity_a(28, 10)
    with pytest.raises(PoEError, match="at least one"):
        nec_ampacity_a(24, 0)
    # every gauge's ampacity falls (or holds) as bundles grow and rises with the rating
    for awg in (22, 23, 24, 26):
        for rating in (60, 75, 90):
            amps = [nec_ampacity_a(awg, n, rating_c=rating) for n in (1, 5, 10, 30, 50, 80, 150)]
            assert amps == sorted(amps, reverse=True), (awg, rating)
        assert nec_ampacity_a(awg, 30, rating_c=60) <= nec_ampacity_a(awg, 30, rating_c=90)


def test_nec_exemption():
    assert not nec_applies(24, 0.3)
    assert nec_applies(24, 0.31)
    assert nec_applies(26, 0.2)  # thinner than 24 AWG: always
    assert bundle(300, 0.6, awg=24).nec_limit_a is None  # 0.3 A per conductor


def test_the_model_meets_its_calibration_points():
    assert bundle(61, 1.0, awg=24, installed_in="air", ambient_c=20).rise_c == pytest.approx(
        15, abs=0.1
    )
    assert bundle(37, 1.0, awg=24, installed_in="conduit", ambient_c=20).rise_c == pytest.approx(
        15, abs=0.1
    )


@pytest.mark.parametrize("row", rows("poe", "bundle_capacity"), ids=lambda r: r["slug"])
def test_the_model_gives_the_published_100_cable_capacities_within_10_percent(row):
    for ambient, amps in zip(row["ambient_c"], row["a_per_pair"], strict=True):
        rise = bundle(100, amps, awg=row["awg"], installed_in="air", ambient_c=ambient).rise_c
        # the current that brings the center to the cable's 60 °C rating
        assert rise == pytest.approx(60 - ambient, rel=0.1), (row["slug"], ambient)


def test_bundle_rise_scales_with_cables_and_current():
    base = bundle(24, 0.6, awg=24)
    assert bundle(48, 0.6, awg=24).rise_c == pytest.approx(2 * base.rise_c, rel=0.02)
    assert bundle(24, 1.2, awg=24).rise_c > 4 * base.rise_c  # I², and hotter copper
    assert bundle(24, 0.6, awg=24, powered_pairs=2).rise_c == pytest.approx(
        base.rise_c / 2, rel=0.02
    )
    assert bundle(24, 0.6, awg=24, installed_in="conduit").rise_c > base.rise_c
    assert bundle(24, 0.6, awg=22).rise_c < base.rise_c
    assert bundle(10, 0.0).rise_c == 0


def test_bundle_failures():
    hot = bundle(96, 0.96, awg=23, ambient_c=30)
    assert len(hot.failures) == 2
    assert "LP-0.5A" in hot.failures[1]
    over = bundle(150, 0.96, awg=23, ambient_c=45)
    assert any("over its 60 °C rating" in f for f in over.failures)
    banned = bundle(100, 0.5, awg=26)
    assert "not allowed at 60 °C" in banned.failures[-1]
    assert bundle(24, 0.6, awg=24).passes


def test_max_bundle():
    n = max_bundle(0.96, awg=23)
    assert bundle(n, 0.96, awg=23).passes and not bundle(n + 1, 0.96, awg=23).passes
    assert max_bundle(0.96, awg=23, installed_in="conduit") < n
    assert max_bundle(0.96, awg=23, ambient_c=45) < n
    assert max_bundle(0.96, awg=23, rating_c=75) >= n
    assert max_bundle(5.0, awg=26) == 0
    assert max_bundle(0.1, awg=24) == 1000  # exempt from the NEC table and barely warm


def test_bundle_inputs():
    with pytest.raises(PoEError, match="not an installation"):
        installation("buried")
    assert installation("Conduit").name == "conduit"
    with pytest.raises(PoEError, match="at least one"):
        bundle(0, 0.5)
    with pytest.raises(PoEError, match="Two or four"):
        bundle(10, 0.5, powered_pairs=3)
    with pytest.raises(PoEError, match="negative"):
        bundle(10, -0.5)


def test_derated_length():
    assert derated_horizontal_m(20) == 90
    assert derated_horizontal_m(40) == pytest.approx(90 / 1.08, abs=0.05)
    assert derated_horizontal_m(40, screened=True) > derated_horizontal_m(40)
    with pytest.raises(PoEError, match="up to 60"):
        derated_horizontal_m(70)


def test_the_calculations_still_import_from_copper_poe():
    """They moved to power.poe in #324; code written before still imports them from copper."""
    from ictdesign.copper import poe as old
    from ictdesign.power import poe as new

    for name in old.MOVED:
        assert getattr(old, name) is getattr(new, name)
    with pytest.raises(AttributeError, match="no attribute 'nothing'"):
        old.nothing  # noqa: B018 (the attribute access is the test)


def test_the_module_examples_run():
    import doctest

    from ictdesign.copper import poe as endpoints
    from ictdesign.power import poe as calculations

    for module in (endpoints, calculations):
        assert doctest.testmod(module).failed == 0


def test_allocated_w_holds_type_1_to_type_1_power():
    from ictdesign.power.poe import allocated_w

    assert allocated_w(3, "Type 1") == pytest.approx(15.4, abs=0.01)
    assert allocated_w(3, "Type 3") == 14.0 and allocated_w(8) == 90.0
    assert allocated_w(1, "Type 1") == pytest.approx(4.0, abs=0.01)  # as Class 1 allocates


# --- limit cases (docs/contributing.md#testing): under, at and over each limit -------------------

from ictdesign.power.poe import TEMPERATURE_RISE_LIMIT_C, BundleResult  # noqa: E402 (limit cases)


@pytest.mark.parametrize(("over_ohm", "fails"), [(-0.01, False), (0.0, False), (0.01, True)])
def test_a_channel_at_the_pse_design_resistance_passes(monkeypatch, over_ohm, fails):
    t = pse_type(2)  # a Type 2 PSE is designed for a 12.5 ohm pair set loop
    monkeypatch.setattr(Port, "conductor_ohm", lambda self: t.channel_ohm + over_ohm)
    r = port(Port("ap", pd_class=1), 2)
    assert any("designed for" in f for f in r.failures) is fails


@pytest.mark.parametrize(("budget_w", "denied"), [(60.01, ()), (60.0, ()), (59.99, ("b",))])
def test_a_switch_loaded_exactly_to_its_budget_denies_no_one(budget_w, denied):
    # Hand calculation: two Class 4 ports on a Type 4 PSE reserve 2 x 30 W = 60 W.
    ports = [Port("a", pd_class=4, priority=1), Port("b", pd_class=4)]
    r = budget(Switch("sw", budget_w), ports)
    assert r.demand_w == 60.0 and r.denied == denied
    assert r.passes is (not denied)


@pytest.mark.parametrize(
    ("rise_c", "fails"),
    [(TEMPERATURE_RISE_LIMIT_C - 0.1, False), (TEMPERATURE_RISE_LIMIT_C, False),
     (TEMPERATURE_RISE_LIMIT_C + 0.1, True)],
)  # fmt: skip
def test_a_bundle_rising_exactly_the_recommended_limit_passes(rise_c, fails):
    b = BundleResult(cables=24, current_per_pair_a=0.3, powered_pairs=4, awg=24,
                     installation=installation("air"), ambient_c=20.0, rating_c=60,
                     rise_c=rise_c, watts_per_m=0.1, nec_limit_a=None,
                     nec_allowed=True)  # fmt: skip
    assert any("TSB-184-A recommends" in f for f in b.failures) is fails


@pytest.mark.parametrize(("ambient_c", "fails"), [(44.9, False), (45.0, False), (45.1, True)])
def test_a_bundle_reaching_exactly_its_cable_rating_passes(ambient_c, fails):
    # A 10 °C rise over the ambient against a 55 °C rating: 45 °C ambient puts it at 55 °C.
    b = BundleResult(cables=24, current_per_pair_a=0.3, powered_pairs=4, awg=24,
                     installation=installation("air"), ambient_c=ambient_c, rating_c=55,
                     rise_c=10.0, watts_per_m=0.1, nec_limit_a=None,
                     nec_allowed=True)  # fmt: skip
    assert any("over its 55 °C rating" in f for f in b.failures) is fails
