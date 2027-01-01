"""Firestop at rated barriers (pathways.firestop, #571 step 7)."""

from dataclasses import replace

import pytest

from ictdesign.cabling.horizontal import Jack, Outlet
from ictdesign.draw import Rect, Text, to_svg
from ictdesign.pathways.drops import Sleeve
from ictdesign.pathways.firestop import (
    FirestopError,
    RatedBarrier,
    check,
    construction,
    constructions,
    penetrant,
    penetrants,
    penetrations,
    schedule,
    schedule_csv,
    schedule_table,
)
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, floor_plan, rect


def _layout() -> Layout:
    lay = Layout(Floor("Level 2", rect(0, 0, 20000, 10000)))
    lay.outlets.append(Outlet("2-001", 15000, 100, jacks=(Jack(link="2TR.A01-35:01"),)))
    lay.barriers.append(RatedBarrier("Corridor wall", ((10000, 0), (10000, 10000)), 1))
    return lay


def test_data_rows_and_categories():
    assert {c.slug for c in constructions()} >= {"gypsum", "concrete", "masonry"}
    assert [p.series for p in penetrants()] == [1000, 2000, 3000, 4000]
    assert construction("concrete").floor == "C-AJ"
    with pytest.raises(FirestopError, match="Unknown construction"):
        construction("straw")
    with pytest.raises(FirestopError, match="Unknown penetrant"):
        penetrant("ducts")
    wall = RatedBarrier("W", ((0, 0), (1, 0)), 2, "masonry")
    assert wall.category("cables") == "W-J-3xxx"
    floor = RatedBarrier("F", ((0, 0), (1, 0), (1, 1)), 2, kind="floor")
    assert floor.construction == "concrete" and floor.category("cable-tray") == "C-AJ-4xxx"


def test_barriers_refuse_bad_inputs():
    with pytest.raises(FirestopError, match="wall or a floor"):
        RatedBarrier("X", ((0, 0), (1, 0)), kind="roof")
    with pytest.raises(FirestopError, match="above 0"):
        RatedBarrier("X", ((0, 0), (1, 0)), 0)
    with pytest.raises(FirestopError, match="two points"):
        RatedBarrier("X", ((0, 0),))
    with pytest.raises(FirestopError, match="can't be a floor"):
        RatedBarrier("X", ((0, 0), (1, 0), (1, 1)), kind="floor", construction="gypsum")


def test_each_pathway_crossing_is_a_penetration_by_carrier():
    lay = _layout()
    lay.pathways += [
        Pathway("T-1", ((2000, 3000), (18000, 3000))),
        Pathway("JH-1", ((2000, 5000), (18000, 5000)), width_mm=50, carrier="jhook",
                product="generic:jhook-2"),
        Pathway("C-1", ((2000, 7000), (18000, 7000)), width_mm=27, carrier="conduit",
                product="conduit:emt-27"),
        Pathway("C-2", ((2000, 9000), (18000, 9000)), width_mm=27, carrier="conduit",
                product="conduit:pvc40-27"),
        Pathway("T-2", ((2000, 1000), (8000, 1000))),  # stops short of the wall
    ]  # fmt: skip
    got = [(p.tag, p.via, p.category) for p in penetrations(lay)]
    assert got == [("FS-1", "T-1", "W-L-4xxx"), ("FS-2", "JH-1", "W-L-3xxx"),
                   ("FS-3", "C-1", "W-L-1xxx"), ("FS-4", "C-2", "W-L-2xxx")]  # fmt: skip
    assert [p.kind for p in check(lay)] == ["sleeve"] * 4


def test_a_sleeve_at_the_crossing_is_its_opening_and_carries_the_cables():
    lay = _layout()
    lay.pathways.append(Pathway("T-1", ((2000, 3000), (18000, 3000))))
    lay.pathway_items.append(Sleeve("S-1", 10000, 3100, outlets=("2-001",), rated=True))
    [p] = penetrations(lay)
    assert (p.sleeve, p.penetrant, p.category) == ("S-1", "cables", "W-L-3xxx")
    assert check(lay) == []


def test_sleeves_without_a_pathway_are_penetrations_too():
    lay = _layout()
    lay.barriers.append(RatedBarrier("Slab", rect(0, 0, 20000, 10000), 2, kind="floor"))
    lay.pathway_items += [
        Sleeve("S-1", 10050, 6000, outlets=("2-001",), rated=True),
        Sleeve("PT-1", 4000, 4000, kind="poke-through", barrier="floor", diameter_mm=76,
               outlets=("2-001",), rated=True),
        Sleeve("S-2", 10000, 8000),  # on the rated wall, not marked rated
        Sleeve("S-3", 4000, 9000, rated=True),  # marked rated, on no rated wall
    ]  # fmt: skip
    got = [(p.via, p.barrier, p.category, p.note) for p in penetrations(lay)]
    assert got == [("S-1", "Corridor wall", "W-L-3xxx", ""),
                   ("PT-1", "Slab", "C-AJ-3xxx", "listed poke-through device"),
                   ("S-2", "Corridor wall", "W-L-1xxx", "")]  # fmt: skip
    assert [(p.kind, p.severity) for p in check(lay)] == [("unrated", "error"),
                                                          ("rated", "warning")]  # fmt: skip


def test_schedule_and_plan():
    lay = _layout()
    lay.pathways.append(Pathway("T-1", ((2000, 3000), (18000, 3000))))
    rows = schedule(lay)
    assert rows == [("FS-1", "Corridor wall", "1", "10000, 3000", "T-1", "Cable tray",
                     "W-L-4xxx", "1 or more", "none")]  # fmt: skip
    assert schedule_csv(lay).startswith("Id,Tag,Barrier,Rating (h)")
    assert schedule_table(lay).rows[0][7] == "1 h+"
    svg = to_svg(floor_plan(lay))
    assert "Corridor wall · 1 h" in svg and "FS-1 · W-L-4xxx" in svg and ">1 HR</text>" in svg
    assert 'stroke="#d03b3b"' in svg
    assert "FS-1 · " not in to_svg(floor_plan(lay, barriers=False))


def test_a_walls_rating_keeps_clear_of_an_outlet_and_a_door_tag():
    def rating(lay):
        d = floor_plan(lay)
        return next(i for i in d.items if isinstance(i, Text) and i.text == "1 HR")

    lay = _layout()
    usual = rating(lay)
    lay.outlets.append(Outlet("2-002", usual.x + 50, usual.y - 100))
    moved = rating(lay)
    assert (moved.x, moved.y) == (usual.x, 4840)  # halfway along
    door = Keepout("201A", rect(9950, 4300, 100, 900), kind="door")
    lay.floor = replace(lay.floor, keepouts=[door])
    tag = next(i for i in floor_plan(lay).items if isinstance(i, Rect) and i.style == "door-tag")
    clear = rating(lay)
    assert not (tag.x < clear.x + 65 and clear.x - 65 < tag.x + tag.w
                and tag.y < clear.y and clear.y - 300 < tag.y + tag.h)  # fmt: skip
