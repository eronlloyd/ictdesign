"""optical.otdr.bidirectional(): a fiber's traces from both ends paired without a design.

The traces are synthetic, modeled on a real pair from a 7 km multimode link (#152): a splice
between fibers that backscatter differently, which reads as a loss from one end and a gain from
the other, and the two ends placing the same events a few meters apart.
"""

import json

import pytest

from ictdesign.optical import otdr

E = otdr.SyntheticEvent
LENGTH_M = 7000.0
# (position from A, loss from A, loss from B): the first splice changes fiber.
SPLICES = [(3100.0, 0.86, -0.49), (5800.0, 0.64, 0.22), (6200.0, 1.82, 2.04)]


def pair(shift_m: float = 0.0, seed: int = 1) -> tuple[otdr.Trace, otdr.Trace]:
    """The A-to-B and B-to-A traces; ``shift_m`` moves every B event that far along B."""
    a = otdr.synthesize([E(x, la) for x, la, _ in SPLICES], LENGTH_M, seed=seed)
    b = otdr.synthesize([E(LENGTH_M - x + shift_m, lb) for x, _, lb in SPLICES], LENGTH_M,
                        seed=seed + 1)  # fmt: skip
    return a, b


def test_each_splice_is_the_mean_of_both_directions():
    a, b = pair()
    result = otdr.bidirectional(a, b)
    assert [round(p.position_m) for p in result.pairs] == [3100, 5800, 6200]
    assert [p.loss_db for p in result.pairs] == pytest.approx([0.185, 0.43, 1.93], abs=0.01)
    assert [p.gainer for p in result.pairs] == [True, False, False]
    assert all(p.both for p in result.pairs)
    assert result.total_loss_db == pytest.approx(2.545, abs=0.02)


def test_the_two_ends_are_lined_up_by_their_events():
    a, b = pair(shift_m=12.0)  # B places every event 12 m further along than A does
    result = otdr.bidirectional(a, b)
    assert result.offset_m == pytest.approx(12.0, abs=1.0)
    assert all(p.both for p in result.pairs)


def test_an_event_seen_from_one_end_is_kept_with_its_reading():
    a, b = pair()
    a = otdr.synthesize([E(x, la) for x, la, _ in SPLICES] + [E(1000.0, 0.3)], LENGTH_M, seed=1)
    result = otdr.bidirectional(a, b)
    (alone,) = [p for p in result.pairs if not p.both]
    assert round(alone.position_m) == 1000 and alone.b_to_a is None and alone.loss_db == 0.3
    assert "one end only" in "\n".join(result.lines())


def test_traces_that_disagree_on_the_length_are_not_paired():
    a, _ = pair()
    other = otdr.synthesize([], 5000.0, seed=3)
    with pytest.raises(otdr.OtdrError, match="disagree on the fiber's length"):
        otdr.bidirectional(a, other)


def test_traces_at_two_wavelengths_are_not_paired():
    a, _ = pair()
    b = otdr.synthesize([], LENGTH_M, wavelength_nm=1550, seed=3)
    with pytest.raises(otdr.OtdrError, match="one wavelength"):
        otdr.bidirectional(a, b)


def test_a_trace_with_no_end_is_refused():
    from dataclasses import replace

    a, b = pair()
    with pytest.raises(otdr.OtdrError, match="b_to_a shows no end"):
        otdr.bidirectional(a, replace(b, events=b.events[:-1]))


def test_found_events_pair_as_the_instrument_s_do():
    a, b = pair()
    found = otdr.bidirectional(otdr.analyze(a).apply(a), otdr.analyze(b).apply(b))
    assert [round(p.position_m, -1) for p in found.pairs] == [3100, 5800, 6200]
    assert [p.loss_db for p in found.pairs] == pytest.approx([0.185, 0.43, 1.93], abs=0.03)


def test_to_dict_is_json_safe():
    a, b = pair()
    data = otdr.bidirectional(a, b).to_dict()
    assert json.loads(json.dumps(data)) == data
    assert data["pairs"][0]["gainer"] is True


