import pytest

from ictdesign.network import pon
from ictdesign.network.pon import PonError, path_class, path_classes
from ictdesign.optical.budget import POWER_PRESETS, PowerInput, calculate_power


@pytest.mark.parametrize("c", path_classes(), ids=lambda c: c.slug)
def test_every_class_is_balanced_and_sourced(c):
    # Each Recommendation sets launch, sensitivity and penalty so that both directions close
    # over exactly the class's maximum loss.
    assert c.balanced, c.slug
    assert c.min_loss_db < c.max_loss_db
    assert c.downstream.min_loss_db <= c.min_loss_db + 1e-9  # no overload at the class minimum
    assert c.upstream.min_loss_db <= c.min_loss_db + 1e-9
    assert c.source.startswith("Recommendation ITU-T")
    assert c.downstream_nm[0] < c.downstream_nm[1] and c.upstream_nm[0] < c.upstream_nm[1]


def test_xgs_pon_n1_by_hand():
    # G.9807.1 Tables B.9.3 and B.9.4: downstream +2 dBm less -28 dBm less 1 dB penalty = 29 dB;
    # upstream +4 dBm less -26 dBm less 1 dB = 29 dB; overload -9 and -5 dBm set 14 dB.
    c = path_class("xgs-pon-n1")
    assert c.range_db == (14, 29)
    assert c.downstream.max_loss_db == pytest.approx(29) and c.upstream.max_loss_db == 29
    assert c.downstream.min_loss_db == 14 and c.upstream.min_loss_db == 14
    assert c.upstream.receiver_power_dbm(29) == (-25, -20)
    assert c.system.upstream_gbit_s == pytest.approx(9.95328)


def test_classes_by_system():
    assert [c.name for c in path_classes("gpon")] == ["B+", "C+"]
    assert [c.name for c in path_classes("xgs-pon")] == ["N1", "N2", "E1", "E2"]
    assert path_class("gpon-c-plus").upstream_nm == (1290, 1330)  # G.984.5 reduced band
    assert path_class("gpon-b-plus").upstream_nm == (1260, 1360)


def test_differential_distance():
    dd = pon.differential_distances("xgs-pon")
    assert [(d.slug, d.max_km, d.downstream_penalty_db) for d in dd] == [
        ("dd20", 20, 1), ("dd40", 40, 2)
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: path_class("gpon-d"), "not a PON class"),
        (lambda: pon.system("epon"), "not a PON system"),
        (lambda: path_classes("epon"), "not a PON system"),
        (lambda: path_class("gpon-b-plus").link("sideways"), "not a direction"),
    ],
)
def test_errors(call, message):
    with pytest.raises(PonError, match=message):
        call()


def test_power_presets_follow_the_data():
    for c in path_classes():
        down, up = POWER_PRESETS[c.slug], POWER_PRESETS[f"{c.slug}-up"]
        assert down.rx_sensitivity_dbm == c.downstream.sensitivity_dbm
        assert up.rx_sensitivity_dbm == c.upstream.sensitivity_dbm
        assert down.attenuation_range_db == up.attenuation_range_db == c.range_db
        r = calculate_power(PowerInput.from_preset(c.slug))
        assert r.max_attenuation_db == pytest.approx(c.max_loss_db)
    assert POWER_PRESETS["xgs-pon-e2"].wavelength_nm == 1577
    assert POWER_PRESETS["xgs-pon-e2-up"].wavelength_nm == 1270
    assert POWER_PRESETS["gpon-b-plus-up"].wavelength_nm == 1310


def test_ont_losses_take_the_class_wavelength():
    plan = pon.gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
    down = pon.ont_losses(plan, pon_class="xgs-pon-n1", write=False)["ont-1"]
    up = pon.ont_losses(plan, pon_class="xgs-pon-n1-up", write=False)["ont-1"]
    # 2.46 km of fiber: 0.30 dB/km at 1577 nm, 0.47 dB/km at 1270 nm (G.652.D extended).
    assert up.loss.total_db - down.loss.total_db == pytest.approx(2.46 * (0.47 - 0.30))
    assert down.range_db == (14, 29)
