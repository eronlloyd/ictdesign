"""Pairing a fiber's traces from both ends, without a design.

``bidirectional()`` mirrors the B-to-A trace's events about its own end of fiber, so both read
from the A end, lines the two directions up by the events they share, and pairs each event with
its counterpart. Each pair's loss is the mean of the two directions
(``optical.testing.bidirectional_loss_db()``): where the fiber changes at a splice, one
direction reads high and the other low, even as a gain, and only their mean is the splice's.
Events seen from one end only are kept, with that end's reading.

``average()`` combines the two traces' samples into one curve along the fiber, the mean of
both directions at every point, on which a change of fiber no longer reads as a gain.

``compare()`` does the same against a design; this needs only the two traces, as an archive or
a contractor's handover usually has them.
"""

import math
from array import array
from dataclasses import dataclass, replace
from statistics import median

from ...precision import fmt
from ..testing import bidirectional_loss_db
from ._compare import _candidates, _end_m, _tolerance
from ._decode import SPEED_OF_LIGHT_M_PER_S
from ._model import Event, OtdrError, Trace, _at_m


@dataclass(frozen=True, slots=True)
class Pair:
    """One event as both directions see it: ``position_m`` from the A end (the mean of the two
    positions when both see it), and ``loss_db`` the mean of both losses, or the one end's."""

    position_m: float
    a_to_b: Event | None
    b_to_a: Event | None
    loss_db: float | None

    @property
    def both(self) -> bool:
        """Whether both directions see the event."""
        return self.a_to_b is not None and self.b_to_a is not None

    @property
    def gainer(self) -> bool:
        """Whether one direction reads a gain: a change of fiber, which only the mean measures."""
        return any(e is not None and (e.loss_db or 0.0) < 0 for e in (self.a_to_b, self.b_to_a))


@dataclass(frozen=True, slots=True)
class Bidirectional:
    """What ``bidirectional()`` found."""

    wavelength_nm: float | None
    length_m: float  # the fiber's end, from the A-to-B trace
    b_length_m: float  # and from the B-to-A trace
    offset_m: float  # added to the mirrored B-to-A positions to line them up with A's
    pairs: tuple[Pair, ...]

    @property
    def length_difference_m(self) -> float:
        """How much the two ends disagree on the fiber's length."""
        return self.b_length_m - self.length_m

    @property
    def total_loss_db(self) -> float | None:
        """The sum of the events' losses, each the mean of both directions where both see it;
        None if any event has no loss."""
        total = 0.0
        for p in self.pairs:
            if p.loss_db is None:
                return None
            total += p.loss_db
        return round(total, 3)

    def lines(self) -> list[str]:
        """The pairs as lines for a test report."""
        nm = f" at {self.wavelength_nm:g} nm" if self.wavelength_nm else ""
        out = [f"Bidirectional{nm}: fiber {_at_m(self.length_m)} from A, "
               f"{_at_m(self.b_length_m)} from B"]  # fmt: skip
        for p in self.pairs:
            a = _loss(p.a_to_b)
            b = _loss(p.b_to_a)
            mean = "–" if p.loss_db is None else fmt(p.loss_db, "db")
            note = " (gainer)" if p.gainer else ("" if p.both else " (one end only)")
            out.append(f"  {_at_m(p.position_m)}: A {a}, B {b}, mean {mean}{note}")
        return out

    def to_dict(self) -> dict:
        """JSON-safe values for a pipeline or a report."""
        return {
            "wavelength_nm": self.wavelength_nm,
            "length_m": self.length_m,
            "b_length_m": self.b_length_m,
            "offset_m": self.offset_m,
            "total_loss_db": self.total_loss_db,
            "pairs": [
                {"position_m": p.position_m, "loss_db": p.loss_db, "gainer": p.gainer,
                 "a_to_b_index": p.a_to_b.index if p.a_to_b else None,
                 "a_to_b_loss_db": p.a_to_b.loss_db if p.a_to_b else None,
                 "b_to_a_index": p.b_to_a.index if p.b_to_a else None,
                 "b_to_a_loss_db": p.b_to_a.loss_db if p.b_to_a else None}
                for p in self.pairs
            ],
        }  # fmt: skip


