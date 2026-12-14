import doctest

import pytest

from ictdesign.power import conductors as module
from ictdesign.power.conductors import (
    COPPER_ALPHA_PER_C,
    ConductorError,
    conductor,
    loop_ohm,
    material,
    parse,
    resistance_ohm,
    size,
    size_for_drop,
    sizes,
    voltage_drop_v,
)


def test_the_module_examples_run():
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize(
    ("text", "slug"),
    [("24 AWG", "24awg"), ("#24", "24awg"), ("24awg", "24awg"), ("4/0", "4-0awg"),
     ("0000", "4-0awg"), ("00 AWG", "2-0awg"), ("1/0 awg", "1-0awg"), ("250 kcmil", "250kcmil"),
     ("250 MCM", "250kcmil"), ("1.5 mm²", "1-5mm2"), ("1,5 mm2", "1-5mm2"), ("1-5mm2", "1-5mm2"),
     (2.5, "2-5mm2"), (10, "10mm2")],
)  # fmt: skip
def test_sizes_read_every_way_drawings_write_them(text, slug):
    assert size(text).slug == slug


def test_unknown_sizes_materials_and_strandings_are_refused():
    for bad in ("41 AWG", "7/0", "251 kcmil", "3 mm²", "big"):
        with pytest.raises(ConductorError, match="not a conductor size"):
            size(bad)
    with pytest.raises(ConductorError, match="not a conductor material"):
        material("gold")
    with pytest.raises(ConductorError, match="not a stranding"):
        conductor("16 AWG", stranding="braided")
    with pytest.raises(ConductorError, match="not a size system"):
        sizes("imperial")


def test_sizes_run_thinnest_first_in_each_system():
    awg = sizes("awg")
    assert awg[0].text == "40 AWG" and awg[-1].text == "4/0 AWG" and len(awg) == 44
    assert [s.text for s in sizes("kcmil")][:2] == ["250 kcmil", "300 kcmil"]
    assert sizes("metric")[0].text == "0.5 mm²" and sizes("metric")[-1].text == "300 mm²"
    areas = [s.area_mm2 for s in sizes()]
    assert areas == sorted(areas)


def test_materials_by_slug_code_symbol_or_name():
    assert material("cu") is material("CU") is material("Cu") is material("copper")
    assert [m.code for m in module.materials()] == ["CU", "TC", "AL", "CCA", "CCS"]
    assert material("cu").alpha_per_c == COPPER_ALPHA_PER_C


def test_awg_resistance_matches_the_published_tables():
    # NBS Handbook 100, Table 2 (solid, ohm per 1000 ft at 20 °C)
    for gauge, per_kft in [(22, 16.14), (23, 20.36), (24, 25.67), (26, 40.81), (28, 64.90)]:
        c = conductor(f"{gauge} AWG", stranding="solid")
        assert c.ohm_per_km_20c * 0.3048 == pytest.approx(per_kft, rel=5e-4), gauge
    # ASTM B8-11, Table 3 (concentric stranding, ohm per 1000 ft at 20 °C)
    for text, per_kft in [("10 AWG", 1.02), ("24 AWG", 26.1), ("250 kcmil", 0.0423)]:
        c = conductor(text, stranding="stranded")
        assert c.ohm_per_km_20c * 0.3048 == pytest.approx(per_kft, rel=5e-3), text


def test_metric_resistance_is_iec_60228s_maximum_by_class():
    assert conductor("1.5 mm² Cu").ohm_per_km_20c == 12.1
    assert conductor("1.5 mm² Cu flexible").ohm_per_km_20c == 13.3
    assert conductor("1.5 mm² TC flexible").ohm_per_km_20c == 13.7
    assert conductor("1.5 mm² Cu").basis == "maximum"
    al = conductor("16 mm² Al")
    assert al.basis == "computed" and al.ohm_per_km_20c == pytest.approx(
        0.028264 / 16 * 1000 * 1.02, rel=1e-4
    )


