"""Generator sizing against hand calculations, and each limit just under, at and just over."""

import math

import pytest

from ictdesign.power.generator import (
    Generator,
    GeneratorError,
    GeneratorLoad,
    calculate,
    recharge_w,
)


def kinds(r):
    return [p.kind for p in r.problems]


def test_loads_of_different_power_factor_add_as_kw_and_kvar():
    # 3 kW at 0.6 is 4 kvar; 5 kW at 1.0 is none: hypot(8, 4) = 8.944 kVA, not 5 + 5 = 10
    r = calculate(
        Generator("G", 10, 12.5), [GeneratorLoad("A", 3000, 0.6), GeneratorLoad("B", 5000)]
    )
    assert r.running_va == pytest.approx(1000 * math.hypot(8, 4), abs=0.1)
    assert r.load_pct == 80


@pytest.mark.parametrize(("watts", "bad"), [(9999, False), (10_000, False), (10_001, True)])
def test_the_kw_limit(watts, bad):
    assert (
        "overload" in kinds(calculate(Generator("G", 10, 12.5), [GeneratorLoad("A", watts)]))
    ) is bad


def test_a_derated_set_has_less_to_give():
    loads = [GeneratorLoad("A", 9000)]
    assert calculate(Generator("G", 10, 12.5), loads).passes
    assert "overload" in kinds(calculate(Generator("G", 10, 12.5, derating=0.85), loads))


@pytest.mark.parametrize(("start_va", "bad"), [(19_999, False), (20_000, False), (20_001, True)])
def test_the_starting_step_limit(start_va, bad):
    g = Generator("G", 10, 12.5, step_kva=20)
    assert ("start" in kinds(calculate(g, [GeneratorLoad("AC", 3000, 0.9, start_va)]))) is bad


def test_starting_two_units_apart_halves_the_step():
    g = Generator("G", 10, 12.5, step_kva=20)
    together = [GeneratorLoad(n, 3000, 0.9, 14_000) for n in ("AC-1", "AC-2")]
    apart = [together[0], GeneratorLoad("AC-2", 3000, 0.9, 14_000, step=2)]
    assert calculate(g, together).problems[0].refs == ("AC-1", "AC-2")
    assert calculate(g, apart).passes


def test_without_a_step_rating_the_start_stacks_on_what_runs():
    loads = [GeneratorLoad("UPS", 5000), GeneratorLoad("AC", 3000, 0.9, 8000, step=2)]
    assert "start" in kinds(calculate(Generator("G", 10, 12.5), loads))  # 5 + 8 = 13 kVA
    assert calculate(Generator("G", 10, 13), loads).passes


def test_fuel_is_read_between_the_makers_points_and_never_past_them():
    g = Generator("G", 10, 12.5, fuel_l_per_h=((0.5, 2.0), (1.0, 3.0)), tank_l=50)
    r = calculate(g, [GeneratorLoad("A", 7500)], runtime_target_h=20)
    assert (r.fuel_l_per_h, r.runtime_h, r.passes) == (2.5, 20.0, True)
    assert g.fuel_at(0.1) == 2.0
    assert g.fuel_at(1.01) is None
    short = calculate(g, [GeneratorLoad("A", 7500)], runtime_target_h=24)
    assert "at least 60 L" in short.problems[0].message


def test_a_runtime_that_cannot_be_shown_is_a_problem():
    r = calculate(Generator("G", 10, 12.5), [GeneratorLoad("A", 5000)], runtime_target_h=8)
    assert kinds(r) == ["fuel"]


def test_running_too_light_is_a_warning():
    r = calculate(Generator("G", 10, 12.5, min_load_pct=30), [GeneratorLoad("A", 2999)])
    assert kinds(r) == ["low-load"]
    assert r.passes
    assert not calculate(
        Generator("G", 10, 12.5, min_load_pct=30), [GeneratorLoad("A", 3000)]
    ).problems


def test_recharge():
    assert recharge_w(4000, hours=10, efficiency=0.8) == 500


@pytest.mark.parametrize(
    "make",
    [
        lambda: Generator("G", 0, 1),
        lambda: Generator("G", 10, 9),
        lambda: Generator("G", 10, 12, derating=0),
        lambda: Generator("G", 10, 12, step_kva=0),
        lambda: Generator("G", 10, 12, fuel_l_per_h=((1.0, 3), (0.5, 2))),
        lambda: GeneratorLoad("A", -1),
        lambda: GeneratorLoad("A", 1000, 0.5, starting_va=1500),
        lambda: recharge_w(100, hours=0, efficiency=1),
    ],
)
def test_what_cannot_be_described_is_refused(make):
    with pytest.raises(GeneratorError):
        make()