def test_an_end_whose_reflection_saturates_the_receiver_is_the_end():
    # A strong end reflection blinds the receiver: the curve stays far above the backscatter for
    # 80 m before it falls to the noise, as on the real multimode pair.
    from array import array
    from dataclasses import replace

    t = otdr.synthesize([E(1000.0, 0.3)], 3000.0, pulse_width_ns=30, seed=1)
    y = list(t.samples_db)
    dx = t.sample_spacing_m
    end = round(3000.0 / dx)
    level = y[end - 5] + 10.0  # 10 dB above the backscatter at the end
    for i in range(end, end + round(80.0 / dx)):
        y[i] = level
    scale = t.sample_scale_db
    blinded = replace(t, samples=array("H", [round(v / scale) for v in y]))
    found = otdr.analyze(blinded)
    *_, last = found.events
    assert found.end_m == pytest.approx(3000.0, abs=5.0)
    assert last.kinds[:2] == ("reflective", "end of fiber")
    assert not any("gain" in e.kinds for e in found.events)


# --- the table and its checks ----------------------------------------------------------------


def test_check_pairs_judges_the_mean_not_either_direction():
    from ictdesign.optical.otdr.draw import Limits, check_pairs

    a, b = pair()
    checks = check_pairs(otdr.bidirectional(a, b), Limits(event_loss_db=0.75))
    # 0.86 dB from A alone would fail the first splice; the mean, 0.18 dB, passes it.
    assert [c.passed for c in checks] == [True, True, False]
    assert checks[2].reasons == ("mean loss 1.93 dB is over 0.75 dB",)


def test_check_pairs_takes_the_higher_reflectance():
    from ictdesign.optical.otdr.draw import Limits, check_pairs

    a = otdr.synthesize([E(1000.0, 0.3, reflectance_db=-55.0)], 2000.0, seed=1)
    b = otdr.synthesize([E(1000.0, 0.3, reflectance_db=-42.0)], 2000.0, seed=2)
    (ck,) = check_pairs(otdr.bidirectional(a, b), Limits(reflectance_db=-45.0))
    assert ck.passed is False
    assert ck.reasons == ("reflectance -42.00 dB is over -45.00 dB",)


def test_the_table_lists_both_readings_and_marks_fails():
    from ictdesign.draw import Text, to_svg
    from ictdesign.optical.otdr.draw import Limits, bidirectional_table

    a, b = pair()
    d = bidirectional_table(otdr.bidirectional(a, b), limits=Limits(event_loss_db=0.75))
    texts = [i.text for i in d.items if isinstance(i, Text)]
    assert "Events from both ends, 1310 nm" in texts
    assert texts.count("gainer") == 1
    assert {"0.86", "-0.49", "0.18"} <= set(texts)
    assert any(t.startswith("FAIL: 1 of 3 events fail on the mean of A to B and B to A")
               for t in texts)  # fmt: skip
    assert sum(1 for i in d.items if isinstance(i, Text) and i.style == "fail") > 1
    svg = to_svg(d, interactive=True)
    assert all(f'data-id="pair-{n}"' in svg for n in (1, 2, 3))


def test_the_table_names_an_event_seen_from_one_end():
    from ictdesign.draw import Text
    from ictdesign.optical.otdr.draw import bidirectional_table

    a = otdr.synthesize([E(500.0, 0.2), E(1000.0, 0.3)], 2000.0, seed=1)
    b = otdr.synthesize([E(1000.0, 0.3)], 2000.0, seed=2)
    texts = [i.text for i in bidirectional_table(otdr.bidirectional(a, b)).items
             if isinstance(i, Text)]  # fmt: skip
    assert "A to B only" in texts and "not seen" in texts
    assert "Result" not in texts  # no limits, no result column


def test_the_table_refuses_no_width():
    from ictdesign.optical.otdr.draw import OtdrDrawError, bidirectional_table

    a, b = pair()
    with pytest.raises(OtdrDrawError):
        bidirectional_table(otdr.bidirectional(a, b), width_mm=0)


