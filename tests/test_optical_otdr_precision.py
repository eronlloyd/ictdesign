"""optical.otdr precision: what the audit of the reader and the analysis changed.

Every trace here is synthetic. The audit itself read real traces, which stay out of the
repository; these tests reproduce what they showed.
"""

import math
import random
import struct
from array import array
from dataclasses import replace

import pytest

from ictdesign.cabling.assemblies import End
from ictdesign.cabling.channels import Bulk, Channel, Equipment
from ictdesign.optical import otdr
from ictdesign.optical.otdr import _analyze, _decode
from ictdesign.optical.otdr._layout import library_layout
from ictdesign.optical.otdr.draw import Limits, grade_events, trace_drawing

E = otdr.SyntheticEvent


# --- line fits ---------------------------------------------------------------------------------


def _direct(y, w, a, b):
    """A weighted least-squares line through samples a to b - 1, summed exactly."""
    n = math.fsum(w[a:b])
    mx = math.fsum(w[i] * i for i in range(a, b)) / n
    my = math.fsum(w[i] * y[i] for i in range(a, b)) / n
    sxx = math.fsum(w[i] * (i - mx) ** 2 for i in range(a, b))
    sxy = math.fsum(w[i] * (i - mx) * (y[i] - my) for i in range(a, b))
    return my, sxy / sxx


def test_running_sums_keep_a_run_a_trillion_times_smaller_than_the_total():
    values = [1e6] * 1000 + [1e-9 * (i + 1) for i in range(1000)]
    sums, errors = _analyze._running(values)
    got = (sums[2000] - sums[1500]) + (errors[2000] - errors[1500])
    assert got == pytest.approx(math.fsum(values[1500:]), rel=1e-12)
    # A plain running sum has lost every digit of it.
    plain = sums[2000] - sums[1500]
    assert plain != pytest.approx(math.fsum(values[1500:]), rel=1e-3)


def test_a_line_far_down_a_noisy_trace_is_the_exact_one():
    """Where the noise grows a millionfold in variance, the far windows weigh a millionth of
    the near ones: their lines must still be the ones an exact sum gives."""
    r = random.Random(4)
    n = 12_000
    noise = [0.001 * 10 ** (3 * i / n) for i in range(n)]  # 0.001 dB to 1 dB
    y = array("d", [-0.004 * i + r.gauss(0.0, noise[i]) for i in range(n)])
    fit = _analyze._Fit(y, noise=noise)
    least = min(noise)
    w = [(least / s) ** 2 for s in noise]
    for a, b in ((10, 60), (6000, 6050), (11_900, 11_960), (9000, 11_990), (0, n)):
        line = fit.line(a, b)
        mean_y, slope = _direct(y, w, a, b)
        assert line.mean_y == pytest.approx(mean_y, rel=1e-9, abs=1e-9)
        assert line.slope == pytest.approx(slope, rel=1e-6, abs=1e-9)


# --- where a long pulse puts a step ------------------------------------------------------------


def test_a_window_of_one_value_is_its_own_line_without_summing_it_again(monkeypatch):
    """A clipped floor past the end of the fiber has no spread at all; every window on it
    used to be summed sample by sample, which took most of the time on a long-pulse trace."""
    y = array("d", [30.0 - 0.001 * i + 0.002 * math.sin(i) for i in range(4000)] + [65.535] * 4000)
    fit = _analyze._Fit(y)
    summed = []
    direct = _analyze._Fit._direct

    def counted(self, a, b, m):
        summed.append((a, b))
        return direct(self, a, b, m)

    monkeypatch.setattr(_analyze._Fit, "_direct", counted)
    line = fit.line(5000, 5700)
    assert (line.mean_y, line.slope, line.scale) == (65.535, 0.0, 0.0)
    assert line.mean_x == pytest.approx(5349.5)
    assert summed == []
    fit.line(3990, 4690)  # the window across the edge is not one value
    assert fit.line(100, 800).scale > 0


@pytest.mark.parametrize(("pulse_width_ns", "tol_samples"), [(20_000, 4), (10_000, 3)])
def test_a_step_under_a_long_pulse_is_placed_where_its_ramp_starts(pulse_width_ns, tol_samples):
    """A 20 us pulse is 2 km long, and a step takes those 2 km to fall. The event is where the
    fall starts. A threshold on the fall found it 5 to 11 samples late; the fitted ramp is
    within a few."""
    plan = [E(25_000.0, 0.3), E(50_000.0, 0.25), E(75_000.0, 1.0), E(100_000.0, 0.8)]
    worst = 0.0
    for seed in (1, 2, 3):
        t = otdr.synthesize(plan, 150_000.0, seed=seed, pulse_width_ns=pulse_width_ns,
                            noise_floor_db=38.0, attenuation_db_per_km=0.2,
                            wavelength_nm=1550, noise_db=0.003)  # fmt: skip
        found = otdr.analyze(t)
        for want in plan:
            got = min(found.events, key=lambda e: abs(e.position_m - want.position_m))
            worst = max(worst, abs(got.position_m - want.position_m) / t.sample_spacing_m)
            assert got.loss_db == pytest.approx(want.loss_db, abs=0.01)
    assert worst <= tol_samples


