"""Pairing a fiber's traces from both ends, without a design.

``bidirectional()`` mirrors the B-to-A trace's events about its own end of fiber, so both read
from the A end, lines the two directions up by the events they share, and pairs each event with
its counterpart. Each pair's loss is the mean of the two directions
(``optical.testing.bidirectional_loss_db()``): where the fiber changes at a splice, one
direction reads high and the other low, even as a gain, and only their mean is the splice's.
Events seen from one end only are kept, with that end's reading.

``compare()`` does the same against a design; this needs only the two traces, as an archive or
a contractor's handover usually has them.
"""

from dataclasses import dataclass
from statistics import median

from ..testing import bidirectional_loss_db
from ._compare import _candidates, _end_m, _tolerance
from ._model import Event, OtdrError, Trace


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
        out = [f"Bidirectional{nm}: fiber {self.length_m:,.1f} m from A, "
               f"{self.b_length_m:,.1f} m from B"]  # fmt: skip
        for p in self.pairs:
            a = _loss(p.a_to_b)
            b = _loss(p.b_to_a)
            mean = "–" if p.loss_db is None else f"{p.loss_db:.2f} dB"
            note = " (gainer)" if p.gainer else ("" if p.both else " (one end only)")
            out.append(f"  {p.position_m:,.1f} m: A {a}, B {b}, mean {mean}{note}")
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
        raise OtdrError(f"the ends disagree on the fiber's length: {a_end:,.1f} m from A and "
                        f"{b_end:,.1f} m from B, more than {reach:,.1f} m apart; they are not "
                        "the same fiber, or one trace's end is wrong")  # fmt: skip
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
    return "–" if e.loss_db is None else f"{e.loss_db:.2f} dB"
