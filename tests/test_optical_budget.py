from dataclasses import replace

import pytest

from ictdesign import api
from ictdesign.optical import budget
from ictdesign.optical.budget import (
    LossInput,
    OpticalError,
    PowerInput,
    calculate_loss,
    calculate_power,
)


class TestLossBudget:
    def test_adds_up_the_path_elements(self):
        r = calculate_loss(
            LossInput(
                1550, length_km=10, connector_count=4, connector_loss_db=0.5, splice_count=6,
                splice_loss_db=0.1, splitter="1x32", other_loss_db=1, margin_db=3,
            )
        )  # fmt: skip
        assert r.nominal_db == pytest.approx(0.28 * 10 + 4 * 0.5 + 6 * 0.1 + 17.5 + 1)
        assert r.total_db == pytest.approx(r.nominal_db + 3)
        assert [i.key for i in r.items] == ["fiber", "connectors", "splices", "splitter", "other"]

    def test_defaults_and_coefficient_by_wavelength(self):
        assert calculate_loss(LossInput(1310, length_km=10)).items[0].loss_db == pytest.approx(4.0)
        r = calculate_loss(
            LossInput(1550, length_km=10, attenuation_db_per_km=0.2, connector_count=2)
        )
        assert r.items[0].loss_db == pytest.approx(2.0)
        assert r.items[1].loss_db == pytest.approx(1.0)
        assert r.margin_db == 3

    def test_budget_check(self):
        ok = calculate_loss(LossInput(1550, length_km=10, connector_count=2, budget_db=20))
        assert ok.passes and ok.keeps_margin
        assert ok.remaining_db == pytest.approx(20 - ok.nominal_db)
        bad = calculate_loss(LossInput(1550, length_km=50, budget_db=10))
        assert not bad.passes and bad.used_pct > 100
        assert calculate_loss(LossInput(1550, length_km=10)).passes

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"wavelength_nm": 1500, "length_km": 1}, "supported wavelength"),
            ({"wavelength_nm": 1550, "length_km": -1}, "between"),
            ({"wavelength_nm": 1550, "splitter": "1x3"}, "not a supported splitter"),
        ],
    )
    def test_rejects_bad_input(self, kwargs, message):
        with pytest.raises(OpticalError, match=message):
            LossInput(**kwargs)

    def test_needs_something_to_add_up(self):
        with pytest.raises(OpticalError, match="at least one"):
            calculate_loss(LossInput(1550, length_km=0, margin_db=3))


class TestOneVerdict:
    """A transceiver's budget is compared with the link's own loss; the margin is reported apart."""

    LINK = LossInput(1310, length_km=6, connector_count=4, splice_count=2)  # loses 4.6 dB

    def test_a_link_within_the_optics_works_and_says_it_is_short_of_the_margin(self):
        power = calculate_power(PowerInput.from_loss("10gbase-lr", calculate_loss(self.LINK)))
        assert power.passes and not power.keeps_margin
        assert power.sensitivity_margin_db == pytest.approx(1.6)

    def test_the_loss_budget_gives_the_same_answer(self):
        loss = calculate_loss(replace(self.LINK, budget_db=6.2))
        assert loss.passes and not loss.keeps_margin
        assert loss.remaining_db == pytest.approx(1.6)

    @pytest.mark.parametrize("length_km", [5, 15, 25])
    def test_every_way_to_check_a_link_agrees(self, length_km):
        link = LossInput(1310, length_km=length_km, budget_db=6.2)
        loss = calculate_loss(link)
        power = calculate_power(PowerInput.from_loss("10gbase-lr", loss))
        said = api.power_budget("10gbase-lr", loss.nominal_db)
        assert loss.passes == power.passes == said["ok"]

    def test_the_margin_to_keep_can_be_given(self):
        loss = calculate_loss(self.LINK)
        power = calculate_power(PowerInput.from_loss("10gbase-lr", loss, design_margin_db=1))
        assert power.passes and power.keeps_margin

    def test_a_failing_link_keeps_no_margin(self):
        loss = calculate_loss(replace(self.LINK, length_km=20, margin_db=0))
        assert not calculate_power(PowerInput.from_loss("10gbase-lr", loss)).keeps_margin


