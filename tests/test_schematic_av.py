import doctest

from ictdesign.av.signal import Device, Link, Port, SignalGraph
from ictdesign.schematic import av
from ictdesign.schematic.av import (
    SIGNALS,
    SYMBOLS,
    AVDevice,
    SignalLink,
    SignalRoute,
    Speaker,
    from_av_signal,
    symbol,
)
from ictdesign.schematic.models import from_av_signal as from_models


def _graph(*links):
    return SignalGraph((
        Device("LT-1", "source", (Port("HDMI", "hdmi", "out"),)),
        Device("SW-1", "switcher", (Port("IN", "hdmi", "in"), Port("OUT", "hdmi", "out"),
                                    Port("AUD", "line-audio", "out"))),
        Device("DISP-1", "display", (Port("HDMI 1", "hdmi", "in"),)),
        Device("DSP-1", "dsp", (Port("IN 1", "line-audio", "in"),)),
        Device("X-1", "widget"),
    ), links)  # fmt: skip


def test_doctests():
    assert doctest.testmod(av, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_every_kind_has_a_symbol_with_its_own_badge():
    badges = [c.badge for c in SYMBOLS.values()]
    assert len(set(badges)) == len(badges)
    assert symbol("speaker") is Speaker and symbol("widget") is AVDevice
    assert all(c.__module__ == "ictdesign.schematic.av" and c.__doc__ for c in SYMBOLS.values())
    assert from_models is from_av_signal


def test_columns_follow_the_chain_and_links_are_drawn_by_signal():
    g = _graph(Link("LT-1", "HDMI", "SW-1", "IN", "hdmi-passive", 3),
               Link("SW-1", "OUT", "DISP-1", "HDMI 1", "hdmi-aoc", 20),
               Link("SW-1", "AUD", "DSP-1", "IN 1", "line-audio", 1))  # fmt: skip
    d = from_av_signal(g, legend=False)
    boxes = {e.text: e for e in d.elements if isinstance(e, AVDevice)}
    assert boxes["LT-1"].west[0] < boxes["SW-1"].west[0] < boxes["DISP-1"].west[0]
    assert boxes["DISP-1"].west[0] == boxes["DSP-1"].west[0]
    routes = [e for e in d.elements if isinstance(e, SignalRoute)]
    assert [r.signal for r in routes] == ["hdmi", "hdmi", "line-audio"]
    # the unconnected widget is flagged and listed
    labels = [e.text for e in d.elements if type(e).__name__ == "Label"]
    assert any("X-1: no link reaches this widget." in t for t in labels)


def test_legend_lists_symbols_and_signals_once():
    g = _graph(Link("LT-1", "HDMI", "SW-1", "IN", "hdmi-passive", 3),
               Link("SW-1", "OUT", "DISP-1", "HDMI 1", "hdmi-passive", 3))  # fmt: skip
    d = from_av_signal(g)
    texts = [getattr(it, "text", "") for it in d.drawing().items]
    flat = " ".join(texts)
    assert "HDMI video" in flat and "A/V source" in flat


def test_signal_link_legend_and_unknown_signal():
    assert SignalLink("usb").legend()[0] == SIGNALS["usb"][2]
    assert SignalLink("pigeon").legend() is None
