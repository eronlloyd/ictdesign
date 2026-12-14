import doctest

from ictdesign.draw import to_svg
from ictdesign.network.wireless.das import downlink, parse
from ictdesign.network.wireless.problems import Problem
from ictdesign.schematic import rf as mod
from ictdesign.schematic.rf import block_diagram

TEXT = (
    "BDA 33dBm/4 > coax:7/8:30 > tap:10(coax:1/2:15 > ant:ceiling-omni:A1 | "
    "amp:20:6 > coax:1/2:20 > split:2(coax:1/2:10 > ant:ceiling-omni:A2 | "
    "coax:1/2:12 > ant:ceiling-omni:A3:3))"
)


def test_doctests():
    assert doctest.testmod(mod).failed == 0


def test_block_diagram_draws_every_part_with_its_level():
    tree = parse(TEXT)
    d = block_diagram(tree, mhz=860, max_spread_db=40)
    svg = to_svg(d.drawing())
    down = downlink(tree, mhz=860)
    for text in ("BDA", "33 dBm, 4 ch", "Tap", "10 dB", "Split", "2-way", "7/8 30 m", "Amp",
                 "(offset 3 dB)"):  # fmt: skip
        assert text in svg, text
    for name in ("A1", "A2", "A3"):
        eirp = down.antenna(name).eirp_per_channel_dbm
        assert f"{eirp:g} dBm EIRP/ch".replace("-", "−") in svg
    ids = [e.id for e in d.elements if e.id]
    assert {"n-source", "n-1", "n-2", "n-A1", "n-A2", "n-A3"} <= set(ids)
    assert 'data-layer="checks"' not in svg  # nothing wrong at a 40 dB target


def test_tap_drops_below_its_through_branch():
    d = block_diagram(parse(TEXT), mhz=860, max_spread_db=40)
    by_id = {e.id: e for e in d.elements if e.id}
    assert by_id["n-A1"].west[1] > by_id["n-A3"].west[1] > by_id["n-A2"].west[1]
    assert by_id["n-A2"].west[1] == by_id["n-source"].west[1]  # the through path stays on the row


def test_problems_are_numbered_in_red_and_listed():
    d = block_diagram(parse(TEXT), mhz=860, max_spread_db=3)
    svg = to_svg(d.drawing())
    assert 'data-layer="checks"' in svg and "(1)" in svg
    assert "1. Antenna EIRP spreads" in svg
    given = [Problem("pim", "Splitter fed too much.", ("2.2.3",))]
    svg = to_svg(block_diagram(parse(TEXT), mhz=860, problems=given).drawing())
    assert "1. Splitter fed too much." in svg and "spreads" not in svg


def test_optical_amplifier_is_drawn_as_rf_over_fiber():
    d = block_diagram(parse(TEXT), mhz=860, optical=("2.2.1",), max_spread_db=40)
    svg = to_svg(d.drawing())
    assert "E/O" in svg and "O/E" in svg and 'data-media="smf-os2"' in svg
    plain = to_svg(block_diagram(parse(TEXT), mhz=860, max_spread_db=40).drawing())
    assert "E/O" not in plain and "smf-os2" not in plain
