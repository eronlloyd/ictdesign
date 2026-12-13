"""optical.otdr on long-haul traces: samples stored modulo 65536, an end of fiber the instrument
doesn't code, and event finding where the noise grows along a 100 to 150 km fiber.

The traces are synthetic. They reproduce what two real long-haul traces showed (#153, #155):
an instrument that writes levels above 0 dB modulo 65536 and codes every event as added by the
user, and a 20 us pulse whose noise grows many times over before the end of the fiber.
"""

from array import array
from dataclasses import replace
from importlib import resources

import pytest

from ictdesign.optical import otdr
from ictdesign.optical.otdr import _decode
from ictdesign.optical.otdr._model import FrozenMap

E = otdr.SyntheticEvent
SPLICES = [E(25_000, 0.23), E(50_000, 0.28), E(75_000, 0.99), E(85_000, 0.23), E(100_000, 0.84)]


def long_haul(events, length_m: float, seed: int, **kwargs) -> otdr.Trace:
    """A trace through a long fiber with a 20 us pulse, noise that widens towards a floor 36 dB
    down, and 18.3 m between samples, as an instrument shoots a 100 to 150 km span."""
    options = {"pulse_width_ns": 20_000, "sample_spacing_m": 18.3, "noise_db": 0.0005,
               "noise_floor_db": 36.0, "seed": seed} | kwargs  # fmt: skip
    return otdr.synthesize(events, length_m, **options)


def as_instrument(
    t: otdr.Trace, *, lift: int = 0, code: str | None = None, end_loss_db: float | None = None
) -> bytes:
    """``t``'s bytes rewritten as the long-haul instrument writes them: a blank supplier, an
    'OR-' mainframe, the samples lifted ``lift`` thousandths of a dB and stored modulo 65536,
    each event coded ``code`` and the last one's loss ``end_loss_db``."""
    fields = dict(t.fields)
    fields["SupParams"] = FrozenMap(dict(t.fields["SupParams"]) | {
        "supplier": "", "mainframe": "OR-   0", "software": ""})  # fmt: skip
    records = dict(t.records)
    group = dict(records["DataPts"][0])
    group["data"] = array("H", [(v - lift) % 65536 for v in group["data"]])
    records["DataPts"] = (FrozenMap(group),)
    events = [dict(r) for r in records["KeyEvents"]]
    for r in events:
        if code is not None:
            r["code"] = code
    if end_loss_db is not None:
        events[-1]["loss"] = end_loss_db
    records["KeyEvents"] = tuple(FrozenMap(r) for r in events)
    edited = replace(t, fields=FrozenMap(fields), records=FrozenMap(records))
    return otdr.write(edited)


# --- samples stored modulo 65536 ----------------------------------------------------------------


def test_levels_above_0_db_are_unwrapped_for_the_instrument_that_wraps_them():
    t = otdr.synthesize([E(1000.0, 0.3)], 3000.0, seed=4)
    lift = min(t.samples) + 1500  # the top of the curve now 1.5 dB above 0 dB
    data = as_instrument(t, lift=lift)
    raw = otdr.read(data, quirks=False)
    assert min(raw.samples_db) < -60  # as stored: dips of 64 dB
    got = otdr.read(data)
    assert max(got.samples_db) == pytest.approx(1.5)
    assert list(got.samples) == [v - lift for v in t.samples]  # the same curve, lifted
    assert any("or-samples-wrap applied" in w for w in got.warnings)
    assert otdr.write(got) == data  # the bytes are kept as written


def test_other_instruments_and_deep_samples_are_not_unwrapped():
    t = otdr.synthesize([E(1000.0, 0.3)], 3000.0, seed=4)
    assert t.samples.typecode == "H"
    assert not any("samples-wrap" in w for w in t.warnings)
    # The noise after the end of the fiber reaches deep into the range, and a short fiber
    # can fall into it in one sample; only a value near the top, beside small ones, moves.
    deep = array("H", [100, 200, 40_000, 52_000, 33_000, 64_000, 30_000])
    got, moved = _decode._unwrap(deep, 65536)
    assert moved == 0 and got is deep


def test_unwrap_takes_the_value_nearer_its_neighbor():
    raw = array("H", [63_000, 10_000, 1_500, 640, 30, 65_530, 65_200, 65_300, 600, 700])
    got, moved = _decode._unwrap(raw, 65536)
    assert moved == 4
    assert list(got) == [-2536, 10_000, 1_500, 640, 30, -6, -336, -236, 600, 700]


def test_an_unwrap_quirk_needs_a_positive_modulus():
    table = resources.files("ictdesign.data").joinpath("sor.toml").read_text(encoding="utf-8")
    text = table.replace("unwrap = 65536", "unwrap = 0")
    with pytest.raises(otdr.OtdrError, match="unwrap"):
        otdr.Layout.from_toml(text, name="bad")


# --- an end of fiber the instrument doesn't code -------------------------------------------------


def test_the_last_event_ends_the_fiber_when_its_loss_passes_the_threshold():
    t = otdr.synthesize([E(1000.0, 0.3)], 3000.0, seed=5)
    got = otdr.read(as_instrument(t, code="0A9999", end_loss_db=12.0))
    first, last = got.events
    assert first.kinds == ("non-reflective", "added by the user")
    assert last.kinds == ("non-reflective", "end of fiber", "added by the user")
    assert last.code == "0A9999"
    plain = otdr.read(as_instrument(t, code="0A9999", end_loss_db=12.0), quirks=False)
    assert "end of fiber" not in plain.events[-1].kinds


