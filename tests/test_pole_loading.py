"""Pole and guy loading of aerial outside plant (pathways.pole_loading, #670 phase 2)."""

import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.aerial import Span, sag_tension, strand
from ictdesign.pathways.pole_loading import (
    DISCLAIMER,
    SCHEDULE_HEADER,
    PoleLoadingError,
    capacity_n_m,
    check,
    class_load_n,
    grade,
    guy_loads,
    loads,
    schedule,
)
from ictdesign.pathways.structures import Guy, Pole, StructureError
from ictdesign.provisions import covering
from ictdesign.spaces.site import Site
from ictdesign.units import ft_to_m, lbf_to_n

FIBER = CableLine.of("fiber-osp", 1)
H = ft_to_m(26)


def _site(points, *, poles_kw=None) -> Site:
    """Poles at ``points`` (mm) with one section of spans between them in order."""
    poles_kw = poles_kw or {}
    poles = [Pole(f"P-{i}", x, y, length_m=ft_to_m(40), **poles_kw.get(i, {}))
             for i, (x, y) in enumerate(points)]  # fmt: skip
    site = Site("S", poles=poles)
    site.pathways += [Span(f"S-{i}", (points[i], points[i + 1]), a=f"P-{i}", b=f"P-{i + 1}",
                           cables=(FIBER,), section="A", heights_m=(H, H))
                      for i in range(len(points) - 1)]  # fmt: skip
    return site


LINE = [(0, 0), (45000, 0), (90000, 0)]


def test_rows_read():
    assert class_load_n("1") == pytest.approx(lbf_to_n(4500))
    assert class_load_n("H6") > class_load_n("1") > class_load_n("7")
    assert class_load_n("10") is None
    b = grade("grade-b")
    assert (b.wind_factor, b.tension_factor, b.wood_strength_factor) == (2.5, 1.65, 0.65)
    assert "needs validation" in b.source
    with pytest.raises(PoleLoadingError, match="Unknown grade"):
        grade("grade-z")


def test_capacity_is_class_load_times_height_less_two_feet():
    p = Pole("P", 0, 0, length_m=ft_to_m(40))
    want = lbf_to_n(2400) * (p.height_m - ft_to_m(2)) * 0.65
    assert capacity_n_m(p) == pytest.approx(want)
    assert capacity_n_m(p, "grade-c") == pytest.approx(want / 0.65 * 0.85)
    assert capacity_n_m(Pole("S", 0, 0, length_m=12, material="steel", pole_class="X")) is None


def test_a_straight_line_cancels_and_dead_ends_pull_the_section_tension():
    site = _site(LINE)
    t = sag_tension("6m", 45, cables=(FIBER,)).loaded.tension_n * 1.65
    end, mid, _ = loads(site)
    assert end.tension_n == pytest.approx(t, rel=1e-3)
    assert mid.tension_n == pytest.approx(0, abs=1e-6)
    assert mid.spans == ("S-0", "S-1") and not mid.guyed
    # the dead end's moment is the pull at its height plus the wind on half a span
    assert end.moment_n_m == pytest.approx(t * H + end.wind_n * H, rel=1e-3)
    assert mid.wind_n == pytest.approx(2 * end.wind_n)


def test_an_angle_pulls_by_twice_the_tension_times_half_the_angle():
    angle = 30
    a = math.radians(angle)
    pts = [(0, 0), (45000, 0), (45000 + 45000 * math.cos(a), -45000 * math.sin(a))]
    site = _site(pts)
    t = sag_tension("6m", 45, cables=(FIBER,)).loaded.tension_n * 1.65
    mid = loads(site)[1]
    assert mid.tension_n == pytest.approx(2 * t * math.sin(a / 2), rel=1e-3)


def test_unguyed_dead_ends_fail_and_guys_carry_them():
    site = _site(LINE)
    problems = check(site)
    assert [p.kind for p in problems] == ["pole-loading", "pole-loading"]
    assert DISCLAIMER in problems[0].message and "unguyed pull" in problems[0].message
    guy = Guy(H, ft_to_m(20), 180, strand="10m", label="DG-1")
    site.poles[0].guys = (guy,)
    site.poles[2].guys = (Guy(H, ft_to_m(20), 0, strand="10m"),)
    assert check(site) == []
    (g0, g2) = guy_loads(site)
    t = loads(site)[0].tension_n
    assert g0.guy == "DG-1" and g2.guy == "guy 1"
    assert g0.tension_n == pytest.approx(t * guy.slope_factor)
    assert g0.allowed_n == pytest.approx(strand("10m").breaking_n * 0.9)
    assert loads(site)[0].residual_n == pytest.approx(0, abs=1e-6)


def test_a_guy_on_the_wrong_side_takes_nothing():
    site = _site(LINE, poles_kw={0: {"guys": (Guy(H, ft_to_m(20), 0),)}})
    (g, _) = (*guy_loads(site), None)
    assert g.tension_n == pytest.approx(0)
    assert any(p.kind == "pole-loading" and p.refs[0] == "P-0" for p in check(site))


def test_two_guys_share_an_angle():
    pts = [(0, 0), (45000, 0), (45000, -45000)]
    # the spans pull west and north (y runs south), so the guys lead east and south
    guys = (Guy(H, 6, 0), Guy(H, 6, 270))
    site = _site(pts, poles_kw={1: {"guys": guys}})
    mid = loads(site)[1]
    assert mid.residual_n == pytest.approx(0, abs=1e-6)
    east, south = guy_loads(site)
    assert east.tension_n == pytest.approx(south.tension_n)
    assert east.tension_n > 0


def test_overloaded_guy_and_anchor():
    weak = Guy(H, 1.0, 180, strand="6m", anchor_n=5000)
    site = _site(LINE, poles_kw={0: {"guys": (weak,)}, 2: {"guys": (Guy(H, 6, 0, "16m"),)}})
    kinds = [p.kind for p in check(site)]
    assert "guy" in kinds and "anchor" in kinds
    bad = _site(LINE, poles_kw={0: {"guys": (Guy(H, 6, 180, strand="99m"),)}})
    (p,) = check(bad)
    assert p.kind == "guy" and "99m" in p.message


def test_bad_guys():
    with pytest.raises(StructureError, match="more than 0"):
        Guy(0, 5, 0)
    with pytest.raises(StructureError, match="more than 0"):
        Guy(5, 0, 0)
    g = Guy(4, 3, 90)
    assert g.slope_factor == pytest.approx(5 / 3)
    assert g.direction == pytest.approx((0, -1))  # north on the page is -y


def test_schedule_and_site_check():
    site = _site(LINE)
    rows = schedule(site)
    assert len(rows) == 3 and all(len(r) == len(SCHEDULE_HEADER) for r in rows)
    assert rows[0][0] == "P-0" and rows[0][-1] == "no" and int(rows[0][7]) > 100
    steel = _site(LINE, poles_kw={0: {"material": "steel", "pole_class": "X"}})
    assert schedule(steel)[0][6] == ""
    assert [p.kind for p in site.check()].count("pole-loading") == 2


def test_unplaced_spans_load_nothing():
    site = Site("S", poles=[Pole("P-0", 0, 0, length_m=12), Pole("P-1", 45000, 0, length_m=12)])
    site.pathways.append(Span("S-0", ((0, 0), (45000, 0)), a="P-0", b="P-1", cables=(FIBER,)))
    assert loads(site) == [] and check(site) == []


def test_nesc_provisions_name_the_check():
    points = {p.point for p in covering("pathways.pole_loading.check")}
    assert points == {"loading/factors", "strength/wood-poles", "strength/guys"}
