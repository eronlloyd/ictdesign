"""Hangers that stand clear of a tray that passes over theirs (R1 to R6 of #1405)."""

import dataclasses
from itertools import pairwise

import pytest

from ictdesign.pathways.components import components
from ictdesign.pathways.services import ServiceRun
from ictdesign.pathways.trapezes import fit_trapezes, is_over, with_services
from ictdesign.planning.floor.overhead import check_overhead
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

from .test_planning_floor_pods import CABINET, crossing_of, open_hall, over_rows

LOW = Pathway("Low", ((1000, 5000), (11_000, 5000)), 600, 2700)
# beside a 600 mm tray: half of it, 127 mm of strut past its edge, and 50 mm
CLEAR = 300 + 127 + 50


def hall(*pathways, **more):
    floor = Floor("Hall", rect(0, 0, 12_000, 10_000), ceiling_mm=4500)
    return Layout(floor, pathways=list(pathways), **more)


def high(x_mm):
    return Pathway("High", ((x_mm, 2000), (x_mm, 8000)), 600, 3000)


def places(parts, name="Low"):
    return sorted(c.points[0][0] for c in parts if c.kind == "support" and c.pathway == name)


def clashes(layout):
    return [p.message for p in check_overhead(layout) if "runs into" in p.message]


def usual():
    return places(components(hall(LOW)))


def test_r1_with_nothing_over_it_or_beside_its_hangers_nothing_moves():
    at = usual()
    between = (at[1] + at[2]) / 2
    assert at[2] - at[1] > 2 * CLEAR
    assert places(components(hall(LOW, high(between)))) == at
    # a tray under it, and one at its side, are no matter
    under = dataclasses.replace(high(at[2]), elevation_mm=2300)
    aside = dataclasses.replace(high(at[2]), points=((at[2], 6000), (at[2], 8000)))
    assert places(components(hall(LOW, under))) == at
    assert places(components(hall(LOW, aside))) == at


@pytest.mark.parametrize(("off", "way"), [(100, -1), (-100, 1)])
def test_r2_a_hanger_moves_the_shorter_way_clear_of_it(off, way):
    at = usual()
    lay = hall(LOW, high(at[2] + off))
    now = places(components(lay))
    assert any(x == pytest.approx(at[2] + off + way * CLEAR, abs=0.11) for x in now)
    assert at[2] not in now
    assert clashes(lay) == []


def test_r3_no_span_is_longer_than_before():
    span = next(c for c in components(hall(LOW)) if c.kind == "support").product.span_m * 1000
    for support in (None, 1500):
        low = dataclasses.replace(LOW, support_mm=support)
        most = min(span, support or span)
        for x in range(1500, 10_500, 150):
            lay = hall(low, high(x))
            at = places(components(lay))
            assert max(b - a for a, b in pairwise(at)) <= most + 0.2, (support, x)
            assert clashes(lay) == [], (support, x)
            assert len({c.key for c in components(lay)}) == len(components(lay))


def test_r4_a_raised_row_crossing_over_a_planned_pod():
    placed = over_rows().with_row_crossing(1, 1, tray_tier=2).place(open_hall(4500), CABINET)
    assert crossing_of(over_rows().with_row_crossing(1, 1, tray_tier=2)).elevation_mm == 3000
    assert clashes(placed) == []
    assert not any(is_over(r) for _, r in fit_trapezes(placed, share=True))


def test_r5_a_busway_under_it():
    run = ServiceRun("Busway", "ac-busway", ((1000, 5000), (11_000, 5000)), 2700, 120, 130, 15)
    at = places(with_services(hall(service_runs=[run]))[1], "Busway")
    lay = hall(high(at[1]), service_runs=[run])
    now = places(with_services(lay)[1], "Busway")
    assert at[1] not in now
    assert clashes(lay) == []


def test_r6_a_hanger_with_no_room_stays_and_is_named():
    short = dataclasses.replace(LOW, points=((5000, 5000), (5800, 5000)))
    wide = dataclasses.replace(high(5400), width_mm=900)
    lay = hall(short, wide)
    assert places(components(lay), "Low") == places(components(hall(short)), "Low")
    assert clashes(lay) == ["Trapeze under Low runs into High. Hang it elsewhere, or hold them "
                            "from one."]  # fmt: skip