# --- the average of both directions ------------------------------------------------------------


@pytest.mark.parametrize("shift_m", [0.0, 12.0])
def test_the_average_steps_by_each_splices_true_loss(shift_m):
    a, b = pair(shift_m=shift_m)
    found = otdr.analyze(otdr.average(a, b))
    assert [round(e.position_m, -1) for e in found.events] == [3100, 5800, 6200, 7000]
    # The mean of both directions: no gain at the change of fiber.
    assert [e.loss_db for e in found.events[:3]] == pytest.approx([0.185, 0.43, 1.93], abs=0.03)


def test_the_averages_events_are_the_pairs_then_the_end():
    a, b = pair()
    result = otdr.bidirectional(a, b)
    both = otdr.average(a, b, result)
    assert [e.loss_db for e in both.events[:3]] == [p.loss_db for p in result.pairs]
    assert "end of fiber" in both.events[-1].kinds
    assert both.events[-1].position_m == pytest.approx(LENGTH_M, abs=1)
    assert [e.index for e in both.events] == [1, 2, 3, 4]
    assert any("averaged" in w for w in both.warnings)
    assert both.total_loss_db is None


def test_the_average_keeps_a_reflection_and_the_higher_reflectance():
    a = otdr.synthesize([E(1000.0, 0.5, reflectance_db=-50.0)], 3000.0, seed=1)
    b = otdr.synthesize([E(2000.0, 0.5, reflectance_db=-45.0)], 3000.0, seed=2)
    both = otdr.average(a, b)
    assert (both.events[0].kind, both.events[0].reflectance_db) == ("reflective", -45.0)
    found = otdr.analyze(both).events
    assert (round(found[0].position_m), found[0].loss_db) == (1000, pytest.approx(0.5, abs=0.02))


def test_the_average_is_as_long_as_a():
    a, b = pair()
    both = otdr.average(a, b)
    assert len(both.samples) == len(a.samples)
    assert both.samples.typecode == "H"
    assert both.sample_spacing_m == a.sample_spacing_m


def test_the_average_needs_samples():
    a, b = pair()
    bare = otdr.read(otdr.write(b), samples=False)
    with pytest.raises(otdr.OtdrError, match="no samples"):
        otdr.average(a, bare)


# --- the acceptance sheet ----------------------------------------------------------------------


def test_the_sheet_puts_both_traces_over_the_table():
    from ictdesign.draw import Group, Polyline, Text, to_svg
    from ictdesign.draw.pdf import pdf_file
    from ictdesign.optical.otdr.draw import Limits, bidirectional_sheet

    a, b = pair()
    d = bidirectional_sheet(a, b, limits=Limits(event_loss_db=0.75))
    assert d.title == "Bidirectional OTDR, 1310 nm, 30 ns pulse"
    curves = [i for i in d.items if isinstance(i, Polyline)]
    assert [c.title for c in curves] == ["A to B trace", "B to A trace"]
    (table,) = [i for i in d.items if isinstance(i, Group)]
    texts = [i.text for i in table.items if isinstance(i, Text)]
    assert any(t.startswith("FAIL: 1 of 3 events fail on the mean") for t in texts)
    # The table sits below the chart.
    chart_bottom = max(y for c in curves for _, y in c.points)
    assert table.transform.f > chart_bottom
    # The chart isn't judged one direction at a time: no verdict but the table's.
    assert sum(1 for t in [*texts, *(i.text for i in d.items if isinstance(i, Text))]
               if t.startswith(("PASS", "FAIL"))) == 1  # fmt: skip
    assert to_svg(d).startswith("<svg")
    pytest.importorskip("reportlab")
    assert pdf_file(d).startswith(b"%PDF")


def test_the_sheet_takes_a_result_and_a_window():
    from ictdesign.optical.otdr.draw import bidirectional_sheet

    a, b = pair()
    result = otdr.bidirectional(a, b)
    d = bidirectional_sheet(a, b, result=result, window_m=(3000.0, 3300.0), title="Fiber 7")
    assert d.title == "Fiber 7"
