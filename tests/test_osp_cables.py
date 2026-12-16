"""Outside plant cable types (cabling.osp, #670 phase 3)."""

import pytest

from ictdesign.cabling.osp import (
    CONSTRUCTIONS,
    PLACEMENTS,
    OspCableError,
    check_placement,
    osp_cable,
    osp_cables,
)
from ictdesign.pathways.aerial import Span, bundle, check
from ictdesign.pathways.structures import Pole
from ictdesign.spaces.site import Site


def test_every_construction_has_a_row_and_every_row_is_consistent():
    rows = osp_cables()
    assert {c.construction for c in rows} == set(CONSTRUCTIONS)
    for c in rows:
        assert (c.fibers > 0) != (c.pairs > 0), c.slug
        assert c.placements and set(c.placements) <= set(PLACEMENTS)
        assert "needs validation" in c.source
        if c.max_tension_n and c.long_term_tension_n:
            assert c.long_term_tension_n < c.max_tension_n
        if c.min_bend_radius_mm and c.long_term_bend_radius_mm:
            assert c.long_term_bend_radius_mm <= c.min_bend_radius_mm
        # a self-supporting type says how far it spans; others don't
        assert (c.max_span_m is not None) == ("self-support" in c.placements), c.slug
        if c.dielectric:
            assert not c.armored and c.construction != "filled-copper"
    assert all(c.filled for c in osp_cables(construction="filled-copper"))


def test_filters():
    assert [c.slug for c in osp_cables(placement="microduct")] == ["micro-288"]
    buried = {c.slug for c in osp_cables(placement="buried")}
    assert "direct-buried-96" in buried and "loose-tube-144" not in buried
    assert {c.construction for c in osp_cables(construction="ribbon")} == {"ribbon"}
    with pytest.raises(OspCableError, match="Unknown placement"):
        osp_cables(placement="orbit")
    with pytest.raises(OspCableError, match="Unknown construction"):
        osp_cables(construction="tight-buffer")
    with pytest.raises(OspCableError, match="Unknown OSP cable type"):
        osp_cable("nope")


def test_line_carries_the_limits():
    c = osp_cable("ribbon-288")
    line = c.line(3, label="Feeder")
    assert (line.count, line.label, line.od_mm) == (3, "Feeder", c.od_mm)
    assert line.weight_kg_per_m == c.weight_kg_per_m
    assert line.max_tension_n == c.max_tension_n
    assert line.min_bend_radius_mm == c.min_bend_radius_mm
    copper = osp_cable("filled-copper-100-24awg").line()
    assert copper.max_tension_n is None


def test_placement_checks():
    assert check_placement("loose-tube-144", "lashed") == []
    (msg,) = check_placement("ribbon-864", "lashed")
    assert "may go in duct, not lashed" in msg
    assert check_placement("adss-144", "self-support", span_m=120) == []
    (msg,) = check_placement("drop-flat-12", "self-support", span_m=75)
    assert "rated for 60 m" in msg
    with pytest.raises(OspCableError, match="Unknown placement"):
        check_placement("adss-144", "orbit")


def test_a_lashed_osp_cable_loads_a_span():
    fiber = osp_cable("loose-tube-144").line()
    b = bundle("6m", (fiber,))
    assert b.diameter_mm > fiber.od_mm
    site = Site("S", poles=[Pole("P-0", 0, 0, length_m=12), Pole("P-1", 45000, 0, length_m=12)])
    site.pathways.append(Span("S-0", ((0, 0), (45000, 0)), a="P-0", b="P-1", cables=(fiber,)))
    assert check(site) == []
