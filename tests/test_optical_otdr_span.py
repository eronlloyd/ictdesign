"""optical.otdr.span, and spans in compare() and the trace drawing (#510)."""

import dataclasses

import pytest

from ictdesign.cabling.channels import Bulk, Channel, End, Equipment
from ictdesign.draw import to_svg
from ictdesign.optical import otdr
from ictdesign.optical.otdr.draw import trace_drawing

from .otdr_synth import CASES


def _quiet(**kw) -> otdr.Trace:
    return otdr.synthesize([otdr.SyntheticEvent(1000.0, 0.3)], 2000.0, noise_db=0.002, seed=1,
                           **kw)  # fmt: skip


def test_a_span_of_plain_fiber_is_its_attenuation():
    s = otdr.span(_quiet(), 100.0, 900.0)
    assert s.length_m == 800.0
    assert s.db_per_km == pytest.approx(0.33, abs=0.005)
    assert s.loss_db == pytest.approx(0.264, abs=0.005)


def test_a_span_takes_in_the_events_inside_it_and_not_those_at_its_ends():
    t = _quiet()
    assert otdr.span(t, 500.0, 1500.0).loss_db == pytest.approx(0.33 + 0.3, abs=0.01)
    splice, end = otdr.analyze(t).events
    assert otdr.span(t, splice, end).loss_db == pytest.approx(0.33, abs=0.01)


def test_a_span_holds_up_in_noise():
    noisy = otdr.synthesize([], 2000.0, seed=3)  # the default 0.02 dB noise
    assert otdr.span(noisy, 100.0, 1900.0).db_per_km == pytest.approx(0.33, abs=0.01)


def test_spans_that_cannot_be_measured_raise():
    t = _quiet()
    with pytest.raises(otdr.OtdrError, match="too short a span"):
        otdr.span(t, 990.0, 1010.0)
    with pytest.raises(otdr.OtdrError, match="nearer end first"):
        otdr.span(t, 900.0, 100.0)
    with pytest.raises(otdr.OtdrError, match="nearer end first"):
        otdr.span(t, 100.0, 1e6)
    with pytest.raises(otdr.OtdrError, match="samples"):
        otdr.span(otdr.read(otdr.write(t), samples=False), 100.0, 900.0)


def _clean_two_spans():
    case = next(c for c in CASES if c.fault == "" and c.spans == 2 and c.wavelength_nm == 1310)
    return case.trace(), case.channel


def test_compare_measures_a_span_between_designed_events():
    trace, channel = _clean_two_spans()
    plain = otdr.compare(trace, channel)
    first, last = plain.matches[1].expected, plain.matches[-2].expected  # the outer splices
    c = otdr.compare(trace, channel, span=(first, last))
    assert c.passes
    assert c.span.start_m == pytest.approx(first.position_m, abs=1.0)
    assert c.span.stop_m == pytest.approx(last.position_m, abs=1.0)
    # 5 km at the outside plant maximum and the one splice between, not the two at the ends
    middle = plain.matches[2].expected
    assert c.span_limit_db == pytest.approx(5.0 * 0.5 + middle.loss_db, abs=0.01)
    assert c.span.loss_db < c.span_limit_db
    assert any(line.lstrip().startswith("span ") for line in c.lines())
    assert c.to_dict()["span"]["limit_db"] == c.span_limit_db
    assert plain.span is None and plain.to_dict()["span"] is None


def test_a_span_over_its_design_fails():
    feeder = Bulk("Feeder", "smf-os2", 2000.0, a=End("lc"), b=End("lc"), outside_plant=True)
    link = Channel((Equipment("A", "lc"), feeder, Equipment("B", "lc")))
    lossy = otdr.synthesize([], 2000.0, attenuation_db_per_km=0.7, seed=2)
    c = otdr.compare(lossy, link, span=(200.0, 1800.0))
    assert "span-loss" in [p.kind for p in c.problems if p.severity == "error"]
    assert not c.passes


def test_a_span_end_must_be_a_designed_event():
    trace, channel = _clean_two_spans()
    first = otdr.compare(trace, channel).matches[0].expected
    stranger = dataclasses.replace(first, position_m=1234.0)
    with pytest.raises(otdr.OtdrError, match="not one of the design's events"):
        otdr.compare(trace, channel, span=(stranger, 3000.0))


def test_the_drawing_brackets_the_span():
    trace, channel = _clean_two_spans()
    plain = otdr.compare(trace, channel)
    c = otdr.compare(trace, channel, span=(plain.matches[1].expected, plain.matches[-2].expected))
    svg = to_svg(trace_drawing(trace, span=c.span), interactive=True)
    assert 'data-id="span"' in svg
    assert f"{c.span.loss_db:.2f} dB" in svg
    assert 'data-id="span"' not in to_svg(trace_drawing(trace), interactive=True)
