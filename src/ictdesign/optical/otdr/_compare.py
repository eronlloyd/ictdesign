"""Accepting an installed link from its OTDR traces: measured events against the design.

``compare()`` pairs each event ``optical.testing.otdr_events()`` expects with the nearest
measured event within a position tolerance, then reports what does not hold: an event that
loses or reflects more than its limit, an event the design does not have, a designed event
the trace does not show, a section that attenuates more than its fiber may, and a fiber that
ends early or late. With the trace from the other end (``b_to_a``) each event's loss is the
mean of the two directions (``bidirectional_loss_db()``), which cancels the gainers and
exaggerated losses a change of fiber causes. With a trace at a second wavelength (``other``) an
extra non-reflective event that loses clearly more at the longer wavelength is named a bend.

Problems follow the shape proposed in #128: a ``kind``, a ``message``, ``refs`` (the expected
event's index in the design, or the measured event's index in its trace) and a ``severity``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from ...precision import fmt, within
from ...problems import Problem as BaseProblem
from ...problems import Severity
from .. import testing
from ._decode import SPEED_OF_LIGHT_M_PER_S
from ._model import Event, OtdrError, Trace, _at_m
from ._span import Span
from ._span import span as measure_span

END_KIND = "end of fiber"


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something an acceptance found: ``kind`` is one of ``loss``, ``reflectance``,
    ``extra-splice``, ``bend``, ``extra-event``, ``extra-reflection``, ``missing``,
    ``attenuation``, ``span-loss``, ``short-fiber``, ``long-fiber``, ``no-end`` or
    ``wavelength``; ``refs``
    are the designed events' indexes; ``position_m`` is where it is along the fiber. A
    warning does not fail the link. ``no-end`` is an error: a trace that shows no end of
    fiber has not measured all of the link, so the link can't be accepted from it."""

    refs: tuple[int, ...] = ()
    position_m: float | None = None


def _problem(kind: str, message: str, position_m: float | None = None,
             refs: tuple[int, ...] = (), severity: Severity = "error") -> Problem:  # fmt: skip
    return Problem(kind, message, refs, severity, position_m=position_m)


@dataclass(frozen=True, slots=True)
class Match:
    """A designed event and what the trace (and the trace from the other end) shows for it."""

    expected: testing.Event
    measured: Event | None
    measured_b_to_a: Event | None = None
    loss_db: float | None = None  # the mean of both directions when both are measured


@dataclass(frozen=True, slots=True)
class Comparison:
    """The outcome of ``compare()``."""

    wavelength_nm: float
    matches: tuple[Match, ...]
    extra: tuple[Event, ...]
    problems: tuple[Problem, ...]
    length_m: float | None
    design_length_m: float
    span: Span | None = None  # the span asked for, as measured
    span_limit_db: float | None = None  # the most the design lets that span lose

    @property
    def passes(self) -> bool:
        return not any(p.severity == "error" for p in self.problems)

    def lines(self) -> list[str]:
        """The result as lines for a test report or a drawing note."""
        head = "PASS" if self.passes else "FAIL"
        length = "no end of fiber" if self.length_m is None else _at_m(self.length_m)
        out = [f"OTDR acceptance at {self.wavelength_nm:g} nm: {head} "
               f"(fiber {length}, design {_at_m(self.design_length_m)})"]  # fmt: skip
        for m in self.matches:
            e = m.expected
            got = fmt(m.loss_db, 'db') if m.loss_db is not None else (
                "not seen" if m.measured is None and m.measured_b_to_a is None
                else "seen, loss not measured")  # fmt: skip
            out.append(f"  {e.kind} at {e.position_m:g} m ({e.name}): {got}, "
                       f"limit {fmt(e.loss_db, 'db')}")  # fmt: skip
        if self.span is not None and self.span_limit_db is not None:
            s = self.span
            out.append(f"  span {_at_m(s.start_m)} to {_at_m(s.stop_m)}: "
                       f"{fmt(s.loss_db, 'db')} ({s.db_per_km:.3f} dB/km), "
                       f"limit {fmt(self.span_limit_db, 'db')}")  # fmt: skip
        out += [f"  {p.severity}: {p.message}" for p in self.problems]
        return out

    def to_dict(self) -> dict:
        """JSON-safe values, for ``ictutils otdr --json`` and pipelines."""
        return {
            "wavelength_nm": self.wavelength_nm,
            "passes": self.passes,
            "length_m": self.length_m,
            "design_length_m": self.design_length_m,
            "matches": [
                {"kind": m.expected.kind, "name": m.expected.name,
                 "position_m": m.expected.position_m, "limit_db": m.expected.loss_db,
                 "loss_db": m.loss_db,
                 "measured_index": m.measured.index if m.measured else None,
                 "b_to_a_index": m.measured_b_to_a.index if m.measured_b_to_a else None}
                for m in self.matches
            ],
            "extra": [e.index for e in self.extra],
            "span": None if self.span is None else {
                "start_m": self.span.start_m, "stop_m": self.span.stop_m,
                "loss_db": self.span.loss_db, "db_per_km": self.span.db_per_km,
                "limit_db": self.span_limit_db},
            "problems": [
                {"kind": p.kind, "message": p.message, "position_m": p.position_m,
                 "refs": list(p.refs), "severity": p.severity}
                for p in self.problems
            ],
        }  # fmt: skip


