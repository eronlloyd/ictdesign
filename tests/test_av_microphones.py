import doctest
from math import log10

import pytest

from ictdesign.av import microphones
from ictdesign.av.microphones import (
    MicError,
    PlacedMic,
    check,
    check_gain,
    mic_plan,
    microphone,
    nag_db,
    pag_db,
    pickup_radius_mm,
)
from ictdesign.av.rooms import Room
from ictdesign.av.seating import arrange
from ictdesign.spaces.floor import rect


def test_module_doctests():
    assert doctest.testmod(microphones, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_pickup_by_hand():
    pendant = PlacedMic("M", (0, 0), microphone("ceiling-pendant"))  # 90 degrees
    assert pickup_radius_mm(pendant, 3000) == pytest.approx(1800)
    assert pickup_radius_mm(pendant, 3000, talker_mm=1600) == pytest.approx(1400)
    assert pickup_radius_mm(PlacedMic("G", (0, 0), microphone("gooseneck")), 3000) == 600
    with pytest.raises(MicError):
        pickup_radius_mm(pendant, 1000)
    with pytest.raises(MicError):
        microphone("shotgun")


def test_gain_equations_by_hand():
    pag = pag_db(d0_m=10, d1_m=5, d2_m=5, ds_m=0.5, nom=2, fsm_db=6)
    assert pag == pytest.approx(20 * log10(10) - 20 * log10(0.5) - 10 * log10(2) - 6)
    assert nag_db(d0_m=10, ead_m=1) == pytest.approx(20)
    # Doubling the open microphones costs 3 dB; halving the talker distance gains 6 dB.
    assert pag_db(d0_m=10, d1_m=5, d2_m=5, ds_m=0.5, nom=4) == pytest.approx(
        pag_db(d0_m=10, d1_m=5, d2_m=5, ds_m=0.5, nom=2) - 10 * log10(2)
    )
    assert check_gain("T", d0_m=10, d1_m=5, d2_m=5, ds_m=0.6, ead_m=1)[0].kind == "feedback"
    assert check_gain("T", d0_m=10, d1_m=5, d2_m=5, ds_m=0.1, ead_m=1) == []
    with pytest.raises(MicError):
        pag_db(d0_m=0, d1_m=1, d2_m=1, ds_m=1)
    with pytest.raises(MicError):
        pag_db(d0_m=1, d1_m=1, d2_m=1, ds_m=1, nom=0)


def test_coverage_and_plan():
    room = Room("Boardroom", rect(0, 0, 6000, 8000), type="conference", seats=14)
    seats = arrange(room)
    table = [PlacedMic(f"B{k}", (3000, 2500 + 1500 * k), microphone("boundary"))
             for k in range(4)]  # fmt: skip
    found = check(room, table, seats)
    assert all(p.kind == "mic-coverage" for p in found)
    d = mic_plan(room, table, seats)
    assert d.title == "Boardroom: microphone zones"
