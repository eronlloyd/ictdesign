"""WDM filters: multiplexers, demultiplexers, OADMs and wavelength selective switches.

ITU-T G.671 (11/2025) lists the parameters of each of these (insertion loss, isolation,
passband width, reflectance) but leaves most of their values to the application, so a
``Filter`` takes them from a data sheet. G.671 does set a few limits, and those are here:

* an optical filter's reflectance is at most −40 dB (clause 6.10);
* a 1 × X WWDM mux/demux (channels 50 nm or more apart) loses at most ``1.5·log2 X`` dB per
  channel, with PDL at most ``0.1·(1 + log2 X)`` dB and reflectance at most −40 dB
  (clause 6.19.3).

A signal crossing several filters (the mux, each ROADM it passes, the demux) sees the product
of their passbands, which is narrower than any one of them. Each passband is modeled as a
super-Gaussian of ``order`` n, whose loss at an offset f from the center is
``3.01·(2f / B)^(2n)`` dB for a 3 dB width B: order 1 is a Gaussian, and higher orders are
flatter with steeper edges. This is a planning approximation, not a measured shape.

>>> wss = Filter("wss", 6.0, passband_ghz=40.0, order=3)
>>> round(cascade_passband_ghz([wss] * 8), 1)
28.3
>>> cascade_loss_db([Filter("mux", 5.0), wss, wss, Filter("demux", 5.5)])
22.5
>>> w = wwdm(2)
>>> w.insertion_loss_db, round(w.pdl_db, 2)
(1.5, 0.2)
>>> round(crosstalk_db(Filter("demux", 5.0, adjacent_isolation_db=25,
...                           nonadjacent_isolation_db=30), channels=40), 1)
-13.6
"""

import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import at_least, fmt

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


_FILTER_REFLECTANCE_DB = -40.0  # G.671 clause 6.10: maximum, for an optical filter
KINDS = ("mux", "demux", "oadm", "wss", "filter")
_DB_AT_EDGE = 10 * math.log10(2)  # the loss, 3.01 dB, at the edge of a 3 dB passband


class FilterError(ICTDesignError):
    """A filter, or a chain of them, that cannot be worked out."""


@dataclass(frozen=True, slots=True)
class Filter:
    """One pass through a WDM filter. ``insertion_loss_db`` is its loss per channel, at its
    worst over the passband; ``passband_ghz`` its 3 dB passband width; ``order`` the
    super-Gaussian order of its shape (1 to 10); isolations are to adjacent and non-adjacent
    channels, as a demux or drop port gives them."""

    kind: str
    insertion_loss_db: float
    passband_ghz: float | None = None
    order: float = 2.0
    adjacent_isolation_db: float | None = None
    nonadjacent_isolation_db: float | None = None
    reflectance_db: float = _FILTER_REFLECTANCE_DB
    pdl_db: float | None = None
    name: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise FilterError(f"A filter's kind is one of {', '.join(KINDS)}, not {self.kind!r}.")
        if self.insertion_loss_db < 0:
            raise FilterError("A filter's insertion loss cannot be negative.")
        if self.passband_ghz is not None and self.passband_ghz <= 0:
            raise FilterError("A passband width must be positive.")
        if not 1 <= self.order <= 10:
            raise FilterError(f"A filter order of {self.order:g} is outside 1 to 10.")
        if self.reflectance_db >= 0:
            raise FilterError("Reflectance is given as a negative number of dB.")

    def loss_at_db(self, offset_ghz: float) -> float:
        """The extra loss, beyond the insertion loss, at ``offset_ghz`` from the center."""
        if self.passband_ghz is None:
            return 0.0
        return _DB_AT_EDGE * (2 * abs(offset_ghz) / self.passband_ghz) ** (2 * self.order)


def cascade_loss_db(filters: Iterable[Filter]) -> float:
    """The insertion loss of a chain of filter passes, in dB.

    Parameters
    ----------
    filters
        The filter passes, in order.

    Returns
    -------
    float
        The insertion loss, in dB.
    """
    return round(sum(f.insertion_loss_db for f in filters), 6)


