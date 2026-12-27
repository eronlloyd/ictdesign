"""Cords whose fibers don't fill their multi-fiber plugs, as parallel optics use them (#1040)."""

import pytest

from ictdesign.cabling.assemblies import (
    Assembly,
    AssemblyError,
    Profile,
    assembly_drawing,
    bend_problems,
)
from ictdesign.cabling.build import (
    Build,
    BuildError,
    Cable,
    Fanout,
    Plug,
    describe,
    diagnose,
    parse,
)
from ictdesign.cabling.catalog import from_part_number
from ictdesign.draw.svg import svg_file

SPLIT = (
    "MPO-12/APC/unpinned → 2 × MPO-12/APC/unpinned, OM4, 30 m, type B, legs 0.5 m, fibers 8, "
    "od 3 mm"
)
# NVIDIA MFP7E20-Nxxx product specifications, interconnection scheme: trunk position to
# (leg, position). Trunk positions 5 to 8 carry nothing.
MFP7E20 = {1: (1, 12), 2: (1, 11), 3: (2, 12), 4: (2, 11),
           9: (2, 2), 10: (2, 1), 11: (1, 2), 12: (1, 1)}  # fmt: skip


def test_the_splitter_has_nvidias_pin_map():
    assert {lane.a[1]: lane.b for lane in parse(SPLIT).lanes()} == MFP7E20


def test_a_straight_cord_with_eight_fibers_is_crossed():
    # A type B cord joins position 1 to 12 and leaves the middle four dark.
    cord = parse("MPO-12/APC/unpinned → MPO-12/APC/unpinned, OM4, 3 m, type B, fibers 8")
    assert {k.a[1]: k.b[1] for k in cord.lanes()} == {
        p: 13 - p for p in (1, 2, 3, 4, 9, 10, 11, 12)
    }


@pytest.mark.parametrize("polarity", ["A", "B", "C"])
@pytest.mark.parametrize("ends", [(1, 2), (1, 1), (2, 2), (2, 4)])
def test_every_fiber_lands_once_and_each_leg_carries_both_directions(polarity, ends):
    a, b = ends
    plug = "MPO-12/APC/unpinned"
    legs = ", legs 1 m" if a != b else ""
    asm = parse(f"{a} × {plug} → {b} × {plug}, OS2, 9 m, type {polarity}{legs}, fibers {8 * a}")
    lanes = asm.lanes()
    assert len({k.a for k in lanes}) == len({k.b for k in lanes}) == len(lanes) == 8 * a
    for leg in range(1, b + 1):
        low = [k.a[1] <= 6 for k in lanes if k.b[0] == leg]
        assert sum(low) * 2 == len(low)


def test_it_round_trips_as_a_line_a_part_number_and_a_record():
    asm = parse(SPLIT)
    assert describe(asm) == SPLIT
    assert asm.part_number == "MPO12AF-2MPO12AF-OM4-30M-B-L0.5-F8"
    assert from_part_number(asm.part_number).lanes() == asm.lanes()
    assert Assembly.from_dict(asm.to_dict()) == asm
    with Build() as b:
        b += Plug("MPO-12").apc().unpinned()
        b += Cable("OM4").length(30).polarity("B").fibers(8)
        b += Fanout(2).legs(0.5)
        b += Plug("MPO-12").apc().unpinned()
    assert b.assembly().lanes() == asm.lanes()


def test_a_full_cord_is_as_it_was():
    asm = parse("MPO-12/APC/unpinned → MPO-12/APC/unpinned, OM4, 3 m, type B")
    assert "fibers" not in describe(asm) and "fibers" not in asm.to_dict()["profile"]
    assert len(asm.lanes()) == 12


def test_the_drawing_keeps_its_bends_and_shows_the_dark_places():
    d = assembly_drawing(parse(SPLIT))
    assert not bend_problems(d)
    svg = svg_file(d).decode()
    assert "A1.1 → B1.12" in svg and "A1.5 →" not in svg


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("MPO-12/APC/unpinned → 2 × MPO-12/APC/unpinned, OM4, 3 m, legs 1 m", "fibers 8"),
        ("MPO-12/APC/unpinned → 2 × MPO-12/APC/unpinned, OM4, 3 m, legs 1 m, fibers 10", "even"),
        ("MPO-12/APC/unpinned → 2 × MPO-12/APC/unpinned, OM4, 3 m, legs 1 m, fibers 16", "not fit"),
        ("MPO-12/APC/unpinned → MPO-12/APC/unpinned, OM4, 3 m, fibers 12", "leave the count out"),
        ("MPO-12/APC/unpinned → MPO-12/APC/unpinned, OM4, 3 m, fibers few", "not a fiber count"),
        ("MPO-24/APC/unpinned → MPO-24/APC/unpinned, OM4, 3 m, fibers 16", "two rows"),
        ("MPO-12/APC/unpinned → 8 × LC/UPC, OS2, 3 m, legs 1 m, fibers 8", "on end B an even"),
        ("LC/UPC → LC/UPC, OS2 + 2 × 12 AWG Cu, 3 m, fibers 8", "not modeled yet"),
    ],
)
def test_a_count_that_does_not_fit_says_why(line, message):
    assert message in str(diagnose(line)[0])
    with pytest.raises(BuildError):
        parse(line)


def test_uneven_legs_are_refused():
    with pytest.raises(AssemblyError, match="can't split evenly"):
        Profile(2, 12, 3, 12, fibers=12)
