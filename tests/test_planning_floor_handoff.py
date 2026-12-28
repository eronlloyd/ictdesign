"""The sheets that go with a planned hall to each person who agrees to it (A6 to A12 of the test
catalog of #994)."""

import doctest
from dataclasses import replace
from itertools import combinations

import pytest

from ictdesign.draw import Line, Text, text_width
from ictdesign.draw.drawing import text_box
from ictdesign.draw.parts import leaf_shapes
from ictdesign.draw.transform import Transform
from ictdesign.geometry.plan import bounding_box
from ictdesign.planning.floor import handoff as module
from ictdesign.planning.floor.assumptions import assumptions, structural
from ictdesign.planning.floor.doors import door_ways
from ictdesign.planning.floor.hall_file import example, load
from ictdesign.planning.floor.hall_results import finish
from ictdesign.planning.floor.handoff import (
    PAGE_MM,
    handoff_pages,
    handoff_pdf,
    limit_rows,
    terms,
)
from ictdesign.planning.floor.overhead import clear_heights
from ictdesign.planning.floor.search import search

from .test_planning_floor_assumptions import POWER, ROOM, confirmed, plan  # noqa: F401 (a fixture)

BLANK = "to be given"
FULL = (
    """
[containment]
aisle = "hot"
height_mm = 2400
[[doors.door]]
name = "Dock"
use = ["check-in", "equipment"]
swing = "out"
[[doors.door]]
name = "*"
use = ["emergency"]
[[area]]
name = "Lift"
corner = [26000, 14500]
size = [1200, 1200]
weight_kg = 1500
[raised_floor]
height = 600
[[trays.tier]]
tray_tier = 2
row_in = [12, 4]
[[service]]
kind = "coolant-supply"
back_mm = 850
elevation_mm = 2900
size = "dn150"
"""
    + POWER
)


@pytest.fixture(scope="module")
def full(plan):  # noqa: F811 (the fixture of the other module)
    """A small hall that uses nearly everything, with its sheets."""
    hall, _, made = plan(ROOM + FULL)
    return hall, made, handoff_pages(hall, made)


@pytest.fixture(scope="module")
def one():
    """The example hall, as it comes."""
    hall = example()
    made = finish(hall, search(**hall.request(), target_value=4).designs[:1])[0]
    return hall, made, handoff_pages(hall, made)


def texts(page, layer="notes"):
    """The words of a page's tables, in drawing order."""
    return [s.text for s, _ in leaf_shapes(page.items) if isinstance(s, Text) and s.layer == layer]


def of(pages, who):
    """All words of the sheet for somebody, on every page of it."""
    return " | ".join(t for p in pages if who in p.title for t in texts(p))


def test_the_docs_example():
    assert doctest.testmod(module).failed == 0


# --- A6: the limits ---------------------------------------------------------------------------


def test_every_rule_is_there_with_the_searchs_own_verdict(full):
    hall, made, pages = full
    rules = hall.ruleset()
    rows = {r.rule: r for r in limit_rows(rules, made)}
    assert list(rows) == [r.id for r in (*rules.settings, *rules.limits)]
    for x in rules.limits:
        assert rows[x.id].met == x.met(made.design.limits[x.id])
        assert rows[x.id].ask == x.ask
    assert all(r.met for r in rows.values())  # a layout that was found keeps them all
    said = of(pages, "limits")
    assert "The layout keeps every one." in pages[1].desc
    for r in rows.values():
        assert r.source and r.basis and r.name.split()[0] in said


def test_a_rule_the_layout_breaks_says_so(full):
    hall, made, _ = full
    rules = hall.ruleset()
    walk = made.design.limits["walk"]
    strict = rules.changed("walk", walk - 1)
    row = next(r for r in limit_rows(strict, made) if r.rule == "walk")
    assert not row.met
    aisle = rules.changed("aisle-min", 2400)
    row = next(r for r in limit_rows(aisle, made) if r.rule == "aisle-min")
    assert (row.met, row.value, row.measured) == (False, "2,400 mm", "1,829 mm")
    assert "It breaks 1." in handoff_pages(hall, made, strict)[1].desc


# --- A7: the terms ----------------------------------------------------------------------------


