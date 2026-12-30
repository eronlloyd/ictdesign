"""A name that nothing has raises the library's own error, and says what there is."""

import importlib

import pytest

from ictdesign.errors import ICTDesignError, UnknownNameError, pick

GETTERS = [
    ("supports.racking", "rule"), ("draw.legibility", "clearance"),
    ("planning.reference", "default"), ("network.frontend", "superpod_ethernet"),
    ("network.frontend", "superpod_oob"), ("network.netbox", "superpod_build"),
    ("network.rail", "superpod"), ("network.topology", "optic"),
    ("parts.plugs", "polish_profile"), ("pathways.services", "service_rule"),
    ("spaces.framing", "framing_rule"), ("spaces.capacity", "fluid"),
    ("spaces.cooling", "limit"), ("spaces.raised_floor", "floor_rule"),
    ("refsheets.tray_sizes", "sizes_table"),
]  # fmt: skip


@pytest.mark.parametrize(("module", "name"), GETTERS)
def test_an_unknown_slug_says_what_there_is(module, name):
    get = getattr(importlib.import_module(f"ictdesign.{module}"), name)
    with pytest.raises(ICTDesignError, match=r"'nope'.*Use one of \w") as raised:
        get("nope")
    assert isinstance(raised.value, KeyError)  # as it was before 0.7


def test_the_message_suggests_the_closest_name():
    with pytest.raises(UnknownNameError) as raised:
        pick({"water": 1, "air": 2}, "watr", "fluid")
    assert str(raised.value) == "No fluid 'watr'. Did you mean water? Use one of water, air."


@pytest.mark.parametrize("name", [None, 3, [], ""])
def test_a_name_of_the_wrong_type_is_refused_too(name):
    with pytest.raises(UnknownNameError, match="Use one of water"):
        pick({"water": 1}, name, "fluid")
