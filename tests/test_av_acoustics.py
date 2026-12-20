import doctest
from math import log

import pytest

from ictdesign.av import acoustics
from ictdesign.av.acoustics import (
    BANDS_HZ,
    AcousticsError,
    absorption_m2,
    check,
    material,
    mid_rt60_s,
    rt60_s,
    rt60_table,
    sti,
    sti_band,
    target,
)
from ictdesign.av.rooms import Opening, Room
from ictdesign.spaces.floor import rect


def test_module_doctests():
    assert doctest.testmod(acoustics, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def room(**finishes):
    f = {"floor": "carpet", "ceiling": "acoustic-tile", "walls": "gypsum-board"} | finishes
    return Room("Room", rect(0, 0, 6000, 4500), ceiling_mm=2700, type="conference", finishes=f)


def test_sabine_and_eyring_by_hand():
    r = room()
    # 500 Hz: carpet 27 x 0.14, tile 27 x 0.65, walls 56.7 x 0.05.
    a500 = 27 * 0.14 + 27 * 0.65 + 56.7 * 0.05
    assert absorption_m2(r)[2] == pytest.approx(a500, abs=0.01)
    assert rt60_s(r)[2] == pytest.approx(0.161 * 72.9 / a500, abs=0.01)
    s = 27 + 27 + 56.7
    eyring = 0.161 * 72.9 / (-s * log(1 - a500 / s))
    assert rt60_s(r, method="eyring")[2] == pytest.approx(eyring, abs=0.01)
    # Eyring is always shorter than Sabine, and people shorten both.
    assert all(e < sa for e, sa in zip(rt60_s(r, method="eyring"), rt60_s(r), strict=True))
    assert mid_rt60_s(r, people=12) < mid_rt60_s(r)
    assert len(rt60_s(r)) == len(BANDS_HZ)


def test_materials_by_name_or_slug_and_openings():
    assert material("Gypsum board").slug == "gypsum-board"
    assert material("gypsum board on studs").slug == "gypsum-board"
    with pytest.raises(AcousticsError):
        material("cork")
    door = Opening(4, 900, 2100, name="Door")
    f = {"floor": "carpet", "ceiling": "acoustic-tile", "walls": "gypsum-board"}
    r = Room("R", rect(0, 0, 6000, 4500), type="conference", openings=(door,), finishes=f)
    assert [p.kind for p in check(r)] == ["finish"]
    with pytest.raises(AcousticsError):
        absorption_m2(r)
    r.finishes["door"] = "wood-door"
    assert check(r) == []


def test_checks_for_live_dead_and_noisy_rooms():
    live = room(ceiling="gypsum-ceiling")
    assert [(p.kind, p.severity) for p in check(live)] == [("reverberation", "error")]
    dead = room(walls="acoustic-panel")
    assert [(p.kind, p.severity) for p in check(dead)] == [("reverberation", "warning")]
    assert [p.kind for p in check(room(), nc_value=40)] == ["background-noise"]
    assert check(room(), nc_value=target("conference").nc_limit) == []


def test_sti_falls_with_reverberation_and_noise():
    assert sti([0.3] * 6) > sti([1.5] * 6)
    assert sti([0.5] * 6, snr_db=20) > sti([0.5] * 6, snr_db=0)
    assert sti_band(0.2) == "bad" and sti_band(0.75) == "excellent"
    with pytest.raises(AcousticsError):
        sti([0.0])


def test_the_summary_table():
    t = rt60_table(room(), people=12)
    rows = t.rows
    assert rows[-2][0] == "RT60, Sabine"
    assert rows[-1][0] == "RT60, Eyring"
    assert any(r[0] == "People" for r in rows)