def test_a_step_that_falls_at_once_is_not_moved_by_the_ramp_fit():
    """The plain synthetic trace steps between two samples though its pulse spans twelve: the
    sharp step fits better than a ramp, so the event stays on the step."""
    t = otdr.synthesize([E(1000.0, 0.3), E(3000.0, 0.5)], 5000.0, seed=2)
    assert t.pulse_length_m / t.sample_spacing_m >= _analyze.RAMP_MIN_SAMPLES
    first, second = otdr.analyze(t).events[:2]
    assert first.position_m == pytest.approx(1000.0, abs=2 * t.sample_spacing_m)
    assert second.position_m == pytest.approx(3000.0, abs=2 * t.sample_spacing_m)


def test_ramp_start_finds_the_start_of_a_ramp_and_of_a_sharp_step():
    pulse = 40.0
    before = _analyze._Line(100, 100.0, 0.0, -10.0, -0.001, 1.0, 0.001)
    after = _analyze._Line(100, 100.0, 0.0, -10.5, -0.001, 1.0, 0.001)

    def level(i: int, start: int, width: float) -> float:
        f = min(1.0, max(0.0, (i - start) / width)) if width else float(i > start)
        mixed = (1 - f) * 10 ** (before.at(i)[0] / 5) + f * 10 ** (after.at(i)[0] / 5)
        return 5 * math.log10(mixed)

    ramp = array("d", [level(i, 300, pulse) for i in range(600)])
    assert _analyze._ramp_start(ramp, before, after, 250, 380, pulse) == 300
    sharp = array("d", [level(i, 300, 0.0) for i in range(600)])
    assert _analyze._ramp_start(sharp, before, after, 250, 380, pulse) == 300


# --- samples stored modulo 65536 ---------------------------------------------------------------


def _unwrap_every_sample(raw: array, modulus: int) -> tuple[array, int]:
    """The unwrapping as it was first written: a walk over every sample."""
    band = modulus - modulus // 8
    anchor = next((i for i, v in enumerate(raw) if v < band), None)
    if anchor is None:
        return raw, 0
    out = [int(v) for v in raw]
    moved = 0
    for order in (range(anchor + 1, len(out)), range(anchor - 1, -1, -1)):
        for i in order:
            v = out[i]
            ref = out[i - 1] if i > anchor else out[i + 1]
            if v >= band and abs(v - modulus - ref) < abs(v - ref):
                out[i] = v - modulus
                moved += 1
    return (array("q", out), moved) if moved else (raw, 0)


@pytest.mark.parametrize("seed", range(40))
def test_the_faster_unwrap_gives_the_same_samples(seed):
    r = random.Random(seed)
    values = []
    for _ in range(r.randint(1, 400)):
        kind = r.random()
        if kind < 0.25:
            values.append(r.randint(65_000, 65_535))  # just under 0 dB, wrapped
        elif kind < 0.35:
            values.append(r.randint(57_344, 65_535))  # anywhere in the top eighth
        elif kind < 0.9:
            values.append(r.randint(0, 3000))
        else:
            values.append(r.randint(0, 65_535))
    raw = array("H", values)
    want, moved = _unwrap_every_sample(raw, 65_536)
    got, got_moved = _decode._unwrap(raw, 65_536)
    assert (list(got), got_moved, got.typecode) == (list(want), moved, want.typecode)


# --- the checksum ------------------------------------------------------------------------------


def _checksum_offset(data: bytes) -> int:
    return data.rindex(b"Cksum\0") + len(b"Cksum\0")


def test_a_checksum_over_the_whole_file_with_its_own_bytes_as_zero_is_right_too():
    """Some makers compute the CRC over the bytes before the value, as write() does; others
    over the whole file with the value's two bytes as zero. Both read as right."""
    data = bytearray(otdr.write(otdr.synthesize([E(500.0, 0.2)], 1000.0, seed=1)))
    assert otdr.read(bytes(data)).checksum_ok is True
    at = _checksum_offset(bytes(data))
    assert at == len(data) - 2
    c = library_layout().checksum
    whole = bytes(data[:at]) + b"\0\0"
    value = _decode.crc16(whole, c.poly, c.init, c.refin, c.refout, c.xorout)
    assert value != struct.unpack_from("<H", data, at)[0]
    struct.pack_into("<H", data, at, value)
    assert otdr.read(bytes(data)).checksum_ok is True


def test_a_checksum_that_fits_neither_rule_is_unknown_not_wrong():
    data = bytearray(otdr.write(otdr.synthesize([E(500.0, 0.2)], 1000.0, seed=1)))
    struct.pack_into("<H", data, _checksum_offset(bytes(data)), 0)  # one maker stores 0
    t = otdr.read(bytes(data), strict=True)
    assert t.checksum_ok is None
    assert not any("checksum" in w for w in t.warnings)


# --- accepting a link --------------------------------------------------------------------------


