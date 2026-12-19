"""End-face zone and identifier label drawings in the library (#417), used by their sheets."""

import doctest

import pytest

from ictdesign import identifier_views
from ictdesign.draw import Circle, Rect, Text
from ictdesign.identifier_views import cable_label, parts
from ictdesign.identifiers import Panel, Port, Rack, Space
from ictdesign.optical import endface_views, testing
from ictdesign.optical.endface_views import ZONE_COLORS, endface_zones


def test_module_doctests():
    for m in (identifier_views, endface_views):
        assert doctest.testmod(m).failed == 0


@pytest.mark.parametrize("c", testing.criteria(), ids=lambda c: c.slug)
def test_each_zone_is_a_ring_to_scale_and_named(c):
    d = endface_zones(c, 0.5)
    radii = sorted(i.r for i in d.items if isinstance(i, Circle))
    assert radii == sorted(z.outer_um / 2 * 0.5 for z in c.zones)
    names = {t.text for t in d.items if isinstance(t, Text)}
    assert all(f"{z.zone} {z.name}" in names for z in c.zones)
    assert {z.zone for z in c.zones} <= set(ZONE_COLORS)


@pytest.mark.parametrize("text", ["2TR.AD02-35:01", "B1-1ER.AG13-07_B:A1-A6", "MDF.A1-01:12"])
def test_the_parts_read_back_as_the_identifier(text):
    port = Port.parse(text)
    assert "".join(t for t, _, _ in parts(port)) == str(port)


def test_a_space_without_a_floor_is_one_part():
    port = Port(Panel(Rack("A", "1", Space("MDF")), "01"), "12")
    assert ("MDF", "space", "space") in parts(port)
    assert not any(role == "floor" for _, _, role in parts(port))


def test_a_label_tag_fits_its_text():
    tag, text = cable_label("2TR.AD02-35:01", 5, 9)
    assert isinstance(tag, Rect) and (tag.x, tag.y) == (5, 9)
    assert text.text == "2TR.AD02-35:01" and tag.x < text.x < tag.x + tag.w
