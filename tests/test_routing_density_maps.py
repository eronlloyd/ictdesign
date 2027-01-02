"""The density report's seating chart and subway map (``routing.density_maps``, #969)."""

import doctest
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.draw import Circle, Rect, Text
from ictdesign.draw.legibility import check
from ictdesign.routing import density_maps as module
from ictdesign.routing.catalog import hall
from ictdesign.routing.density_maps import (
    _cut,
    _fits,
    _spread,
    _steps,
    backbone_pages,
    seating_pages,
)
from ictdesign.routing.density_report import density_pages
from ictdesign.routing.tray_records import (
    StudyAssembly,
    StudyCable,
    StudyEnd,
    StudyPod,
    TrayRecords,
    example,
    run,
)
from ictdesign.spaces.keys import rack_name

CORD = "Cat 6A cord"


def _words(p) -> list[str]:
    return [it.text for it, _, _ in p.d.walk() if isinstance(it, Text)]


def _hall(rows: int, racks: int, start: str, each: int = 2):
    """A hall of rows off a spine, a pod a row, with cords from ``start`` to every other rack."""
    lay = hall(rows, racks)
    names = [rack_name(lay, p) for p in lay.racks]
    cables = tuple(
        StudyCable(CORD, StudyEnd(rack=start), StudyEnd(rack=n), quantity=each)
        for n in names
        if n != start
    )
    pods: dict[str, list[str]] = {}
    for n in names:
        pods.setdefault(n[:-2], []).append(n)
    made = (StudyAssembly(CORD, "8P8C → 8P8C, Cat6A, 90 m"),)
    return run(
        TrayRecords(
            "Rows",
            made,
            cables,
            starts=(start,),
            pods=tuple(StudyPod(f"Pod {k}", tuple(v)) for k, v in pods.items()),
        ),
        lay,
    )


def test_doctests():
    assert doctest.testmod(module).failed == 0


def test_each_square_has_the_cables_that_land_in_its_rack():
    case = run(example())
    words = _words(seating_pages(case)[0])
    landed = sum(x.quantity for x in case.study.loads)
    counts = {}
    for name in ("MDA", "HDA", *(f"{r}{i}" for r in "ABC" for i in range(1, 7))):
        counts[name] = int(words[words.index(name) + 1].replace(",", ""))
    assert sum(counts.values()) == 2 * landed  # each cable is in two racks
    assert counts["MDA"] == 764


def test_a_pods_line_has_its_cables_and_its_fill():
    words = _words(seating_pages(run(example()))[0])
    i = words.index("Row A")
    assert words[i : i + 3] == ["Row A", "18.1% fill OVER", "362 cables"]


def test_cables_within_a_pod_are_told_from_those_that_leave_it():
    cables = tuple(
        StudyCable(CORD, StudyEnd(rack=a), StudyEnd(rack="A2"), quantity=n)
        for a, n in (("A1", 30), ("MDA", 12))
    )
    case = run(replace(example(), cables=cables, routes=(), coils=()))
    assert "42 cables, 12 to other racks" in _words(seating_pages(case)[0])


def test_a_rack_with_no_cable_is_an_empty_square():
    cable = StudyCable(CORD, StudyEnd(rack="MDA"), StudyEnd(rack="B3"), quantity=5)
    words = _words(seating_pages(run(replace(example(), cables=(cable,), coils=())))[0])
    assert words[words.index("A1") + 1] == "none"
    assert words[words.index("B3") + 1] == "5"


def test_racks_apart_on_the_floor_are_apart_on_the_page():
    """Racks 600 mm wide side by side, one half a rack along in another row, and past an aisle."""
    at = _spread([0, 600, 300, 1200, 3000], [600.0] * 5)
    assert at == {0: 0.0, 300: 0.5, 600: 1.0, 1200: 2.0, 3000: pytest.approx(3.45)}


@pytest.mark.parametrize(
    ("counts", "steps"), [((3, 60, 108), (50, 100)), ((6,), (2, 4, 6)), ((1,), (1,)), ((0,), ())]
)
def test_shades_change_at_round_figures(counts, steps):
    assert _steps(counts) == steps


def test_no_two_squares_overlap_and_none_leaves_the_page():
    pages = seating_pages(_hall(12, 30, "R005"))
    assert len(pages) > 1
    seen = 0
    for p in pages:
        boxes = [(it.x, it.y, it.x + it.w, it.y + it.h) for it, _, _ in p.d.walk()
                 if isinstance(it, Rect) and it.h > 5]  # fmt: skip
        seen += len(boxes)
        for i, a in enumerate(boxes):
            assert a[0] >= 12 and a[2] <= 267 and a[3] <= 200
            assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                           for b in boxes[i + 1 :])  # fmt: skip
    assert seen == 12 * 30


def test_a_page_ends_between_two_pods():
    """Fourteen places with room for ten: cut after the eighth, where the first pod ends."""
    assert _cut(range(14), 10, [(0, 7), (8, 13)]) == [(0, 7), (8, 13)]
    assert _cut(range(14), 10) == [(0, 9), (10, 13)]
    assert _cut(range(14), 10, [(0, 1), (2, 13)]) == [(0, 9), (10, 13)]  # not a page of two


