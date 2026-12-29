"""Adversary path analysis: whether a response force can interrupt an adversary on a path
before the target is reached, the way the EASI model (Estimate of Adversary Sequence
Interruption) estimates it, the critical detection point, and the most vulnerable path through
the layers of a site.

A path is a list of ``Element``s an adversary crosses in turn: each with the probability it
detects them (``detect_probability``), the delay it costs them (``delay_s``, with a standard
deviation that defaults to 30 % of it, the EASI convention), and where along it detection
happens: at the beginning (``"B"``), the middle (``"M"``) or the end (``"E"``). The
``Response`` is the time from alarm to the force arriving, and the chance the alarm reaches
them:

>>> path = [
...     Element("Fence", "Climb fence", detect_probability=0.5, delay_s=10, at="B"),
...     Element("Building", "Force door", detect_probability=0.9, delay_s=90, at="M"),
...     Element("Vault", "Cut vault door", detect_probability=0.9, delay_s=240, at="B"),
...     Element("Target", "Remove asset", detect_probability=0.0, delay_s=60),
... ]
>>> r = interruption(path, Response(180, sd_s=60, communicate_probability=0.95))
>>> round(r.interrupt_probability, 3)
0.916
>>> r.critical
'Cut vault door'

``interrupt_probability`` adds, for each element, the chance detection first happens there,
times the chance the alarm gets through, times the chance the force arrives before the delay
left after that point runs out (both times taken as normal). The critical detection point is
the last element where detection still leaves more delay, on average, than the response
takes: detection after it comes too late.

``most_vulnerable`` tries every way through a site's layers (one element from each) and gives
the path with the lowest chance of interruption, the one to harden first:

>>> layers = [
...     [Element("Fence", "Climb fence", detect_probability=0.5, delay_s=10, at="B"),
...      Element("Fence", "Drive through gate", detect_probability=0.3, delay_s=5, at="B")],
...     [Element("Building", "Force door", detect_probability=0.9, delay_s=90, at="M"),
...      Element("Building", "Break window", detect_probability=0.4, delay_s=30, at="M")],
...     [Element("Target", "Remove asset", detect_probability=0.0, delay_s=60)],
... ]
>>> worst = most_vulnerable(layers, Response(180, sd_s=60))
>>> [e.name for e in worst.path], round(worst.interrupt_probability, 3)
(['Drive through gate', 'Break window', 'Remove asset'], 0.04)

``path_sheet`` draws a path as a timely detection chart (the elements as bars of delay in
turn, each detection point marked, and the response time back from the end) over a table of
the analysis. The probabilities and times are the designer's estimates for the site: this
module adds them up, it holds no default values for any barrier or sensor.
"""

import itertools
import math
from collections.abc import Iterable, Sequence
from dataclasses import KW_ONLY, dataclass, field

from ..draw import Drawing
from ..draw.drawing import standard_layers
from ..draw.shapes import Line, Polygon, Rect, Text
from ..draw.sheets import Column, Table
from .doors import DoorError

__all__ = [
    "SD_FRACTION",
    "Element",
    "Response",
    "Step",
    "Result",
    "interruption",
    "most_vulnerable",
    "path_sheet",
]

SD_FRACTION = 0.3  # the EASI convention: a delay's standard deviation is 30 % of its mean
_AT = {"B": 1.0, "M": 0.5, "E": 0.0}  # the share of an element's delay left after detection


@dataclass(frozen=True, slots=True)
class Element:
    """One step of a path through a ``layer``: its ``detect_probability``, ``delay_s`` (and its
    standard deviation ``delay_sd_s``, 30 % of it when not given) and where detection happens
    along it: ``at`` the beginning ``"B"``, middle ``"M"`` or end ``"E"``."""

    layer: str
    name: str
    _: KW_ONLY
    detect_probability: float
    delay_s: float
    at: str = "E"
    delay_sd_s: float | None = None

    def __post_init__(self):
        if not 0 <= self.detect_probability <= 1:
            raise DoorError(f"{self.name}: detect_probability is between 0 and 1.")
        if self.delay_s < 0:
            raise DoorError(f"{self.name}: a delay can't be negative.")
        if self.at not in _AT:
            raise DoorError(f"{self.name}: detection is at 'B', 'M' or 'E', not {self.at!r}.")

    @property
    def sd_s(self) -> float:
        return self.delay_sd_s if self.delay_sd_s is not None else SD_FRACTION * self.delay_s


@dataclass(frozen=True, slots=True)
class Response:
    """The response force: ``time_s`` from alarm to arrival, its standard deviation ``sd_s``
    (30 % of it when not given) and ``communicate_probability``, the chance the alarm reaches
    them."""

    time_s: float
    _: KW_ONLY
    sd_s: float | None = None
    communicate_probability: float = 1.0

    @property
    def sd(self) -> float:
        return self.sd_s if self.sd_s is not None else SD_FRACTION * self.time_s


@dataclass(frozen=True, slots=True)
class Step:
    """One element's share of the analysis: the chance detection first happens there
    (``first_probability``), the mean delay left after it (``remaining_s``), the chance the
    response arrives in that time (``in_time_probability``) and what it adds to the chance of
    interruption (``interrupt_probability``)."""

    element: Element
    first_probability: float
    remaining_s: float
    in_time_probability: float
    interrupt_probability: float


@dataclass(frozen=True, slots=True)
class Result:
    """A path's ``interrupt_probability``, its ``steps`` and its ``critical`` detection point
    (the name of the last element where detection is still timely, or empty when none is)."""

    path: tuple[Element, ...]
    response: Response
    interrupt_probability: float
    steps: tuple[Step, ...] = field(default_factory=tuple)
    critical: str = ""


