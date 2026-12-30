"""Draw an OTDR trace: the curve, its events, the event table, a second trace over it, and
pass or fail against limits.

``trace_drawing()`` gives one ``Drawing`` in mm, so ``draw.to_svg``, ``draw.pdf.pdf_file`` and
``draw.dxf.to_dxf`` write it as SVG, PDF or DXF, and ``draw.png.png_file`` as PNG.
``grade_events()`` gives the same pass or fail as values, for a script that needs the answer
without the picture.
``bidirectional_table()`` lists a fiber's events as ``bidirectional()`` paired them, both
readings and their mean side by side, and ``check_pairs()`` gives its pass or fail as values.
``bidirectional_sheet()`` puts the two directions' chart over that table, for a fiber's
acceptance report.
``plot()`` draws the same curves, events and results on a matplotlib ``Axes``, for pan and
zoom in a notebook or a PNG; it needs ``ictdesign[plot]``.

Only the public ``Trace`` and ``Event`` are read: the samples in dB, their distances, the
events and the header values, never the field table or the raw blocks.

>>> from array import array
>>> from ictdesign.draw import to_svg
>>> from ictdesign.optical.otdr import Event, Trace
>>> from ictdesign.optical.otdr.draw import Limits, grade_events, trace_drawing
>>> t = Trace(1, wavelength_nm=1310.0, sample_spacing_m=10.0, sample_scale_db=0.01,
...           samples=array("H", range(100)),
...           events=(Event(1, 300.0, "splice", loss_db=0.42), Event(2, 990.0, "end")))
>>> [c.passed for c in grade_events(t, Limits(event_loss_db=0.3))]
[False, None]
>>> to_svg(trace_drawing(t, limits=Limits(event_loss_db=0.3))).startswith("<svg")
True
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any

from ..._compat import renamed_function
from ...draw import (
    INK,
    MUTED,
    Circle,
    Drawing,
    Group,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    translate,
)  # fmt: skip
from ...errors import ICTDesignError
from ...precision import at_least, fmt, round_down, round_up, within
from .. import testing
from ._analyze import noise_start_m
from ._bidirectional import Bidirectional, Pair
from ._model import Event, Trace, _at_m
from ._span import Span

__all__ = [
    "trace_drawing", "plot", "Limits", "EventCheck", "grade_events", "check", "OtdrDrawError",
    "PairCheck", "check_pairs", "bidirectional_table", "bidirectional_sheet",
]  # fmt: skip

PRIMARY, _SECONDARY, FAIL, PASS = "#1f6feb", "#c2410c", "#b91c1c", "#15803d"
GRID = "#d8d6cf"
_PRIMARY_NOISE, _SECONDARY_NOISE = "#d2e2fb", "#f3d9ce"  # each color at about 20% on white
_CHART_H = 90.0  # mm
_LEFT = 14.0  # room for the dB labels, mm
_BAND_COLUMN_MM = 0.4  # the width of a column of the noise band: two of a curve's columns
_ROW = 4.2  # event table row, mm
_DASH = "–"  # shown for a value the trace does not give


class OtdrDrawError(ICTDesignError):
    """A trace or a set of limits that can't be drawn or checked as given."""


@dataclass(frozen=True, slots=True)
class Limits:
    """The most an event or the whole trace may show. A limit left at None is not checked.

    ``event_loss_db`` applies to non-reflective events (splices, bends),
    ``reflective_loss_db`` to reflective ones (connections), and ``reflectance_db`` (negative,
    such as -35.0) is the highest reflectance a reflective event may show.
    """

    event_loss_db: float | None = None
    reflective_loss_db: float | None = None
    reflectance_db: float | None = None
    total_loss_db: float | None = None

    def __post_init__(self):
        for name in ("event_loss_db", "reflective_loss_db", "total_loss_db"):
            v = getattr(self, name)
            if v is not None and not v >= 0:
                raise OtdrDrawError(f"{name} must be 0 or more, not {v}.")
        if self.reflectance_db is not None and not self.reflectance_db <= 0:
            raise OtdrDrawError(
                f"reflectance_db is a negative dB value (such as -35.0), not {self.reflectance_db}."
            )


@dataclass(frozen=True, slots=True)
class EventCheck:
    """One event against the limits: ``passed`` is None when no limit applies to it (or it is
    the end of the fiber), and ``reasons`` says what failed."""

    event: Event
    passed: bool | None
    reasons: tuple[str, ...] = ()


def grade_events(trace: Trace, limits: Limits, *, end_event: bool = True) -> tuple[EventCheck, ...]:
    """Check each of the trace's events against ``limits``.

    Parameters
    ----------
    trace
        The trace, as ``otdr.read()`` gives it.
    limits
        The limits to check against.
    end_event
        True (the default) takes the last event as the end of the fiber, which is not checked.

    Returns
    -------
    tuple of EventCheck
        One per event, in the trace's order.

    Examples
    --------
    >>> from ictdesign.optical.otdr import Event, Trace
    >>> t = Trace(1, events=(Event(1, 500.0, "connection", loss_db=0.5, reflectance_db=-30.0),
    ...                      Event(2, 900.0, "end")))
    >>> grade_events(t, Limits(reflective_loss_db=0.75, reflectance_db=-35.0))[0].reasons
    ('reflectance -30.00 dB is over -35.00 dB',)
    """
    out = []
    last = len(trace.events) - 1
    for i, e in enumerate(trace.events):
        if end_event and i == last:
            out.append(EventCheck(e, None))
            continue
        reasons: list[str] = []
        checked = False
        loss_limit = limits.reflective_loss_db if e.is_reflective else limits.event_loss_db
        if loss_limit is not None and e.loss_db is not None and math.isfinite(e.loss_db):
            checked = True
            if e.loss_db > loss_limit:
                over = f"over {fmt(loss_limit, 'loss_db')}"
                reasons.append(f"loss {fmt(e.loss_db, 'loss_db')} is {over}")
        # An event can be coded reflective and give no reflectance: nothing to check then.
        if (limits.reflectance_db is not None and e.is_reflective
                and e.reflectance_db is not None):  # fmt: skip
            checked = True
            if e.reflectance_db > limits.reflectance_db:
                reasons.append(f"reflectance {fmt(e.reflectance_db, 'reflectance_db')} is over "
                               f"{fmt(limits.reflectance_db, 'reflectance_db')}")  # fmt: skip
        out.append(EventCheck(e, (not reasons) if checked else None, tuple(reasons)))
    return tuple(out)


check = renamed_function("check", grade_events)  # the old name, until 0.8