def test_other_materials_are_worked_out_from_their_resistivity():
    cu, tc = conductor("20 AWG Cu"), conductor("20 AWG TC")
    assert tc.ohm_per_km_20c / cu.ohm_per_km_20c == pytest.approx(0.15940 / 8.89 / 0.017241,
                                                                  rel=1e-3)  # fmt: skip
    assert conductor("12 AWG CCA").ohm_per_km_20c > conductor("12 AWG Cu").ohm_per_km_20c
    assert conductor("12 AWG CCS").ohm_per_km_20c > conductor("12 AWG CCA").ohm_per_km_20c
    with pytest.raises(ConductorError, match="strand diameter"):
        conductor("6 AWG TC").ohm_per_km_20c  # noqa: B018 (the property raises)
    with pytest.raises(ConductorError, match="No flexible resistance"):
        conductor("16 AWG Cu flexible").ohm_per_km_20c  # noqa: B018 (the property raises)


def test_text_and_slugs_round_trip():
    for s in sizes():
        for m in ("cu", "al"):
            for stranding in ("solid", "stranded"):
                c = conductor(s, m, stranding=stranding)
                assert parse(c.text) == c == conductor(c.slug)
    assert conductor("16 AWG").text == "16 AWG Cu"
    assert conductor("6 AWG").text == "6 AWG Cu" and conductor("6 AWG").stranding == "stranded"
    assert conductor("16 AWG Cu stranded").slug == "16awg-cu-stranded"
    assert parse("16 awg cu stranded").text == "16 AWG Cu stranded"
    assert conductor("2.5 mm2 tc flexible").text == "2.5 mm² TC flexible"
    assert conductor("4/0 AWG Al").material_code == "AL"


def test_resistance_with_length_and_temperature():
    c = conductor("12 AWG Cu")
    assert resistance_ohm(c, 1000) == c.ohm_per_km_20c
    assert resistance_ohm(c, 100, temperature_c=75) == pytest.approx(
        c.ohm_per_km_20c / 10 * (1 + 0.00393 * 55)
    )
    assert loop_ohm(c, 50) == pytest.approx(2 * resistance_ohm(c, 50))
    assert loop_ohm(c, 50, sets=2) == pytest.approx(resistance_ohm(c, 50))
    with pytest.raises(ConductorError, match="negative"):
        resistance_ohm(c, -1)
    with pytest.raises(ConductorError, match="at least one"):
        loop_ohm(c, 1, sets=0)
    with pytest.raises(ConductorError, match="No temperature coefficient"):
        resistance_ohm(conductor("12 AWG CCA"), 10, temperature_c=40)
    assert resistance_ohm(conductor("12 AWG CCA"), 10) > 0


def test_voltage_drop_and_sizing_for_a_drop():
    c = conductor("6 AWG Cu")
    assert voltage_drop_v(c, 25, 30) == round(25 * loop_ohm(c, 30), 2)
    with pytest.raises(ConductorError, match="negative"):
        voltage_drop_v(c, -1, 30)
    pick = size_for_drop(25, 30, 1.0)
    assert voltage_drop_v(pick, 25, 30) <= 1.0
    thinner = sizes("awg")[sizes("awg").index(pick.size) - 1]
    assert 25 * loop_ohm(conductor(thinner), 30) > 1.0
    assert size_for_drop(25, 30, 1.0, material_name="al").area_mm2 > pick.area_mm2
    assert size_for_drop(25, 30, 1.0, system="metric").size.system == "metric"
    with pytest.raises(ConductorError, match="parallel sets"):
        size_for_drop(2000, 500, 0.5)
    with pytest.raises(ConductorError, match="more than 0 V"):
        size_for_drop(1, 1, 0)


def test_bonding_reads_its_sizes_from_the_shared_table():
    from ictdesign.spaces.bonding import area_kcmil

    assert area_kcmil("6 AWG") == size("6 AWG").area_kcmil
    assert area_kcmil("4/0") == pytest.approx(211.6, rel=1e-3)  # NEC Chapter 9, Table 8
