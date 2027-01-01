"""Aerial spans, strand, sag and tension (pathways.aerial, #670 phase 2)."""

import itertools
import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways import systems
from ictdesign.pathways.aerial import (
    AerialError,
    Span,
    bundle,
    check,
    limit,
    loading,
    loadings,
    ruling_span_m,
    sag_tension,
    schedule,
    schedule_csv,
    sections,
    strand,
    strands,
    stringing,
)
from ictdesign.pathways.structures import Pole
from ictdesign.spaces.site import Site
from ictdesign.units import STANDARD_GRAVITY, f_to_c, ft_to_m, in_to_mm

FIBER = CableLine.of("fiber-osp", 1)


def _line(lengths_m, *, strand_slug="6m", cables=(FIBER,), section="A") -> Site:
    xs = [0.0]
    for x in lengths_m:
        xs.append(xs[-1] + x * 1000)
    site = Site("S", poles=[Pole(f"P-{i}", x, 0, length_m=ft_to_m(40)) for i, x in enumerate(xs)])
    site.pathways += [Span(f"S-{i}", ((xs[i], 0), (xs[i + 1], 0)), a=f"P-{i}", b=f"P-{i + 1}",
                           strand=strand_slug, cables=cables, section=section)
                      for i in range(len(lengths_m))]  # fmt: skip
    return site


def test_strands_get_heavier_and_stronger():
    rows = strands()
    assert [s.slug for s in rows] == ["6m", "10m", "16m", "25m"]
    for a, b in itertools.pairwise(rows):
        assert a.weight_kg_per_m < b.weight_kg_per_m and a.breaking_n < b.breaking_n
    s = strand("6m")
    assert s.diameter_mm == pytest.approx(6.35)
    assert s.breaking_n == pytest.approx(26689, rel=1e-4)  # 6,000 lbf
    assert s.thermal_per_c == pytest.approx(6.4e-6 * 1.8)


def test_loading_cases_convert():
    heavy = loading("heavy")
    assert heavy.ice_mm == pytest.approx(12.7)
    assert heavy.wind_pa == pytest.approx(191.52, rel=1e-4)  # 4 lb/ft²
    assert heavy.temperature_c == pytest.approx(f_to_c(0))
    assert heavy.ice_kg_per_m3 == pytest.approx(913.05, rel=1e-4)  # 57 lb/ft³
    assert [c.slug for c in loadings()] == ["heavy", "medium", "light"]
    assert loading("light").ice_mm == 0
    assert stringing().temperature_c == pytest.approx(f_to_c(60))
    assert limit().max_fraction == 0.6


def test_bundle_weight_and_diameter_by_hand():
    b = bundle("6m", [FIBER])
    s = strand("6m")
    assert b.weight_n_per_m == pytest.approx((s.weight_kg_per_m + 0.073) * STANDARD_GRAVITY)
    assert b.diameter_mm == pytest.approx(6.35 + 10.5)
    # heavy: 1/2 in of ice round 16.85 mm, 4 lb/ft² on the iced 42.25 mm, plus 0.30 lb/ft
    d, t = 16.85e-3, in_to_mm(0.5) / 1000
    ice = math.pi / 4 * ((d + 2 * t) ** 2 - d**2) * loading("heavy").ice_kg_per_m3 * 9.80665
    wind = loading("heavy").wind_pa * (d + 2 * t)
    want = math.hypot(b.weight_n_per_m + ice, wind) + loading("heavy").constant_n_per_m
    assert b.loaded_n_per_m(loading("heavy")) == pytest.approx(want)
    assert bundle("6m", [FIBER], bundle_mm=20).diameter_mm == 20


def test_ruling_span_by_hand():
    assert ruling_span_m([40]) == 40
    assert ruling_span_m([30, 45, 60]) == pytest.approx(math.sqrt((27000 + 91125 + 216000) / 135))


def test_stringing_tension_is_one_percent_sag():
    st = sag_tension("6m", 45)
    w0 = strand("6m").weight_kg_per_m * STANDARD_GRAVITY
    assert st.stringing_n == pytest.approx(w0 * 45**2 / (8 * 0.45))


