"""Attachments and clearances of aerial spans (pathways.aerial, #670 phase 2)."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.aerial import (
    AerialError,
    Crossing,
    Span,
    check,
    clearance_states,
    clearances,
    separation,
    spacing,
    surface,
    surfaces,
)
from ictdesign.pathways.structures import Attachment, Pole, StructureError
from ictdesign.provisions import covering, document, resolves
from ictdesign.spaces.site import Site
from ictdesign.units import f_to_c, ft_to_m, in_to_mm

FIBER = CableLine.of("fiber-osp", 1)
POWER = (Attachment(ft_to_m(30), "neutral", owner="Utility"),
         Attachment(ft_to_m(34), "supply", owner="Utility"))  # fmt: skip
TWENTY_SIX_FT = (ft_to_m(26), ft_to_m(26))


def _site(heights=TWENTY_SIX_FT, *, span_m=45.0, attachments=POWER, crossings=(),
          grades_mm=(0.0, 0.0), length_ft=40) -> Site:  # fmt: skip
    poles = [Pole(f"P-{i}", i * span_m * 1000, 0, length_m=ft_to_m(length_ft), grade_mm=g,
                  attachments=attachments) for i, g in enumerate(grades_mm)]  # fmt: skip
    site = Site("S", poles=poles)
    site.pathways.append(Span("S-0", ((0, 0), (span_m * 1000, 0)), a="P-0", b="P-1",
                              cables=(FIBER,), heights_m=heights, crossings=crossings))  # fmt: skip
    return site


def test_rows_read_and_convert():
    assert {s.slug for s in surfaces()} >= {"road", "pedestrian", "railroad", "water"}
    assert surface("road").clearance_m == pytest.approx(ft_to_m(15.5))
    assert surface("pedestrian").clearance_m == pytest.approx(ft_to_m(9.5))
    s = separation("supply")
    assert s.separation_m == pytest.approx(in_to_mm(40) / 1000) and s.below
    assert not separation("communication").below
    hot, ice = clearance_states()
    assert hot.temperature_c == pytest.approx(f_to_c(120)) and not hot.iced
    assert ice.temperature_c == pytest.approx(0) and ice.iced
    for slug in ("road", "railroad"):
        assert "needs validation" in surface(slug).source
    with pytest.raises(AerialError, match="Unknown surface"):
        surface("moat")
    with pytest.raises(AerialError, match="No separation"):
        separation("cable-tv")


def test_level_span_lowest_at_mid_span_less_the_worse_sag():
    site = _site()
    (c,) = clearances(site)
    assert c.where == "span" and c.station_m == pytest.approx(22.5)
    # the iced state sags more than the hot one for this light fiber bundle
    assert c.state == "ice"
    assert c.clearance_m < ft_to_m(26) and c.ok
    assert check(site) == []


def test_uneven_heights_match_a_brute_force_low_point():
    site = _site((ft_to_m(30), ft_to_m(22)))
    (c,) = clearances(site)
    # the lowest point moves toward the lower attachment
    assert c.station_m > 22.5
    span = 45.0
    ha, hb = ft_to_m(30), ft_to_m(22)
    level = clearances(_site((ft_to_m(26), ft_to_m(26))))[0]
    sag = ft_to_m(26) - level.clearance_m
    brute = min(ha + (hb - ha) * x / span - 4 * sag * x * (span - x) / span**2
                for x in (i * span / 4500 for i in range(4501)))  # fmt: skip
    assert c.clearance_m == pytest.approx(brute, abs=1e-3)


def test_a_low_span_fails_its_surface_and_raising_it_fixes_it():
    low = _site((ft_to_m(16), ft_to_m(16)))
    (p,) = [p for p in check(low) if p.kind == "clearance"]
    assert "S-0" in p.refs and "needs 4.72 m" in p.message and p.source
    assert not [p for p in check(_site((ft_to_m(20), ft_to_m(20)))) if p.kind == "clearance"]


def test_crossings_take_their_own_surface_and_grade():
    road = Crossing(20, "road", label="Main St")
    crown = Crossing(20, "road", grade_mm=500, label="Crown")
    rail = Crossing(30, "railroad", label="Spur")
    site = _site((ft_to_m(24), ft_to_m(24)), crossings=(road, crown, rail))
    by = {c.where: c for c in clearances(site)}
    assert by["Crown"].clearance_m == pytest.approx(by["Main St"].clearance_m - 0.5)
    assert by["Spur"].required_m == pytest.approx(ft_to_m(23.5)) and not by["Spur"].ok
    (p,) = [p for p in check(site) if p.kind == "clearance"]
    assert "over Spur" in p.message
    with pytest.raises(AerialError, match="station"):
        Crossing(-1)


def test_ground_between_poles_of_different_grades():
    # heights are above each pole's own grade, so a slope changes nothing at the span
    flat = clearances(_site())[0]
    slope = clearances(_site(grades_mm=(0.0, 2000.0)))[0]
    assert slope.clearance_m == pytest.approx(flat.clearance_m)
    # a crossing with its own grade is measured from it
    level = Crossing(22.5, "road", grade_mm=1000, label="Road")
    on = {c.where: c for c in clearances(_site(grades_mm=(0.0, 2000.0), crossings=(level,)))}
    assert on["Road"].clearance_m == pytest.approx(flat.clearance_m, abs=0.01)


def test_spacing_below_neutral_and_supply():
    site = _site((ft_to_m(27), ft_to_m(27)))
    rows = [g for g in spacing(site) if g.pole == "P-0"]
    assert {(g.upper, g.lower) for g in rows} == {("Utility supply", "S-0"),
                                                  ("Utility neutral", "S-0")}  # fmt: skip
    assert all(g.ok for g in rows)
    close = _site((ft_to_m(28.5), ft_to_m(28.5)))
    problems = [p for p in check(close) if p.kind == "separation"]
    assert len(problems) == 2 and "need 0.76 m" in problems[0].message


def test_communication_above_supply_is_inverted():
    above = (Attachment(ft_to_m(20), "supply", owner="Utility"),)
    site = _site((ft_to_m(26), ft_to_m(26)), attachments=above)
    g = next(g for g in spacing(site) if g.pole == "P-0")
    assert g.inverted and not g.ok
    assert any("communication goes at least" in p.message for p in check(site))


def test_communication_attachments_keep_apart_but_a_line_through_a_pole_is_one_strand():
    other = (Attachment(ft_to_m(26.5), "communication", owner="CATV"),)
    site = _site((ft_to_m(26), ft_to_m(26)), attachments=other)
    g = next(g for g in spacing(site) if g.pole == "P-0")
    assert g.upper == "CATV communication" and not g.ok
    # two spans meeting at a pole at one height are one strand, not two attachments
    poles = [Pole(f"P-{i}", i * 45000, 0, length_m=ft_to_m(40)) for i in range(3)]
    line = Site("L", poles=poles)
    line.pathways += [Span(f"S-{i}", ((i * 45000, 0), ((i + 1) * 45000, 0)), a=f"P-{i}",
                           b=f"P-{i + 1}", cables=(FIBER,), section="A",
                           heights_m=(ft_to_m(26), ft_to_m(26))) for i in range(2)]  # fmt: skip
    assert spacing(line) == [] and check(line) == []


def test_attachment_above_the_pole_top():
    site = _site((ft_to_m(36), ft_to_m(26)), attachments=())
    (p,) = [p for p in check(site) if p.kind == "attachment"]
    assert "P-0" in p.refs and "stands 10.36 m" in p.message


def test_bad_attachments_and_heights():
    with pytest.raises(StructureError, match="Unknown attachment kind"):
        Attachment(5, "cable-tv")
    with pytest.raises(StructureError, match="more than 0"):
        Attachment(0)
    with pytest.raises(AerialError, match="heights_m"):
        Span("S", ((0, 0), (1000, 0)), heights_m=(5,))
    with pytest.raises(AerialError, match="Unknown surface"):
        Span("S", ((0, 0), (1000, 0)), over="moat")


def test_unplaced_spans_have_no_clearances():
    site = _site(())
    assert clearances(site) == []
    assert [g for g in spacing(site) if "S-0" in (g.upper, g.lower)] == []


def test_nesc_provisions_name_the_checks():
    nesc = document("nesc")
    assert nesc["clearances/ground"].check == "pathways.aerial.clearances"
    assert nesc.coverage_of("clearances/mid-span") == "not-covered"
    for p in nesc.provisions:
        if p.check:
            assert resolves(p.check), p.point
    assert {p.point for p in covering("pathways.aerial.spacing")} == {
        "clearances/at-structure", "clearances/streetlight"}  # fmt: skip