def bidirectional(
    a_to_b: Trace,
    b_to_a: Trace,
    *,
    position_tol_m: float | None = None,
    max_offset_m: float | None = None,
) -> Bidirectional:
    """Pair the events of a fiber's traces from its two ends.

    Parameters
    ----------
    a_to_b, b_to_a
        The traces from each end at one wavelength, each with an end of fiber among its
        events: as the instrument wrote them, or ``analyze(t).apply(t)``.
    position_tol_m
        How far apart, once lined up, two readings of one event may be: by default 5 m or the
        longer pulse's length in the fiber, if longer, plus two sample spacings.
    max_offset_m
        The most the two directions may be shifted to line up: by default three tolerances or
        1% of the fiber, if more. The two ends often place the end of fiber a few meters apart.

    Raises
    ------
    OtdrError
        A trace has no end of fiber, the two ends disagree on the fiber's length by more than
        ``max_offset_m``, or the traces are at different wavelengths.

    Examples
    --------
    A splice 700 m from A between fibers that backscatter differently: 0.6 dB from A, a gain
    of 0.2 dB from B, 1,300 m from its end.

    >>> from ictdesign.optical import otdr
    >>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
    >>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
    >>> (splice,) = otdr.bidirectional(a, b).pairs
    >>> round(splice.position_m), splice.loss_db, splice.gainer
    (700, 0.2, True)
    """
    if a_to_b.wavelength_nm != b_to_a.wavelength_nm:
        raise OtdrError(f"the traces are at {a_to_b.wavelength_nm} and "
                        f"{b_to_a.wavelength_nm} nm: pair traces at one wavelength")  # fmt: skip
    a_end, b_end = _end_m(a_to_b), _end_m(b_to_a)
    if a_end is None or b_end is None:
        which = "a_to_b" if a_end is None else "b_to_a"
        raise OtdrError(f"{which} shows no end of fiber, so its events can't be mirrored: "
                        "analyze it first, or mark its end")  # fmt: skip
    tol = position_tol_m if position_tol_m is not None else max(_tolerance(a_to_b),
                                                                _tolerance(b_to_a))  # fmt: skip
    reach = max_offset_m if max_offset_m is not None else max(3 * tol, 0.01 * a_end)
    if abs(a_end - b_end) > reach:
        raise OtdrError(f"the ends disagree on the fiber's length: {_at_m(a_end)} from A and "
                        f"{_at_m(b_end)} from B, more than {_at_m(reach)} apart; they are "
                        "not the same fiber, or one trace's end is wrong")  # fmt: skip
    a_events = _candidates(a_to_b, tol)
    b_events = [(b_end - x, e) for x, e in _candidates(b_to_a, tol)]
    # Line up: the median shift between each A event and the nearest mirrored B event in reach.
    shifts = []
    for x, _ in a_events:
        near = min(b_events, key=lambda b: abs(b[0] - x), default=None)
        if near is not None and abs(near[0] - x) <= reach:
            shifts.append(x - near[0])
    offset = round(median(shifts), 3) if shifts else 0.0
    b_events = [(x + offset, e) for x, e in b_events]

    candidates = sorted((abs(xa - xb), i, j)
                        for i, (xa, _) in enumerate(a_events)
                        for j, (xb, _) in enumerate(b_events) if abs(xa - xb) <= tol)  # fmt: skip
    a_used: dict[int, int] = {}
    b_used: set[int] = set()
    for _, i, j in candidates:
        if i not in a_used and j not in b_used:
            a_used[i] = j
            b_used.add(j)
    pairs = []
    for i, (xa, ea) in enumerate(a_events):
        match = a_used.get(i)
        if match is None:
            pairs.append(Pair(round(xa, 3), ea, None, ea.loss_db))
            continue
        xb, eb = b_events[match]
        loss = None
        if ea.loss_db is not None and eb.loss_db is not None:
            loss = round(bidirectional_loss_db(ea.loss_db, eb.loss_db), 3)
        pairs.append(Pair(round((xa + xb) / 2, 3), ea, eb, loss))
    for j, (xb, eb) in enumerate(b_events):
        if j not in b_used:
            pairs.append(Pair(round(xb, 3), None, eb, eb.loss_db))
    pairs.sort(key=lambda p: p.position_m)
    return Bidirectional(a_to_b.wavelength_nm, a_end, b_end, offset, tuple(pairs))


def _loss(e: Event | None) -> str:
    if e is None:
        return "not seen"
    return "–" if e.loss_db is None else fmt(e.loss_db, "db")