def cascade_passband_ghz(filters: Iterable[Filter], drop_db: float = _DB_AT_EDGE) -> float:
    """The width over which a chain of filters together lose no more than ``drop_db`` beyond
    their insertion loss (by default 3 dB). Filters with no passband width are left out.

    Parameters
    ----------
    filters
        The filter passes, in order.
    drop_db
        The extra loss that bounds the width.

    Returns
    -------
    float
        The width, in GHz.
    """
    shaped = [f for f in filters if f.passband_ghz is not None]
    if not shaped:
        raise FilterError("None of these filters has a passband width.")
    if drop_db <= 0:
        raise FilterError("The drop must be positive.")

    def drop(half_ghz: float) -> float:
        return sum(f.loss_at_db(half_ghz) for f in shaped)

    lo, hi = 0.0, max(f.passband_ghz for f in shaped if f.passband_ghz is not None)
    while drop(hi) < drop_db:
        hi *= 2
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if drop(mid) < drop_db else (lo, mid)
    return 2 * lo


@dataclass(frozen=True, slots=True)
class PassbandCheck:
    """A chain of filters' 3 dB passband against a signal's width, and the margin left."""

    passband_ghz: float  # the chain's 3 dB width
    signal_ghz: float
    margin_ghz: float  # passband less signal width

    @property
    def passes(self) -> bool:
        return at_least(self.margin_ghz, 0.0)


def check_passband(filters: Iterable[Filter], signal_ghz: float) -> PassbandCheck:
    """Whether a chain of filters leaves a 3 dB passband at least as wide as a signal (for a
    coherent signal, about its symbol rate in GBd times one plus its roll-off).

    Parameters
    ----------
    filters
        The filter passes, in order.
    signal_ghz
        The signal's width.

    Returns
    -------
    PassbandCheck
        The result.
    """
    if signal_ghz <= 0:
        raise FilterError("A signal width must be positive.")
    width = cascade_passband_ghz(filters)
    return PassbandCheck(width, signal_ghz, width - signal_ghz)


@keywords("adjacent")
def crosstalk_db(demux: Filter, channels: int, *, adjacent: int = 2) -> float:
    """The total crosstalk into one dropped channel from all the others, relative to it, when
    all arrive at equal power: ``adjacent`` channels at the adjacent isolation and the rest at
    the non-adjacent isolation (the adjacent figure, when that is the only one given).

    Parameters
    ----------
    demux
        The demux.
    channels
        The channels arriving.
    adjacent
        How many of them are adjacent to the one dropped.

    Returns
    -------
    float
        The crosstalk, in dB.
    """
    if demux.adjacent_isolation_db is None:
        raise FilterError("This filter has no adjacent-channel isolation.")
    if channels < 1:
        raise FilterError("Give at least one channel.")
    others = channels - 1
    near = min(adjacent, others)
    far = others - near
    far_iso = demux.nonadjacent_isolation_db or demux.adjacent_isolation_db
    total = near * 10 ** (-demux.adjacent_isolation_db / 10) + far * 10 ** (-far_iso / 10)
    return -math.inf if total == 0 else 10 * math.log10(total)


def wwdm(outputs: int) -> Filter:
    """The G.671 clause 6.19.3 limits for a 1 × ``outputs`` WWDM mux/demux (such as a
    1310/1550 nm coupler): maximum insertion loss, PDL and reflectance.

    Parameters
    ----------
    outputs
        The outputs.

    Returns
    -------
    Filter
        The limits as a filter.
    """
    if outputs < 2:
        raise FilterError("A WWDM mux/demux has at least two channels.")
    log2x = math.log2(outputs)
    return Filter("mux", round(1.5 * log2x, 6), pdl_db=0.1 * (1 + log2x),
                  name=f"WWDM 1x{outputs} (G.671 limits)")  # fmt: skip


# --- drawing --------------------------------------------------------------------------------


