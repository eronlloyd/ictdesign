"""Finding events in a trace's samples: the instrument's event table worked out again.

``analyze()`` reads only the samples and the settings (sample spacing, pulse width, group
index, backscatter coefficient), so it gives the same answer whoever made the file. It slides
a pair of least-squares windows along the curve, one on each side of a gap as long as the
pulse, and marks a step where the two lines disagree at the gap by more than the noise and the
loss threshold allow, and a reflection where the curve rises above both. Each event's loss is
then fitted again by least squares (LSA) over the whole sections on either side of it, each
section's slope is its attenuation, and the first event that falls by the end-of-fiber
threshold or more ends the fiber.

Each sample weighs in a line by its own noise (from its neighborhood's second differences),
so on a long fiber, where the noise grows a thousandfold towards the floor, the quiet samples
set the lines. The noise on each window comes from its own residuals, so a quiet trace finds
small splices and a noisy one doesn't report its noise as events, and a rise counts as a
reflection only when it lasts half a pulse. Events closer to the start than the pulse
and one window (the dead zone) can't be found: that is what a launch cord is for.

Where the curve sinks into the receiver's noise (each sample's noise 1 dB or more from there
on), nothing more is reported but a reflection that rises clear of the noise's peaks, which
ends the fiber. A fiber whose end is lost in the noise has no end: ``Analysis.noise_m`` says
where the trace was lost. An event whose loss the noise around it could make is marked
``low confidence`` among its kinds, and one that gains is marked ``gain``, as one direction
can't measure it.
"""

from __future__ import annotations

import math
from array import array
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import accumulate

from ._layout import Layout, library_layout
from ._model import Event, OtdrError, Trace

SPEED_OF_LIGHT_M_PER_S = 299_792_458.0
REFLECTIVE, NON_REFLECTIVE, END = "reflective", "non-reflective", "end of fiber"
FOUND = "found by analysis"
DEFAULT_BACKSCATTER_DB = -80.0  # a typical single-mode coefficient for a 1 ns pulse
SIGMAS = 5.0  # how far above its noise a step or a peak must stand
PEAK_MIN_DB = 0.3  # the least rise taken for a reflection, so a gainer is not one
NOISE_FLOOR_DB = 0.001  # the least noise a sample is weighed by
NOISE_LIMIT_DB = 1.0  # a sample's noise from which on the curve is lost in the noise floor
CLEAR_DB = 3.0  # how far a reflection in the noise must rise above the noise's peaks
DOUBT_NOISE_DB = 0.1  # the noise around an event from which its loss is in doubt
LOW_CONFIDENCE, GAIN = "low confidence", "gain"
RAMP_MIN_SAMPLES = 4.0  # the pulse length, in samples, from which a step is fitted as a ramp
RAMP_LINE_PULSES = 6  # how many pulses of curve either side of a step its ramp is fitted between
# A curve past a big step is still fiber when it falls within this range of attenuations (dB/km:
# single-mode at 1625 nm to multimode at 850 nm, with room), by this many standard errors.
BACKSCATTER_DB_PER_KM = (0.1, 5.0)
SLOPE_SIGMAS = 6.0
MAX_HIDDEN = 8  # the most steps looked for in the sections after the search
HIDDEN_SIGMAS = 8.0  # how clearly the lines either side of such a step must disagree
HIDDEN_SIDE_GAPS = 4  # the least curve, in gaps, each side of such a step must have


@dataclass(frozen=True, slots=True)
class Section:
    """The fiber between two events, with its least-squares attenuation."""

    start_m: float
    stop_m: float
    db_per_km: float | None  # None when the section is too short to fit

    @property
    def length_m(self) -> float:
        return self.stop_m - self.start_m


@dataclass(frozen=True, slots=True)
class Analysis:
    """What ``analyze()`` found: the events (the end of the fiber last, when there is one), the
    sections between them, and the noise it judged against."""

    events: tuple[Event, ...]
    sections: tuple[Section, ...]
    end_m: float | None
    noise_db: float  # the samples' standard deviation about the fitted line, median of windows
    total_loss_db: float | None  # from 0 m to the last group of events, the end's
    noise_m: float | None = None  # where the curve sinks into the noise floor, if it does

    @property
    def lost_in_noise(self) -> bool:
        """Whether the trace sank into the noise before any end of fiber could be found."""
        return self.end_m is None and self.noise_m is not None

    def apply(self, trace: Trace) -> Trace:
        """``trace`` with these events in place of the instrument's, for ``compare()`` and
        ``draw``. ``write()`` still writes the file's own event table."""
        return replace(trace, events=self.events)


