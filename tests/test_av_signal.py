import doctest

import pytest

from ictdesign.av import signal
from ictdesign.av.signal import (
    Device,
    Link,
    Port,
    SignalError,
    SignalGraph,
    check,
    labels,
    reaches,
    transport,
    transports,
)


def _graph(*links):
    src = Device("LT-1", "source", (Port("HDMI", "hdmi", "out"), Port("USB", "usb")))
    sw = Device("SW-1", "switcher", (Port("IN 1", "hdmi", "in"), Port("IN 2", "hdmi", "in"),
                                     Port("OUT", "hdmi", "out"), Port("USB", "usb")))  # fmt: skip
    disp = Device("DISP-1", "display", (Port("HDMI 1", "hdmi", "in"),))
    return SignalGraph((src, sw, disp), links)


def test_doctests():
    assert doctest.testmod(signal, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_every_transport_has_a_source_and_a_length():
    for t in transports():
        assert t.source and t.max_length_m > 0
    assert {t.slug for t in transports("hdmi")} == {"hdmi-passive", "hdmi-aoc"}
    with pytest.raises(SignalError):
        transport("nope")


def test_a_clean_graph_passes_and_reaches_in_order():
    g = _graph(Link("LT-1", "HDMI", "SW-1", "IN 1", "hdmi-passive", 3),
               Link("SW-1", "OUT", "DISP-1", "HDMI 1", "hdmi-aoc", 20),
               Link("LT-1", "USB", "SW-1", "USB", "usb-2", 3))  # fmt: skip
    assert check(g) == []
    assert reaches(g, "LT-1") == ["SW-1", "DISP-1"]
    assert reaches(g, "DISP-1") == []


def test_mismatch_direction_and_reuse():
    g = _graph(Link("LT-1", "USB", "SW-1", "IN 1", "usb-2", 1),
               Link("DISP-1", "HDMI 1", "SW-1", "OUT", "hdmi-passive", 2),
               Link("LT-1", "HDMI", "SW-1", "IN 2", "hdmi-passive", 2),
               Link("LT-1", "HDMI", "SW-1", "IN 2", "hdmi-passive", 2))  # fmt: skip
    kinds = [p.kind for p in check(g)]
    assert kinds.count("signal-mismatch") == 1
    assert kinds.count("direction") == 1
    assert kinds.count("input-reused") == 1


def test_wrong_transport_and_unknown_port():
    g = _graph(Link("LT-1", "HDMI", "SW-1", "IN 1", "hdbaset", 3),
               Link("SW-1", "OUT", "DISP-1", "HDMI 9", "hdmi-passive", 2))  # fmt: skip
    found = check(g)
    assert [p.kind for p in found] == ["transport-mismatch", "unknown", "unconnected"]
    assert "HDMI 9" in found[1].message


def test_too_long_suggests_a_longer_transport_or_an_extender():
    g = _graph(Link("LT-1", "USB", "SW-1", "USB", "usb-2", 30))
    (p, *_) = check(g)
    assert p.kind == "too-long" and "or an extender" in p.message


def test_named_cables_and_labels():
    g = _graph(Link("LT-1", "HDMI", "SW-1", "IN 1", "hdmi-passive", 3, name="AV-17"),
               Link("SW-1", "OUT", "DISP-1", "HDMI 1", "hdmi-aoc", 20))  # fmt: skip
    a, b = labels(g)
    assert a.number == "AV-17" and b.number == "C-002"
    assert b.source_end == "C-002 SW-1 OUT > DISP-1 HDMI 1"
    assert b.destination_end == "C-002 DISP-1 HDMI 1 < SW-1 OUT"
    assert [c.number for c in labels(g, [1])] == ["C-002"]


def test_bad_inputs():
    with pytest.raises(SignalError):
        Port("X", "hdmi", "sideways")  # type: ignore[arg-type]
    with pytest.raises(SignalError):
        SignalGraph((Device("A", "x"), Device("A", "y")))
    with pytest.raises(SignalError):
        reaches(_graph(), "nope")