def test_change_of_state_keeps_the_length_balance():
    st = sag_tension("10m", 50, cables=(FIBER, FIBER))
    s = strand("10m")

    def length(w, h):
        return 50 + w**2 * 50**3 / (24 * h**2)

    a, b = st.lashed, st.loaded
    lhs = length(b.weight_n_per_m, b.tension_n)
    rhs = length(a.weight_n_per_m, a.tension_n) * (
        1 + s.thermal_per_c * (b.temperature_c - a.temperature_c)
        + (b.tension_n - a.tension_n) / s.stiffness_n)  # fmt: skip
    assert lhs == pytest.approx(rhs, rel=1e-9)
    assert b.tension_n > a.tension_n  # ice, wind and cold tighten it
    assert b.sag_m(50) > a.sag_m(50)  # but the extra weight sags it more


def test_warmer_means_more_sag():
    st = sag_tension("6m", 45, cables=(FIBER,))
    cold, hot = st.at(-20), st.at(40)
    assert hot.sag_m(45) > st.lashed.sag_m(45) > cold.sag_m(45)
    assert st.at(st.lashed.temperature_c).tension_n == pytest.approx(st.lashed.tension_n)


def test_a_light_line_passes_and_a_long_heavy_one_does_not():
    assert check(_line([40, 45, 50])) == []
    big = tuple(CableLine.custom(25, 1, weight_kg_per_m=0.55, label="ribbon-864") for _ in range(4))
    found = check(_line([90, 95, 100], cables=big))
    assert [p.kind for p in found] == ["tension"]
    assert found[0].refs == ("A", "S-0", "S-1", "S-2")
    assert found[0].source == limit().source
    assert check(_line([90, 95, 100], cables=big, strand_slug="25m")) == []


def test_sections_and_their_ruling_span():
    site = _line([40, 50], section="")
    assert list(sections(site)) == ["S-0", "S-1"]  # no section: each its own
    site = _line([40, 50])
    rows = schedule(site)
    assert [r[6] for r in rows] == ["A", "A"]
    assert rows[0][7] == f"{ruling_span_m([40, 50]):.1f}"
    assert float(rows[1][10]) > float(rows[0][10])  # the longer span sags more
    assert schedule_csv(site).splitlines()[1].startswith("pathway:S-0,S-0,P-0,P-1,")


def test_one_section_is_one_strand():
    site = _line([40, 50])
    site.pathways[1] = Span("S-1", ((40000, 0), (90000, 0)), a="P-1", b="P-2", strand="10m",
                            cables=(FIBER,), section="A")  # fmt: skip
    assert [(p.kind, p.refs) for p in check(site)] == [("strand", ("A", "S-1"))]


def test_ends_must_be_poles():
    site = _line([40])
    site.pathways.append(Span("X", ((0, 5000), (40000, 5000)), a="P-0", b="P-9"))
    kinds = [(p.kind, p.refs, p.severity) for p in check(site)]
    assert ("end", ("X", "P-9"), "error") in kinds
    assert ("end", ("X", "P-0"), "warning") in kinds  # 5 m from P-0


def test_bad_spans_are_refused():
    with pytest.raises(AerialError, match="Unknown strand"):
        Span("X", ((0, 0), (1, 0)), strand="1m")
    with pytest.raises(AerialError, match="two points"):
        Span("X", ((0, 0), (1, 0), (2, 0)))
    with pytest.raises(AerialError, match="longer than 0"):
        Span("X", ((0, 0), (0, 0)))
    with pytest.raises(AerialError, match="no weight"):
        bundle("6m", [CableLine.custom(10, 1)])
    with pytest.raises(AerialError, match="Unknown loading"):
        loading("arctic")
    with pytest.raises(AerialError, match="ruling span"):
        sag_tension("6m", 0)


def test_pole_lines_are_pathway_systems():
    site = _line([40, 45, 50])
    t = systems.create(site, "Pole line 1", connected_to="S-0")
    assert t.pathway_names == ("S-0", "S-1", "S-2")
    assert {s.carrier for s in t.sections} == {"strand"}
    assert site.check() == []