@dataclass(frozen=True, slots=True)
class PairCheck:
    """One paired event against the limits, as ``EventCheck`` is for one direction's: its loss
    is the mean of both directions (or the one end's), and its reflectance the higher of the
    two. ``passed`` is None when no limit applies, or the pair is the end of the fiber."""

    pair: Pair
    passed: bool | None
    reasons: tuple[str, ...] = ()


def check_pairs(result: Bidirectional, limits: Limits) -> tuple[PairCheck, ...]:
    """Check each event ``bidirectional()`` paired against ``limits``.

    A splice between fibers that backscatter differently reads high from one end and low from
    the other; only the mean of the two is the splice's, so the mean is what's checked. The
    end of the fiber isn't checked.

    Parameters
    ----------
    result
        The paired events.
    limits
        The limits.

    Returns
    -------
    tuple[PairCheck, ...]
        Each pair's check.

    Examples
    --------
    >>> from ictdesign.optical import otdr
    >>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
    >>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
    >>> [c.passed for c in check_pairs(otdr.bidirectional(a, b), Limits(event_loss_db=0.3))]
    [True]

    From A alone, the splice's 0.6 dB would fail.
    """
    out = []
    for p in result.pairs:
        if _pair_is_end(p):
            out.append(PairCheck(p, None))
            continue
        reasons: list[str] = []
        checked = False
        loss_limit = limits.reflective_loss_db if _pair_reflective(p) else limits.event_loss_db
        if loss_limit is not None and p.loss_db is not None and math.isfinite(p.loss_db):
            checked = True
            if p.loss_db > loss_limit:
                what = "mean loss" if p.both else "loss"
                over = f"over {fmt(loss_limit, 'loss_db')}"
                reasons.append(f"{what} {fmt(p.loss_db, 'loss_db')} is {over}")
        refl = _pair_reflectance(p)
        if limits.reflectance_db is not None and refl is not None:
            checked = True
            if refl > limits.reflectance_db:
                over = f"over {fmt(limits.reflectance_db, 'reflectance_db')}"
                reasons.append(f"reflectance {fmt(refl, 'reflectance_db')} is {over}")
        out.append(PairCheck(p, (not reasons) if checked else None, tuple(reasons)))
    return tuple(out)


def bidirectional_table(result: Bidirectional, *, limits: Limits | None = None,
                        labels: tuple[str, str] = ("A to B", "B to A"), title: str = "",
                        width_mm: float = 240.0) -> Drawing:  # fmt: skip
    """A fiber's events as ``bidirectional()`` paired them, as a table: where each is from the
    A end, what each direction reads, their mean and, with ``limits``, pass or fail.

    Parameters
    ----------
    result
        What ``bidirectional()`` gave.
    limits
        Pass or fail limits, checked as ``check_pairs()`` checks them: rows over them are drawn
        in red, with a summary line.
    labels
        The names of the two directions, used in the column headings' notes and the summary.
    title
        The heading; by default the wavelength.
    width_mm
        The table's width.

    Returns
    -------
    Drawing
        In mm. Each row carries a ``Meta`` (id ``pair-<n>``, kind ``otdr-pair``) with its
        position, both losses and the mean, for ``to_svg(interactive=True)``.

    Raises
    ------
    OtdrDrawError
        ``width_mm`` is not positive.

    Examples
    --------
    >>> from ictdesign.draw import to_svg
    >>> from ictdesign.optical import otdr
    >>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
    >>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
    >>> d = bidirectional_table(otdr.bidirectional(a, b), limits=Limits(event_loss_db=0.3))
    >>> 'data-id="pair-1"' in to_svg(d, interactive=True)
    True
    """
    if not width_mm > 0:
        raise OtdrDrawError(f"width_mm must be more than 0, not {width_mm}.")
    checks = check_pairs(result, limits) if limits else None
    styles = {
        "label": Style(color=INK),
        "muted": Style(color=MUTED),
        "fail": Style(color=FAIL),
        "pass": Style(color=PASS),
        "grid": Style(stroke=GRID, width=0.15),
    }
    nm = f", {result.wavelength_nm:g} nm" if result.wavelength_nm else ""
    head = title or f"Events from both ends{nm}"
    summary = [f"fiber {fmt(result.length_m / 1000, 'length_km')} from A, "
               f"{fmt(result.b_length_m / 1000, 'length_km')} from B"]  # fmt: skip
    if result.offset_m:
        summary.append(f"B lined up by {result.offset_m:+.1f} m")
    if result.total_loss_db is not None:
        summary.append(f"events {fmt(result.total_loss_db, 'total_loss_db')} in all")
    d = Drawing(units="mm", stroke=0.3, font=2.4, title=head, desc=", ".join(summary) + ".",
                styles=styles)  # fmt: skip
    d.add(Text(_LEFT, 0.0, head, 3.2, anchor="start", style="label"))
    d.add(Text(_LEFT, 4.5, " · ".join(summary), 2.4, anchor="start", style="muted"))
    y = 10.0
    if checks is not None and limits is not None:
        line, ok = _pair_verdict(checks, labels)
        d.add(Text(_LEFT, y, line, 2.6, anchor="start", style="pass" if ok else "fail"))
        y += 6.0
    a, b = labels
    columns = [
        ("#", 0.0, "start"), ("km from A", 0.12, "end"), ("Kind", 0.15, "start"),
        (f"{a} dB", 0.37, "end"), (f"{b} dB", 0.47, "end"), ("Mean dB", 0.56, "end"),
        ("Refl. dB", 0.66, "end"), ("Note", 0.69, "start"),
    ]  # fmt: skip
    if checks is not None:
        columns.append(("Result", 0.84, "start"))
    for head_text, share, anchor in columns:
        d.add(Text(_LEFT + share * width_mm, y, head_text, 2.2, anchor=anchor, style="muted"))
    d.add(Line(_LEFT, y + 1.8, _LEFT + width_mm, y + 1.8, style="grid"))
    if not result.pairs:
        y += _ROW
        d.add(Text(_LEFT, y, "Neither trace has events.", 2.2, anchor="start", style="muted"))
    for n, p in enumerate(result.pairs, start=1):
        y += _ROW
        ck = checks[n - 1] if checks else None
        end = _pair_is_end(p)
        cells = [
            str(n),
            f"{p.position_m / 1000:.3f}",
            _pair_kind(p),
            _seen(p.a_to_b),
            _seen(p.b_to_a),
            _DASH if end else _fmt(p.loss_db, 2),
            _fmt(_pair_reflectance(p), 1),
            _pair_note(p, labels),
        ]
        if checks is not None:
            cells.append(_result_of(ck) + (f": {'; '.join(ck.reasons)}" if ck and ck.reasons
                                           else ""))  # fmt: skip
        style = "fail" if ck is not None and ck.passed is False else "label"
        meta = Meta.of(f"pair-{n}", "otdr-pair", position_m=p.position_m,
                       a_to_b_loss_db=_opt(p.a_to_b.loss_db if p.a_to_b else None),
                       b_to_a_loss_db=_opt(p.b_to_a.loss_db if p.b_to_a else None),
                       loss_db=_opt(p.loss_db), result=_result_of(ck))  # fmt: skip
        for k, ((_, share, anchor), cell) in enumerate(zip(columns, cells, strict=False)):
            x = _LEFT + share * width_mm
            if k == 0:
                d.add(Text(x, y, cell, 2.2, anchor=anchor, style=style, meta=meta))
            else:
                d.add(Text(x, y, cell, 2.2, anchor=anchor, style=style))
    return d.fit(4)


