import pytest

from ictdesign.planning.graphs import fmp_graph, single_points_of_failure
from ictdesign.power.conductors import conductor
from ictdesign.power.fmp import (
    FMPError,
    cable_type,
    cable_types,
    edition,
    link,
    receiver,
    receivers,
    rule,
    transmitter,
    transmitter_check,
    transmitters,
)
from ictdesign.schematic.models import from_fmp

TX = transmitter("voltserver-pcx500e-ac")
RX = receiver("voltserver-rx54-300")
RX2K = receiver("voltserver-rx54-2k")
CU16 = conductor("16 AWG Cu")


def _link(rx=RX, **kw):
    kw = {"cable": "CL4R", "conductor": CU16, "length_m": 500, "load_w": 250, "space": "riser",
          "rated_a": 3.0, **kw}  # fmt: skip
    return link("L-1", TX, rx, **kw)


def test_data():
    assert rule("max-voltage-peak-v") == 450
    assert TX.max_v <= rule("max-voltage-peak-v")
    assert {t.slug for t in cable_types()} == {"CL4P", "CL4R", "CL4"}
    assert {t.maker for t in transmitters()} | {r.maker for r in receivers()} == {"VoltServer"}
    assert all(r.min_v < TX.nominal_v <= r.max_v for r in receivers())
    with pytest.raises(FMPError):
        transmitter("nope")
    with pytest.raises(FMPError):
        receiver("nope")
    with pytest.raises(FMPError):
        cable_type("CL3P")
    with pytest.raises(FMPError):
        rule("nope")


def test_cable_type_spaces():
    assert cable_type("cl4p").allowed_in("plenum")
    assert cable_type("CL4P").allowed_in("general")
    assert cable_type("CL4R").allowed_in("riser") and cable_type("CL4R").allowed_in("general")
    assert not cable_type("CL4R").allowed_in("plenum")
    assert not cable_type("CL4").allowed_in("riser")


def test_editions():
    assert not edition("2023").dwelling_units and edition("2026").dwelling_units
    assert edition("2026").separation != edition("2023").separation
    with pytest.raises(FMPError):
        edition("2020")


def test_link_passes_and_power():
    r = _link()
    assert r.passes and not r.short
    assert r.receiver_v >= RX.min_v
    # the current solves P = I (V - I R): what the receiver takes, with its conversion loss
    assert r.current_a * r.receiver_v == pytest.approx(250 / 0.95, rel=0.01)
    assert r.input_w > r.load_w
    # the run's drop, not the equipment, limits a long 16 AWG pair
    assert r.channel_limit_a == pytest.approx((336 - 310) / r.loop_ohm, abs=0.01)


def test_link_limits():
    short = _link(length_m=100)
    assert short.channel_limit_a == 3.0  # the transmitter's channel
    rated = link("L-2", TX, RX, "CL4", conductor("22 AWG Cu"), 20, load_w=200, rated_a=0.5)
    assert rated.channel_limit_a == 0.5 and not rated.passes
    assert "FMP-0.5A rating" in rated.problems[0]
    both = link("L-3", TX, RX2K, "CL4", CU16, 50, load_w=1800, channels=2)
    assert both.channel_limit_a == 3.0
    assert both.passes, both.problems


def test_link_failures():
    assert "not listed for a plenum" in _link(cable="CL4", space="plenum").problems[0]
    assert "outside Class 4 cable" in _link(conductor=conductor("4 AWG Cu")).problems[0]
    assert "outside Class 4 cable" in _link(conductor=conductor("26 AWG Cu")).problems[0]
    assert "FMP-XXA" in _link(conductor=conductor("18 AWG Cu"), rated_a=None).problems[0]
    assert _link(conductor=conductor("14 AWG Cu"), rated_a=None).passes
    shared = _link(shares_with=["L1-12"])
    assert "726.136" in shared.problems[0]
    assert "722.13" in _link(shares_with=["L1-12"], nec="2026").problems[0]
    assert "dwelling unit" in _link(dwelling_unit=True).problems[0]
    assert _link(dwelling_unit=True, nec="2026").passes
    assert "takes 1" in _link(channels=2).problems[0]
    assert "300 W" in _link(load_w=400, length_m=50).problems[0]
    far = _link(length_m=3000)
    assert far.short and "below 310 V" in far.problems[-1]


