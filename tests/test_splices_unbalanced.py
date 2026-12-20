"""Unbalanced splitters, taps and 2:N splitters on splice plans and diagrams (#374 step 14)."""

import pytest

from ictdesign.cabling.splices import (
    SpliceError,
    SplicePlan,
    Splitter,
    check,
    schedule,
    splice_diagram,
    strand,
)
from ictdesign.cabling.splicing import describe, diagnose, parse
from ictdesign.draw.svg import to_svg
from ictdesign.network.pon import Odn, PonError, tapped

TEXT = """splice plan "SC-7 tap closure"
a F1, 24 fibers
a D1, 12 fibers
a D2, 12 fibers
b TAP1, tap 10/90
b SP2, splitter 2×16
F1 1 to TAP1 in
D1 1-2 to TAP1 out 1-2
F1 2-3 to SP2 in 1-2
D2 1-4 to SP2 out 1-4
"""


def test_a_tap_names_its_outputs_by_share_and_loses_its_share():
    tap = Splitter("TAP1", 2, ratios=(10, 90))
    assert tap.unbalanced and tap.ratio == "10/90" and tap.loss_db is None
    assert [strand(tap, f).port for f in (1, 2, 3)] == ["IN", "OUT 1 · 10 %", "OUT 2 · 90 %"]
    assert round(tap.port_loss_db(1), 2) == 10.0
    assert round(tap.port_loss_db(2, excess_loss_db=0.5), 2) == 0.96
    three = Splitter("U1", 3, ratios=(5, 15, 80))
    assert three.heading == "U1 · 5/15/80 splitter"
    assert round(Splitter("SP", 8).port_loss_db(3), 2) == 9.03


def test_bad_ratios_are_refused():
    for ratios in ((10, 80), (10, 80, 10), (0, 100)):
        with pytest.raises(SpliceError):
            Splitter("T", 2, ratios=ratios)


def test_two_by_n_and_taps_read_write_and_check():
    plan = parse(TEXT)
    assert check(plan) == []
    assert describe(plan) == TEXT.rstrip("\n")
    assert parse(describe(plan)) == plan
    rows = schedule(plan)
    assert [r[8] for r in rows[:4]] == ["IN", "OUT 1 · 10 %", "OUT 2 · 90 %", "IN 1"]
    assert SplicePlan.from_dict(plan.to_dict()) == plan
    assert parse("a F1, 2 fibers\nb T, splitter 5/15/80\nF1 1 to T in").cable("T").outputs == 3


def test_the_diagram_labels_each_output_with_its_share():
    d = splice_diagram(parse(TEXT))
    out = to_svg(d)
    assert "TAP1 · 10/90 tap" in out and "OUT 2 · 90 % Orange" in out
    assert "SP2 · 2×16 splitter" in out and "IN 2 Orange" in out


def test_a_bad_ratio_line_is_diagnosed():
    e = diagnose("a F1, 24 fibers\nb T, tap 10/80\nF1 1 to T in")[0]
    assert "add up to 100 %" in str(e) and "tap 10/90" in str(e)


def test_an_odn_gives_its_splitters_for_a_splice_plan():
    odn = tapped([10, 20], 8, feeder_m=1000, spacing_m=200, excess_loss_db=0.5)
    names = [n for n, a in odn.graph.nodes.items() if a.get("role") == "splitter"]
    items = {n: odn.splice_splitter(n) for n in names}
    assert [n for n, s in items.items() if s.unbalanced] == ["tap-1", "tap-2"]
    assert items["tap-2"].heading == "tap-2 · 20/80 tap"
    assert items["t1"].heading == "t1 · 1×8 splitter"
    o = Odn()
    o.splitter("sp", "olt", split="2:32", length_m=10)
    assert (o.splice_splitter("sp").inputs, o.splice_splitter("sp").outputs) == (2, 32)
    with pytest.raises(PonError, match="not a splitter"):
        o.splice_splitter("olt")