def test_the_terms_are_those_the_hall_uses(full, one):
    names = {t.name for t in terms(full[1])}
    assert {"corridor", "row", "pod", "tray tier", "closed aisle", "busway", "coolant pipe",
            "cooling unit (CDU)", "raised floor", "reserved area", "check-in door",
            "emergency exit", "equipment door"} <= names  # fmt: skip
    plain = {t.name for t in terms(one[1])}
    assert {"corridor", "row", "pod", "row tray", "backbone tray", "cross tray"} <= plain
    assert not plain & {"tray tier", "closed aisle", "busway", "coolant pipe", "raised floor",
                        "reserved area", "check-in door", "racking"}  # fmt: skip


def test_each_term_is_marked_where_the_plan_has_one(full):
    _, made, pages = full
    layout, every = made.layout, {t.name: t for t in terms(made)}

    def inside(at, box):
        return box[0] <= at[0] <= box[2] and box[1] <= at[1] <= box[3]

    cabinets = [p.box_mm for p in layout.racks]
    assert inside(every["reserved area"].at, (26000, 14500, 27200, 15700))
    dock = next(k for k in layout.floor.keepouts if k.name == "Dock")
    assert inside(every["check-in door"].at, bounding_box(dock.outline))
    assert not any(inside(every["corridor"].at, b) for b in cabinets)
    assert not any(inside(every["cold aisle"].at, b) for b in cabinets)
    marks = [s.text for s, _ in leaf_shapes(pages[0].items)
             if isinstance(s, Text) and s.layer == "marks"]  # fmt: skip
    assert marks == [str(n) for n in range(1, len(every) + 1)]
    said = texts(pages[0])
    assert all(name.split()[0] in " ".join(said) for name in every)


# --- A8: the architect ------------------------------------------------------------------------


def test_the_architects_sheet_matches_the_layout(full, one):
    _, made, pages = full
    said = of(pages, "architect")
    assert "30,000 mm | " in said and "17,000 mm | " in said and "510 m²" in said
    assert "600 mm" in said  # the raised floor
    assert "1,800 × 2,500 mm" in said and "restricted" in said and "| out |" in said
    assert BLANK in said  # the Exit's height and swing
    assert {w.door for w in door_ways(made.layout)} == {"Dock", "Exit"}
    least = min(c.clear_mm for c in clear_heights(made.layout) if c.kind == "row")
    assert f"{least:,.0f} mm" in said
    _, made, pages = one
    said = of(pages, "architect")
    columns = [k for k in made.layout.floor.keepouts if k.kind == "column"]
    assert len(columns) == 3
    for k in columns:
        a, b, c, d = bounding_box(k.outline)
        at = f"{k.name} | {(a + c) / 2:,.0f} mm | {(b + d) / 2:,.0f} mm | 400 × 400 mm"
        assert at in said


# --- A9 and A11: the structural engineer ------------------------------------------------------


def test_the_structural_engineers_sheet_has_the_checks_and_a_blank_for_each_rating(full):
    hall, made, pages = full
    said = of(pages, "structural engineer")
    for c in structural(hall, made).checks:
        assert f"{c.load_value:g} {c.unit}" in said
        assert f"{c.rating_value:g}{' *' if c.assumed else ''}" in said
    for name in ("room.distributed_kn_m2", "structure.concentrated_kn", "room.rolling_kn",
                 "structure.hanging_kn_m2"):  # fmt: skip
        assert f"{BLANK}: ________ | {name}" in said
    for kind in ("Dead", "Live", "Snow", "Seismic", "Wind", "Flood", "Rain", "Ice"):
        assert kind in said


def test_a_rating_that_came_back_fills_its_blank(plan):  # noqa: F811 (the fixture)
    text = ROOM.replace("[structure]", '[structure]\nhanging_kn_m2 = 9\nloads = {snow = "1 kN/m2"}')
    hall, _, made = plan(text + confirmed("room.distributed_kn_m2", 7.18, "S. Beam"))
    said = of(handoff_pages(hall, made), "structural engineer")
    assert "9 kN/m² | structure.hanging_kn_m2" in said
    assert "7.18 kN/m², S. Beam | room.distributed_kn_m2" in said
    assert "1 kN/m2" in said
    assert f"{BLANK}: ________ | structure.concentrated_kn" in said


# --- A10: the mechanical and electrical engineers ---------------------------------------------


def test_the_engineers_sheet_has_the_power_sheets_numbers(full):
    _, made, pages = full
    said = of(pages, "mechanical and electrical")
    p = made.served.power
    for x in p.pods:
        assert f"{x.name} | " in said and f"{x.heat_kw:,.0f} kW" in said
    assert f"{p.feed_kw:,.0f} kW" in said
    assert BLANK in said  # the feed the building gives
    assert len(p.gear) >= 4 and all(g.name in said for g in p.gear)
    assert "Coolant supply and return" in said and "Building water supply" in said
    assert "Power in" in said