def _phi(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def interruption(path: Iterable[Element], response: Response) -> Result:
    """The chance ``response`` interrupts an adversary on ``path`` (a list of elements in the
    order crossed), the EASI way."""
    path = tuple(path)
    steps: list[Step] = []
    missed = 1.0  # the chance nothing has detected them yet
    total = 0.0
    critical = ""
    for i, e in enumerate(path):
        share = _AT[e.at]
        after = path[i + 1 :]
        mean = share * e.delay_s + sum(a.delay_s for a in after)
        var = (share * e.sd_s) ** 2 + sum(a.sd_s**2 for a in after)
        spread = math.sqrt(var + response.sd**2)
        if spread > 0:
            in_time = _phi((mean - response.time_s) / spread)
        else:
            in_time = 1.0 if mean > response.time_s else 0.0
        first = e.detect_probability * missed
        part = first * response.communicate_probability * in_time
        steps.append(Step(e, first, mean, in_time, part))
        total += part
        missed *= 1 - e.detect_probability
        if e.detect_probability > 0 and mean > response.time_s:
            critical = e.name
    return Result(path, response, total, tuple(steps), critical)


def most_vulnerable(layers: Sequence[Sequence[Element]], response: Response) -> Result:
    """The path through ``layers`` (each a list of the elements an adversary may choose there,
    in the order crossed) with the lowest chance of interruption."""
    if not layers or any(not layer for layer in layers):
        raise DoorError("Every layer needs at least one element.")
    best: Result | None = None
    for path in itertools.product(*layers):
        r = interruption(path, response)
        if best is None or r.interrupt_probability < best.interrupt_probability:
            best = r
    assert best is not None
    return best


INK, PAPER, _DELAY, _LATE, _ALARM = "#1a1a1a", "#ffffff", "#cbd5e0", "#c53030", "#2b6cb0"
_STEP_COLUMNS = [
    Column("Layer", 24, key="layer"),
    Column("Element", 38, key="name"),
    Column("P(D)", 13, "end", key="p", format=".2f"),
    Column("At", 8, "middle", key="at"),
    Column("Delay", 15, "end", unit="s", key="delay", format=".0f"),
    Column("Left", 14, "end", unit="s", key="left", format=".0f"),
    Column("In time", 17, "end", key="in_time", format=".2f"),
    Column("P(I) adds", 20, "end", key="adds", format=".3f"),
]


def path_sheet(result: Result, *, title: str = "Adversary path", width_mm: float = 150.0,
               size: float = 2.5) -> Drawing:  # fmt: skip
    """A path's analysis on paper (mm): a timely detection chart over a table of each step.
    The chart lays the elements' delays end to end, marks each detection point (a triangle,
    blue when timely) and draws the response time back from the end of the path: detection to
    the right of that line comes too late."""
    d = Drawing(units="mm", title=title, layers=standard_layers("checks", "notes", "labels"))
    path = result.path
    total = sum(e.delay_s for e in path) or 1.0
    k = width_mm / total
    bar_y, bar_h = 14.0, 8.0
    x = 0.0
    for e, step in zip(path, result.steps, strict=True):
        w = e.delay_s * k
        d.add(Rect(x, bar_y, w, bar_h, fill=_DELAY, stroke=INK, width=0.25, layer="notes"))
        d.add(Text(x + w / 2, bar_y + bar_h + size * 1.2, e.name, size * 0.8, anchor="middle",
                   layer="labels", rotate=-30 if w < size * 6 else 0.0))  # fmt: skip
        if e.detect_probability > 0:
            px = x + w * (1 - _AT[e.at])
            color = _ALARM if step.remaining_s > result.response.time_s else _LATE
            d.add(Polygon(((px, bar_y), (px - 1.6, bar_y - 3), (px + 1.6, bar_y - 3)),
                          fill=color, stroke="", layer="checks"))  # fmt: skip
            d.add(Text(px, bar_y - 4.5, f"{e.detect_probability:.2f}", size * 0.7, layer="labels"))
        x += w
    rx = width_mm - result.response.time_s * k
    if rx >= 0:
        d.add(Line(rx, bar_y - 8, rx, bar_y + bar_h + 2, stroke=_LATE, width=0.4, dash=True,
                   layer="labels"))  # fmt: skip
        d.add(Text(rx, bar_y - 9.5, f"Response {result.response.time_s:g} s before the end",
                   size * 0.75, color=_LATE, anchor="end" if rx > width_mm / 2 else "start",
                   layer="labels"))  # fmt: skip
    d.add(Text(0, 2, title.upper(), size * 1.25, anchor="start", layer="labels"))
    records = [{"layer": s.element.layer, "name": s.element.name, "p": s.element.detect_probability,
                "at": s.element.at if s.element.detect_probability > 0 else "",
                "delay": s.element.delay_s, "left": s.remaining_s, "in_time": s.in_time_probability,
                "adds": s.interrupt_probability} for s in result.steps]  # fmt: skip
    cdp = result.critical or "none; no detection is timely"
    notes = [
        f"P(interruption) {result.interrupt_probability:.3f}, with P(communication) "
        f"{result.response.communicate_probability:g}.",
        f"Critical detection point: {cdp}.",
        "Estimates for the site: validate against its own performance testing.",
    ]
    table = Table.from_records("Path analysis", _STEP_COLUMNS, records, size=size, notes=notes)
    d.add(*table.draw(0, bar_y + bar_h + size * 6))
    return d.fit(5)