def compare(
    trace: Trace,
    channel,
    *,
    b_to_a: Trace | None = None,
    other: Trace | None = None,
    grade: str = "",
    rl_grade: str = "",
    position_tol_m: float | None = None,
    length_tol_m: float | None = None,
    bend_margin_db: float = 0.1,
    fiber_length_factor: float = 1.0,
    span: tuple[float | testing.Event, float | testing.Event] | None = None,
) -> Comparison:
    """Compare an A-to-B ``trace`` with the designed ``channel``.

    Parameters
    ----------
    trace
        The trace shot from the channel's A end.
    channel
        The designed ``cabling.channels.Channel``.
    b_to_a
        The trace shot from the B end at the same wavelength, for bidirectional losses.
    other
        The A-to-B trace at a second wavelength, to tell bends from splices.
    grade, rl_grade
        The connection attenuation and return loss grades the limits come from
        (``optical.components``); the ANSI/TIA-568.3 maxima and no reflectance limit by default.
    position_tol_m
        How far a measured event may sit from its designed place: by default 5 m or the pulse's
        length in the fiber, if longer, plus two sample spacings.
    length_tol_m
        How far the end of the fiber may be from the designed length: the position tolerance
        by default.
    bend_margin_db
        How much more an extra event must lose at the longer wavelength to be called a bend.
    fiber_length_factor
        Meters of fiber per meter of cable. An OTDR measures the fiber, and the fiber in a
        stranded cable is longer than the cable it lies in (the cable's datasheet gives the
        excess); the design's lengths are the cable's. Every designed position and the
        designed length are multiplied by it, so ``Comparison.design_length_m`` and
        ``Match.expected.position_m`` are then in fiber meters. 1.0 (the default) takes the
        two as equal, which suits patch cords and tight-buffered cable.
    span
        Two points to measure the fiber between (``otdr.span()``), nearer the A end first:
        each a position in the design's meters or one of the designed events
        (``optical.testing.otdr_events()``, as ``Match.expected`` gives them), which is taken
        where the trace shows it. The span's loss is checked against what the design
        lets it lose: its fiber at the cabling maximum and the limits of the designed events
        between (not those at its ends), as ``span-loss``; ``Comparison.span`` has it.

    Raises
    ------
    OtdrError
        The trace has no wavelength, ``b_to_a`` or ``other`` don't suit it, or
        ``fiber_length_factor`` is under 1.

    Examples
    --------
    A kilometer of cable whose fiber is 2 % longer: the trace ends at 1020 m, which is 20 m
    too long for the cable's length and right for the fiber's.

    >>> from ictdesign.cabling.channels import Bulk, Channel, End, Equipment
    >>> from ictdesign.optical import otdr
    >>> feeder = Bulk("Feeder", "smf-os2", 1000.0, a=End("lc"), b=End("lc"), outside_plant=True)
    >>> link = Channel((Equipment("A", "lc"), feeder, Equipment("B", "lc")))
    >>> trace = otdr.synthesize([], 1020.0, seed=1)
    >>> [p.kind for p in otdr.compare(trace, link).problems]
    ['long-fiber']
    >>> otdr.compare(trace, link, fiber_length_factor=1.02).passes
    True

    The cable from 100 m to 900 m, which is 816 m of its fiber: at the outside plant maximum of
    0.5 dB/km, the design lets it lose 0.41 dB.

    >>> c = otdr.compare(trace, link, fiber_length_factor=1.02, span=(100.0, 900.0))
    >>> round(c.span.loss_db, 2), round(c.span_limit_db, 2), c.passes
    (0.27, 0.41, True)
    """
    from ..testing import bidirectional_loss_db, otdr_events

    if trace.wavelength_nm is None:
        raise OtdrError("the trace gives no wavelength to compare at")
    nm = trace.wavelength_nm
    if b_to_a is not None and b_to_a.wavelength_nm != nm:
        raise OtdrError(f"b_to_a is at {b_to_a.wavelength_nm} nm, not {nm:g} nm")
    if other is not None and other.wavelength_nm in (None, nm):
        raise OtdrError("other must be a trace at a second wavelength")
    if not fiber_length_factor >= 1.0:
        raise OtdrError(f"fiber_length_factor is {fiber_length_factor}: fiber is never shorter "
                        "than its cable, so it must be 1 or more")  # fmt: skip
    k = fiber_length_factor
    expected = otdr_events(channel, round(nm), grade=grade, rl_grade=rl_grade)
    designed = list(expected)  # as the design gives them, before fiber_length_factor
    if k != 1.0:
        expected = [replace(e, position_m=e.position_m * k) for e in expected]
    sections = [(length * k, per_km) for length, per_km in _design_sections(channel, nm)]
    design_m = sum(length for length, _ in sections)
    tol = position_tol_m if position_tol_m is not None else _tolerance(trace)
    length_tol = length_tol_m if length_tol_m is not None else tol
    problems: list[Problem] = []

    end_m = _end_m(trace)
    if end_m is None:
        # Not a warning: the far part of the fiber is not measured, so nothing accepts it.
        problems.append(_problem("no-end", "the trace shows no end of fiber, so the link can't "
                                "be accepted from it: shoot it again with more range, a "
                                "longer pulse or more averaging"))  # fmt: skip
    elif end_m < design_m - length_tol:
        problems.append(_problem("short-fiber", f"the fiber ends at {_at_m(end_m)}, "
                                f"{_at_m(design_m - end_m)} short of the design's "
                                f"{_at_m(design_m)}: "
                                f"a break or a short cable", end_m))  # fmt: skip
    elif end_m > design_m + length_tol:
        problems.append(_problem("long-fiber", f"the fiber ends at {_at_m(end_m)}, "
                                f"{_at_m(end_m - design_m)} past the design's "
                                f"{_at_m(design_m)}", end_m))  # fmt: skip
    seen_to = end_m if end_m is not None else float("inf")

    a_events = _candidates(trace, tol)
    a_match = _pair(expected, a_events, tol)
    b_match: dict[int, Event] = {}
    b_events: list[tuple[float, Event]] = []
    if b_to_a is not None:
        b_end = _end_m(b_to_a)
        if b_end is None:
            raise OtdrError("b_to_a shows no end of fiber, so its positions can't be mirrored")
        b_events = [(b_end - x, e) for x, e in _candidates(b_to_a, tol)]
        b_match = _pair(expected, b_events, tol)

    matches = []
    for i, e in enumerate(expected):
        a, b = a_match.get(i), b_match.get(i)
        loss: float | None = None
        if a is not None and b is not None:
            loss = bidirectional_loss_db(a.loss_db or 0.0, b.loss_db or 0.0)
        elif a is not None:
            loss = a.loss_db
        elif b is not None:
            loss = b.loss_db
        matches.append(Match(e, a, b, loss))
        where = f"{e.kind} at {e.position_m:g} m ({e.name})"
        if loss is None and (a is not None or b is not None):
            continue  # seen, but too close to another event for its own loss
        if loss is None:
            if e.position_m < seen_to - tol:
                # A splice can be too good to show; a connection always reflects.
                sev: Severity = "warning" if e.kind == "splice" else "error"
                problems.append(_problem("missing", f"{where}: not in the trace", e.position_m,
                                        (i,), sev))  # fmt: skip
            continue
        if not within(loss, e.loss_db):
            problems.append(_problem("loss", f"{where}: loses {fmt(loss, 'db')}, over its "
                                    f"{fmt(e.loss_db, 'db')} limit", e.position_m,
                                     (i,)))  # fmt: skip
        refl = max(
            (
                x.reflectance_db
                for x in (a, b)
                if x is not None and x.is_reflective and x.reflectance_db
            ),
            default=None,
        )
        if e.reflectance_db is not None and refl is not None and refl > e.reflectance_db:
            problems.append(
                _problem(
                    "reflectance",
                    f"{where}: reflects {fmt(refl, 'db')}, over its {e.reflectance_db:g} dB limit",
                    e.position_m,
                    (i,),
                )
            )

    used = {id(m) for m in a_match.values()}
    extra = [ev for _, ev in a_events if id(ev) not in used]
    for ev in extra:
        problems.append(_extra(ev, ev.position_m or 0.0, nm, other, tol, bend_margin_db))
    used_b = {id(m) for m in b_match.values()}
    for x, ev in b_events:
        if id(ev) in used_b or any(
            a.position_m is not None and abs(x - a.position_m) <= tol for a in extra
        ):
            continue
        problems.append(_extra(ev, x, nm, None, tol, bend_margin_db, " (seen from the B end)"))

    for ev in trace.events:
        if ev.position_m is None:
            continue
        limit = _design_db_per_km(sections, ev.position_m)
        if ev.slope_db_per_km and limit is not None and not within(ev.slope_db_per_km, limit):
            problems.append(_problem("attenuation", f"the fiber before {_at_m(ev.position_m)} "
                                    f"loses {ev.slope_db_per_km:.3f} dB/km, over its "
                                    f"{limit:.3f} dB/km", ev.position_m, (ev.index,)))  # fmt: skip

    measured_span, span_limit = None, None
    if span is not None:
        ends = [_span_end(x, designed, matches, k) for x in span]
        measured_span = measure_span(trace, ends[0], ends[1])
        lo, hi = measured_span.start_m, measured_span.stop_m
        span_limit = _fiber_db(sections, lo, hi) + sum(
            e.loss_db for e in expected if lo + tol < e.position_m < hi - tol
        )
        if not within(measured_span.loss_db, span_limit):
            problems.append(_problem("span-loss", f"the span from {_at_m(lo)} to {_at_m(hi)} "
                                    f"loses {fmt(measured_span.loss_db, 'db')}, over the "
                                    f"{fmt(span_limit, 'db')} its design allows", lo))  # fmt: skip

    problems.sort(key=lambda p: (p.position_m is None, p.position_m or 0.0))
    return Comparison(nm, tuple(matches), tuple(extra), tuple(problems), end_m, design_m,
                      measured_span, span_limit)  # fmt: skip


