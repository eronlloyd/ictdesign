"""Duct assignment through a run of maintenance holes (routing.site, #670 phase 4)."""

import pytest

from ictdesign.cabling.osp import Placement
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Pole, Structure
from ictdesign.pathways.underground import DuctRoute, UndergroundError
from ictdesign.routing.site import (
    DUCT_SCHEDULE_HEADER,
    Position,
    assign_ducts,
    duct_schedule,
)
from ictdesign.spaces.site import Site

MH = "mh-6x12x7-h20"


def _site(*, ducts=(4, 4, 4), innerducts=(3, 3, 3), rows=2) -> Site:
    """MH-0 to MH-3 joined by D-0 .. D-2, then a riser to P-1 and a span to P-2."""
    site = Site("S", structures=[Structure(f"MH-{i}", i * 150000, 0, MH, setting="roadway")
                                 for i in range(4)])  # fmt: skip
    for i, (n, k) in enumerate(zip(ducts, innerducts, strict=True)):
        site.pathways.append(DuctRoute(f"D-{i}", ((i * 150000, 0), ((i + 1) * 150000, 0)),
                                       a=f"MH-{i}", b=f"MH-{i + 1}", ducts=n, rows=min(rows, n),
                                       innerducts=k, innerduct_mm=35 if k else 0,
                                       elevation_mm=-900))  # fmt: skip
    site.poles += [Pole("P-1", 455000, 0, length_m=12.2), Pole("P-2", 500000, 0, length_m=12.2)]
    site.pathways += [DuctRoute("D-R", ((450000, 0), (455000, 0)), a="MH-3", b="P-1"),
                      Span("S-1", ((455000, 0), (500000, 0)), a="P-1", b="P-2")]  # fmt: skip
    return site


RUN = ("D-0", "D-1", "D-2")


def test_positions_name_ducts_and_innerducts():
    assert Position("B2").name == "B2" and Position("A1", 3).name == "A1/3"


def test_each_cable_keeps_its_innerduct_through_the_run():
    site = _site()
    site.cables += [Placement(f"F-{i}", "loose-tube-144", RUN) for i in range(5)]
    a = assign_ducts(site)
    got = {c: {p.name for _, p in ps} for c, ps in a.positions.items()}
    assert got == {"F-0": {"A1/1"}, "F-1": {"A1/2"}, "F-2": {"A1/3"}, "F-3": {"A2/1"},
                   "F-4": {"A2/2"}}  # fmt: skip
    assert a.problems == ()
    assert a.occupants("D-1")["A1/2"] == ["F-1"]


def test_a_cable_moves_only_when_its_position_is_taken():
    site = _site()
    # F-X takes A1/1 in D-1 only, so F-0 coming through must move there
    site.cables += [Placement("F-X", "loose-tube-144", ("D-1",)),
                    Placement("F-0", "loose-tube-144", RUN)]  # fmt: skip
    a = assign_ducts(site)
    assert [p.name for _, p in a.positions["F-0"]] == ["A1/1", "A1/2", "A1/2"]
    (w,) = a.problems
    assert w.kind == "duct-change" and w.warning and "at MH-1" in w.message


def test_innerducts_take_one_cable_that_fits():
    site = _site(ducts=(1, 1, 1), innerducts=(2, 2, 2), rows=1)
    site.cables += [Placement(f"F-{i}", "loose-tube-144", RUN) for i in range(3)]
    a = assign_ducts(site)
    full = [p for p in a.problems if p.kind == "duct-full"]
    assert {p.refs[0] for p in full} == {"F-2"} and len(full) == 3
    # an 864F ribbon (20.5 mm) is too big for a 25 mm innerduct at 53 %
    small = _site(ducts=(1, 1, 1), innerducts=(1, 1, 1), rows=1)
    small.pathways[0] = DuctRoute("D-0", ((0, 0), (150000, 0)), a="MH-0", b="MH-1",
                                  innerducts=1, innerduct_mm=25, elevation_mm=-900)  # fmt: skip
    small.cables.append(Placement("R", "ribbon-864", ("D-0",)))
    assert [p.kind for p in assign_ducts(small).problems] == ["duct-full"]


def test_plain_ducts_fill_to_the_limit_for_their_count():
    site = _site(ducts=(1, 1, 1), innerducts=(0, 0, 0), rows=1)
    site.cables += [Placement(f"C-{i}", "filled-copper-100-24awg", RUN) for i in range(3)]
    a = assign_ducts(site)
    # one 25 mm cable fills a 4 in duct to 6 %, two to 12 %, three to 18 %: all within 40 %
    assert a.problems == ()
    rows = duct_schedule(site, a)
    assert rows[0] == ("D-0", "A1", "C-0, C-1, C-2", "18")


def test_spans_are_skipped_and_spares_listed():
    site = _site()
    site.cables.append(Placement("F-0", "loose-tube-144", (*RUN, "D-R", "S-1")))
    a = assign_ducts(site)
    assert [r for r, _ in a.positions["F-0"]] == ["D-0", "D-1", "D-2", "D-R"]
    rows = duct_schedule(site, a)
    assert all(len(r) == len(DUCT_SCHEDULE_HEADER) for r in rows)
    assert ("D-0", "A1/2", "spare", "0") in rows
    assert ("D-R", "A1", "F-0", "2") in rows


def test_innerduct_size_is_checked():
    with pytest.raises(UndergroundError, match="innerducts need"):
        DuctRoute("D", ((0, 0), (1000, 0)), innerducts=3)
    with pytest.raises(UndergroundError, match="innerducts need"):
        DuctRoute("D", ((0, 0), (1000, 0)), innerducts=3, innerduct_mm=500)