def test_a_last_event_under_the_threshold_is_not_the_end():
    t = otdr.synthesize([E(1000.0, 0.3)], 3000.0, seed=5)
    got = otdr.read(as_instrument(t, code="0A9999", end_loss_db=1.0))
    assert "end of fiber" not in got.events[-1].kinds


def test_an_end_coded_by_the_instrument_is_left_alone():
    t = otdr.synthesize([E(1000.0, 0.3)], 3000.0, seed=5)
    got = otdr.read(as_instrument(t, end_loss_db=12.0))  # codes 0F9999 and 1E9999
    assert [e.kinds for e in got.events] == [
        ("non-reflective", "found by the instrument"),
        ("reflective", "end of fiber"),
    ]


# --- finding events on a long, noisy trace -------------------------------------------------------


def test_the_noise_widens_towards_the_floor():
    t = long_haul([], 120_000, seed=1, attenuation_db_per_km=0.2)
    found = otdr.analyze(t)
    y = t.samples_db
    near = [y[i + 1] - y[i] for i in range(500, 1000)]
    far = [y[i + 1] - y[i] for i in range(6000, 6500)]
    spread = [max(d) - min(d) for d in (near, far)]
    assert spread[1] > 5 * spread[0]
    assert [e.kinds[1] for e in found.events] == ["end of fiber"]


@pytest.mark.parametrize("seed", range(1, 6))
def test_finds_every_splice_on_a_150_km_fiber(seed):
    t = long_haul(SPLICES, 150_000, seed, wavelength_nm=1550, attenuation_db_per_km=0.195)
    found = otdr.analyze(t)
    *splices, end = found.events
    assert len(splices) == len(SPLICES)
    pulse_m = 2033  # 20 us in fiber of index 1.4682, one way
    for want, got in zip(SPLICES, splices, strict=True):
        assert got.position_m == pytest.approx(want.position_m, abs=pulse_m / 2), want
        assert got.loss_db == pytest.approx(want.loss_db, abs=0.03), want
        assert got.kind == "non-reflective"
    assert end.kinds[:2] == ("reflective", "end of fiber")
    assert found.end_m == pytest.approx(150_000, abs=50)
    assert [s.db_per_km for s in found.sections] == pytest.approx([0.195] * 6, abs=0.01)
    assert not any("low confidence" in e.kinds for e in found.events)


@pytest.mark.parametrize("seed", range(1, 4))
def test_no_false_reflections_where_a_100_km_trace_nears_the_noise(seed):
    t = long_haul([E(50_000, 0.15)], 100_000, seed, attenuation_db_per_km=0.32)
    assert len(otdr.analyze(t, loss_threshold_db=0.2).events) == 1  # under a 0.2 dB threshold
    found = otdr.analyze(t, loss_threshold_db=0.1)
    splice, end = found.events
    assert splice.position_m == pytest.approx(50_000, abs=500)
    assert splice.loss_db == pytest.approx(0.15, abs=0.02)
    assert end.kinds[:2] == ("reflective", "end of fiber")
    assert found.end_m == pytest.approx(100_000, abs=50)


def test_short_traces_are_found_as_before():
    plan = [E(500.0, 0.1), E(1500.0, 0.3, -45.0), E(2500.0, 0.5), E(3500.0, -0.1)]
    for pulse_width_ns in (10, 30, 100):
        t = otdr.synthesize(plan, 5000.0, pulse_width_ns=pulse_width_ns, seed=pulse_width_ns)
        found = otdr.analyze(t)
        assert [round(e.position_m, -1) for e in found.events] == [500, 1500, 2500, 3500, 5000]


# --- where the curve sinks into the noise floor ---------------------------------------------------


def test_a_fiber_whose_end_is_lost_in_the_noise_has_no_end():
    # A floor 22 dB down: the curve meets it near 62 km, well before the 100 km end, and the
    # end reflects too little to show through it.
    t = long_haul([E(25_000, 0.3)], 100_000, seed=3, noise_floor_db=22.0,
                  end_reflectance_db=-70.0)  # fmt: skip
    found = otdr.analyze(t)
    assert found.end_m is None and found.lost_in_noise
    assert found.noise_m == pytest.approx(62_000, abs=2_000)
    assert all(e.position_m < found.noise_m for e in found.events)
    assert found.sections[-1].stop_m < found.noise_m


def test_an_end_that_reflects_is_seen_through_the_noise():
    t = long_haul([E(25_000, 0.3)], 70_000, seed=3, noise_floor_db=22.0)
    found = otdr.analyze(t)
    *_, end = found.events
    assert found.noise_m < 70_000 < found.end_m < 70_100
    assert end.kinds[:2] == ("reflective", "end of fiber")
    assert end.loss_db is None  # its fall is lost in the noise


def test_an_event_where_the_noise_grows_is_in_doubt():
    t = long_haul([E(25_000, 0.3), E(50_000, 0.4)], 100_000, seed=3, noise_floor_db=22.0)
    near, far = otdr.analyze(t).events
    assert "low confidence" not in near.kinds
    assert "low confidence" in far.kinds


def test_a_gain_is_marked():
    t = otdr.synthesize([E(1000.0, -0.3), E(1500.0, 0.2)], 2000.0, seed=1)
    gain, loss, _ = otdr.analyze(t).events
    assert gain.loss_db == pytest.approx(-0.3, abs=0.02)
    assert "gain" in gain.kinds and "gain" not in loss.kinds
