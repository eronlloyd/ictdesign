import doctest

import pytest

from ictdesign.power.batteries import Battery, DischargeTable
from ictdesign.power.conductors import conductor
from ictdesign.power.dc import Load, Plant, feed
from ictdesign.power.ups import Ups
from ictdesign.schematic import Schematic, power
from ictdesign.schematic.elements import Box, Label, SchematicError
from ictdesign.schematic.models import from_dc_plant, from_mv_feed, from_ups
from ictdesign.schematic.power import (
    BDFB,
    Disconnect,
    FMPReceiver,
    FMPTransmitter,
    Fuse,
    MvSource,
    PowerBus,
    Rectifier,
    StaticSwitch,
)


def _flags(d):
    return [e.text for e in d.elements if isinstance(e, Label) and e.style == "check"]


def test_the_power_symbol_examples_run():
    assert doctest.testmod(power).failed == 0


def test_new_symbols_draw_and_have_legends():
    d = Schematic()
    d += (r := Rectifier("R-1", count=2, amps_a=100)).right()
    d += PowerBus(volts="-48 V", amps_a=400).length(30)
    d += StaticSwitch(amps_a=100).length(12)
    d += (tx := FMPTransmitter("TX-1", volts="450 V", kw=2)).right()
    d += FMPReceiver("RX-1", watts=600).right().at(tx.east, dx_mm=20)
    d += BDFB("BDFB-1", taps=2).down().at((0, 30))
    assert r.input == r.west and r.output == r.east
    assert "Class 4 TX" in tx.text and "2 kW" in tx.text
    assert d.drawing() is not None
    for cls in (Rectifier, PowerBus, StaticSwitch, FMPTransmitter, FMPReceiver, BDFB, MvSource):
        text, sample = cls().legend()
        assert text and type(sample) is cls
    assert PowerBus(volts="-48 V", amps_a=400).rating_text() == "-48 V, 400 A"
    assert StaticSwitch().rating_text() == ""


def test_dc_plant_draws_each_feed_and_flags_its_problems():
    p = Plant("PL-1", rectifiers=4, rectifier_a=50)
    good = feed(p, "F-12", 40, conductor("2 AWG Cu"), 25, [Load("OLT-1", 1200)])
    far = feed(p, "F-14", 40, conductor("6 AWG Cu"), 40, [Load("OLT-2", 1200)])
    d = from_dc_plant(p, [good, far])
    fuses = [e for e in d.elements if isinstance(e, Fuse)]
    assert [f.id for f in fuses] == ["F-12", "F-14"] and fuses[0].start[0] < fuses[1].start[0]
    loads = [e for e in d.elements if type(e) is Box]
    assert loads[0].text.splitlines() == ["OLT-1", "1200 W", "41.25 V"]
    assert any("39 V" in t for t in _flags(d))
    with pytest.raises(SchematicError, match="at least one feed"):
        from_dc_plant(p, [])


def test_dc_plant_lists_the_plants_own_problems_once():
    p = Plant("PL-2", rectifiers=2, rectifier_a=20)
    f = feed(p, "F-1", 40, conductor("2 AWG Cu"), 5, [Load("OLT-1", 1200)])
    flags = " ".join(_flags(from_dc_plant(p, [f])))
    assert "PL-2 carries 28.57 A" in flags


def test_ups_one_line_draws_bypasses_by_mode_and_its_loads():
    t = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)
    u = Ups(
        "UPS-A01",
        10,
        10,
        battery=Battery("BAT-A01", cells=40, table=t, strings=2),
        efficiency=((0.5, 0.945), (1.0, 0.95)),
    )
    d = from_ups(u, [4000, 3500], names=("Rack A01",))
    ids = {e.id for e in d.elements if e.id}
    assert {"ups", "bypass", "maintenance-bypass", "out", "Rack A01", "Load 2"} <= ids
    texts = " ".join(e.text for e in d.elements if isinstance(e, Label))
    assert "BAT-A01" in texts and "46.1 min battery (35.0 min at end of life)" in texts
    standby = Ups("UPS-S", 1, 1, mode="standby")
    plain = from_ups(standby, [500], maintenance_bypass=False)
    assert not {"bypass", "maintenance-bypass"} & {e.id for e in plain.elements if e.id}
    over = from_ups(standby, [1500])
    assert any("1.5 kW" in t for t in _flags(over))
    with pytest.raises(SchematicError, match="at least one load"):
        from_ups(standby, [])


def test_voltage_drop_schedule_lists_each_circuit_and_its_problems():
    from ictdesign.power.circuits import Circuit, Feed
    from ictdesign.power.circuits import Load as AcLoad
    from ictdesign.schematic.models import from_circuits

    good = Circuit(Feed("PP-1A-12", 208, 30), conductor("10 AWG Cu"), 30, [AcLoad("A", 4200)])
    bad = Circuit(Feed("PP-1A-14", 208, 30), conductor("12 AWG Cu"), 45, [AcLoad("B", 5200)])
    metric = Circuit(Feed("PP-1A-16", 230, 16), conductor("4 mm² Cu"), 20, [AcLoad("C", 2000)])
    d = from_circuits([good.calculate(), bad.calculate(), metric.calculate()])
    texts = [e.text for e in d.elements if isinstance(e, Label)]
    assert "PP-1A-14" in texts and "1.91 %" in texts and "—" in texts
    assert "(1, 2, 3, 4)" in _flags(d)
    assert any(t.startswith("4. PP-1A-14 needs") for t in _flags(d))
    with pytest.raises(SchematicError, match="at least one circuit"):
        from_circuits([])


def test_mv_single_line_draws_each_source_its_loads_and_the_reserve():
    from ictdesign.power.ocp import mv_feed, mv_source

    sst = mv_source("sst-34.5kv")
    loads = {"Pod 1": 4000, "Pod 2": 4000, "Pod 3": 4000}
    d = from_mv_feed(mv_feed(sst, loads, rating_mw=10), "Hall 1")
    sources = [e for e in d.elements if isinstance(e, MvSource)]
    assert [e.id for e in sources] == ["SST-R1", "SST-1", "SST-2"]
    assert all(e.input == e.north and e.output == e.south for e in sources)
    ties = [e for e in d.elements if isinstance(e, Disconnect)]
    assert len(ties) == 2 and not any(t.closed for t in ties)
    texts = [e.text for e in d.elements if isinstance(e, Label)]
    assert "- 1 spare source" in texts and not _flags(d)

    alone = from_mv_feed(mv_feed(sst, {"Pod 1": 12000}, rating_mw=10, spare=0))
    assert not [e for e in alone.elements if isinstance(e, Disconnect)]
    assert not any("Assumed" in e.text for e in alone.elements if isinstance(e, Label))
    assert any("12000 kW" in t for t in _flags(alone))