class TestPowerBudget:
    def test_gpon_b_plus_budget(self):
        # G.984.2 Annex A: OLT launches +1.5 to +5 dBm, the ONU receives down to -27 dBm, with a
        # 0.5 dB path penalty: the budget closes over exactly the class's 28 dB.
        r = calculate_power(PowerInput.from_preset("gpon-b-plus", attenuation_max_db=20))
        assert r.max_attenuation_db == pytest.approx(1.5 + 27 - 0.5)
        assert r.min_attenuation_db == pytest.approx(5 + 8)
        assert r.rx_power_min_dbm == pytest.approx(-18.5)
        assert r.rx_power_max_dbm == pytest.approx(-15)
        assert r.sensitivity_margin_db == pytest.approx(8)
        assert r.overload_headroom_db == pytest.approx(7)
        assert r.passes

    def test_penalty_and_margin_reduce_the_budget(self):
        r = calculate_power(PowerInput.from_preset("gpon-c-plus", path_penalty_db=1, margin_db=3))
        assert r.max_attenuation_db == pytest.approx(3 + 30 - 1 - 3)
        assert r.preset.attenuation_range_db == (17, 32)

    def test_too_much_attenuation_fails(self):
        r = calculate_power(PowerInput.from_preset("gpon-b-plus", attenuation_max_db=30))
        assert r.too_lossy and (not r.passes) and ("exceeds" in r.problem)

    def test_too_little_attenuation_overloads(self):
        r = calculate_power(PowerInput.from_preset("gpon-b-plus", attenuation_max_db=5))
        assert r.overloaded and (not r.passes) and ("overloaded" in r.problem)

    def test_margin_is_required_above_sensitivity(self):
        ok = PowerInput.from_preset("gpon-b-plus", margin_db=3, attenuation_max_db=25)
        bad = PowerInput.from_preset("gpon-b-plus", margin_db=3, attenuation_max_db=26)
        assert calculate_power(ok).passes and not calculate_power(bad).passes

    def test_best_case_attenuation_drives_overload(self):
        r = calculate_power(
            PowerInput.from_preset("gpon-b-plus", attenuation_max_db=20, attenuation_min_db=10)
        )
        assert r.rx_power_max_dbm == pytest.approx(-5) and r.overloaded

    def test_no_usable_range(self):
        r = calculate_power(
            PowerInput.from_preset(
                "custom", launch_power_min_dbm=-10, launch_power_max_dbm=5,
                rx_sensitivity_dbm=-12, rx_overload_dbm=-3,
            )
        )  # fmt: skip
        assert not r.range_valid and (not r.passes) and ("no usable" in r.problem)

    @pytest.mark.parametrize(
        ("preset", "kwargs", "message"),
        [
            ("nope", {}, "equipment preset"),
            ("custom", {"launch_power_min_dbm": 9, "launch_power_max_dbm": 1}, "cannot exceed"),
            ("custom", {"rx_sensitivity_dbm": -5, "rx_overload_dbm": -10}, "higher than"),
            ("custom", {"attenuation_max_db": 5, "attenuation_min_db": 6}, "cannot exceed"),
            ("custom", {"margin_db": float("nan")}, "between"),
        ],
    )
    def test_rejects_bad_input(self, preset, kwargs, message):
        with pytest.raises(OpticalError, match=message):
            PowerInput.from_preset(preset, **kwargs)

    def test_transceiver_presets(self):
        wanted = {"1000base-lx": 1310, "1000base-bx10-d": 1490, "10gbase-er": 1550}
        for slug, nm in wanted.items():
            assert f"{nm} nm" in budget.POWER_PRESETS[slug].label
            inp = PowerInput.from_preset(slug)
            assert inp.launch_power_min_dbm <= inp.launch_power_max_dbm
            assert inp.rx_sensitivity_dbm < inp.rx_overload_dbm
        assert len({p.family for p in budget.POWER_PRESETS.values()}) == 4


# Limit cases (docs/contributing.md#testing): just under, exactly at and just over the budget.
@pytest.mark.parametrize(("budget_db", "passes"), [(3.51, True), (3.5, True), (3.49, False)])
def test_a_link_at_its_budget_passes(budget_db, passes):
    # Hand calculation: 10 km x 0.25 dB/km + 2 mated pairs x 0.5 dB, no margin = 3.5 dB.
    link = LossInput(1310, length_km=10, attenuation_db_per_km=0.25, connector_count=2,
                     connector_loss_db=0.5, margin_db=0, budget_db=budget_db)  # fmt: skip
    r = calculate_loss(link)
    assert r.total_db == pytest.approx(3.5)
    assert r.passes is passes


def test_float_noise_at_the_budget_still_passes():
    # 0.1 + 0.2 dB of other loss sums to 0.30000000000000004 dB: at a 0.3 dB budget, not over.
    r = calculate_loss(LossInput(1310, other_loss_db=0.1 + 0.2, margin_db=0, budget_db=0.3))
    assert r.total_db > 0.3 and r.passes


def test_equal_launch_powers_are_allowed_but_equal_receiver_limits_are_not():
    base = {"preset": "custom", "launch_power_min_dbm": -3, "launch_power_max_dbm": 2,
            "rx_sensitivity_dbm": -14, "rx_overload_dbm": 0}  # fmt: skip
    PowerInput(**{**base, "launch_power_min_dbm": 2})  # min = max: a fixed launch power
    with pytest.raises(OpticalError, match="cannot exceed"):
        PowerInput(**{**base, "launch_power_min_dbm": 2.1})
    PowerInput(**{**base, "rx_overload_dbm": -13.9})
    with pytest.raises(OpticalError, match="higher than receiver sensitivity"):
        PowerInput(**{**base, "rx_overload_dbm": -14})