def bidirectional_sheet(a_to_b: Trace, b_to_a: Trace, *, limits: Limits | None = None,
                        result: Bidirectional | None = None,
                        labels: tuple[str, str] = ("A to B", "B to A"), title: str = "",
                        window_m: tuple[float, float] | None = None,
                        width_mm: float = 240.0) -> Drawing:  # fmt: skip
    """A fiber's acceptance from both ends on one sheet: the two traces on one chart, the
    B-to-A trace mirrored to the A end, over ``bidirectional_table()``'s table of the pairs,
    with the pass or fail on the mean of both directions.

    The chart's markers carry each direction's own reading, a gain as a negative loss, so the
    chart shows why the table's mean is what's judged. ``draw.pdf.pdf_file`` makes it a page.

    Parameters
    ----------
    a_to_b, b_to_a
        The traces from each end at one wavelength, each with an end of fiber among its
        events: as the instrument wrote them, or ``analyze(t).apply(t)``.
    limits
        Pass or fail limits for the pairs, as ``check_pairs()`` checks them. The chart is not
        judged one direction at a time.
    result
        What ``bidirectional(a_to_b, b_to_a)`` gave, if you have it; worked out if not.
    labels
        The names of the two directions.
    title
        The heading; by default the wavelength and pulse width.
    window_m
        The stretch of fiber the chart shows, (from, to) in meters; the table lists every pair.
    width_mm
        The chart's and the table's width.

    Raises
    ------
    OtdrError
        ``bidirectional()`` refuses the pair.
    OtdrDrawError
        ``width_mm`` is not positive, or ``window_m`` is empty.

    Examples
    --------
    >>> from ictdesign.draw import to_svg
    >>> from ictdesign.optical import otdr
    >>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
    >>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
    >>> d = bidirectional_sheet(a, b, limits=Limits(event_loss_db=0.3))
    >>> d.title
    'Bidirectional OTDR, 1310 nm, 30 ns pulse'
    >>> to_svg(d).count("PASS: 1 events pass")
    1
    """
    from ._bidirectional import bidirectional

    if result is None:
        result = bidirectional(a_to_b, b_to_a)
    head = title or _heading(a_to_b).replace("OTDR trace", "Bidirectional OTDR", 1)
    d = trace_drawing(a_to_b, overlay=b_to_a, reverse_overlay=True, labels=labels, table=False,
                      window_m=window_m, width_mm=width_mm, title=head)  # fmt: skip
    table = bidirectional_table(result, limits=limits, labels=labels, width_mm=width_mm)
    for name, style in table.styles.items():
        d.styles.setdefault(name, style)
    bounds = d.bounds()
    below = (bounds[3] if bounds else 0.0) + 8.0
    d.add(Group(tuple(table.items), translate(0.0, below), title=table.title))
    d.desc = ". ".join(p for p in (d.desc.rstrip("."), table.desc.rstrip(".")) if p) + "."
    return d.fit(4)


def _pair_events(p: Pair) -> list[Event]:
    return [e for e in (p.a_to_b, p.b_to_a) if e is not None]


def _pair_is_end(p: Pair) -> bool:
    return any(_is_end(e) for e in _pair_events(p))


def _pair_reflective(p: Pair) -> bool:
    return any(e.is_reflective for e in _pair_events(p))


def _pair_reflectance(p: Pair) -> float | None:
    """The higher (worse) of the two directions' reflectances."""
    values = [e.reflectance_db for e in _pair_events(p) if e.is_reflective
              and e.reflectance_db is not None and math.isfinite(e.reflectance_db)]  # fmt: skip
    return max(values) if values else None


def _pair_kind(p: Pair) -> str:
    if _pair_is_end(p):
        return "end of fiber"
    return "reflective" if _pair_reflective(p) else "non-reflective"


def _pair_note(p: Pair, labels: tuple[str, str]) -> str:
    if _pair_is_end(p):
        return ""
    if not p.both:
        return f"{labels[0] if p.a_to_b else labels[1]} only"
    return "gainer" if p.gainer else ""


def _seen(e: Event | None) -> str:
    return "not seen" if e is None else _fmt(e.loss_db, 2)


def _result_of(ck: PairCheck | None) -> str:
    if ck is None or ck.passed is None:
        return _DASH
    return "pass" if ck.passed else "fail"


def _pair_verdict(checks: Sequence[PairCheck], labels: tuple[str, str]) -> tuple[str, bool]:
    checked = [c for c in checks if c.passed is not None]
    failed = [c for c in checked if not c.passed]
    text = (f"{len(failed)} of {len(checked)} events fail" if failed
            else f"{len(checked)} events pass")  # fmt: skip
    text += f" on the mean of {labels[0]} and {labels[1]}"
    one_end = sum(1 for c in checks if not c.pair.both and not _pair_is_end(c.pair))
    if one_end:
        text += f"; {one_end} seen from one end only"
    return ("PASS" if not failed else "FAIL") + ": " + text + ".", not failed