def average(a_to_b: Trace, b_to_a: Trace, result: Bidirectional | None = None) -> Trace:
    """One trace of the fiber from both directions: at each point, half the difference between
    the A-to-B level and the mirrored B-to-A level.

    A trace's level at a point is the launch level, less the loss up to there, plus the fiber's
    backscatter there; the mirrored trace from B has the same backscatter but the loss from the
    far end. Half their difference cancels the backscatter and falls by exactly the loss up to
    each point: a splice between fibers that backscatter differently steps down by its true loss,
    with no gain, and a section's slope is its true attenuation. The curve is set to A's level
    where the two agree best (their median difference is 0).

    Parameters
    ----------
    a_to_b, b_to_a
        The traces from each end at one wavelength, read with their samples and each with an
        end of fiber among its events.
    result
        What ``bidirectional(a_to_b, b_to_a)`` gave, if you have it; worked out if not.

    Returns
    -------
    Trace
        A's settings, its samples up to its end of fiber, each the mean of both directions, and
        as its events the pairs: each with the mean loss and the higher reflectance, then A's
        end of fiber. ``warnings`` says it is averaged. A reflection reads up on one side of
        its event and down on the other, as each direction's spike lands on its own side;
        the pairs, not the curve, give the reflectances. It is for drawing, ``analyze()``
        and ``compare()``: ``write()`` would still write A's own file.

    Raises
    ------
    OtdrError
        A trace has no samples or sample spacing, or ``bidirectional()`` refuses the pair.

    Examples
    --------
    The splice that reads 0.6 dB from A and a gain of 0.2 dB from B: on the average it steps
    down 0.2 dB, as ``analyze()`` finds.

    >>> from ictdesign.optical import otdr
    >>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
    >>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
    >>> both = otdr.average(a, b)
    >>> [(round(e.position_m), e.kind, e.loss_db) for e in both.events]
    [(700, 'non-reflective', 0.2), (2000, 'reflective', 0.0)]
    >>> [(round(e.position_m), e.loss_db) for e in otdr.analyze(both).events][:1]
    [(700, 0.2)]
    """
    for name, t in (("a_to_b", a_to_b), ("b_to_a", b_to_a)):
        if not t.samples or not t.sample_spacing_m or t.sample_scale_db is None:
            raise OtdrError(f"{name} has no samples to average: read it with samples=True")
    if result is None:
        result = bidirectional(a_to_b, b_to_a)
    ya, yb = a_to_b.samples_db, b_to_a.samples_db
    dxa, dxb = a_to_b.sample_spacing_m or 1.0, b_to_a.sample_spacing_m or 1.0
    # A mirrored B event sits at b_length - x + offset from A, so A's point x is B's
    # b_length + offset - x.
    mirror_m = result.b_length_m + result.offset_m
    # Where either trace is still blind from its own launch, A's samples stand alone, set to
    # meet the average: so the launch's reflection, the end's and the fall into the noise
    # past it are A's, and analyze() finds the fiber's start and end as on A.
    first = math.ceil(_dead_m(a_to_b) / dxa)
    last = min(len(ya) - 1, math.floor((result.length_m - _dead_m(b_to_a)) / dxa))
    half: dict[int, float] = {}
    for i in range(first, last + 1):
        at = (mirror_m - i * dxa) / dxb
        if 0 <= at <= len(yb) - 1:
            k = min(int(at), len(yb) - 2)
            half[i] = (ya[i] - (yb[k] + (yb[k + 1] - yb[k]) * (at - k))) / 2
    if len(half) < 8:
        raise OtdrError("the two traces overlap too little along the fiber to be averaged")
    shift = median(ya[i] - h for i, h in half.items())
    lo, hi = min(half), max(half)
    edge = 4  # samples each side of a join over which the two curves are matched
    before = median(half[i] + shift - ya[i] for i in range(lo, min(hi, lo + edge) + 1))
    after = median(half[i] + shift - ya[i] for i in range(max(lo, hi - edge), hi + 1))
    levels = [half[i] + shift if i in half else ya[i] + (before if i < lo else after)
              for i in range(len(ya))]  # fmt: skip
    scale = a_to_b.sample_scale_db
    raw = [round(v / scale) for v in levels]
    # In the file's unsigned 16 bits if they fit, as the reader keeps an unwrapped trace if not.
    samples = array("H" if all(0 <= r <= 65_535 for r in raw) else "q", raw)
    events: list[Event] = []
    for p in result.pairs:
        reflective = any(e.is_reflective for e in (p.a_to_b, p.b_to_a) if e is not None)
        refl = [e.reflectance_db for e in (p.a_to_b, p.b_to_a) if e is not None
                and e.is_reflective and e.reflectance_db is not None]  # fmt: skip
        kind = "reflective" if reflective else "non-reflective"
        events.append(Event(len(events) + 1, p.position_m, kind, p.loss_db,
                            max(refl) if refl else 0.0, kinds=(kind,)))  # fmt: skip
    ends = [e for e in a_to_b.events if _end(e)]
    if ends:
        events.append(replace(ends[0], index=len(events) + 1))
    note = "averaged from both directions: the events are the pairs, each loss their mean"
    return replace(a_to_b, samples=samples, events=tuple(events), total_loss_db=None,
                   orl_db=None, warnings=(*a_to_b.warnings, note))  # fmt: skip


def _dead_m(t: Trace) -> float:
    """How far from its launch a trace is blind: its front reflection's top, then three pulses,
    as ``analyze()`` starts looking."""
    y, dx = t.samples_db, t.sample_spacing_m or 1.0
    pulse_m = 0.0
    if t.pulse_width_ns and t.group_index:
        pulse_m = SPEED_OF_LIGHT_M_PER_S * t.pulse_width_ns * 1e-9 / t.group_index / 2
    p = max(1, math.ceil(pulse_m / dx))
    top = max(range(min(len(y), 4 * (p + 1))), key=lambda i: y[i])
    return (top + 3 * (p + 1)) * dx


def _end(e: Event) -> bool:
    return "end of fiber" in e.kinds