def test_a_long_name_keeps_its_last_parts():
    assert _fits("R305", 3.4, 9.5) == ("R305", 3.4)
    assert _fits("P01-R01-C1-GPU4", 3.4, 9.5) == ("GPU4", 3.4)
    assert _fits("MDA-A-01", 3.4, 9.5) == ("A-01", 3.4)
    assert _fits("P01-SPINE1", 3.4, 9.8) == ("SPINE1", 2.5)
    assert _fits("DISTRIBUTION", 3.4, 9.5)[0].startswith("…")


def test_parts_of_the_floor_with_no_cable_have_no_page():
    """Of 30 rows only the first two have cables, so one page is left and it says so."""
    lay = hall(30, 4)
    names = [rack_name(lay, p) for p in lay.racks]
    cable = StudyCable(CORD, StudyEnd(rack=names[0]), StudyEnd(rack=names[5]), quantity=3)
    made = (StudyAssembly(CORD, "8P8C → 8P8C, Cat6A, 90 m"),)
    pods = tuple(StudyPod(f"Pod {i}", tuple(names[i * 4 : i * 4 + 4])) for i in range(30))
    case = run(TrayRecords("Few", made, (cable,), starts=(names[0],), pods=pods), lay)
    (page,) = seating_pages(case)
    words = _words(page)
    left = next(w for w in words if w.endswith("left out."))
    assert int(left.split()[0]) == 30 * 4 - words.count("none") - 2


def test_the_map_has_a_stop_for_each_row_and_the_share_on_the_way():
    words = _words(backbone_pages(run(example()))[0])
    for row, cables in (("Row A", "254 cables"), ("Row B", "256 cables"), ("Row C", "254 cables")):
        assert (row, cables) in pairwise(words)
    assert words[words.index("187% OVER") + 1 :][:2] == ["764 cables", "MDA feed"]
    assert "112% OVER in Row A" in words
    assert "The tightest spot on the way is MDA feed, at 187% of its limit." in words


def test_every_cable_from_the_start_gets_off_the_map_once():
    """What gets off at the stops, and at those of the lines that leave, is all that got on."""
    case = _hall(8, 12, "R305")
    m = module._Map(case, "R305")
    assert len(m.lines) == 2  # the spine goes both ways from row 3
    off = 0
    for line in m.lines:
        for stubs in (line.stubs, *(s.stubs for s in line.stops)):
            off += sum(s.ride.cables for s in stubs if not s.line)
        off += sum(s.dropped for s in line.stops)
    assert off == m.lines[0].cables == 2 * (8 * 12 - 1)


def test_a_tray_with_branches_of_its_own_is_another_line():
    words = _words(backbone_pages(_hall(8, 12, "R305"))[0])
    assert "Line 2: 3 pods" in words and "Line 2" in words


def test_a_line_with_many_stops_goes_on_in_another_strip():
    pages = backbone_pages(_hall(14, 4, "R000"))
    words = [w for p in pages for w in _words(p)]
    assert "goes on" in words and "continued" in words
    assert {f"Pod R{i}" for i in range(1, 14)} <= set(words)


def test_the_tightest_spot_says_where_the_same_cables_fit():
    """All the cables leave by row 0's tray; where the spine after it is wider, they fit there."""
    lay = hall(4, 6)
    i = next(k for k, w in enumerate(lay.pathways) if w.name == "Spine")
    lay.pathways[i] = replace(lay.pathways[i], width_mm=914.4)
    names = [rack_name(lay, p) for p in lay.racks]
    cables = tuple(
        StudyCable(CORD, StudyEnd(rack="R005"), StudyEnd(rack=n), quantity=20)
        for n in names
        if not n.startswith("R0")
    )
    made = (StudyAssembly(CORD, "8P8C → 8P8C, Cat6A, 60 m"),)
    pods = (StudyPod("All", tuple(names)),)
    case = run(TrayRecords("Wide", made, cables, starts=("R005",), pods=pods), lay)
    says = " ".join(_words(backbone_pages(case)[0]))
    assert "Spine is 914.4 mm wide, so the same 360 cables fit there." in says


def test_a_study_without_pods_has_neither_page():
    case = run(replace(example(), pods=()))
    assert seating_pages(case) == [] == backbone_pages(case)


def test_the_report_has_the_pages_in_order_and_all_can_be_read():
    titles = [d.title for d in density_pages(run(example()))]
    assert titles[5:] == [
        "The hall as a seating chart", "What hangs at each pod’s door",
        "The trays from MDA as a subway map", "Phase by phase: when the trays run out"]  # fmt: skip
    for case in (run(example()), _hall(8, 12, "R305"), _hall(14, 30, "R1005")):
        for p in (*seating_pages(case), *backbone_pages(case)):
            assert not check(p.d)
            assert all(0 < it.cy < 200 for it, _, _ in p.d.walk() if isinstance(it, Circle))