def test_link_makers():
    other = receiver("voltserver-rx54-300")
    other = type(other)(**{**{f: getattr(other, f) for f in other.__slots__}, "maker": "Other"})
    assert "listed together" in link("L", TX, other, "CL4", CU16, 10, 100).problems[0]


def test_link_bad_input():
    with pytest.raises(FMPError):
        _link(space="attic")
    with pytest.raises(FMPError):
        _link(length_m=0)
    with pytest.raises(FMPError):
        _link(efficiency=1.5)


def test_transmitter_check():
    links = [_link(load_w=280) for _ in range(3)]
    ok = transmitter_check(TX, links)
    assert ok.passes and ok.channels == 3 and ok.capacity_w == 9000
    big = [link(f"L{i}", TX, RX2K, "CL4", CU16, 20, load_w=1900, channels=2) for i in range(5)]
    over = transmitter_check(TX, big)
    assert not over.passes and "spare power module out" in over.problems[-1]
    assert transmitter_check(TX, big, redundant=False).passes
    many = transmitter_check(TX, [_link(length_m=10, load_w=10) for _ in range(25)])
    assert "24 channels" in many.problems[0]


def test_graph_and_drawing():
    idf = link("IDF-3", TX, RX2K, "CL4P", CU16, 300, load_w=1500, channels=2, space="plenum",
               rated_a=3.0)  # fmt: skip
    g = fmp_graph(TX, [idf, _link()])
    assert single_points_of_failure(g, ["ac"], ["load:IDF-3"]) == ["ac", "rx:IDF-3",
                                                                    "transmitter"]  # fmt: skip
    assert "pair:L-1:1" in single_points_of_failure(g, ["ac"], ["load:L-1"])
    d = from_fmp(TX, [idf, _link(cable="CL4", space="plenum")], name="TX-1")
    svg = d.to_svg()
    assert "TX-1" in svg and "IDF-3" in svg and "plenum" in svg and "(use CL4P)" in svg


# --- limit cases (docs/contributing.md#testing): under, at and over each limit -------------------

from dataclasses import replace  # noqa: E402 (limit cases)


@pytest.mark.parametrize(("over_a", "short"), [(-0.01, False), (0.0, False), (0.01, True)])
def test_a_link_carrying_exactly_its_channel_limit_is_not_short(over_a, short):
    r = _link()
    assert replace(r, current_a=r.channel_limit_a + over_a).short is short


@pytest.mark.parametrize(("max_v", "fails"), [(449.9, False), (450.0, False), (450.1, True)])
def test_a_transmitter_at_class_4_peak_voltage_passes(max_v, fails):
    assert rule("max-voltage-peak-v") == 450
    r = link("L-1", replace(TX, max_v=max_v), RX, cable="CL4R", conductor=CU16, length_m=500,
             load_w=250, space="riser", rated_a=3.0)  # fmt: skip
    assert any("V peak" in p for p in r.problems) is fails


@pytest.mark.parametrize(("over_w", "fails"), [(-0.01, False), (0.0, False), (0.01, True)])
def test_a_transmitter_loaded_exactly_to_its_capacity_passes(over_w, fails):
    capacity_w = TX.redundant_kw * 1000
    links = [
        replace(_link(), input_w=capacity_w / 2),
        replace(_link(), input_w=capacity_w / 2 + over_w),
    ]
    r = transmitter_check(TX, links)
    assert any(f"gives {capacity_w:g} W" in p for p in r.problems) is fails
