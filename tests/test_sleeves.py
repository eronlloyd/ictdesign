"""Sleeves and firestop devices as parts (#1163)."""

import itertools
import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.ifc import ifc_model, site_from_ifc, write_ifc
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.drops import DropError, Sleeve, check, schedule
from ictdesign.pathways.sleeves import (
    SleeveError,
    choose,
    cover_mm,
    device,
    devices,
    holds,
    length_mm,
    openings_drawing,
    place,
    plates,
)
from ictdesign.serialize import dumps, loads
from ictdesign.spaces.floor import Floor, Layout, rect

CAT6A = CableLine.custom(7.5, 260, label="Cat 6A")
EZ44 = "sti-ez-path-44"


def room(*sleeves):
    layout = Layout(Floor("Room", rect(0, 0, 6000, 4000), ceiling_mm=3500))
    layout.pathway_items += sleeves
    return layout


def through(product, lines=(CAT6A,), **more):
    return place(choose(product, lines), "S-1", (3000, 2000), lines=lines, facing_deg=90,
                 elevation_mm=2700, barrier_mm=150, **more)  # fmt: skip


def test_a_conduit_sleeve_holds_40_percent_by_hand():
    # EMT 4 in: 9,521 mm2 inside (NEC Chapter 9, Table 4); a 7.5 mm cable takes 44.2 mm2.
    assert holds("conduit:emt-103", 7.5) == math.floor(0.4 * 9521 / 44.18)


@pytest.mark.parametrize(
    ("product", "od_mm", "cables"),
    [
        (EZ44, 7.0, 156),  # the maker's own row
        (EZ44, 7.1, 90),  # the next one up, never a guess between two
        (EZ44, 81, 0),
        ("sti-ez-path-22", 5.99, 15),
        ("sti-ez-path-22", 7.5, 9),  # one count published: by area
        ("conduit:emt-27", 15.5, 1),
        ("conduit:emt-27", 25, 0),
    ],
)
def test_how_many_cables_one_holds(product, od_mm, cables):
    assert holds(product, od_mm) == cables


def test_mixed_cables_share_the_ways():
    fiber = CableLine.custom(12.5, 42, label="Trunk")
    assert choose(EZ44, [CAT6A, fiber]).ways == 4  # 260/90 + 42/42


def test_more_ways_than_a_plate_has_take_two():
    choice = choose(EZ44, [CAT6A], spare_ways=4)
    assert [p.ways for p in choice.plates] == [5, 2]
    assert (choice.ways, choice.spare_ways) == (7, 4)


def test_a_plate_with_more_ways_adds_spares():
    six = CableLine.custom(7.5, 5 * 35, label="Cat 6A")
    choice = choose("sti-ez-path-33", [six])
    assert (choice.ways, choice.spare_ways) == (7, 2)


def test_a_floor_takes_the_floors_plate():
    choice = choose(EZ44, [CAT6A], barrier="floor")
    assert [p.part_number for p in choice.plates] == ["EZP144F"] * 3
    assert choice.openings_mm[0] == (152, 152)


def test_what_makes_no_sense_is_refused():
    with pytest.raises(SleeveError, match="takes no Feeder"):
        choose("sti-ez-path-22", [CableLine.custom(50, 1, label="Feeder")])
    with pytest.raises(SleeveError, match="No sleeve or firestop device"):
        device("ez")
    with pytest.raises(SleeveError):
        choose(EZ44, [])
    with pytest.raises(DropError):
        Sleeve("S", 0, 0, product=EZ44)  # a device isn't a plain sleeve
    with pytest.raises(DropError):
        Sleeve("S", 0, 0, kind="device")


@pytest.mark.parametrize("product", ["conduit:emt-103", EZ44, "sti-ez-path-33", "hilti-cp-653-4in"])
def test_a_row_shares_its_cables_and_keeps_its_plates_apart(product):
    row = through(product)
    assert sum(line.count for s in row for line in s.extra) == 260
    assert not check(room(*row))
    for s, t in itertools.pairwise(row):
        need = (cover_mm(product, s.ways)[0] + cover_mm(product, t.ways)[0]) / 2
        assert t.x_mm - s.x_mm >= need - 0.2
    assert (row[0].x_mm - 3000) * (row[-1].x_mm - 3000) <= 0


def test_too_many_cables_and_too_thick_a_wall_are_problems():
    few = Sleeve("S-1", 0, 0, "device", product=EZ44, ways=2, barrier_mm=400, extra=(CAT6A,))
    said = check(room(few))
    assert [p.kind for p in said] == ["fill", "sleeve"]
    assert "needs 3 of sti-ez-path-44" in said[0].message
    odd = Sleeve("S-2", 0, 0, "device", product=EZ44, ways=6)
    assert "no plate holds 6" in check(room(odd))[0].message