# --- pieces ------------------------------------------------------------------------------------


def _tolerance(trace: Trace) -> float:
    pulse_m = 0.0
    if trace.pulse_width_ns and trace.group_index:
        pulse_m = SPEED_OF_LIGHT_M_PER_S * trace.pulse_width_ns * 1e-9 / trace.group_index / 2
    return max(5.0, pulse_m) + 2 * (trace.sample_spacing_m or 0.0)


def _end_m(trace: Trace) -> float | None:
    ends = [e.position_m for e in trace.events if END_KIND in e.kinds and e.position_m is not None]
    return ends[0] if ends else None


def _candidates(trace: Trace, tol: float) -> list[tuple[float, Event]]:
    """The trace's events that can stand for designed ones: not the end of the fiber, and not
    the front panel's reflection at the start."""
    out = []
    for e in trace.events:
        if e.position_m is None or END_KIND in e.kinds:
            continue
        if e.position_m < min(tol, 2.0) and e.index == 1:
            continue  # the launch: the instrument's own connector
        out.append((e.position_m, e))
    return out


def _pair(expected, measured: list[tuple[float, Event]], tol: float) -> dict[int, Event]:
    """Each expected event's nearest measured one within ``tol``, each used once, closest
    pairs first."""
    pairs = sorted((abs(x - e.position_m), i, j)
                   for i, e in enumerate(expected) for j, (x, _) in enumerate(measured)
                   if abs(x - e.position_m) <= tol)  # fmt: skip
    out: dict[int, Event] = {}
    taken: set[int] = set()
    for _, i, j in pairs:
        if i in out or j in taken:
            continue
        out[i] = measured[j][1]
        taken.add(j)
    return out