def test_a_hall_with_no_loads_asks_for_them(one):
    _, made, pages = one
    said = of(pages, "mechanical and electrical")
    kinds = {c.kind for c in made.design.plan.cabinets()}
    assert said.count(f"{BLANK}: ________") == 2 * len(kinds)  # its load, and the coolant's share
    assert "[power]" in next(p.desc for p in pages if "mechanical" in p.title)


# --- A12: the set -----------------------------------------------------------------------------


@pytest.mark.parametrize("which", ["full", "one"])
def test_every_page_has_its_count_its_notice_and_no_words_cut_or_overlapping(which, request):
    hall, made, pages = request.getfixturevalue(which)
    listed = assumptions(hall, made)
    for person, values in listed.by_person().items():
        page = next(p for p in pages if person.split()[0] in p.title)
        if "mechanical" not in page.title:
            n = sum(v.open for v in values)
            assert f"{n or 'No'} value" in page.desc
    for n, p in enumerate(pages, 1):
        shapes = list(leaf_shapes(p.items))
        words = [(s, bounding_box(text_box(s))) for s, _ in shapes
                 if isinstance(s, Text) and s.text.strip() and not s.rotate]  # fmt: skip
        every = [s.text for s, _ in words]
        assert any("ictdesign.dev · CC BY 4.0" in t for t in every)
        assert f"{hall.name}, page {n} of {len(pages)}" in every
        for s, (x0, y0, x1, y1) in words:
            assert x0 >= 5 and y0 >= 2 and x1 <= PAGE_MM[0] - 5 and y1 <= PAGE_MM[1] - 2, s.text
        rules = [s for s, _ in shapes
                 if isinstance(s, Line) and s.layer == "notes" and s.x1 == s.x2]  # fmt: skip
        for s, (x0, y0, x1, y1) in words:
            if s.layer == "notes":
                mid = (y0 + y1) / 2
                assert not [r for r in rules if x0 + 0.1 < r.x1 < x1 - 0.1
                            and min(r.y1, r.y2) < mid < max(r.y1, r.y2)], s.text  # fmt: skip
        for (s, a), (t, b) in combinations(words, 2):
            apart = (
                min(a[2], b[2]) - max(a[0], b[0]) < 0.1 or min(a[3], b[3]) - max(a[1], b[1]) < 0.3
            )
            assert apart, (p.title, s.text, t.text)


def test_every_row_has_its_name_level_and_off_the_cabinets(full, one):
    """A row of one cabinet, deeper than it is long, is named like the others."""
    _, made, _ = one
    first = made.layout.racks[0].group.name
    racks = [p for p in made.layout.racks if p.group.name != first] + [made.layout.racks[0]]
    page = module._Page(module._Sheet("Hall", "", tables=[]), False)
    page._names(replace(made.layout, racks=racks), Transform(0.005, 0, 0, 0.005, 12, 34))
    names = [s for s in page.d.items if isinstance(s, Text) and s.text.startswith("Row ")]
    assert len(names) == len({p.group.name for p in racks})
    assert not any(s.rotate for s in names)


def test_a_long_name_breaks_in_its_column():
    assert module._broken("short", 20) == "short"
    said = module._broken("assembly.Trunk.min_bend_radius_mm", 20)
    assert said.replace(" ", "") == "assembly.Trunk.min_bend_radius_mm"
    assert all(text_width(x, module._TEXT_MM) <= 20 for x in said.split())
    assert " ".join(module._broken("m" * 40, 10).split()).count(" ") >= 3


def test_the_pdf_has_a_page_for_each_sheet_and_the_same_bytes_each_time(full):
    pypdf = pytest.importorskip("pypdf")
    from io import BytesIO

    hall, made, pages = full
    data = handoff_pdf(hall, made)
    assert data == handoff_pdf(hall, made)
    read = pypdf.PdfReader(BytesIO(data))
    assert len(read.pages) == len(pages)
    assert "Small hall" in read.metadata.title
    assert "ictdesign.dev" in read.metadata.subject


def test_the_swing_of_a_door_is_one_of_three(tmp_path):
    from ictdesign.planning.floor.rules import RuleError

    text = ROOM + '\n[[doors.door]]\nname = "Dock"\nuse = ["equipment"]\nswing = "up"\n'
    (tmp_path / "hall.toml").write_text(text)
    with pytest.raises(RuleError, match="swing"):
        load(tmp_path / "hall.toml")