def test_the_bill_of_materials_counts_the_pipe_the_bushings_and_the_plates():
    counts = {slug: n for n, _, slug, *_ in bom(room(*through("conduit:emt-103")))}
    assert length_mm(through("conduit:emt-103")[0]) == 300  # 150 mm of wall and 75 mm each side
    assert counts == {"conduit:emt-103-sleeve": 1.2, "conduit:emt-103-bushing": 8}
    counts = {slug: n for n, _, slug, *_ in bom(room(*through(EZ44)))}
    assert counts == {"firestop:sti-ez-path-44": 3, "firestop:ezp544w": 1}


def test_a_sleeve_with_no_product_is_only_an_opening():
    layout = room(Sleeve("S-1", 3000, 2000))
    assert not bom(layout)
    assert not [e for e in ifc_model(layout).elements if e.key.startswith("sleeve:")]


@pytest.mark.parametrize("schema", ["IFC4", "IFC4X3_ADD2"])
def test_it_goes_through_the_wall_in_the_model(schema):
    [s] = through(EZ44)
    [e] = [e for e in ifc_model(room(s), schema=schema).elements if e.key == "sleeve:S-1"]
    assert e.origin == (3000, -2000, 2700)
    assert e.x_axis == pytest.approx((0, 1))
    assert len(e.geometry) == 3 + 2  # three devices and a plate on each face
    xs = [p[0] for p in e.geometry[0].points]
    assert (min(xs), max(xs)) == (-178, 178)
    plate = [p[0] for g in e.geometry[3:] for p in g.points]
    assert min(plate) < -75
    assert max(plate) > 75


def test_a_floor_sleeve_stands_up_out_of_the_floor():
    s = Sleeve("S-1", 1000, 1000, barrier="floor", product="conduit:emt-103", barrier_mm=150)
    [e] = [e for e in ifc_model(room(s)).elements if e.key == "sleeve:S-1"]
    zs = [p[2] for p in e.geometry[0].points]
    assert (min(zs), max(zs)) == (-225, 75)


def test_solids_are_closed_and_face_out():
    [s] = through(EZ44)
    [e] = [e for e in ifc_model(room(s)).elements if e.key == "sleeve:S-1"]
    for g in e.geometry:
        edges = set()
        for outer, holes in g.faces:
            for loop in (outer, *holes):
                edges |= set(zip(loop, (*loop[1:], loop[0]), strict=True))
        assert all((b, a) in edges for a, b in edges)
        # The volume by the divergence theorem is the shell's: positive only when faces look out.
        total = 0.0
        for outer, holes in g.faces:
            for loop in (outer, *holes):
                p = [g.points[i] for i in loop]
                for q, r in itertools.pairwise(p):
                    (a, b, c), (d, f, h), (i, j, k) = p[0], q, r
                    total += (a * (f * k - h * j) - b * (d * k - h * i) + c * (d * j - f * i)) / 6
        assert total > 0


def test_it_is_kept_in_the_layouts_record():
    layout = room(*through(EZ44, rated=True))
    assert loads(dumps(layout)).pathway_items == layout.pathway_items


def test_the_schedule_names_the_product():
    assert schedule(room(*through(EZ44)))[0][3] == "3 x sti-ez-path-44"


def test_the_openings_to_cut():
    d = openings_drawing([*through("conduit:emt-103")])
    texts = [i.text for i in d.items if hasattr(i, "text")]
    assert texts.count("⌀114.3") == 4
    assert "middle 2700 above the floor" in texts
    with pytest.raises(SleeveError):
        openings_drawing([Sleeve("S-1", 0, 0)])


def test_every_device_has_a_plate_and_a_way_through():
    for d in devices():
        assert plates(d.slug, "wall")
        assert d.inner_mm[0] < d.outer_mm[0]
        assert all(n > 0 for _, n in d.counts)


def test_a_building_model_gives_its_sleeves_back(tmp_path):
    pytest.importorskip("ifcopenshell")
    layout = room(*through("conduit:emt-103"), *through(EZ44, rated=True))
    floor = Sleeve("F-1", 1000, 1000, barrier="floor", product="conduit:emt-53", barrier_mm=200)
    layout.pathway_items.append(floor)
    write_ifc(layout, tmp_path / "room.ifc")
    read = site_from_ifc(tmp_path / "room.ifc")
    assert not read.pathways  # a sleeve isn't a run of conduit
    assert len(read.pathway_items) == 6
    for was, now in zip(layout.pathway_items, read.pathway_items, strict=True):
        assert (now.tag, now.kind, now.barrier, now.product, now.ways, now.rated) == (
            was.tag, was.kind, was.barrier, was.product, was.ways, was.rated)  # fmt: skip
        assert (now.x_mm, now.y_mm, now.elevation_mm) == pytest.approx(
            (was.x_mm, was.y_mm, was.elevation_mm or 0), abs=0.2
        )
        assert (now.facing_deg, now.barrier_mm) == pytest.approx((was.facing_deg, was.barrier_mm))
