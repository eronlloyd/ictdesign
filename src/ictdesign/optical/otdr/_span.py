"""The loss of the fiber between two chosen points of a trace, as an OTDR's two markers give it.

``span()`` fits a least-squares line to the backscatter just inside each end of the stretch,
clear of the events there (two pulse lengths and two samples), and takes the level of each line
at its end. The span's loss is the difference: the fiber between the two points and every
event inside them. An end placed on an event leaves that event's own loss out, as an
instrument's markers do. Its attenuation is that loss over the span's length, which is the fiber's
own only when no event lies between.

Each line needs two pulse lengths of clean backscatter (and at least eight samples), so a span
must be some six pulse lengths long: shorter ones raise rather than guess.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ._model import Event, OtdrError, Trace, _at_m

__all__ = ["Span", "span"]

MIN_FIT_SAMPLES = 8  # the fewest samples a line is fitted to
FIT_M = 200.0  # the most fiber each end's line is fitted over


@dataclass(frozen=True, slots=True)
class Span:
    """The fiber between two points of a trace: its loss and attenuation."""

    start_m: float
    stop_m: float
    loss_db: float

    @property
    def length_m(self) -> float:
        return self.stop_m - self.start_m

    @property
    def db_per_km(self) -> float:
        return self.loss_db / self.length_m * 1000


def span(trace: Trace, start: float | Event, stop: float | Event) -> Span:
    """The loss of the fiber in ``trace`` from ``start`` to ``stop``: positions in meters, or
    events of the trace.

    Parameters
    ----------
    trace
        The trace, read with its samples.
    start, stop
        The two ends of the span, nearer the A end first.

    Returns
    -------
    Span
        The span's loss and attenuation.

    Raises
    ------
    OtdrError
        The trace has no samples or spacing, an end is outside it or has no position, or the
        span is too short to fit a line at each end.

    Examples
    --------
    Two kilometers of fiber at 0.33 dB/km with a 0.3 dB splice at 1000 m:

    >>> from ictdesign.optical import otdr
    >>> t = otdr.synthesize([otdr.SyntheticEvent(1000.0, 0.3)], 2000.0, noise_db=0.002, seed=1)
    >>> s = otdr.span(t, 100.0, 900.0)
    >>> round(s.loss_db, 2), round(s.db_per_km, 2)
    (0.26, 0.33)
    >>> round(otdr.span(t, 500.0, 1500.0).loss_db, 2)  # 1 km of fiber and the splice
    0.63

    Between two events, their own losses are left out: from the splice to the end of the
    fiber is the last kilometer's fiber alone.

    >>> splice, end = otdr.analyze(t).events
    >>> round(otdr.span(t, splice, end).loss_db, 2)
    0.33
    """
    y = trace.samples_db
    dx = trace.sample_spacing_m
    if not y or not dx:
        raise OtdrError("a span needs the trace's samples and sample spacing")
    a, b = _at(start), _at(stop)
    end = (len(y) - 1) * dx
    if not 0.0 <= a < b <= end:
        raise OtdrError(f"a span runs from 0 m to {_at_m(end)}, nearer end first: "
                        f"not {a:g} m to {b:g} m")  # fmt: skip
    pulse_m = trace.pulse_length_m or 0.0
    gap = 2 * pulse_m + 2 * dx
    least = max(MIN_FIT_SAMPLES * dx, 2 * pulse_m)  # the shortest stretch a line is fitted to
    fit = min(FIT_M, (b - a - 2 * gap) / 2)
    if fit < least:
        raise OtdrError(f"{b - a:g} m is too short a span at this pulse: give it at least "
                        f"{_at_m(2 * gap + 2 * least)}")  # fmt: skip
    first = _line(y, dx, a + gap, a + gap + fit)
    last = _line(y, dx, b - gap - fit, b - gap)
    return Span(a, b, _level(first, a) - _level(last, b))


def _at(point: float | Event) -> float:
    if isinstance(point, Event):
        if point.position_m is None:
            raise OtdrError("the event has no position")
        return point.position_m
    return float(point)


def _line(y: Sequence[float], dx: float, lo_m: float, hi_m: float) -> tuple[float, float, float]:
    """The least-squares line through the samples from ``lo_m`` to ``hi_m``: its mean distance,
    slope in dB per meter and mean level."""
    i0, i1 = max(0, round(lo_m / dx)), min(len(y) - 1, round(hi_m / dx))
    xs = [i * dx for i in range(i0, i1 + 1)]
    ys = [y[i] for i in range(i0, i1 + 1)]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (v - my) for x, v in zip(xs, ys, strict=True)) / sxx
    return mx, slope, my


def _level(line: tuple[float, float, float], x: float) -> float:
    mx, slope, my = line
    return my + slope * (x - mx)
