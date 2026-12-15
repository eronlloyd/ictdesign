"""Transport and rigging check for prefab modules (#548, briefing decision 4)."""

import pytest

from ictdesign.modules import Module, ModuleError, Opening, routes, row, trailers, transport
from ictdesign.spaces.capacity import RackProfile
from ictdesign.spaces.racks import Rack, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")
BLOCK = Module("pb", "Power block", kind="power", size_mm=(12190, 2440))


def test_us_federal_envelope_in_metric():
    """102 in, 13 ft 6 in and 80,000 lb, by hand: 2,590.8 mm, 4,114.8 mm, 36,287.4 kg."""
    us = routes()["us-national-network"]
    assert (us.width_mm, us.height_mm, us.gross_kg) == (2590.8, 4114.8, 36287.4)
    assert "FHWA" in us.source and "pending" in us.source
    assert list(trailers()) == ["flatbed-48", "step-deck-53", "rgn-29"]
    assert all("pending" in t.source for t in trailers().values())


def test_a_legal_load_takes_the_first_trailer_that_carries_it():
    haul = transport(BLOCK, height_mm=2500, weight_kg=15000)
    assert haul.legal and haul.trailer.slug == "flatbed-48"
    assert (haul.width_mm, haul.length_mm) == (2440, 12190)  # longer side along the deck
    assert haul.road_height_mm == 2500 + 1524.0


def test_height_moves_it_to_a_lower_deck():
    haul = transport(BLOCK, height_mm=2900, weight_kg=15000)
    assert haul.legal and haul.trailer.slug == "step-deck-53"


def test_too_long_for_every_deck_is_an_error():
    haul = transport(Module("long", "Long", size_mm=(2400, 15000)), height_mm=2000,
                     weight_kg=10000)  # fmt: skip
    assert [p.kind for p in haul.problems] == ["length"]
    assert haul.problems[0].is_error and haul.permits == ()


def test_permits_for_width_height_and_weight():
    haul = transport(Module("big", "Big", size_mm=(3700, 8000)), height_mm=3300,
                     weight_kg=30000)  # fmt: skip
    assert haul.trailer.slug == "rgn-29"  # the lowest deck that is long enough
    assert haul.permits == ("oversize width", "overweight")
    assert not haul.legal


def test_weight_comes_from_the_racks_and_tare():
    heavy = RackProfile("h", it_kw=20, weight_kg=1500)
    skid = Module("skid", "Skid", row([Rack(CAB, name=f"R{i}") for i in range(1, 5)], (0, 0),
                                      profile=heavy), size_mm=(2400, 2400))  # fmt: skip
    assert transport(skid, height_mm=2400, tare_kg=4000).weight_kg == 4 * 1500 + 4000
    none = transport(Module("e", "Empty", size_mm=(2000, 2000)), height_mm=2000)
    assert [p.kind for p in none.problems] == ["weight"] and none.problems[0].warning


def test_openings_and_the_pick():
    haul = transport(BLOCK, height_mm=2900, weight_kg=15000, skate_mm=150, pick_kg=12000,
                     openings=[Opening("Dock door", 3000, 3200),
                               Opening("Corridor", 2400, 3600)])  # fmt: skip
    assert [(p.kind, p.refs) for p in haul.problems] == [
        ("opening", ("pb", "Corridor")),
        ("pick", ("pb",)),
    ]
    assert all(p.is_error for p in haul.problems)


def test_bad_input_is_refused():
    with pytest.raises(ModuleError, match="size_mm"):
        transport(Module("x", "X"), height_mm=1)
    with pytest.raises(ModuleError, match="route"):
        transport(BLOCK, height_mm=1, weight_kg=1, route="mars")
    with pytest.raises(ModuleError, match="trailer"):
        transport(BLOCK, height_mm=1, weight_kg=1, trailer_slugs=["sled"])