def trace_drawing(trace: Trace, *, overlay: Trace | None = None, reverse_overlay: bool = False,
                  labels: tuple[str, str] | None = None, limits: Limits | None = None,
                  expected: Sequence[testing.Event] | None = None,
                  window_m: tuple[float, float] | None = None, descending: bool | None = None,
                  width_mm: float = 240.0, table: bool = True, end_event: bool = True,
                  title: str = "", summary: bool = True,
                  height_mm: float = _CHART_H, span: Span | None = None,
                  callouts: Mapping[int, str] | None = None) -> Drawing:  # fmt: skip
    """The trace as a chart of dB against distance, with its events marked and listed.

    Parameters
    ----------
    trace
        The trace to draw, as ``otdr.read()`` gives it.
    overlay
        A second trace drawn over the first in another color: the other direction, or the
        same fiber before and after work.
    reverse_overlay
        True for a B-to-A overlay: its distances are mirrored about its end of fiber (its last
        event, if none is marked as the end) so both directions line up from the A end.
    labels
        The legend names of the trace and the overlay; ("A to B", "B to A") when the overlay is
        reversed, ("Trace", "Overlay") otherwise.
    limits
        Pass or fail limits: events over them are drawn and listed in red, with a summary.
    expected
        The designed events, as ``optical.testing.otdr_events()`` gives them, marked in a row
        above the chart.
    window_m
        The stretch of fiber to show, (from, to) in meters, to zoom in on part of the trace; the
        whole trace by default. The event table still lists every event.
    descending
        True if the samples fall along the fiber as the file holds them, False if they rise
        (and are negated to draw). None guesses from the samples.
    width_mm
        The chart's width; the drawing is a little wider for its labels.
    table
        False to leave out the event table: each event's marker then carries its loss, a
        gain as a negative loss.
    end_event
        True takes each trace's last event as the end of the fiber, which is not checked.
    title
        The heading; by default the wavelength and pulse width.
    summary
        False to leave out the line of settings under the heading (fiber length, range, total
        loss, ORL, index and instrument), for a small view such as a zoomed-in panel.
    height_mm
        The chart's height, 90 mm by default.
    span
        A span between two points (``otdr.span()``, or ``Comparison.span``), drawn as a
        bracket along the foot of the chart and stated under it with its loss and attenuation.
    callouts
        Text to name events by, keyed by event index (``{2: "Splice"}``): each is written in
        the open part of the chart beside the event, on the side of the curve with more room,
        and joined to the curve at the event by a leader. Labels that would overlap are set
        in lanes one under another.

    Returns
    -------
    Drawing
        In mm. Each event carries a ``Meta`` (id ``event-<index>``, or ``overlay-event-<index>``)
        for ``to_svg(interactive=True)``.

    Raises
    ------
    OtdrDrawError
        ``width_mm`` is not positive, ``window_m`` is empty, neither trace has samples or
        events to place, or a callout names an event the trace does not have.
    """
    if callouts:
        known = {e.index for e in trace.events}
        missing = sorted(set(callouts) - known)
        if missing:
            raise OtdrDrawError(f"No event {', '.join(map(str, missing))} to call out; the "
                                f"trace's events are {sorted(known)}.")  # fmt: skip
    if not width_mm > 0:
        raise OtdrDrawError(f"width_mm must be more than 0, not {width_mm}.")
    if not height_mm > 0:
        raise OtdrDrawError(f"height_mm must be more than 0, not {height_mm}.")
    if labels is None:
        labels = ("A to B", "B to A") if reverse_overlay else ("Trace", "Overlay")
    series = [_series(trace, descending, False, second=False)]
    if overlay is not None:
        series.append(_series(overlay, descending, reverse_overlay, second=True))
    span_m = max((s.span_m for s in series), default=0.0)
    if expected:
        span_m = max(span_m, max(e.position_m for e in expected))
    if span_m <= 0:
        raise OtdrDrawError("The trace has no samples, sample spacing or event positions to draw: "
                            "read it with samples=True, or give it events.")  # fmt: skip
    checks = [grade_events(trace, limits, end_event=end_event) if limits else None]
    if overlay is not None:
        checks.append(grade_events(overlay, limits, end_event=end_event) if limits else None)

    styles = {
        "label": Style(color=INK),
        "muted": Style(color=MUTED),
        "fail": Style(color=FAIL),
        "pass": Style(color=PASS),
        "grid": Style(stroke=GRID, width=0.15),
        "frame": Style(stroke=MUTED, width=0.25),
        "trace": Style(stroke=PRIMARY, width=0.3),
        "overlay": Style(stroke=_SECONDARY, width=0.3),
        "noise": Style(fill=_PRIMARY_NOISE, stroke=_PRIMARY_NOISE, width=0.05),
        "overlay-noise": Style(fill=_SECONDARY_NOISE, stroke=_SECONDARY_NOISE, width=0.05),
        "marker": Style(stroke=PRIMARY, width=0.15, dash=True),
        "overlay-marker": Style(stroke=_SECONDARY, width=0.15, dash=True),
        "fail-marker": Style(stroke=FAIL, width=0.25, dash=True),
        "expected": Style(fill="#ffffff", stroke=MUTED, width=0.25),
        "span": Style(stroke=INK, width=0.3),
    }
    head = title or _heading(trace)
    summary_items = _summary(trace)
    d = Drawing(units="mm", stroke=0.3, font=2.4, title=head,
                desc=", ".join(summary_items) + "." if summary_items else "",
                styles=styles)  # fmt: skip
    d.add(Text(_LEFT, 0.0, head, 3.2, anchor="start", style="label"))
    if summary and summary_items:
        d.add(Text(_LEFT, 4.5, " · ".join(summary_items), 2.4, anchor="start", style="muted"))

    top = 12.0
    if overlay is not None:  # the legend
        x = _LEFT + width_mm
        for label, style in reversed(list(zip(labels, ("trace", "overlay"), strict=True))):
            x -= _text_w(label, 2.4) + 2.0
            d.add(Text(x, top - 2.0, label, 2.4, anchor="start", style="muted"))
            d.add(Line(x - 7.0, top - 2.0, x - 1.5, top - 2.0, style=style))
            x -= 10.0
    if expected:
        top += 6.0
    if window_m is not None:
        x0_km, x1_km = window_m[0] / 1000.0, window_m[1] / 1000.0
        if not x1_km > x0_km:
            raise OtdrDrawError(f"window_m must run from a shorter to a longer distance, not "
                                f"{window_m}.")  # fmt: skip
        km_step = _step(x1_km - x0_km, max(2, int(width_mm / 25)))
    else:
        km_step = _step(span_m / 1000.0, max(2, int(width_mm / 25)))
        x0_km, x1_km = 0.0, round_up(span_m / 1000.0 / km_step) * km_step

    def x_at(m: float) -> float:
        return _LEFT + (m / 1000.0 - x0_km) / (x1_km - x0_km) * width_mm

    def shown(m: float) -> bool:
        return at_least(m / 1000.0, x0_km) and within(m / 1000.0, x1_km)

    # The dB scale, from the curves in the window, short of the noise floor: the noise is
    # drawn as a pale band, cut off at the frame, so it can't squeeze the curve.
    curves = [_thin(_clip(s.signal, x0_km * 1000, x1_km * 1000)) for s in series]
    bands = [_thin(_clip(s.noise, x0_km * 1000, x1_km * 1000)) for s in series]
    values = sorted(y for c in curves for _, y in c) or sorted(y for c in bands for _, y in c)
    # The lowest 1% left out: the few samples where the curve falls into the floor.
    lo, hi = (values[len(values) // 100], values[-1]) if values else (-1.0, 0.0)
    if hi - lo < 1.0:
        lo, hi = lo - 0.5, hi + 0.5
    db_step = _step(hi - lo, 6)
    lo, hi = math.floor(lo / db_step) * db_step, math.ceil(hi / db_step) * db_step
    bottom = top + height_mm

    def y_at(db: float) -> float:
        return top + (hi - db) / (hi - lo) * height_mm

    # Grid, axes and their labels.
    v = lo
    while v <= hi + db_step / 2:
        d.add(Line(_LEFT, y_at(v), _LEFT + width_mm, y_at(v), style="grid"))
        d.add(Text(_LEFT - 1.5, y_at(v), _num(v, db_step), 2.2, anchor="end", style="muted"))
        v += db_step
    km = round_up(x0_km / km_step) * km_step
    while km <= x1_km + km_step * 1e-6:  # a window ends between ticks: none past it
        x = x_at(km * 1000.0)
        d.add(Line(x, top, x, bottom, style="grid"))
        d.add(Text(x, bottom + 3.0, _num(km, km_step), 2.2, style="muted"))
        km += km_step
    d.add(Rect(_LEFT, top, width_mm, height_mm, style="frame"))
    d.add(Text(_LEFT + width_mm, bottom + 6.5, "km", 2.2, anchor="end", style="muted"))
    d.add(Text(_LEFT - 1.5, top - 3.0, "dB", 2.2, anchor="end", style="muted"))

    if expected:
        y = top - 3.5
        d.add(Text(_LEFT + width_mm + 1.5, y, "design", 2.0, anchor="start", style="muted"))
        for i, want in enumerate(expected):
            if not shown(want.position_m):
                continue
            d.add(Circle(x_at(want.position_m), y, 1.1, style="expected",
                         title=f"Expected {want.kind}: {want.name}, {want.position_m:g} m, "
                               f"up to {fmt(want.loss_db, 'loss_db')}",
                         meta=Meta.of(f"expected-{i}", "otdr-expected", event_kind=want.kind,
                                      position_m=want.position_m,
                                      loss_db=want.loss_db)))  # fmt: skip

    # The noise bands, the curves, then the event markers over them.
    for s, band, style in zip(series, bands, ("noise", "overlay-noise"), strict=False):
        outline = _envelope(band, x_at, lambda db: y_at(min(hi, max(lo, db))))
        if len(outline) > 2:
            d.add(Polygon(outline, style=style, title=f"{s.label(labels)} noise floor"))
    for s, curve, style in zip(series, curves, ("trace", "overlay"), strict=False):
        pts = tuple((x_at(m), y_at(min(hi, max(lo, db)))) for m, db in curve)
        if len(pts) > 1:
            d.add(Polyline(pts, style=style, title=f"{s.label(labels)} trace"))
    for k, (s, checks_k) in enumerate(zip(series, checks, strict=True)):
        prefix = "overlay-event" if k else "event"
        for j, e in enumerate(s.trace.events):
            pos = s.position(e)
            if pos is None or not shown(pos):
                continue
            ck = checks_k[j] if checks_k else None
            failed = ck is not None and ck.passed is False
            x = x_at(pos)
            marker = "fail-marker" if failed else ("overlay-marker" if k else "marker")
            meta = Meta.of(f"{prefix}-{e.index}", "otdr-event", event_kind=e.kind, position_m=pos,
                           loss_db=_opt(e.loss_db), reflectance_db=_opt(e.reflectance_db),
                           result=_result(ck))  # fmt: skip
            d.add(Line(x, top, x, bottom, style=marker, meta=meta))
            mark_y = top + 2.0 if k == 0 else bottom - 2.0
            color = FAIL if failed else (_SECONDARY if k else PRIMARY)
            tip = f"{s.label(labels)} event {e.index}: {e.kind}, {fmt(pos / 1000, 'length_km')}"
            if e.is_reflective:
                d.add(Polygon(((x - 1.1, mark_y - 1.0), (x + 1.1, mark_y - 1.0), (x, mark_y + 1.0)),
                              fill=color, stroke=color, width=0.15, title=tip))  # fmt: skip
            else:
                d.add(Circle(x, mark_y, 0.9, fill="#ffffff", stroke=color, width=0.3, title=tip))
            label_y = mark_y + 3.0 if k == 0 else mark_y - 3.0
            # Without the table, the marker carries the event's loss: a gain reads negative.
            text = str(e.index)
            if not table and e.loss_db is not None and not (end_event and e is s.trace.events[-1]):
                text += f" · {fmt(e.loss_db, 'loss_db')}"
            d.add(Text(x + 1.0, label_y, text, 2.0, anchor="start",
                       style="fail" if failed else "label"))  # fmt: skip

    if span is not None and (shown(span.start_m) or shown(span.stop_m)):
        lo_x = x_at(max(span.start_m, x0_km * 1000.0))
        hi_x = x_at(min(span.stop_m, x1_km * 1000.0))
        at_y = bottom - 6.0
        text = f"{fmt(span.loss_db, 'loss_db')} · {span.db_per_km:.3f} dB/km"
        meta = Meta.of("span", "otdr-span", start_m=span.start_m, stop_m=span.stop_m,
                       loss_db=span.loss_db)  # fmt: skip
        tip = f"Span {_at_m(span.start_m)} to {_at_m(span.stop_m)}: {text}"
        d.add(Line(lo_x, at_y, hi_x, at_y, style="span", meta=meta, title=tip))
        for x in (lo_x, hi_x):
            d.add(Line(x, at_y - 1.5, x, at_y + 1.5, style="span"))
        d.add(Text((lo_x + hi_x) / 2, at_y - 1.5, text, 2.0, style="label"))

    if callouts:
        _callouts(d, series[0], callouts, x_at, y_at, shown, (top, bottom, lo, hi),
                  (_LEFT, _LEFT + width_mm))  # fmt: skip

    y = bottom + 10.0
    if span is not None:
        d.add(Text(_LEFT, y, f"Span {fmt(span.start_m / 1000, 'length_km', unit=False)} to "
                   f"{fmt(span.stop_m / 1000, 'length_km')}: "
                   f"{fmt(span.loss_db, 'loss_db')}, {span.db_per_km:.3f} "
                   f"dB/km", 2.6, anchor="start",
                   style="label"))  # fmt: skip
        y += 6.0
    if limits:
        line, ok = _verdict(trace, overlay, checks, limits, labels)
        d.add(Text(_LEFT, y, line, 2.6, anchor="start", style="pass" if ok else "fail"))
        y += 6.0
    if table:
        for s, checks_k in zip(series, checks, strict=True):
            caption = f"{s.label(labels)} events" if overlay is not None else "Events"
            y = _table(d, s, checks_k, caption, y, width_mm) + 4.0
    return d.fit(4)


def plot(
    trace: Trace,
    ax: Any = None,
    *,
    overlay: Trace | None = None,
    reverse_overlay: bool = False,
    labels: tuple[str, str] | None = None,
    limits: Limits | None = None,
    expected: Sequence[testing.Event] | None = None,
    window_m: tuple[float, float] | None = None,
    descending: bool | None = None,
    end_event: bool = True,
) -> Any:
    """Draw the trace on a matplotlib ``Axes``: the same curves, events, expected events and
    pass or fail as ``trace_drawing()``, without the event table.

    Parameters
    ----------
    trace
        The trace to draw, as ``otdr.read()`` gives it.
    ax
        The ``Axes`` to draw on; a new figure's by default.
    overlay, reverse_overlay, labels, limits, expected, window_m, descending, end_event
        As for ``trace_drawing()``.

    Returns
    -------
    matplotlib.axes.Axes
        The axes drawn on, so ``ax.figure.savefig("trace.png")`` writes a PNG.

    Raises
    ------
    ImportError
        matplotlib is not installed: ``pip install ictdesign[plot]``.
    """
    try:
        import matplotlib.pyplot as plt
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise ImportError("plot() needs matplotlib: pip install ictdesign[plot]") from exc

    if labels is None:
        labels = ("A to B", "B to A") if reverse_overlay else ("Trace", "Overlay")
    if ax is None:
        _, ax = plt.subplots(figsize=(10, 4.5))
    series = [_series(trace, descending, False, second=False)]
    if overlay is not None:
        series.append(_series(overlay, descending, reverse_overlay, second=True))
    lo_m, hi_m = window_m if window_m is not None else (0.0, math.inf)
    limits_db: list[float] = []
    for k, (s, color) in enumerate(zip(series, (PRIMARY, _SECONDARY), strict=False)):
        curve = _thin(_clip(s.signal, lo_m, hi_m), columns=4000)
        if curve:
            ax.plot([m / 1000 for m, _ in curve], [v for _, v in curve], color=color,
                    linewidth=0.8, label=labels[k])  # fmt: skip
            body = sorted(v for _, v in curve)
            low, high = body[len(body) // 100], body[-1]
            pad = max(1.0, 0.05 * (high - low))
            limits_db.extend((low - pad, high + pad))
        band = _thin(_clip(s.noise, lo_m, hi_m), columns=4000)
        if band:
            cols: dict[float, list[float]] = {}
            for m, v in band:
                cols.setdefault(round(m / 1000, 4), []).append(v)
            xs = sorted(cols)
            ax.fill_between(xs, [min(cols[x]) for x in xs], [max(cols[x]) for x in xs],
                            color=color, alpha=0.18, linewidth=0)  # fmt: skip
        cks = grade_events(s.trace, limits, end_event=end_event) if limits else None
        for j, e in enumerate(s.trace.events):
            pos = s.position(e)
            if pos is None or not lo_m <= pos <= hi_m:
                continue
            failed = cks is not None and cks[j].passed is False
            c = FAIL if failed else color
            ax.axvline(pos / 1000, color=c, linewidth=0.6, linestyle="--", alpha=0.7)
            ax.annotate(str(e.index), (pos / 1000, 1.0 if k == 0 else 0.0),
                        xycoords=("data", "axes fraction"), xytext=(3, -10 if k == 0 else 4),
                        textcoords="offset points", color=c, fontsize=8)  # fmt: skip
    for want in expected or ():
        if lo_m <= want.position_m <= hi_m:
            ax.plot([want.position_m / 1000], [1.0], marker="o", markerfacecolor="white",
                    markeredgecolor=MUTED, transform=ax.get_xaxis_transform(),
                    clip_on=False)  # fmt: skip
    if window_m is not None:
        ax.set_xlim(lo_m / 1000, hi_m / 1000)
    if limits_db:  # the curve sets the scale; the noise band runs off it
        ax.set_ylim(min(limits_db), max(limits_db))
    ax.set_xlabel("km")
    ax.set_ylabel("dB")
    ax.set_title(_heading(trace), loc="left", fontsize=10)
    ax.grid(True, color=GRID, linewidth=0.5)
    if overlay is not None:
        ax.legend(loc="upper right", fontsize=8)
    if limits:
        checks = [grade_events(s.trace, limits, end_event=end_event) for s in series]
        line, ok = _verdict(trace, overlay, checks, limits, labels)
        ax.text(0.0, -0.2, line, transform=ax.transAxes, color=PASS if ok else FAIL, fontsize=8)
    return ax


# --- the series drawn -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Series:
    trace: Trace
    points: list[tuple[float, float]]  # (m, dB), every sample, in distance order
    reverse: bool
    end_m: float  # the distance mirrored about, when reversed
    span_m: float
    second: bool
    lost_m: float | None = None  # where the curve is drawn as the noise floor from

    @property
    def signal(self) -> list[tuple[float, float]]:
        """The points drawn as the curve: all of them, or those short of the noise floor."""
        if self.lost_m is None:
            return self.points
        return [p for p in self.points if p[0] <= self.lost_m]

    @property
    def noise(self) -> list[tuple[float, float]]:
        """The points drawn as the noise floor's band."""
        if self.lost_m is None:
            return []
        return [p for p in self.points if p[0] >= self.lost_m]

    def position(self, e: Event) -> float | None:
        if e.position_m is None or not math.isfinite(e.position_m):
            return None
        return self.end_m - e.position_m if self.reverse else e.position_m

    def label(self, labels: tuple[str, str]) -> str:
        return labels[1] if self.second else labels[0]


def _series(t: Trace, descending: bool | None, reverse: bool, *, second: bool) -> _Series:
    dist = t.distances_m
    db: Sequence[float] = t.samples_db
    n = min(len(db), len(dist))
    positions = [e.position_m for e in t.events if e.position_m is not None
                 and math.isfinite(e.position_m)]  # fmt: skip
    length_m = dist[n - 1] if n else 0.0
    # Mirrored about the end of the fiber, or the last event if none is marked as the end.
    ends = [e.position_m for e in t.events if e.position_m is not None and _is_end(e)]
    end_m = ends[0] if ends else (positions[-1] if positions else length_m)
    if n and _falls(db, n, end_m, dist, descending) is False:
        db = [-v for v in db]
    pts = [(dist[i], db[i]) for i in range(n)]
    if reverse:
        pts = [(end_m - m, v) for m, v in reversed(pts) if m <= end_m]
    span_m = max([length_m if not reverse else end_m, *positions], default=0.0)
    return _Series(t, pts, reverse, end_m, span_m, second, None if reverse else _lost_m(t))


_CALLOUT_MM = 2.2  # callout text size
_LANE_MM = 4.0  # one callout lane under another
_MAX_LANES = 8  # past these, a callout takes the last lane


def _level_db(points: list[tuple[float, float]], m: float) -> float | None:
    """The curve's level just short of ``m``: the last sample before it, else the first."""
    before = [db for x, db in points if x < m]
    if before:
        return before[-1]
    return points[0][1] if points else None


def _callouts(d: Drawing, s: _Series, callouts: Mapping[int, str], x_at, y_at, shown,
              frame: tuple[float, float, float, float],
              edges: tuple[float, float]) -> None:  # fmt: skip
    """Each callout's text in lanes on the roomier side of the curve, with its leader."""
    top, bottom, lo, hi = frame
    left, right = edges
    # Each placed callout by side: (lane, label's left, right, leader's x).
    placed: dict[str, list[tuple[int, float, float, float]]] = {"below": [], "above": []}

    def free(side: str, lane: int, x0: float, x1: float, x: float) -> bool:
        for ln, a, b, lx in placed[side]:
            if ln == lane and not (x1 + 1.0 < a or b < x0 - 1.0):
                return False  # the labels overlap
            if ln < lane and a - 0.5 <= x <= b + 0.5:
                return False  # this leader would cross that label
            if ln > lane and x0 - 0.5 <= lx <= x1 + 0.5:
                return False  # that leader would cross this label
        return True

    events_at = [p for p in (s.position(e) for e in s.trace.events) if p is not None and shown(p)]
    # Right to left, so a label reaching right over a later event sits beyond its leader.
    for e in sorted(s.trace.events, key=lambda e: -(s.position(e) or 0.0)):
        text = callouts.get(e.index)
        pos = s.position(e)
        if not text or pos is None or not shown(pos):
            continue
        level = _level_db(s.signal or s.points, pos)
        cy = y_at(min(hi, max(lo, level))) if level is not None else (top + bottom) / 2
        x = x_at(pos)
        w = _text_w(text, _CALLOUT_MM)
        side = "below" if bottom - cy >= cy - top else "above"
        # Right of the event, else left of it, in the nearest lane free of other labels and
        # leaders and of the other events' marker lines (where a trace drops steeply).
        starts = [x0 for x0 in (x + 1.0, x - 1.0 - w) if left + 1.0 <= x0 and x0 + w <= right - 1.0]
        starts = starts or [x + 1.0]
        others = [x_at(p) for p in events_at if abs(x_at(p) - x) > 0.5]
        lane, x0 = _MAX_LANES - 1, starts[0]
        for ln in range(_MAX_LANES):
            fits = [a for a in starts if free(side, ln, a, a + w, x)
                    and not any(a - 0.5 <= ox <= a + w + 0.5 for ox in others)]  # fmt: skip
            if fits:
                lane, x0 = ln, fits[0]
                break
        placed[side].append((lane, x0, x0 + w, x))
        step = 6.0 + lane * _LANE_MM
        ty = min(cy + step, bottom - 1.5) if side == "below" else max(cy - step, top + 2.5)
        end = ty - _CALLOUT_MM * 0.6 if side == "below" else ty + _CALLOUT_MM * 0.4
        meta = Meta.of(f"callout-{e.index}", "otdr-callout", event_kind=e.kind, position_m=pos)
        d.add(Circle(x, cy, 0.5, fill=INK, stroke=INK, width=0.1, title=text))
        d.add(Line(x, cy, x, end, stroke=INK, width=0.15, meta=meta))
        d.add(Text(x0, ty, text, _CALLOUT_MM, anchor="start", style="label",
                   halo="#ffffff", title=f"Event {e.index}: {text}"))  # fmt: skip


def _lost_m(t: Trace) -> float | None:
    """Where the curve is lost in the noise floor, as ``analyze()`` judges it. An end seen
    through the noise is drawn in the band, where its marker shows it."""
    return noise_start_m(t)


def _is_end(e: Event) -> bool:
    return "end of fiber" in e.kinds or e.kind in ("end", "end of fiber")


def _envelope(points, x_at, y_at) -> tuple[tuple[float, float], ...]:
    """The outline of a band through thinned points: the highest point of each column along
    the top, back along the bottom by the lowest. A column is ``_BAND_COLUMN_MM`` wide, so it
    holds the pair of points ``_thin()`` kept for it and the band has an inside to fill."""
    cols: dict[int, list[float]] = {}
    edges: list[float] = []
    for m, db in points:
        x = x_at(m)
        edges.append(x)
        cols.setdefault(math.floor(x / _BAND_COLUMN_MM), []).append(db)
    keys = sorted(cols)
    xs = {k: round((k + 0.5) * _BAND_COLUMN_MM, 2) for k in keys}
    if keys:  # the band starts and ends at its own first and last points, not a column's middle
        xs[keys[0]], xs[keys[-1]] = min(edges), max(edges)
    top = [(xs[k], round(y_at(max(cols[k])), 2)) for k in keys]
    bottom = [(xs[k], round(y_at(min(cols[k])), 2)) for k in reversed(keys)]
    return tuple(top + bottom)


def _falls(db, n: int, end_m: float, dist, descending: bool | None) -> bool:
    """Whether the level falls along the fiber: given, or guessed from the backscatter between
    the launch and the end (5 to 15 percent of the way, against 75 to 85 percent)."""
    if descending is not None:
        return descending
    stop = n
    if end_m > 0:
        stop = max(2, min(n, sum(1 for i in range(n) if dist[i] <= end_m)))
    a = [db[i] for i in range(int(stop * 0.05), max(int(stop * 0.15), int(stop * 0.05) + 1))]
    b = [db[i] for i in range(int(stop * 0.75), max(int(stop * 0.85), int(stop * 0.75) + 1))]
    if not a or not b:
        return True
    return median(b) <= median(a)


def _clip(points, lo_m: float, hi_m: float) -> list[tuple[float, float]]:
    """The points in [lo_m, hi_m], with the curve cut where it crosses either edge."""
    out: list[tuple[float, float]] = []
    prev = None
    for p in points:
        inside = lo_m <= p[0] <= hi_m
        if prev is not None and inside != (lo_m <= prev[0] <= hi_m) and p[0] != prev[0]:
            edge = lo_m if min(p[0], prev[0]) < lo_m else hi_m
            t = (edge - prev[0]) / (p[0] - prev[0])
            out.append((edge, prev[1] + t * (p[1] - prev[1])))
        if inside:
            out.append(p)
        prev = p
    return out


def _thin(points: list[tuple[float, float]], columns: int = 1200) -> list[tuple[float, float]]:
    """At most two points per column, the lowest and the highest in the order they come, so
    reflections and dead zones survive."""
    n = len(points)
    if n <= 2 * columns:
        return points
    out: list[tuple[float, float]] = []
    for c in range(columns):
        i0, i1 = c * n // columns, (c + 1) * n // columns
        lo_i = hi_i = i0
        for i in range(i0, i1):
            if points[i][1] < points[lo_i][1]:
                lo_i = i
            elif points[i][1] > points[hi_i][1]:
                hi_i = i
        out.extend(points[i] for i in sorted({lo_i, hi_i}))
    return out


# --- text ----------------------------------------------------------------------------------------


def _heading(t: Trace) -> str:
    parts = ["OTDR trace"]
    if t.wavelength_nm is not None:
        parts.append(f"{t.wavelength_nm:g} nm")
    if t.pulse_width_ns is not None:
        parts.append(f"{t.pulse_width_ns:g} ns pulse")
    return ", ".join(parts)


def _summary(t: Trace) -> list[str]:
    out = []
    ends = [e.position_m for e in t.events if e.position_m is not None and _is_end(e)]
    if ends:
        out.append(f"fiber {fmt(max(ends) / 1000, 'length_km')}")
    if t.span_m is not None:
        out.append(f"range {fmt(t.span_m / 1000, 'length_km')}")
    # Instruments that don't work them out store 0 for the totals: no fiber loses nothing.
    if t.total_loss_db:
        out.append(f"total loss {fmt(t.total_loss_db, 'total_loss_db')}")
    if t.orl_db:
        out.append(f"ORL {fmt(t.orl_db, 'orl_db', places=1)}")
    if t.group_index is not None:
        out.append(f"IOR {t.group_index:.4f}")
    inst = " ".join(p for p in (t.instrument.maker, t.instrument.model) if p)
    if inst:
        out.append(inst)
    return out


def _verdict(trace, overlay, checks, limits: Limits, labels) -> tuple[str, bool]:
    parts, ok = [], True
    for k, (t, cks) in enumerate(zip((trace, overlay), checks, strict=False)):
        if t is None:
            continue
        checked = [c for c in cks if c.passed is not None]
        failed = [c for c in checked if not c.passed]
        ok = ok and not failed
        who = f"{labels[k]}: " if overlay is not None else ""
        text = (f"{len(failed)} of {len(checked)} events fail" if failed
                else f"{len(checked)} events pass")  # fmt: skip
        if limits.total_loss_db is not None and t.total_loss_db is not None:
            passes = t.total_loss_db <= limits.total_loss_db
            ok = ok and passes
            verb = "passes" if passes else "fails"
            limit = fmt(limits.total_loss_db, "total_loss_db")
            text += f"; total loss {fmt(t.total_loss_db, 'total_loss_db')} {verb} ({limit})"
        parts.append(who + text)
    return ("PASS" if ok else "FAIL") + ": " + ". ".join(parts) + ".", ok


_COLUMNS = (  # heading, x as a share of the width, anchor
    ("#", 0.0, "start"), ("km", 0.12, "end"), ("Kind", 0.16, "start"), ("Loss dB", 0.42, "end"),
    ("Refl. dB", 0.54, "end"), ("dB/km", 0.66, "end"), ("Result", 0.70, "start"),
)  # fmt: skip


def _table(d: Drawing, s: _Series, cks, caption: str, y: float, width_mm: float) -> float:
    d.add(Text(_LEFT, y, caption, 2.6, anchor="start", style="label"))
    y += _ROW
    for head, share, anchor in _COLUMNS:
        if head == "Result" and cks is None:
            continue
        d.add(Text(_LEFT + share * width_mm, y, head, 2.2, anchor=anchor, style="muted"))
    d.add(Line(_LEFT, y + 1.8, _LEFT + width_mm, y + 1.8, style="grid"))
    if not s.trace.events:
        y += _ROW
        d.add(Text(_LEFT, y, "The trace has no events.", 2.2, anchor="start", style="muted"))
    for j, e in enumerate(s.trace.events):
        y += _ROW
        ck = cks[j] if cks else None
        pos = s.position(e)
        cells = [
            str(e.index),
            _DASH if pos is None else f"{pos / 1000:.3f}",
            _kind(e),
            _fmt(e.loss_db, 2),
            # Files write 0 for an event that doesn't reflect: not a reflectance of 0 dB.
            _fmt(e.reflectance_db or None, 1),
            _fmt(e.slope_db_per_km, 3),
        ]
        if cks is not None:
            cells.append(_result(ck) + (f": {'; '.join(ck.reasons)}" if ck and ck.reasons else ""))
        style = "fail" if ck is not None and ck.passed is False else "label"
        for (_, share, anchor), cell in zip(_COLUMNS, cells, strict=False):
            d.add(Text(_LEFT + share * width_mm, y, cell, 2.2, anchor=anchor, style=style))
    return y


def _kind(e: Event) -> str:
    """The event's kind, with what ``analyze()`` doubts about it."""
    doubts = [k for k in ("gain", "low confidence") if k in e.kinds]
    return f"{e.kind} ({', '.join(doubts)})" if doubts else e.kind


def _result(ck: EventCheck | None) -> str:
    if ck is None or ck.passed is None:
        return _DASH
    return "pass" if ck.passed else "fail"


def _fmt(v: float | None, places: int) -> str:
    if v is None or not math.isfinite(v):
        return _DASH
    return f"{v:.{places}f}"


def _opt(v: float | None) -> str:
    return "" if v is None or not math.isfinite(v) else f"{v:g}"


def _num(v: float, step: float) -> str:
    places = max(0, -round_down(math.log10(step))) if step < 1 else 0
    return f"{v:.{places}f}".replace("-0", "0") if abs(v) < step / 2 else f"{v:.{places}f}"


def _step(span: float, ticks: int) -> float:
    """A tick step of 1, 2 or 5 times a power of ten giving about ``ticks`` ticks."""
    if span <= 0:
        return 1.0
    raw = span / ticks
    p = 10 ** math.floor(math.log10(raw))
    return next(m * p for m in (1, 2, 5, 10) if m * p >= raw)


def _text_w(text: str, size: float) -> float:
    from ...draw import text_width

    return text_width(text, size)