def _feeder(length_m: float) -> Channel:
    cable = Bulk("Feeder", "smf-os2", length_m, a=End("lc"), b=End("lc"), outside_plant=True)
    return Channel((Equipment("A", "lc"), cable, Equipment("B", "lc")))


def test_fiber_longer_than_its_cable_passes_with_the_cable_s_length_factor():
    """40 km of cable whose fiber is 2.5 % longer: every position is right for the fiber."""
    link = _feeder(40_000.0)
    trace = otdr.synthesize([], 41_000.0, seed=1, pulse_width_ns=100, attenuation_db_per_km=0.2)
    plain = otdr.compare(trace, link)
    assert [p.kind for p in plain.problems] == ["long-fiber"] and not plain.passes
    factored = otdr.compare(trace, link, fiber_length_factor=1.025)
    assert factored.passes and factored.problems == ()
    assert factored.design_length_m == pytest.approx(41_000.0)
    assert factored.length_m == pytest.approx(41_000.0, abs=2 * trace.sample_spacing_m)


def test_the_length_factor_moves_every_designed_event():
    link = _feeder(1000.0)
    k = 1.02
    plain = otdr.compare(otdr.synthesize([], 1000.0, seed=1), link)
    factored = otdr.compare(otdr.synthesize([], 1020.0, seed=1), link, fiber_length_factor=k)
    assert [m.expected.position_m for m in factored.matches] == pytest.approx(
        [m.expected.position_m * k for m in plain.matches]
    )


@pytest.mark.parametrize("factor", [0.99, 0.0, -1.0, float("nan")])
def test_a_length_factor_under_one_is_refused(factor):
    with pytest.raises(otdr.OtdrError, match="fiber_length_factor"):
        otdr.compare(otdr.synthesize([], 1000.0, seed=1), _feeder(1000.0),
                     fiber_length_factor=factor)  # fmt: skip


def test_a_trace_that_shows_no_end_can_t_accept_the_link():
    """A trace lost in the noise before the end has not measured the far part of the fiber:
    it must not read as a pass."""
    far = otdr.synthesize([], 100_000.0, pulse_width_ns=20_000, sample_spacing_m=18.3,
                          noise_db=0.0005, noise_floor_db=22.0, end_reflectance_db=-70.0,
                          attenuation_db_per_km=0.33, seed=3)  # fmt: skip
    found = otdr.analyze(far)
    assert found.lost_in_noise
    result = otdr.compare(found.apply(far), _feeder(100_000.0))
    assert not result.passes
    (no_end,) = [p for p in result.problems if p.kind == "no-end"]
    assert no_end.severity == "error"


# --- limits and drawing ------------------------------------------------------------------------


def test_an_event_coded_reflective_without_a_reflectance_is_checked_on_its_loss_alone():
    events = (otdr.Event(1, 500.0, "reflective", loss_db=0.5, kinds=("reflective",)),
              otdr.Event(2, 900.0, "end"))  # fmt: skip
    first = grade_events(otdr.Trace(2, events=events), Limits(0.3, 0.75, -35.0))[0]
    assert first.passed is True and first.reasons == ()


def _table_cells(drawing) -> list[str]:
    from ictdesign.draw import Text

    return [it.text for it in drawing.items if isinstance(it, Text)]


def test_the_event_table_leaves_an_unstated_reflectance_blank():
    """Files write 0 for an event that doesn't reflect; a table that printed 0.0 dB would say
    it reflects everything."""
    t = otdr.synthesize([E(400.0, 0.2), E(700.0, 0.3, -50.0)], 1000.0, seed=1)
    assert [e.reflectance_db for e in t.events[:2]] == [0.0, -50.0]
    cells = _table_cells(trace_drawing(t))
    at = cells.index("Refl. dB") + 2  # past the last heading, dB/km
    assert cells[at : at + 6] == ["1", "0.400", "non-reflective", "0.20", "\u2013", "0.330"]
    assert cells[at + 6 : at + 12] == ["2", "0.700", "reflective", "0.30", "-50.0", "0.330"]


def test_the_noise_band_is_an_outline_with_an_inside():
    """One point along the top and one along the bottom for each 0.4 mm column, so the band
    fills, and a long noise floor costs hundreds of points, not thousands."""
    from ictdesign.draw import Polygon

    far = otdr.synthesize([], 60_000.0, pulse_width_ns=20_000, sample_spacing_m=18.3,
                          noise_db=0.0005, noise_floor_db=30.0, seed=3)  # fmt: skip
    far = replace(far, events=())
    drawing = trace_drawing(far, table=False)
    (band,) = [it for it in drawing.items if isinstance(it, Polygon) and it.style == "noise"]
    half = len(band.points) // 2
    top, bottom = band.points[:half], band.points[half:][::-1]
    assert [x for x, _ in top] == [x for x, _ in bottom]
    assert any(lo - hi > 1.0 for (_, hi), (_, lo) in zip(top, bottom, strict=True))
    width = max(x for x, _ in top) - min(x for x, _ in top)
    assert half <= width / 0.4 + 2