def _extra(e: Event, x: float, nm: float, other: Trace | None, tol: float, margin: float,
           note: str = "") -> Problem:  # fmt: skip
    """Name an event the design does not have: a reflection, a bend (it loses clearly more at
    the longer of two wavelengths), a splice (it doesn't), or, at one wavelength, either."""
    loss = e.loss_db or 0.0
    if e.is_reflective:
        return _problem("extra-reflection", f"a reflective event at {_at_m(x)} the design does "
                       f"not have ({fmt(loss, 'db')}){note}", x, (e.index,))  # fmt: skip
    if other is not None:
        near = [o for o in other.events
                if o.position_m is not None and abs(o.position_m - x) <= tol]  # fmt: skip
        twin = min(near, key=lambda o: abs((o.position_m or 0.0) - x), default=None)
        twin_db = (twin.loss_db or 0.0) if twin is not None else 0.0
        long_db, short_db = (
            (twin_db, loss) if (other.wavelength_nm or 0.0) > nm else (loss, twin_db)
        )
        if long_db - short_db > margin:
            return _problem(
                "bend",
                f"a bend at {_at_m(x)}: {fmt(long_db, 'db')} at the longer "
                f"wavelength against {fmt(short_db, 'db')}{note}",
                x,
                (e.index,),
            )
        return _problem("extra-splice", f"a splice at {_at_m(x)} the design does not have "
                       f"({fmt(loss, 'db')}){note}", x, (e.index,))  # fmt: skip
    return _problem("extra-event", f"a non-reflective event at {_at_m(x)} the design does not "
                   f"have ({fmt(loss, 'db')}): a splice, or a bend if it loses more at 1550 nm"
                   f"{note}", x, (e.index,))  # fmt: skip


