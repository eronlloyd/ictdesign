import math

import pytest

from ictdesign.network import pon
from ictdesign.network.pon import PonError, plan_area, plan_areas


def test_demand_by_hand():
    # 250 units, 35 % take, 20 % growth: ceil(250 x 0.35 x 1.2) = 105 subscribers; 10 % spares
    # = 25, so 275 outputs; at 1:32 that is ceil(275 / 32) = 9 splitters, ports from
    # ceil(105 / 32) = 4 to 9, fill 105 / 288.
    p = plan_area("A", 250, distance_m=3000, take_rate_pct=35, growth_pct=20, split=32)
    assert (p.subscribers, p.spares, p.outputs_needed) == (105, 25, 275)
    c = p.chosen
    assert c.split == 32 and c.splitters == 9 and c.olt_ports == (4, 9)
    assert c.fill_pct == pytest.approx(100 * 105 / 288)
    assert p.passes


def test_fit_follows_the_budget_at_the_distance():
    p = plan_area("A", 100, distance_m=6000, pon_class="gpon-b-plus")
    for o in p.options:
        b = pon.ont_budgets(pon.gpon([o.split], feeder_m=5950, drop_m=50), write=False)["ont-1"]
        assert o.fits == b.passes or (o.fits and not b.passes and o.needs_attenuator)
        assert o.keeps_margin == (o.fits and o.margin_db >= 3)
    # A 1:64 works here with less than 3 dB to spare, so the planner takes the 1:32.
    assert p.options[-1].fits and not p.options[-1].keeps_margin
    assert p.chosen.split == max(o.split for o in p.options if o.keeps_margin) == 32
    # XGS-PON E2 has 7 dB more than B+: a 1:64 fits far further out.
    assert plan_area("A", 100, distance_m=15000, pon_class="xgs-pon-e2").chosen.split == 64


def test_reach_stops_a_split_that_the_budget_allows():
    p = plan_area("A", 16, distance_m=22000, pon_class="gpon-c-plus", splits=(8,))
    assert p.options[0].fits  # C+ reaches 60 km
    q = plan_area("A", 16, distance_m=22000, pon_class="gpon-b-plus", splits=(8,))
    assert not q.options[0].fits and "fiber distance" in q.options[0].why
    assert q.chosen is None and "No split ratio fits A" in q.problems[0]


def test_a_fixed_split_that_does_not_fit_is_reported():
    p = plan_area("A", 100, distance_m=15000, split=64)
    assert p.chosen.split == 64 and not p.passes
    assert p.problems[0].startswith("1:64 does not fit A: Over the power budget")


def test_short_paths_need_an_attenuator():
    p = plan_area("A", 8, distance_m=200, splits=(8,))
    assert p.options[0].needs_attenuator


def test_growth_never_passes_the_units_and_no_subscribers():
    assert plan_area("A", 10, distance_m=1000, take_rate_pct=100, growth_pct=50).subscribers == 10
    z = plan_area("A", 10, distance_m=1000, take_rate_pct=0)
    assert z.subscribers == 0 and z.chosen.olt_ports == (0, 0) and z.chosen.fill_pct == 0


def test_desks_for_a_passive_optical_lan():
    p = plan_area("Floor 3", 96, distance_m=800, unit="desks", spare_pct=25)
    assert p.unit == "desks" and p.outputs_needed == 120
    assert p.chosen.splitters == math.ceil(120 / p.chosen.split)


def test_several_areas():
    p = plan_areas([{"name": "A", "units": 64, "distance_m": 2000},
                    {"name": "B", "units": 32, "distance_m": 2000, "take_rate_pct": 50}],
                   spare_pct=0)  # fmt: skip
    assert p.subscribers == 64 + 16
    assert p.splitters == sum(a.chosen.splitters for a in p.areas)
    assert p.olt_ports == (sum(a.chosen.olt_ports[0] for a in p.areas),
                           sum(a.chosen.olt_ports[1] for a in p.areas))  # fmt: skip
    assert p.passes
    with pytest.raises(PonError, match="has no units"):
        plan_areas([{"name": "A", "distance_m": 1}])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"units": 0},
        {"units": 2.5},
        {"unit": "rooms"},
        {"take_rate_pct": 120},
        {"growth_pct": -1},
        {"spare_pct": 101},
        {"distance_m": 0},
        {"distance_m": 100, "drop_m": 200},
        {"pon_class": "nope"},
    ],
)
def test_errors(kwargs):
    args = {"units": 10, "distance_m": 1000} | kwargs
    with pytest.raises(PonError):
        plan_area("A", args.pop("units"), **args)