def analyze(
    trace: Trace,
    *,
    loss_threshold_db: float | None = None,
    reflectance_threshold_db: float | None = None,
    end_threshold_db: float | None = None,
    layout: Layout | None = None,
    splitters: bool = False,
) -> Analysis:
    """Find the events in ``trace``'s samples.

    Parameters
    ----------
    trace
        A trace read with its samples.
    loss_threshold_db, reflectance_threshold_db, end_threshold_db
        The smallest step to report, the weakest reflection to report and the step that ends
        the fiber; by default the file's own thresholds, else 0.05 dB, -65 dB and 3 dB.
    layout
        The field table the trace was read with, to find its thresholds and backscatter
        coefficient; the library's by default.
    splitters
        True for a fiber through passive splitters, as an instrument's PON mode does: a fall
        of the end-of-fiber threshold or more is the end only if the curve past it no longer
        falls as fiber does (clearly, at 0.1 to 5 dB/km, for eight pulses, clear of the noise
        floor). Otherwise it is an event with the splitter's loss and the search goes on. By
        default any such fall ends the fiber, as the threshold says.

    Raises
    ------
    OtdrError
        The trace has no samples, or no sample spacing to place them.

    Examples
    --------
    >>> from ictdesign.optical import otdr
    >>> t = otdr.synthesize([otdr.SyntheticEvent(1000.0, 0.3),
    ...                      otdr.SyntheticEvent(1500.0, 0.5, -50.0)], 2000.0, seed=1)
    >>> found = otdr.analyze(t)
    >>> [(round(e.position_m), e.kind, round(e.loss_db, 2)) for e in found.events[:-1]]
    [(1000, 'non-reflective', 0.3), (1500, 'reflective', 0.5)]
    >>> round(found.end_m), round(found.events[1].reflectance_db)
    (2000, -50)
    >>> [round(s.db_per_km, 2) for s in found.sections]
    [0.33, 0.33, 0.33]
    """
    y = trace.samples_db
    if not y:
        raise OtdrError("the trace has no samples to analyze: read it with samples=True")
    dx = trace.sample_spacing_m
    if not dx:
        raise OtdrError("the trace gives no sample spacing to place its samples")
    table = layout if layout is not None else library_layout()
    loss_thr = _given(loss_threshold_db, _setting(trace, table, "loss_threshold_db"), 0.05)
    refl_thr = _given(reflectance_threshold_db,
                      _setting(trace, table, "reflectance_threshold_db"), -65.0)  # fmt: skip
    end_thr = _given(end_threshold_db, _setting(trace, table, "end_of_fiber_threshold_db"), 3.0)
    pulse_ns = trace.pulse_width_ns or 0.0
    backscatter = _setting(trace, table, "backscatter_db")
    if backscatter is None or not -100.0 < -abs(backscatter) < -50.0:
        backscatter = DEFAULT_BACKSCATTER_DB
    backscatter = -abs(backscatter)
    peak_ref_db = backscatter + 10 * math.log10(max(pulse_ns, 1e-3))

    pulse_m = SPEED_OF_LIGHT_M_PER_S * pulse_ns * 1e-9 / (trace.group_index or 1.4682) / 2
    p = max(1, math.ceil(pulse_m / dx))
    noise = _local_noise(y, p + 1)
    plain = _Fit(y, noise=noise)
    # The front panel's reflection and its tail: from its top, three pulses on.
    top = max(range(min(len(y), 4 * (p + 1))), key=lambda i: y[i])
    start = top + 3 * (p + 1)
    # A first look with a gap of one pulse measures how far the instrument smears a step;
    # the events are then found again with a gap that wide.
    first = _Pass(y, plain, start, p + 1, loss_thr, p, noise)
    gap = max(p + 1, min(first.response(y, end_thr) + 1, 4 * (p + 1)))
    found = first if gap == p + 1 else _Pass(y, plain, start, gap, loss_thr, p, noise)
    places = found.places()
    lines = found.lines(places)
    places = found.refine(y, places, lines, pulse_m / dx)
    # Where the curve sinks into the noise floor, only a reflection clear of the noise's peaks
    # is real, and it ends the fiber; a step or a rise in the noise is the noise.
    lost = noise_start(noise, p + 1)
    forced_end = None
    if lost is not None:
        slack = lost + max(64, p + 1) + gap
        places = [(i, last) for i, last in places if i < slack]
        # Not one of the places found, whose test the noise there swamps: a run of samples at
        # least half a pulse long, clear of the noise's usual peaks (its 95th percentile, with
        # the longest run well above the noise's median left out, as it may be the end).
        least = max(2, p // 2)
        noise_y = y[lost:]
        middle = _median(list(noise_y))
        over = [j for j, v in enumerate(noise_y) if v > middle + CLEAR_DB]
        high = [r for r in _runs(over) if len(r) >= least]
        longest: set[int] = set()
        if high:
            biggest: list[int] = max(high, key=len)
            longest.update(biggest)
        ceiling = _percentile([v for j, v in enumerate(noise_y) if j not in longest], 0.95)
        above = [j for j in range(lost, len(y)) if y[j] > ceiling + CLEAR_DB]
        runs = [r for r in _runs(above) if len(r) >= least]
        if runs:
            forced_end = (runs[0][0], runs[0][-1])
            places = [(i, last) for i, last in places if i < forced_end[0] - gap]
            places.append(forced_end)
    lines = found.lines(places)
    # The end of the fiber: the first event after which the curve stays the end-of-fiber
    # threshold or more below the line before it (a median, as the fall into the noise can
    # be slow).
    end_drop = None
    for k, (i, last) in enumerate(places):
        before = next((ln for ln in reversed(lines[: k + 1]) if ln is not None), None)
        tail = max(i, last) + gap
        stop = places[k + 1][0] - gap if k + 1 < len(places) else len(y)
        beyond = sorted(y[tail : min(stop, tail + found.width)])
        if before is not None and len(beyond) >= 3:
            drop = before.at(i)[0] - beyond[len(beyond) // 2]
            if drop >= end_thr and splitters and _backscatter(y, tail, stop, dx, lost, p):
                continue  # a splitter's loss: the fiber goes on beyond it
            if drop >= end_thr:
                places, end_drop = places[: k + 1], drop
                break
            if last >= 0 and drop <= -end_thr and k + 1 < len(places):
                # A reflection the curve stays far above, as it does in the long tail of a
                # receiver the end's reflection saturates: the end is here if the curve falls
                # by the threshold beyond the next place.
                nxt = max(places[k + 1]) + gap
                fall = sorted(y[nxt : nxt + found.width])
                if len(fall) >= 3 and before.at(i)[0] - fall[len(fall) // 2] >= end_thr:
                    places = places[: k + 1]
                    end_drop = before.at(i)[0] - fall[len(fall) // 2]
                    break
    through_noise = end_drop is None and forced_end is not None
    if through_noise and forced_end is not None:
        # The reflection seen through the noise: the fiber's end, its fall not measurable.
        places = places[: places.index(forced_end) + 1]
        end_drop = end_thr
    # Steps whose loss, fitted over whole sections, is under the threshold aren't events.
    lines = found.lines(places)
    for _ in range(3):
        keep = []
        for k, (i, last) in enumerate(places):
            before, after = lines[k], lines[k + 1]
            small = (last < 0 and before is not None and after is not None
                     and abs(before.at(i)[0] - after.at(i)[0]) < loss_thr)  # fmt: skip
            if not small or (end_drop is not None and k == len(places) - 1):
                keep.append((i, last))
        if len(keep) == len(places):
            break
        places = keep
        lines = found.lines(places)
    # On a noisy trace a small step hides from the windows the search slides along the curve,
    # but not from lines over the whole sections either side of it: look in each section for
    # the one split that two such lines disagree at most clearly.
    for _ in range(MAX_HIDDEN):
        hidden = _hidden_step(found, places, loss_thr, lost, end_drop is not None)
        if hidden is None:
            break
        places = sorted([*places, (hidden, -1)])
        lines = found.lines(places)
    if end_drop is not None and lines[-2] is not None and lines[-1] is not None:
        # A clean fit into the noise floor measures the end's fall better than a median.
        i = places[-1][0]
        fitted = lines[-2].at(i)[0] - lines[-1].at(i)[0]
        if fitted >= end_thr:
            end_drop = fitted

    # Events too close for a line between them form a group: its loss is known only as a whole,
    # and goes on its first event (on its last, the end of the fiber, if it ends the fiber).
    events: list[Event] = []
    sections: list[Section] = []
    end_m = total = None
    ref = lines[0]
    k = 0
    while k < len(places) and end_m is None:
        j = k
        while j + 1 < len(places) and lines[j + 1] is None:
            j += 1
        after = lines[j + 1]
        drop = None
        ends = end_drop is not None and j == len(places) - 1
        if ends and k == j:
            drop = end_drop
        elif ref is not None and (after is not None or ends):
            level = None
            if ends and end_drop is not None:
                level = ref.at(places[j][0])[0] - end_drop
            elif after is not None:
                level = after.at(places[j][0])[0]
            if level is not None:
                drop = ref.at(places[k][0])[0] - level
        for m in range(k, j + 1):
            i, last = places[m]
            loss = drop if m == (j if ends else k) else None
            if through_noise and ends and m == j:
                loss = None
            before = lines[m] or (ref if m == k else None)
            is_end = ends and m == j
            reflectance = None
            if last >= 0:
                base = before.at(i)[0] if before is not None else y[max(0, i - 1)]
                height = max(y[i : last + 1]) - base
                if height > 0:
                    reflectance = peak_ref_db + 10 * math.log10(10 ** (height / 5) - 1)
            reflects = reflectance is not None and (is_end or reflectance >= refl_thr)
            line = lines[m]
            slope = line.slope_db_per_km(dx) if line is not None else None
            sections.append(Section(places[m - 1][0] * dx if m else start * dx, i * dx, slope))
            kind = REFLECTIVE if reflects else NON_REFLECTIVE
            kinds: tuple[str, ...] = (kind, END, FOUND) if is_end else (kind, FOUND)
            if loss is not None and not is_end:
                local = max(noise[max(0, i - gap - 1)], noise[min(len(noise) - 1, i + gap)])
                if loss < -loss_thr:
                    kinds += (GAIN,)
                if abs(loss) < 3 * local or local >= DOUBT_NOISE_DB:
                    kinds += (LOW_CONFIDENCE,)
            events.append(
                Event(
                    len(events) + 1,
                    i * dx,
                    kind,
                    None if loss is None else round(loss, 3),
                    None if reflectance is None else round(reflectance, 2),
                    None if slope is None else round(slope, 3),
                    kinds=kinds,
                )
            )
            if is_end:
                end_m = i * dx
                head = lines[0]
                if head is not None and ref is not None:
                    total = round(head.at(0)[0] - ref.at(places[k][0])[0], 3)
        ref = after
        k = j + 1
    if end_m is None:
        last_line = lines[-1]
        sections.append(Section(places[-1][0] * dx if places else start * dx,
                                ((len(y) if lost is None else lost) - 1) * dx,
                                last_line.slope_db_per_km(dx) if last_line else None))  # fmt: skip
    stop = round(end_m / dx) if end_m is not None else len(y)
    sigmas = [s for i, s in found.sigmas if i < stop]
    noise_db = _median(sigmas) if sigmas else 0.0
    noise_m = None if lost is None else lost * dx
    return Analysis(tuple(events), tuple(sections), end_m, round(noise_db, 4), total, noise_m)


def noise_start(noise: Sequence[float], block: int = 64) -> int | None:
    """The first sample from which the curve is lost in the noise floor: its noise is
    ``NOISE_LIMIT_DB`` or more, and stays so for most of the rest (the median of the rest's
    noise is over the limit too). None when the curve stays above the noise."""
    n = len(noise)
    block = max(64, block)
    for a in range(0, n, block):
        if noise[a] >= NOISE_LIMIT_DB and _median(list(noise[a::block])) >= NOISE_LIMIT_DB:
            return a
    return None


def noise_start_m(trace: Trace) -> float | None:
    """Where ``trace``'s curve sinks into the noise floor, in meters, as ``analyze()`` judges
    it; None when it doesn't, or the trace has no samples or spacing."""
    y, dx = trace.samples_db, trace.sample_spacing_m
    if not y or not dx:
        return None
    pulse_m = (
        SPEED_OF_LIGHT_M_PER_S
        * (trace.pulse_width_ns or 0.0)
        * 1e-9
        / (trace.group_index or 1.4682)
        / 2
    )
    block = max(1, math.ceil(pulse_m / dx)) + 1
    i = noise_start(_local_noise(y, block), block)
    return None if i is None else i * dx


def _percentile(values: Sequence[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))] if s else 0.0


class _Pass:
    """Reflections and steps found with one gap: the samples either side of an event that its
    pulse smears, left out of the lines that measure it."""

    def __init__(self, y: array, plain: _Fit, start: int, gap: int, loss_thr: float,
                 pulse: int, noise: Sequence[float]) -> None:  # fmt: skip
        n = len(y)
        self.n, self.start, self.gap = n, start, gap
        self.width = width = max(20, 4 * gap)
        # Reflections: samples that rise above the line through the samples before them.
        rising = []
        weights, sqrt = plain.weights, math.sqrt
        for i in range(start + 3 + gap, n):
            left = plain.fit(max(start, i - gap - width), i - gap)
            if left is None:
                continue
            # _Line.at() and _Fit.noise_at(), written out: this loop runs once a sample.
            m, weight, mean_x, mean_y, slope, sxx, scale = left
            dx = i - mean_x
            var = scale**2 * (1 / weight + (dx * dx / sxx if sxx else 0.0))
            w = weights[i]
            own = scale / sqrt(w) if w else scale * sqrt(m / weight)
            if y[i] - (mean_y + slope * dx) > max(PEAK_MIN_DB, SIGMAS * sqrt(var + own**2)):
                rising.append(i)
        # A reflection lasts as long as the pulse; a shorter rise is a spike of noise, which
        # far down a long trace, where the curve nears the noise floor, comes often.
        least = max(1, pulse // 2)
        self.peaks = [(run[0], run[-1]) for run in _runs(rising) if len(run) >= least]
        mask = [i < start for i in range(n)]
        for first, last in self.peaks:
            for i in range(first, min(n, last + gap)):
                mask[i] = True
        self.fit = fit = _Fit(y, mask, noise)
        # Steps: where the lines either side of the gap, reflections left out, disagree.
        self.d = d = [0.0] * n
        z = [0.0] * n
        marked = []
        self.sigmas: list[tuple[int, float]] = []
        # The window right of sample i is the one left of sample i + 2 gap + width: each is
        # fitted once and kept for its second use.
        kept: dict[int, tuple | None] = {}
        for i in range(start + 3, n - 3):
            a = i - gap - width
            left = kept.pop(a) if a in kept else fit.fit(a, i - gap)
            right = fit.fit(i + gap, i + gap + width)
            if i + gap + width <= n:
                kept[i + gap] = right
            if left is None or right is None:
                continue
            m, weight, mean_x, mean_y, slope, sxx, scale = left
            dx = i - mean_x
            at_l = mean_y + slope * dx
            var_l = scale**2 * (1 / weight + (dx * dx / sxx if sxx else 0.0))
            self.sigmas.append((i, scale * sqrt(m / weight)))
            m, weight, mean_x, mean_y, slope, sxx, scale = right
            dx = i - mean_x
            at_r = mean_y + slope * dx
            var_r = scale**2 * (1 / weight + (dx * dx / sxx if sxx else 0.0))
            d[i] = at_l - at_r
            spread = sqrt(var_l + var_r)
            if abs(d[i]) > max(loss_thr, SIGMAS * spread):
                marked.append(i)
                z[i] = abs(d[i]) / spread if spread else math.inf
        # The surest step first; each other one is judged again with its windows stopped
        # short of the events already found, so the edge of a step's window isn't taken for
        # another. Surest, not biggest: a window that takes in a neighbor's step can make a
        # bigger difference than the neighbor itself, but its line fits badly, so the
        # difference is less sure.
        taken = [(first - gap, last + gap) for first, last in self.peaks]
        self.steps: list[int] = []
        is_marked = set(marked)
        for i in sorted(marked, key=lambda j: -z[j]):
            if any(lo <= i <= hi for lo, hi in taken):
                continue
            floor_ = max([hi + 1 for lo, hi in taken if hi < i], default=start)
            ceiling = min([lo for lo, hi in taken if lo > i], default=n)
            before = fit.line(max(floor_, i - gap - width), i - gap)
            after = fit.line(i + gap, min(ceiling, i + gap + width))
            if before is None or after is None or min(before.n, after.n) < width // 2:
                continue
            at_l, var_l = before.at(i)
            at_r, var_r = after.at(i)
            if abs(at_l - at_r) <= max(loss_thr, SIGMAS * math.sqrt(var_l + var_r)):
                continue
            lo = hi = i
            while lo - 1 in is_marked and abs(d[lo - 1]) >= 0.5 * abs(d[i]):
                lo -= 1
            while hi + 1 in is_marked and abs(d[hi + 1]) >= 0.5 * abs(d[i]):
                hi += 1
            at = (lo + hi + 1) // 2
            self.steps.append(at)
            taken.append((at - gap, at + gap))

    def places(self) -> list[tuple[int, int]]:
        """Each reflection (its first and last sample), and each step that isn't one's loss
        (its sample and -1), in order."""
        gap = self.gap
        out = list(self.peaks)
        for i in self.steps:
            if not any(first - gap <= i <= last + gap for first, last in self.peaks):
                out.append((i, -1))
        return sorted(out)

    def lines(self, places: list[tuple[int, int]]) -> list[_Line | None]:
        """The line through each section: from the start to the first event, between each
        pair, and from the last to the end of the samples."""
        tails = [self.start - self.gap] + [max(i, last) for i, last in places]
        out = []
        for k in range(len(places) + 1):
            stop = places[k][0] - self.gap + 1 if k < len(places) else self.n
            out.append(self.fit.line(tails[k] + self.gap, stop))
        return out

    def refine(self, y: array, places, lines, pulse: float = 0.0) -> list[tuple[int, int]]:
        """Move each step to where the event is, as an instrument places it, rather than the
        middle of the smeared step: where a pulse ``pulse`` samples long starts to cross it
        (``_ramp_start()``) when the pulse spans ``RAMP_MIN_SAMPLES`` or more, else where the
        curve leaves the line before it."""
        out = []
        for k, (i, last) in enumerate(places):
            before, after = lines[k], lines[k + 1]
            if last >= 0 or before is None or after is None:
                out.append((i, last))
                continue
            if pulse >= RAMP_MIN_SAMPLES:
                # The step was marked somewhere on its ramp or within a gap of it.
                lo = max(self.start, i - self.gap - math.ceil(pulse),
                         max(places[k - 1]) + 1 if k else 0)  # fmt: skip
                hi = min(i + self.gap, len(y) - 2)
                # Lines through the few pulses either side, which follow the curve by the
                # step more closely than the lines through the whole sections do.
                reach = RAMP_LINE_PULSES * math.ceil(pulse)
                floor_ = max(places[k - 1]) + self.gap if k else self.start
                ceiling = places[k + 1][0] - self.gap if k + 1 < len(places) else len(y)
                near = self.fit.line(max(floor_, lo - reach), lo)
                far = self.fit.line(hi + 1, min(ceiling, hi + 1 + reach))
                enough = reach // 2
                if near is not None and far is not None and min(near.n, far.n) >= enough:
                    before, after = near, far
                at = _ramp_start(y, before, after, lo, hi, pulse)
                out.append((max(self.start, at), -1))
                continue
            loss = before.at(i)[0] - after.at(i)[0]
            limit = max(0.05 * abs(loss), 3 * self.fit.noise_at(before, i)) * math.copysign(1, loss)
            j = max(self.start, i - self.gap)
            stop = min(i + self.gap, len(y) - 2)
            while j < stop and not (_off(before, y, j, limit) and _off(before, y, j + 1, limit)):
                j += 1
            out.append((max(self.start, j - 1), -1))
        return out

    def response(self, y: array, end_thr: float) -> int:
        """How many samples the instrument smears its strongest clear step (short of the end)
        over: from where the curve leaves the line before it to where it meets the line
        after it."""
        places = self.places()
        lines = self.lines(places)
        best = None
        for k, (i, last) in enumerate(places):
            if last >= 0:
                continue
            # Lines that stop short of the neighboring events, so another step's smear isn't
            # taken for this one's.
            floor_ = max(places[k - 1]) + self.gap if k else self.start
            ceiling = places[k + 1][0] - self.gap if k + 1 < len(places) else self.n
            before = self.fit.line(max(floor_, i - 4 * self.gap - self.width), i - 4 * self.gap)
            after = self.fit.line(i + 4 * self.gap, min(ceiling, i + 4 * self.gap + self.width))
            if before is None or after is None or min(before.n, after.n) < self.width // 2:
                continue
            if before is None or after is None or lines[k] is None:
                continue
            loss = before.at(i)[0] - after.at(i)[0]
            if not 10 * max(before.sigma, after.sigma, 1e-3) <= abs(loss) < end_thr:
                continue
            if best is None or abs(loss) > abs(best[1]):
                best = (i, loss, before, after)
        if best is None:
            return 0
        i, loss, before, after = best
        sign = math.copysign(1, loss)
        lo = i
        while lo > i - 4 * self.gap and (before.at(lo - 1)[0] - y[lo - 1]) * sign > 0.1 * abs(loss):
            lo -= 1
        hi = i
        while hi < i + 4 * self.gap and (y[hi + 1] - after.at(hi + 1)[0]) * sign > 0.1 * abs(loss):
            hi += 1
        return hi - lo


# --- pieces ------------------------------------------------------------------------------------


def _given(value: float | None, from_file: float | None, default: float) -> float:
    if value is not None:
        return value
    return from_file if from_file else default


def _setting(trace: Trace, table: Layout, role: str) -> float | None:
    """A setting by its role in the field table, as the file wrote it."""
    for f in table.fields:
        if f.group is None and (f.maps_to == role or f.role == role):
            block = trace.fields.get(f.block)
            v = block.get(f.name) if block is not None else None
            if isinstance(v, tuple) and v:
                v = v[0]
            if isinstance(v, int | float) and not isinstance(v, bool):
                return float(v)
    return None


def _backscatter(y: array, a: int, b: int, dx: float, lost: int | None, pulse: int) -> bool:
    """Whether samples ``a`` to ``b - 1``, past a fall of the end-of-fiber threshold or more,
    are still fiber: clear of the noise floor, long enough to judge (eight pulses and 32
    samples), and falling at a fiber's attenuation, clearly more than their noise allows (an
    unweighted least-squares slope, by its standard error). A splitter's loss (10 dB for 1:8,
    21 dB for 1:128) leaves the curve falling as it did; the fiber's end leaves it flat, in the
    noise."""
    b = min(b, len(y))
    n = b - a
    if n < max(32, 8 * pulse) or (lost is not None and lost < b):
        return False
    mx = (a + b - 1) / 2
    my = math.fsum(y[a:b]) / n
    sxx = math.fsum((i - mx) ** 2 for i in range(a, b))
    slope = math.fsum((i - mx) * (y[i] - my) for i in range(a, b)) / sxx
    ss = math.fsum((y[i] - my - slope * (i - mx)) ** 2 for i in range(a, b))
    per_km = -slope / dx * 1000
    if not BACKSCATTER_DB_PER_KM[0] <= per_km <= BACKSCATTER_DB_PER_KM[1]:
        return False
    return -slope >= SLOPE_SIGMAS * math.sqrt(ss / (n - 2) / sxx)


def _hidden_step(found: _Pass, places: list[tuple[int, int]], loss_thr: float,
                 lost: int | None, ends: bool) -> int | None:  # fmt: skip
    """The sample of the clearest step in any section that the search missed: where lines
    fitted over the rest of the section either side, a gap clear of it, differ by the loss
    threshold or more and by ``HIDDEN_SIGMAS`` times their uncertainty. None if there is
    none. The section past the end of the fiber, and any into the noise floor, are not
    searched."""
    gap, fit = found.gap, found.fit
    bounds = [found.start] + [max(i, last) + gap for i, last in places]
    stops = [i - gap for i, _ in places] + [found.n]
    if ends:
        bounds, stops = bounds[:-1], stops[:-1]
    best: tuple[float, int] | None = None
    side = HIDDEN_SIDE_GAPS * gap
    for a, b in zip(bounds, stops, strict=True):
        if lost is not None:
            b = min(b, lost)
        step = max(1, gap // 2)
        for j in range(a + side + gap, b - side - gap, step):
            left, right = fit.line(a, j - gap), fit.line(j + gap, b)
            if left is None or right is None:
                continue
            (lv, lvar), (rv, rvar) = left.at(j), right.at(j)
            loss = lv - rv
            z = abs(loss) / math.sqrt(lvar + rvar) if lvar + rvar > 0 else 0.0
            if abs(loss) >= loss_thr and z >= HIDDEN_SIGMAS and (best is None or z > best[0]):
                best = (z, j)
    return None if best is None else best[1]


def _ramp_start(y: array, before: _Line, after: _Line, lo: int, hi: int, pulse: float) -> int:
    """The sample between ``lo`` and ``hi`` where a step from the line ``before`` to the line
    ``after`` starts, fitted by least squares.

    The backscatter at a sample comes from the fiber one pulse long behind it, so a step in
    the fiber shows as a ramp one pulse long: it starts at the event, where the front of the
    pulse reaches it, and ends a pulse later, when all of the pulse is past. On the ramp the
    power is the two lines' powers mixed in proportion to how much of the pulse has crossed
    (one-way dB is 5 log10 of power). A threshold on how far the curve has left the first
    line finds the ramp late, by more the smaller the step and the noisier the trace; a fit of
    the whole ramp does not.
    """
    first, stop = max(0, lo - 1), min(len(y), hi + math.ceil(pulse) + 2)
    span = range(first, stop)
    y1 = [before.at(j)[0] for j in span]
    y2 = [after.at(j)[0] for j in span]
    p1 = [10 ** (v / 5) for v in y1]
    p2 = [10 ** (v / 5) for v in y2]
    # The squared misfit of the samples left on the first line, and of those on the second.
    on_first = [0.0, *accumulate((y[j] - y1[j - first]) ** 2 for j in span)]
    on_second = [0.0, *accumulate((y[j] - y2[j - first]) ** 2 for j in span)]
    log10 = math.log10

    def misfit(x0: int) -> float:
        a, b = x0 + 1 - first, min(stop, math.ceil(x0 + pulse)) - first
        total = on_first[a] + (on_second[-1] - on_second[b])
        for j in range(a, b):
            f = (j + first - x0) / pulse
            total += (5 * log10((1 - f) * p1[j] + f * p2[j]) - y[j + first]) ** 2
        return total

    step = max(1, int(pulse) // 8)
    coarse = min(range(lo, hi + 1, step), key=misfit)
    ramp = min(range(max(lo, coarse - step + 1), min(hi, coarse + step - 1) + 1), key=misfit)

    # A step that falls at once (a trace an instrument's pulse did not smear, such as a
    # synthetic one) fits a ramp badly: take the sharp step where it fits better.
    def sharp_misfit(x0: int) -> float:
        return on_first[x0 + 1 - first] + (on_second[-1] - on_second[x0 + 1 - first])

    sharp = min(range(lo, hi + 1), key=sharp_misfit)
    return sharp if sharp_misfit(sharp) < misfit(ramp) else ramp


def _off(line: _Line, y: array, j: int, limit: float) -> bool:
    """Whether sample ``j`` has left ``line`` by more than ``limit`` (signed: below it for a
    loss, above it for a gain)."""
    gone = line.at(j)[0] - y[j]
    return gone > limit if limit > 0 else gone < limit


def _runs(indexes: list[int], slack: int = 1) -> list[list[int]]:
    """Runs of indexes no more than ``slack`` apart."""
    out: list[list[int]] = []
    for i in indexes:
        if out and i - out[-1][-1] <= slack:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _median(values: list[float]) -> float:
    s = sorted(values)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


@dataclass(slots=True)  # not frozen: a hundred thousand are made for one trace
class _Line:
    """A weighted least-squares line through samples ``a`` to ``b - 1``, in sample units."""

    n: int  # the samples in the fit
    weight: float  # their total weight
    mean_x: float
    mean_y: float
    slope: float
    sxx: float  # weighted sum of squares of x about its mean
    scale: float  # the noise of a sample of weight 1: its noise is scale / sqrt(weight)

    @property
    def sigma(self) -> float:
        """The noise of a typical sample in the fit: its residual standard deviation."""
        return self.scale * math.sqrt(self.n / self.weight)

    def at(self, x: float) -> tuple[float, float]:
        """The line's value at ``x`` and that value's variance."""
        dx = x - self.mean_x
        var = self.scale**2 * (1 / self.weight + (dx * dx / self.sxx if self.sxx else 0.0))
        return self.mean_y + self.slope * dx, var

    def slope_db_per_km(self, spacing_m: float) -> float:
        return -self.slope / spacing_m * 1000


class _Fit:
    """Weighted least-squares lines over any run of samples in constant time, from running
    sums. Each sample weighs by its local noise (1 / variance), so on a long trace the quiet
    near end sets a line and the noisy far end, whose spread can be a thousand times wider,
    doesn't drag it. Masked samples (the reflections, the launch) are left out of every line."""

    def __init__(self, y: array, mask: Sequence[bool] = (), noise: Sequence[float] = ()) -> None:
        least = min(noise) if noise else 1.0
        w = [0.0 if (mask and mask[i]) else ((least / noise[i]) ** 2 if noise else 1.0)
             for i in range(len(y))]  # fmt: skip
        self.y, self.weights = y, w
        self.c = [0, *accumulate(1 if v else 0 for v in w)]
        # steps[i]: how many samples before i differ from the one before them, so a window
        # a to b - 1 holds one value throughout when steps[b] == steps[a + 1].
        self.steps = [0, 0, *accumulate(1 if y[i] != y[i - 1] else 0 for i in range(1, len(y)))]
        n = range(len(y))
        self.w, self.w_ = _running(w)
        self.sx, self.sx_ = _running([i * w[i] for i in n])
        self.sxx, self.sxx_ = _running([i * i * w[i] for i in n])
        self.sy, self.sy_ = _running([w[i] * y[i] for i in n])
        self.syy, self.syy_ = _running([w[i] * y[i] * y[i] for i in n])
        self.sxy, self.sxy_ = _running([i * w[i] * y[i] for i in n])

    def line(self, a: int, b: int) -> _Line | None:
        """The line through the unmasked samples ``a`` to ``b - 1``; None under 3 of them."""
        found = self.fit(a, b)
        return None if found is None else _Line(*found)

    def fit(self, a: int, b: int) -> tuple[int, float, float, float, float, float, float] | None:
        """``line()`` as the bare values of a ``_Line``, in its order, for the loops that fit
        a line at every sample and would spend their time making objects."""
        a, b = max(0, a), min(len(self.w) - 1, b)
        if b - a < 3:
            return None
        m = self.c[b] - self.c[a]
        n = (self.w[b] - self.w[a]) + (self.w_[b] - self.w_[a])
        if m < 3 or n <= 0:
            return None
        sx = (self.sx[b] - self.sx[a]) + (self.sx_[b] - self.sx_[a])
        sy = (self.sy[b] - self.sy[a]) + (self.sy_[b] - self.sy_[a])
        raw_xx = (self.sxx[b] - self.sxx[a]) + (self.sxx_[b] - self.sxx_[a])
        raw_yy = (self.syy[b] - self.syy[a]) + (self.syy_[b] - self.syy_[a])
        raw_xy = (self.sxy[b] - self.sxy[a]) + (self.sxy_[b] - self.sxy_[a])
        mx, my = sx / n, sy / n
        sxx = raw_xx - n * mx * mx
        sxy_c = raw_xy - n * mx * my
        slope = sxy_c / sxx if sxx > 0 else 0.0
        ss = raw_yy - n * my * my - slope * sxy_c
        # Taking the means out of a window's own sums cancels most of their digits when the
        # window is narrow and far from the start, or its samples sit on their line to a part
        # in a million: where too few digits are left to trust, sum the window directly.
        if sxx <= 1e-10 * raw_xx or ss <= 1e-10 * raw_yy:
            if sxx > 1e-10 * raw_xx and self.steps[b] == self.steps[a + 1]:
                # One value throughout (a clipped floor past the end): the line is that value
                # exactly, and summing the window again would only find the same.
                return m, n, mx, float(self.y[a]), 0.0, sxx, 0.0
            return self._direct(a, b, m)
        return m, n, mx, my, slope, sxx, math.sqrt(ss / (m - 2))

    def _direct(self, a: int, b: int, m: int):
        w, y = self.weights, self.y
        n = math.fsum(w[a:b])
        mx = math.fsum(w[i] * i for i in range(a, b)) / n
        my = math.fsum(w[i] * y[i] for i in range(a, b)) / n
        sxx = math.fsum(w[i] * (i - mx) ** 2 for i in range(a, b))
        sxy = math.fsum(w[i] * (i - mx) * (y[i] - my) for i in range(a, b))
        slope = sxy / sxx if sxx > 0 else 0.0
        ss = math.fsum(w[i] * (y[i] - my - slope * (i - mx)) ** 2 for i in range(a, b))
        if sxx <= 0:
            return None
        return m, n, mx, my, slope, sxx, math.sqrt(ss / (m - 2))

    def noise_at(self, line: _Line, i: int) -> float:
        """The noise of sample ``i`` by ``line``'s scale (the window's, if it is masked)."""
        w = self.weights[i] if 0 <= i < len(self.weights) else 0.0
        return line.scale / math.sqrt(w) if w else line.sigma


def _running(values: Sequence[float]) -> tuple[list[float], list[float]]:
    """Running sums of ``values`` from 0, each as a sum and the rounding error it left out
    (compensated summation), so that the sum of any run of them, however small
    beside the total before it, is ``(s[b] - s[a]) + (e[b] - e[a])`` to the last digit or two.
    A plain running sum loses a far window's weight when the samples near the start weigh a
    million times more."""
    sums = [0.0, *accumulate(values)]
    # Each step's rounding error, exactly (Knuth's two-sum), from the sums either side of it.
    steps = zip(sums, sums[1:], values, strict=False)
    errors = [0.0, *accumulate((before - (after - (step := after - before))) + (v - step)
                               for before, after, v in steps)]  # fmt: skip
    return sums, errors


def _local_noise(y: array, block: int) -> list[float]:
    """Each sample's noise: the median absolute second difference over its block of
    ``block`` samples (a straight line's second differences are noise alone, and a median
    passes over the few large ones at a reflection's edges), floored at 0.001 dB, the
    samples' usual step."""
    n = len(y)
    d2 = [abs(y[i + 1] - 2 * y[i] + y[i - 1]) for i in range(1, n - 1)]
    # The median |second difference| of white noise of deviation s is 0.6745 * s * sqrt(6).
    k = 0.6745 * math.sqrt(6)
    out: list[float] = []
    block = max(64, block)
    for a in range(0, n, block):
        part = d2[max(0, a - 1) : min(len(d2), a + block - 1)]
        sigma = _median(part) / k if part else 0.0
        out.extend([max(NOISE_FLOOR_DB, sigma)] * min(block, n - a))
    return out
