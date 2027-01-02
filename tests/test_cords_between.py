"""The cables that could join two ports, and more like one of them on the next ports."""

import pytest

from ictdesign.cabling.connections import PlantError, Termination
from ictdesign.cabling.crossconnect import cord_length_m, drawn_length_m
from ictdesign.cabling.patching import (
    cords_after,
    cords_between,
    cords_from,
    describe_cable,
    parse,
    ports_for,
)

RACKS = """
rack A, generic-4-post-42u
U40 FP-1, fiber-enclosure-1u
U39 FP-2, fiber-enclosure-1u
U38 PP-1, patch-panel-24-1u
U36 SW-1, switch-48-1u
"""


@pytest.fixture
def xc():
    return parse(RACKS + "FP-1 7-8 to FP-2 7-8, lc-lc-duplex-om4-2m")


def lines(xc, a, b, **more):
    return [
        describe_cable(c) for c in cords_between(xc.plant, Termination(*a), Termination(*b), **more)
    ]


def test_copper_ports_take_a_cord_and_plain_cable(xc):
    a, b = ("PP-1", "front", "1"), ("SW-1", "interface", "1")
    assert lines(xc, a, b) == [
        f"PP-1 1 to SW-1 interface 1, {what}"
        for what in ("cat6a-8p8c-3m", "cat6a", "cat6", "cat5e")
    ]
    assert lines(xc, a, ("PP-1", "rear", "1"))[0] == "PP-1 1 to PP-1 rear 1, cat6a"  # no plug fits


def test_every_line_reads_back_in_any_length(xc):
    pairs = [
        (("PP-1", "front", "1"), ("SW-1", "interface", "1")),
        (("FP-1", "front", "1"), ("FP-2", "front", "1")),
        (("FP-1", "front", "1"), ("SW-1", "interface", "uplink1")),
        (("FP-1", "rear", "MPO 1"), ("FP-2", "rear", "MPO 1")),
    ]
    for a, b in pairs:
        found = lines(xc, a, b, length=(5, "ft"))
        assert found
        for line in found:
            [cable] = parse(f"{RACKS}{line}").plant.cables
            assert cable.cable_length == (5, "ft")
            if cable.assembly:
                assert cable.assembly.name.endswith(", 5 ft")


def test_a_duplex_cord_takes_the_next_port_if_it_is_free(xc):
    assert lines(xc, ("FP-1", "front", "5"), ("FP-2", "front", "9"))[0].startswith(
        "FP-1 5-6 to FP-2 9-10"
    )
    assert lines(xc, ("FP-1", "front", "6"), ("FP-2", "front", "9")) == []  # 7 has a cable
    assert lines(xc, ("FP-1", "front", "48"), ("FP-2", "front", "9")) == []  # the last port


def test_fiber_does_not_go_in_copper(xc):
    assert lines(xc, ("FP-1", "front", "1"), ("PP-1", "front", "1")) == []


@pytest.mark.parametrize(
    ("a", "b", "says"),
    [
        (("FP-1", "front", "7"), ("FP-2", "front", "1"), "has a cable already"),
        (("FP-1", "front", "1"), ("FP-1", "front", "1"), "same port"),
        (("FP-1", "front", "99"), ("FP-2", "front", "1"), "no port FP-1 front 99"),
        (("FP-9", "front", "1"), ("FP-2", "front", "1"), "no port FP-9 front 1"),
    ],
)
def test_what_can_not_be(xc, a, b, says):
    with pytest.raises(PlantError, match=says):
        lines(xc, a, b)


def test_a_length_is_above_0(xc):
    with pytest.raises(PlantError, match="above 0"):
        lines(xc, ("FP-1", "front", "1"), ("FP-2", "front", "1"), length=(0, "m"))


def test_more_on_the_next_ports(xc):
    first = cords_between(
        xc.plant, Termination("FP-1", "front", "1"), Termination("FP-2", "front", "1")
    )[0]
    assert [describe_cable(c).partition(",")[0] for c in cords_after(xc.plant, first, 3)] == [
        "FP-1 1-2 to FP-2 1-2",
        "FP-1 3-4 to FP-2 3-4",
        "FP-1 5-6 to FP-2 5-6",
    ]
    with pytest.raises(PlantError, match="for 3 of these in a row, not 4"):
        cords_after(xc.plant, first, 4)  # 7-8 has one
    with pytest.raises(PlantError, match="1 cable or more"):
        cords_after(xc.plant, first, 0)


def test_two_ends_on_one_device_do_not_meet(xc):
    first = cords_between(
        xc.plant, Termination("SW-1", "interface", "1"), Termination("SW-1", "interface", "3")
    )[0]
    assert len(cords_after(xc.plant, first, 2)) == 2
    with pytest.raises(PlantError, match="for 2 of these"):
        cords_after(xc.plant, first, 3)  # 3 is taken by the first


def test_the_length_of_the_way_it_is_drawn(xc):
    cable = cords_between(
        xc.plant, Termination("PP-1", "front", "1"), Termination("SW-1", "interface", "1")
    )[0]
    # Two units down, and out to the channel and back: about 0.3 m.
    assert drawn_length_m(xc.plant, xc.racks, cable) == pytest.approx(0.3, abs=0.15)
    assert drawn_length_m(xc.plant, xc.racks, cable, face="rear") is None
    assert len(xc.plant.cables) == 1


def test_a_cord_is_ordered_with_slack():
    assert cord_length_m(0.5) == 1
    assert cord_length_m(0.5, slack_m=0) == 0.5
    assert cord_length_m(32) == 33


def test_the_ports_to_go_to(xc):
    found = ports_for(xc.plant, Termination("FP-1", "front", "1"))
    assert Termination("SW-1", "interface", "uplink1") in found
    assert Termination("FP-2", "front", "1") in found
    assert Termination("FP-2", "front", "6") not in found  # 7 has a cable, and a cord needs both
    assert {t.device for t in found} == {"FP-1", "FP-2", "SW-1"}
    with pytest.raises(PlantError, match="has a cable"):
        ports_for(xc.plant, Termination("FP-1", "front", "7"))


def test_a_panel_is_cabled_to_a_switch_in_one_go():
    plant = parse("""
rack A, generic-4-post-42u
U40 PP-1, patch-panel-24-1u
U38 SW-1, switch-48-1u
U36 FP-1, fiber-enclosure-1u
U34 PP-2, patch-panel-24-1u
PP-1 1-6 to SW-1 interface 1-6, cat6a, 1 m
""").plant
    cords = cords_from(plant, "SW-1", "PP-1")
    assert len(cords) == 18
    assert str(cords[0].a_terminations[0]) == "SW-1 interface 7"
    assert str(cords[-1].b_terminations[0]) == "PP-1 front 24"
    assert len(cords_from(plant, "SW-1", "PP-2", 5)) == 5
    assert cords_from(plant, "PP-1", "FP-1") == []  # copper to fiber
    with pytest.raises(PlantError, match="not 30"):
        cords_from(plant, "SW-1", "PP-2", 30)
    with pytest.raises(PlantError, match="no device"):
        cords_from(plant, "SW-1", "PP-9")
