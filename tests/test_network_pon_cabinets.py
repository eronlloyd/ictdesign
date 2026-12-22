"""FDH and splitter cabinets and their elevations (#374 step 13)."""

import pytest

from ictdesign.draw.svg import to_svg
from ictdesign.network.pon import Odn, PonError, cascaded
from ictdesign.network.pon import cabinets as cab


def ports(n: int, onts: int = 32) -> list[Odn]:
    out = []
    for i in range(1, n + 1):
        o = Odn(f"olt-1/{i}", site="CO")
        o.splitter(f"sp-{i}", o.olt, split="1:32", length_m=4000, kind="fdh", site="FDH 1")
        for k in range(1, (onts if i == n else 32) + 1):
            o.ont(f"ont-{i}-{k}", f"sp-{i}", length_m=400)
        out.append(o)
    return out


def test_types():
    assert [t.slug for t in cab.fdh_types()] == ["fdh-144", "fdh-288", "fdh-432"]
    assert cab.fdh_type().distribution_ports == 288
    with pytest.raises(PonError, match="Unknown FDH"):
        cab.fdh_type("fdh-1")


def test_a_cabinet_counts_its_ports():
    hub = cab.fdh(ports(7, onts=11), "FDH 1")
    assert len(hub.modules) == 7 and hub.name == "FDH 1"
    assert (hub.feeder_used, hub.distribution_used, hub.parked) == (7, 203, 21)
    assert hub.modules[-1].spare == 21 and cab.check(hub) == []


def test_two_by_n_and_taps_take_their_inputs_and_outputs():
    o = Odn()
    o.splitter("sp", "olt", split="2:16", length_m=10, kind="cabinet", site="C1")
    o.splitter("tap", "sp", ratios=(30, 70), excess_loss_db=0.4, length_m=10, kind="cabinet",
               site="C1")  # fmt: skip
    hub = cab.fdh(o, "C1", fdh_type="fdh-144", name="Cabinet 1")
    assert [(m.split, m.inputs, m.outputs, m.used) for m in hub.modules] == [
        ("2:16", 2, 16, 1), ("30/70", 1, 2, 0)]  # fmt: skip
    assert hub.feeder_used == 3 and hub.name == "Cabinet 1"
    assert cab.fdh(o, "tap").modules[0].name == "tap"  # by name when no site matches


def test_what_does_not_fit():
    problems = cab.check(cab.fdh(ports(12), "FDH 1", fdh_type="fdh-288"))
    assert [(p.kind, p.severity) for p in problems] == [
        ("slots", "error"), ("distribution", "error")]  # fmt: skip
    unbuilt = [Odn(f"olt-1/{i}") for i in range(1, 3)]
    for i, o in enumerate(unbuilt, 1):
        o.splitter(f"sp-{i}", o.olt, split="1:32", length_m=4000, site="FDH 1")
    spares = cab.check(cab.fdh(unbuilt, "FDH 1", fdh_type="fdh-144"))
    assert [(p.kind, p.severity) for p in spares] == [("parking", "warning")]
    with pytest.raises(PonError, match="No splitter"):
        cab.fdh(ports(1), "FDH 9")


def test_the_elevation_shows_every_field():
    hub = cab.fdh(ports(7, onts=11), "FDH 1")
    d = cab.elevation(hub)
    svg = to_svg(d)
    assert d.title == "FDH 1 · FDH cabinet, 288 distribution ports"
    for text in ("Feeder", "Splitter modules", "Distribution", "Parking", "7 of 9 slots",
                 "203 of 288 in use", "Slot 8: empty", "Parking 21: sp-7 out 32",
                 "Distribution 203: sp-7 out 11"):  # fmt: skip
        assert text in svg, text
    assert "7 of 9 splitter slots" in d.desc
    assert d.view[3] > 150


def test_terminals_of_a_cascade():
    odn = cascaded([8, 4], 3000, distribution_m=[600], onts=26)
    last = cab.fdh(odn, "S2-7")
    assert (last.distribution_used, last.parked) == (2, 2)
