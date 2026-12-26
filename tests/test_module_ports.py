"""The empty ports on a transceiver's face, and the color of its pull tab."""

import pytest

from ictdesign.draw import Drawing, Use
from ictdesign.errors import ICTDesignError
from ictdesign.optical.transceivers import transceiver, transceiver_drawing, transceivers
from ictdesign.parts.formfactors import TAB_COLORS, form_factor, module_top, tab_color
from ictdesign.parts.joins import JOIN_STYLES, module_opening


def _on_the_face(t):
    """The placed openings of a module's drawing."""
    uses = [i for i in transceiver_drawing(t).items if isinstance(i, Use)]
    return [u for u in uses if u.component.name.startswith("module-opening")]


@pytest.mark.parametrize("t", transceivers().values(), ids=lambda t: t.slug)
def test_the_ports_are_empty_and_stay_on_the_module(t):
    ports = _on_the_face(t)
    assert len(ports) == t.connectors * t.ports
    x0, y0, x1, y1 = Drawing(styles=dict(JOIN_STYLES)).add(*ports).bounds()
    f = form_factor(t.form_factor)
    assert x1 - x0 < f.width_mm
    assert y1 - y0 < f.height_mm


@pytest.mark.parametrize("slug", ["osfp-2x400gbase-dr4", "osfp-2x400gbase-fr4"])
def test_two_ports_stand_back_to_back_with_their_keys_outwards(slug):
    left, right = _on_the_face(transceiver(slug))
    up = 0.0, -1.0  # where the key is on a port that is not turned
    assert left.transform.apply(*up)[0] < left.transform.apply(0, 0)[0]
    assert right.transform.apply(*up)[0] > right.transform.apply(0, 0)[0]


def test_a_module_mpo_has_pins_and_an_adapter_has_holes():
    pins = [i for i in module_opening("mpo", positions=12).items if i.style == "opening-sleeve"]
    assert len(pins) == 2
    with pytest.raises(ICTDesignError, match="No module opening"):
        module_opening("f")


@pytest.mark.parametrize(("slug", "color"), [
    ("sfp-plus-10gbase-sr", "beige"), ("sfp-plus-10gbase-er", "blue"),
    ("qsfp28-100gbase-dr", "blue"), ("qsfp-dd-400gbase-sr8", "beige"),
    ("osfp-800gbase-dr8", "yellow"), ("osfp-2x400gbase-fr4", "green"),
])  # fmt: skip
def test_the_pull_tab_has_the_color_of_its_standard(slug, color):
    t = transceiver(slug)
    assert t.tab_color == color
    assert dict(t.spec())["Pull tab or bail"] == color.capitalize()


def test_every_module_has_a_tab_color_and_an_unknown_one_is_refused():
    assert all(t.tab_color in TAB_COLORS and t.tab_color for t in transceivers().values())
    assert tab_color("osfp", 1550, 80_000, "smf") == "white"
    assert tab_color("sfp-dd", 850, 100, "mmf") == ""  # its document was not read for one
    with pytest.raises(ICTDesignError, match="No tab color"):
        module_top("osfp", tab="pink")