def passband_drawing(
    filters: Iterable[Filter],
    signal_ghz: float | None = None,
    *,
    width_mm: float = 150.0,
    height_mm: float = 70.0,
    floor_db: float = 12.0,
    title: str = "",
) -> "Drawing":
    """The passband of a chain of filters as a chart, in mm: the extra loss across the
    channel, from its center out, of one pass through the narrowest filter (dashed) and of
    the whole chain, with the 3 dB line and the chain's 3 dB width marked. With
    ``signal_ghz``, the signal's width is shaded behind them, and the chain is drawn red when
    it is narrower than the signal (``check_passband``). Losses beyond ``floor_db`` are cut
    off at the bottom of the chart.

    Parameters
    ----------
    filters
        The filter passes, in order.
    signal_ghz
        The signal's width, to shade.
    width_mm
        The chart's width.
    height_mm
        The chart's height.
    floor_db
        The most extra loss shown.
    title
        The title.

    Returns
    -------
    Drawing
        The chart.

    Examples
    --------
    >>> wss = Filter("wss", 6.0, passband_ghz=75.0, order=3)
    >>> d = passband_drawing([wss] * 6, signal_ghz=60)
    >>> d.desc
    '6 passes: 55.6 GHz wide at 3 dB, 4.4 GHz narrower than the 60 GHz signal.'
    """
    from ..draw import INK, MUTED, Drawing, Line, Polyline, Rect, Style, Text
    from ..draw.text import text_width

    shaped = [f for f in filters if f.passband_ghz is not None]
    width = cascade_passband_ghz(shaped)  # raises when no filter has a shape
    narrowest = min(shaped, key=lambda f: f.passband_ghz or 0.0)
    fit = check_passband(shaped, signal_ghz) if signal_ghz is not None else None
    blue, red = "#257de0", "#ec4647"  # draw.chart.PALETTE's first and last hues
    color = red if fit is not None and not fit.passes else blue
    styles = {
        "grid": Style(stroke="#dedcd6", width=0.15),
        "axis": Style(stroke=INK, width=0.3),
        "edge": Style(stroke=MUTED, width=0.2),
        "signal": Style(fill="#efeee9", stroke=None),
        "one": Style(stroke=MUTED, width=0.4, linetype="DASHED"),
        "chain": Style(stroke=color, width=0.6),
        "mark": Style(stroke=color, width=0.3),
        "label": Style(color=INK),
        "muted": Style(color=MUTED),
        "verdict": Style(color=color),
    }
    passes = len(shaped)
    summary = f"{passes} pass{'es' if passes != 1 else ''}: {fmt(width, 'width_ghz')} wide at 3 dB"
    if fit is not None:
        gap = abs(fit.margin_ghz)
        side = "wider" if fit.passes else "narrower"
        summary += f", {fmt(gap, 'width_ghz')} {side} than the {signal_ghz:g} GHz signal"
    head = title or f"Passband of {passes} filter pass{'es' if passes != 1 else ''}"
    d = Drawing(units="mm", stroke=0.3, font=2.4, title=head, desc=summary + ".",
                styles=styles)  # fmt: skip
    left, top = 12.0, 12.0
    half = 0.75 * (narrowest.passband_ghz or width)  # the span either side of the center
    if signal_ghz is not None:
        half = max(half, 0.75 * signal_ghz)
    half = math.ceil(half / 12.5) * 12.5
    floor_db = math.ceil(floor_db / 3) * 3

    def x_at(ghz: float) -> float:
        return left + (ghz + half) / (2 * half) * width_mm

    def y_at(db: float) -> float:
        return top + min(db, floor_db) / floor_db * height_mm

    d.add(Text(left, 2.0, head, 3.0, anchor="start", style="label"))
    d.add(Text(left, 6.2, summary + ".", 2.4, anchor="start", style="verdict"))
    if signal_ghz is not None:
        s0, s1 = x_at(-signal_ghz / 2), x_at(signal_ghz / 2)
        d.add(Rect(s0, top, s1 - s0, height_mm, style="signal",
                   title=f"The signal, {signal_ghz:g} GHz"))  # fmt: skip
        d.add(Text((s0 + s1) / 2, top + height_mm - 2.5, f"signal {signal_ghz:g} GHz", 2.2,
                   style="muted"))  # fmt: skip
    for db in range(0, int(floor_db) + 1, 3):
        d.add(Line(left, y_at(db), left + width_mm, y_at(db), style="grid"))
        d.add(Text(left - 1.5, y_at(db), f"{-db}" if db else "0", 2.2, anchor="end",
                   style="muted"))  # fmt: skip
    step = 25.0 if half > 50 else 12.5
    for k in range(-int(half // step), int(half // step) + 1):
        ghz = k * step
        d.add(Line(x_at(ghz), top + height_mm, x_at(ghz), top + height_mm + 1.2, style="axis"))
        d.add(Text(x_at(ghz), top + height_mm + 3.2, f"{ghz:+g}" if ghz else "0", 2.2,
                   style="muted"))  # fmt: skip
    d.add(Line(left, top + height_mm, left + width_mm, top + height_mm, style="axis"))
    d.add(Text(left + width_mm / 2, top + height_mm + 7.0, "Offset from the channel center (GHz)",
               2.4, style="muted"))  # fmt: skip
    d.add(Text(left - 1.5, top - 3.0, "dB", 2.2, anchor="end", style="muted"))

    samples = [-half + i * (2 * half) / 240 for i in range(241)]
    one = _above(samples, narrowest.loss_at_db, floor_db, x_at, y_at)
    chain = _above(samples, lambda f: sum(g.loss_at_db(f) for g in shaped), floor_db, x_at, y_at)
    d.add(Polyline(tuple(one), style="one", title=f"One pass, {narrowest.passband_ghz:g} GHz"))
    d.add(Polyline(tuple(chain), style="chain", title=summary))
    # The 3 dB line, and the chain's width across it.
    y3 = y_at(_DB_AT_EDGE)
    d.add(Line(left, y3, left + width_mm, y3, style="edge"))
    d.add(Text(left + width_mm + 1.0, y3, "3 dB", 2.2, anchor="start", style="muted"))
    w0, w1 = x_at(-width / 2), x_at(width / 2)
    d.add(Line(w0, y3, w0, top - 1.0, style="mark"), Line(w1, y3, w1, top - 1.0, style="mark"))
    d.add(Line(w0, top + 1.0, w1, top + 1.0, style="mark", arrow="both"))
    d.add(Text((w0 + w1) / 2, top + 3.2, fmt(width, "width_ghz"), 2.4, style="verdict"))
    # The legend, above the chart at the right, clear of the curves.
    one_name = f"one pass, {narrowest.passband_ghz:g} GHz"
    lx = left + width_mm - text_width(one_name, 2.2) - 10.0
    d.add(Line(lx, 1.6, lx + 7, 1.6, style="chain"),
          Text(lx + 9, 1.6, f"all {passes} passes", 2.2, anchor="start", style="label"),
          Line(lx, 5.6, lx + 7, 5.6, style="one"),
          Text(lx + 9, 5.6, one_name, 2.2, anchor="start", style="label"))  # fmt: skip
    return d.fit(3)


def _above(samples, loss, floor_db: float, x_at, y_at) -> tuple[tuple[float, float], ...]:
    """A curve's points down to ``floor_db`` and no further: the samples whose loss is above
    the floor, ended where the curve crosses it."""
    pts = []
    for a, b in itertools.pairwise(samples):
        la, lb = loss(a), loss(b)
        if la <= floor_db:
            pts.append((x_at(a), y_at(la)))
        if (la <= floor_db) != (lb <= floor_db):  # crossing the floor: end on it
            t = (floor_db - la) / (lb - la)
            pts.append((x_at(a + t * (b - a)), y_at(floor_db)))
    if samples and loss(samples[-1]) <= floor_db:
        pts.append((x_at(samples[-1]), y_at(loss(samples[-1]))))
    return tuple(pts)