def _design_sections(channel, nm: float) -> list[tuple[float, float]]:
    """The channel's fiber as (length_m, maximum dB/km) sections from the A end."""
    from ...cabling import channels as chn
    from .. import media

    out = []
    for it in channel.items:
        t = getattr(it, "type", "")
        if not isinstance(it, chn.Assembly | chn.Bulk) or not t.startswith(("smf", "mmf")):
            continue
        family = "mmf" if t.startswith("mmf") else "smf"
        if family == "smf" and isinstance(it, chn.Bulk) and it.outside_plant:
            family = "smf-osp"
        out.append((it.length_m, media.cabling_attenuation_db_per_km(family, nm)))
    if not out:
        raise OtdrError("the channel has no optical fiber to compare with")
    return out


def _span_end(x: float | testing.Event, designed, matches: Sequence[Match], k: float) -> float:
    """A span's end: a design position in meters (scaled to fiber), or a designed event where
    the trace shows it (else where the design puts it)."""
    if not isinstance(x, testing.Event):
        return float(x) * k
    for e, m in zip(designed, matches, strict=True):
        if e == x or m.expected == x:
            if m.measured is not None and m.measured.position_m is not None:
                return m.measured.position_m
            return m.expected.position_m
    raise OtdrError(f"{x.kind} at {x.position_m:g} m ({x.name}) is not one of the design's "
                    "events")  # fmt: skip


def _fiber_db(sections: Sequence[tuple[float, float]], lo: float, hi: float) -> float:
    """The most the design's fiber from ``lo`` to ``hi`` may lose."""
    at, total = 0.0, 0.0
    for length, per_km in sections:
        start, stop = at, at + length
        overlap = min(stop, hi) - max(start, lo)
        if overlap > 0:
            total += overlap * per_km / 1000
        at = stop
    return total


def _design_db_per_km(sections: Sequence[tuple[float, float]], x: float) -> float | None:
    """The most the fiber just before ``x`` may lose per km: the worst section it crosses in
    the last kilometer, as an instrument's lead-in slope spans one."""
    at, worst = 0.0, None
    for length, per_km in sections:
        start, stop = at, at + length
        if stop > x - 1000 and start < x:
            worst = per_km if worst is None else max(worst, per_km)
        at = stop
    return worst
