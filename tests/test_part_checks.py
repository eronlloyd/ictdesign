"""Tests for ictdesign.spaces.part_checks and the same rule in a fitted rack."""

from dataclasses import replace

from ictdesign.spaces.fitted_racks import FittedRack, Placed
from ictdesign.spaces.part_checks import check_parts
from ictdesign.spaces.rack_equipment import equipment, equipment_items
from ictdesign.spaces.rack_products import rack_product
from ictdesign.spaces.racks import DeviceType, device_type, device_types


def _found(part):
    return [(p.kind, p.severity) for p in check_parts([part])]


def test_every_part_of_the_library_has_a_source():
    parts = [*equipment_items().values(), *device_types().values()]
    assert not [p for p in check_parts(parts) if p.kind == "source"]


def test_a_size_and_a_source_are_needed_and_the_rest_is_a_warning():
    tray = equipment("mgx-compute-tray")
    assert _found(tray) == [("weight", "warning"), ("power", "warning")]
    assert _found(replace(tray, weight_kg=40, load_w=6000)) == []
    assert _found(replace(tray, weight_kg=40, load_w=6000, source=" ")) == [("source", "error")]
    assert _found(replace(tray, weight_kg=40, load_w=6000, depth_mm=None)) == [("size", "error")]
    # A power shelf is held to what it delivers, not to what it draws.
    shelf = replace(equipment("power-shelf-72kw"), weight_kg=45)
    assert _found(shelf) == []
    assert [p.message for p in check_parts([replace(shelf, supply_w=None)])] == [
        f"{shelf.name} has no output: totals leave it out."]  # fmt: skip


def test_only_a_device_that_draws_power_needs_a_load():
    assert _found(device_type("patch-panel-24-1u")) == []
    assert _found(device_type("pdu-1u")) == []
    assert _found(device_type("nvidia-sn2201")) == [("weight", "warning"), ("power", "warning")]
    # What no role is given for may draw power, so it is named.
    assert _found(DeviceType("Box", weight_kg=1, source="data sheet")) == [("power", "warning")]


def test_a_fitted_rack_names_a_part_with_no_source_once():
    part = replace(equipment("mgx-compute-tray"), source="", weight_kg=40, load_w=100)
    rack = FittedRack(rack_product("mgx"), (Placed(1, part), Placed(2, part)))
    found = [p for p in rack.check() if p.kind == "source"]
    assert [(p.severity, p.refs) for p in found] == [("error", (0, 1))]
