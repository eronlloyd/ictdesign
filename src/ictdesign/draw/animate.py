"""Animated drawings: parts that appear, lines that draw themselves, light along a fiber.

A ``Timeline`` takes a finished ``Drawing`` and says when each of its parts comes in, moves,
changes state or goes. The drawing itself is what the animation ends on, so nothing is drawn
twice, and one timeline gives every output:

* ``Timeline.svg`` writes one SVG file that plays by itself, with CSS and no script, wherever it
  is shown as an image. It stays sharp at any size, its text stays text, and a viewer that
  prefers reduced motion sees the finished drawing, still.
* ``Timeline.at`` gives the drawing as it is at a moment, for any output (a PNG, a PDF page).
* ``draw.movie`` makes GIF, animated PNG and WebP images and MP4 video of the same timeline.

Steps follow one another: each starts when the one before it ends, unless ``at_s`` says when. A
step picks its parts by ``Meta`` id (``"rack-*"`` takes them all), ``kind``, ``style`` or
``layer``, and ``each_s`` starts them one after another in the order they are drawn.

Some steps lead the eye and leave the drawing as it was: ``point_at`` draws an arrow to a part,
``ring`` a line around it, ``label`` names it, ``spotlight`` dims the rest, ``pulse`` makes it
blink and ``caption`` says what is happening. They go when their ``stay_s`` is over. A callout
goes wherever its part goes, and ``tour`` carries a part along a path with a note at each stop.

>>> from ictdesign.draw import Drawing, Line, Meta, Rect
>>> d = Drawing(view=(0, 0, 60, 20))
>>> _ = d.add(Rect(2, 5, 10, 10, meta=Meta("a")), Rect(48, 5, 10, 10, meta=Meta("b")),
...           Line(12, 10, 48, 10, stroke="#2a78d6", meta=Meta("cord")))
>>> story = Timeline(d).show("a", "b", for_s=0.5).draw_in("cord", for_s=1)
>>> story.end_s
1.5
>>> round(story.at(1.0).items[-1].x2)  # the cord, half drawn
30
>>> b"@keyframes" in story.svg()
True
"""

from __future__ import annotations

import bisect
import itertools
import math
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import partial
from typing import Any

from ..errors import ICTDesignError
from ..geometry.plan import line_length, point_along
from ..precision import EPS
from . import _callouts
from .drawing import SEP, STATE_SEP, Drawing, arc_points, bezier, shape_bounds
from .lower import leaves, lower_items
from .shapes import Arc, Circle, Component, Curve, Group, Line, Meta, Polyline, Style, Text, Use
from .states import ANIMATION_S
from .styles import StyleSheet, apply_style
from .svg import _file, _Motion, _with_style, _write, font_css
from .transform import IDENTITY, Transform, translate

__all__ = ["EASES", "Timeline", "TimelineError", "ease"]

Point = tuple[float, float]
Path = tuple[int, ...]  # a part's place: its index in the drawing, then in each group it is in

# How a step's speed changes on its way, as CSS names them: a cubic Bezier's two control points.
EASES: dict[str, tuple[float, float, float, float]] = {
    "linear": (0.0, 0.0, 1.0, 1.0),
    "ease-in": (0.42, 0.0, 1.0, 1.0),
    "ease-out": (0.0, 0.0, 0.58, 1.0),
    "ease-in-out": (0.42, 0.0, 0.58, 1.0),
}
_LINES = (Line, Polyline, Curve, Arc)
CALLOUT = "#c2410c"  # an arrow's color unless a step gives one: dark orange, 5:1 on white
_SHOT = Meta(kind="camera")  # so a page can find what the camera moves: the group inside
_GONE_S = 0.3  # how long a callout takes to fade away


class TimelineError(ICTDesignError):
    """A step that can't be animated: no part matches, a time isn't positive, or two steps move
    one part in different ways at once."""


def ease(name: str, share: float) -> float:
    """How far along a step is after ``share`` of its time, both from 0 to 1.

    Parameters
    ----------
    name
        One of ``EASES``.
    share
        The share of the step's time that has passed.

    Returns
    -------
    float
        The share of its way.

    Raises
    ------
    TimelineError
        If there is no such ease.

    Examples
    --------
    >>> [round(ease("ease-in-out", s), 2) for s in (0, 0.25, 0.5, 0.75, 1)]
    [0.0, 0.13, 0.5, 0.87, 1.0]
    """
    if name not in EASES:
        raise TimelineError(f"Unknown ease {name!r}; use one of {', '.join(EASES)}.")
    s = min(max(float(share), 0.0), 1.0)
    if name == "linear" or s in (0.0, 1.0):
        return s
    x1, y1, x2, y2 = EASES[name]
    lo, hi = 0.0, 1.0
    for _ in range(50):  # the curve's own parameter where it has come this far in time
        mid = (lo + hi) / 2
        if 3 * (1 - mid) ** 2 * mid * x1 + 3 * (1 - mid) * mid**2 * x2 + mid**3 < s:
            lo = mid
        else:
            hi = mid
    u = (lo + hi) / 2
    return 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u**2 * y2 + u**3


@dataclass
class _Track:
    """One property of a part over time: its value at each key, and the ease on the way to the
    next. Two keys at one time are a jump."""

    first: Any
    keys: list[tuple[float, Any, str]] = field(default_factory=list)
    steps: bool = False  # it only jumps, as a state does

    @property
    def last(self) -> Any:
        return self.keys[-1][1] if self.keys else self.first

    def add(self, what: str, start: float, keys: Iterable[tuple[float, Any, str]]) -> None:
        if self.keys and start < self.keys[-1][0]:
            raise TimelineError(
                f"{what} at {start:g} s starts before the step before it on the same part ends, "
                f"at {self.keys[-1][0]:g} s; start it later, or pick other parts."
            )
        self.keys += keys

    def at(self, t: float) -> Any:
        i = bisect.bisect_right(self.keys, t, key=lambda k: k[0])
        if not i:
            return self.first
        t0, v0, how = self.keys[i - 1]
        if i == len(self.keys):
            return v0
        t1, v1, _ = self.keys[i]
        if v0 == v1 or self.steps:
            return v0
        k = ease(how, (t - t0) / (t1 - t0))
        if isinstance(v0, tuple):
            return tuple(a + (b - a) * k for a, b in zip(v0, v1, strict=True))
        return v0 + (v1 - v0) * k


@dataclass
class _Flow:
    """A dash that runs along a part's lines, over them."""

    color: str | None
    width: float | None
    share: float
    shown: _Track
    head: _Track  # where the dash's front is: 0 at the line's start, 1 + share when it is gone


@dataclass
class _Part:
    """What a timeline does to one part."""

    opacity: _Track | None = None
    offset: _Track | None = None
    drawn: _Track | None = None
    back: bool = False  # drawn in from the end of its lines
    state: _Track | None = None  # (state, label)
    light: _Track | None = None  # dimmed by a spotlight, or blinking
    follows: Path = ()  # the part that this callout moves with
    flows: list[_Flow] = field(default_factory=list)
    looks: list[_Look] = field(default_factory=list)  # one after another; none is its own look


@dataclass
class _Look:
    """A shape as a style sheet draws it, from ``start_s``, when it fades in over the look it had
    until it is ``there_s``."""

    start_s: float
    there_s: float
    shapes: tuple[Any, ...]


@dataclass
class _Ties:
    """What a drawing says belongs together, by each part's place in it."""

    owner: dict[Path, Path] = field(default_factory=dict)  # a port's device
    owned: dict[Path, list[Path]] = field(default_factory=dict)  # a device's ports and name
    joins: dict[Path, list[Path]] = field(default_factory=dict)  # a cord's ports

    @classmethod
    def of(cls, items: Sequence[Any]) -> _Ties:
        """Those among some items (``Meta.part_of`` and ``Meta.joins``)."""
        out, lines = cls(), list[tuple[Path, tuple[str, ...]]]()
        known: dict[str, Path] = {}

        def visit(items: Sequence[Any], path: Path) -> None:
            beside = {meta.id: (*path, i) for i, it in enumerate(items)
                      if (meta := getattr(it, "meta", None)) and meta.id}  # fmt: skip
            known.update({k: v for k, v in beside.items() if k not in known})
            for i, it in enumerate(items):
                here, meta = (*path, i), getattr(it, "meta", None)
                if meta is not None and (by := beside.get(meta.part_of)) and by != here:
                    out.owner[here] = by
                    out.owned.setdefault(by, []).append(here)
                if meta is not None and meta.joins:
                    lines.append((here, meta.joins))
                if isinstance(it, Group):
                    visit(it.items, here)

        visit(items, ())
        out.joins = {line: [known[e] for e in ends if e in known] for line, ends in lines}
        return out


class Timeline:
    """When each part of a drawing comes in, moves, changes and goes.

    Every step returns the timeline, so steps chain. A step takes the ids of its parts
    (``Meta.id``), where ``*`` stands for any characters, or picks them by ``kind``
    (``Meta.kind``), ``style`` or ``layer`` (with its sublayers), which take ``*`` too; given
    more than one, a part must match them all. All steps share:

    * ``at_s``: when it starts, in seconds. Without it, when the step added before it ends.
    * ``for_s``: how long it takes for each part.
    * ``each_s``: how long after one part the next one starts; 0 is all together.
    * ``ease``: how its speed changes on the way, one of ``EASES``.

    A part that a step brings in (``show``, ``draw_in``, ``slide_in``) is hidden until then.
    Parts no step names are there throughout.

    What is drawn for a part comes, moves and goes with it (``Meta.part_of``): a device's ports
    and its name. A cord is there while all that it joins (``Meta.joins``) is in its place, and
    fades while one of them moves. A step that shows, draws in or hides one of these itself
    decides for it instead.

    ``point_at``, ``ring``, ``label`` and ``caption`` add callouts of their own to the drawing,
    on the layer ``"callouts"``. They take ``stay_s``, how long a callout stays once it is
    there; the next step starts when it has gone. With ``stay_s=None`` it stays to the end and
    the next step starts as soon as it is there, and ``name`` gives it an id, so that ``hide``
    can take it away.

    ``zoom`` moves the camera, and it stays there until the next one. Callouts that come while it
    is close are drawn to suit what it shows, and a ``caption`` stays where it is on the screen.

    Parameters
    ----------
    drawing
        The finished drawing. The timeline keeps a copy, so add its parts first.
    hold_s
        How long the finished drawing stays before the animation starts again.

    Raises
    ------
    TimelineError
        If ``hold_s`` is negative.
    """

    def __init__(self, drawing: Drawing, *, hold_s: float = 2.0) -> None:
        if hold_s < 0:
            raise TimelineError(f"hold_s can't be negative, not {hold_s:g}.")
        self.drawing = replace(drawing, items=list(drawing.items))
        self.hold_s = float(hold_s)
        self._cursor = 0.0  # where the next step starts
        self._end = 0.0
        self._parts: dict[Path, _Part] = {}
        self._own = len(self.drawing.items)  # the drawing's own parts; callouts come after them
        self._camera: _Track | None = None  # (dx, dy, scale), of the drawing in the frame
        self._frame = self.drawing.view  # where the camera shows it
        self._still: set[int] = set()  # the items that the camera doesn't move
        self._known: _Ties | None = None  # what belongs to what, once it is asked for
        self._sheets = 0  # how many style sheets it has put on, for the names of their styles

    @property
    def end_s(self) -> float:
        """When the last step ends."""
        return self._end

    @property
    def duration_s(self) -> float:
        """How long one run takes, with the hold at its end."""
        return self._end + self.hold_s

    # --- steps ---------------------------------------------------------------------------------

    def show(self, *ids: str, kind: str = "", style: str = "", layer: str = "",
             at_s: float | None = None, for_s: float = 0.4, each_s: float = 0.0,
             ease: str = "ease-in-out") -> Timeline:  # fmt: skip
        """Parts fade in; with ``for_s=0`` they appear at once.

        Parameters
        ----------
        *ids
            The parts, by id.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it takes for each part.
        each_s
            How long after one part the next starts.
        ease
            How its speed changes on the way.

        Returns
        -------
        Timeline
            This timeline.
        """
        for part, t0, t1 in self._steps(ids, kind, style, layer, at_s, for_s, each_s, ease):
            self._opacity(part, 0.0).add("show", t0, [(t0, 0.0, ease), (t1, 1.0, "linear")])
        return self

    def hide(self, *ids: str, kind: str = "", style: str = "", layer: str = "",
             at_s: float | None = None, for_s: float = 0.4, each_s: float = 0.0,
             ease: str = "ease-in-out") -> Timeline:  # fmt: skip
        """Parts fade out; with ``for_s=0`` they go at once.

        Parameters
        ----------
        *ids
            The parts, by id.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it takes for each part.
        each_s
            How long after one part the next starts.
        ease
            How its speed changes on the way.

        Returns
        -------
        Timeline
            This timeline.
        """
        for part, t0, t1 in self._steps(ids, kind, style, layer, at_s, for_s, each_s, ease):
            self._opacity(part, 1.0).add("hide", t0, [(t0, 1.0, ease), (t1, 0.0, "linear")])
        return self

    def draw_in(self, *ids: str, kind: str = "", style: str = "", layer: str = "",
                at_s: float | None = None, for_s: float = 1.0, each_s: float = 0.0,
                ease: str = "ease-in-out", reverse: bool = False) -> Timeline:  # fmt: skip
        """Lines draw themselves from their start to their end, as a cable is run: a ``Line``,
        ``Polyline``, ``Curve`` or ``Arc``. An arrowhead comes when its line is done, and
        anything else in the part (a box, a label) fades in meanwhile.

        Parameters
        ----------
        *ids
            The parts, by id.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it takes for each part.
        each_s
            How long after one part the next starts.
        ease
            How its speed changes on the way.
        reverse
            Whether to draw from the lines' ends instead.

        Returns
        -------
        Timeline
            This timeline.
        """
        if for_s <= 0:
            raise TimelineError("draw_in takes some time; use show(for_s=0) to appear at once.")
        for part, t0, t1 in self._steps(ids, kind, style, layer, at_s, for_s, each_s, ease):
            if part.drawn is not None:
                raise TimelineError("A part is drawn in only once.")
            self._enter(part, t0)
            part.drawn, part.back = _Track(0.0), reverse
            part.drawn.add("draw_in", t0, [(t0, 0.0, ease), (t1, 1.0, "linear")])
        return self

    def slide_in(self, *ids: str, dx: float = 0.0, dy: float = 0.0, kind: str = "",
                 style: str = "", layer: str = "", at_s: float | None = None,
                 for_s: float = 0.8, each_s: float = 0.0,
                 ease: str = "ease-in-out") -> Timeline:  # fmt: skip
        """Parts slide to their place, as a module into its cage or a switch into its rack.

        Parameters
        ----------
        *ids
            The parts, by id.
        dx
            How far to the right of its place a part starts, in drawing units.
        dy
            How far below its place it starts.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it takes for each part.
        each_s
            How long after one part the next starts.
        ease
            How its speed changes on the way.

        Returns
        -------
        Timeline
            This timeline.
        """
        away = (float(dx), float(dy))
        for part, t0, t1 in self._steps(ids, kind, style, layer, at_s, for_s, each_s, ease):
            self._enter(part, t0)
            if part.offset is None:
                part.offset = _Track(away)
            part.offset.add("slide_in", t0, [(t0, away, ease), (t1, (0.0, 0.0), "linear")])
        return self

    def travel(self, *ids: str, along: Sequence[Point], kind: str = "", style: str = "",
               layer: str = "", at_s: float | None = None, for_s: float = 2.0,
               each_s: float = 0.0, ease: str = "ease-in-out",
               into_place: bool = False) -> Timeline:  # fmt: skip
        """Parts are carried along a path and stay where it ends: a pulling head through a
        tray, a rack on its way to its place.

        Parameters
        ----------
        *ids
            The parts, by id.
        along
            The path's points, two or more. A part goes as far as the path does from its first
            point, so draw it there; or with ``into_place``, draw it where the path ends.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it takes for each part.
        each_s
            How long after one part the next starts.
        ease
            How its speed changes on the way.
        into_place
            Whether the path ends, not starts, where the part is drawn: it comes in at the
            path's start and ends in its place.

        Returns
        -------
        Timeline
            This timeline.
        """
        points = [(float(x), float(y)) for x, y in along]
        length = line_length(points) if len(points) > 1 else 0.0
        if not length or for_s <= 0:
            raise TimelineError("travel takes a path with some length, and some time.")
        shares = _shares(points, length, ease)
        for part, t0, t1 in self._steps(ids, kind, style, layer, at_s, for_s, each_s, ease):
            if into_place:
                self._bring(part, points, t0)
            if part.offset is None:
                part.offset = _Track((0.0, 0.0))
            x0, y0 = part.offset.last
            keys = []
            for s, way in shares:
                (x, y), _ = point_along(points, way * length)
                spot = (x0 + x - points[0][0], y0 + y - points[0][1])
                keys.append((t0 + s * (t1 - t0), spot, "linear"))
            part.offset.add("travel", t0, keys)
        return self

    def flow(self, *ids: str, kind: str = "", style: str = "", layer: str = "",
             at_s: float | None = None, for_s: float = 3.0, each_s: float = 0.0,
             every_s: float = 1.0, color: str | None = None, width: float | None = None,
             share: float = 0.15, reverse: bool = False) -> Timeline:  # fmt: skip
        """A short dash runs along the parts' lines, over them, again and again: light in a
        fiber, power in a feeder, air in a duct.

        Parameters
        ----------
        *ids
            The parts, by id.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it goes on.
        each_s
            How long after one part the next starts.
        every_s
            How long one dash takes from end to end.
        color
            The dash's color; white by default.
        width
            Its width; by default half its line's.
        share
            Its length, as a share of the line's.
        reverse
            Whether it runs from the lines' ends to their starts.

        Returns
        -------
        Timeline
            This timeline.
        """
        if every_s <= 0 or for_s <= 0 or not 0 < share < 1:
            raise TimelineError("flow takes a for_s and every_s above 0, and a share between "
                                "0 and 1.")  # fmt: skip
        first, last = 0.0, 1.0 + share
        if reverse:
            first, last = last, first
        for part, t0, t1 in self._steps(ids, kind, style, layer, at_s, for_s, each_s, "linear"):
            head, shown = _Track(first), _Track(0.0)
            keys = []
            for n in range(math.ceil(round((t1 - t0) / every_s, 6))):
                a = t0 + n * every_s
                b = min(a + every_s, t1)
                keys += [(a, first, "linear"),
                         (b, first + (last - first) * (b - a) / every_s, "linear")]  # fmt: skip
            head.add("flow", t0, keys)
            shown.add("flow", t0, [(t0, 1.0, "linear"), (t1, 0.0, "linear")])
            shown.keys.insert(1, (t1, 1.0, "linear"))
            part.flows.append(_Flow(color, width, share, shown, head))
        return self

    def set_state(self, *ids: str, state: str, label: str = "", kind: str = "", style: str = "",
                  layer: str = "", at_s: float | None = None,
                  each_s: float = 0.0) -> Timeline:  # fmt: skip
        """Parts change state (``draw.states``): a link light turns green, a door unlocks.

        Parameters
        ----------
        *ids
            The parts, by id.
        state
            The state, whose looks are the styles named ``"<style>:<state>"``.
        label
            The state in words.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it changes; by default when the step before it ends.
        each_s
            How long after one part the next changes.

        Returns
        -------
        Timeline
            This timeline.
        """
        for path, part, t0, _ in self._timed(ids, kind, style, layer, at_s, 0.0, each_s, "linear"):
            it = self._item(path)
            meta = getattr(it, "meta", None)
            if not isinstance(meta, Meta):
                raise TimelineError(f"A {type(it).__name__} has no state.")
            if part.state is None:
                part.state = _Track((meta.state, meta.state_label), steps=True)
            part.state.add("set_state", t0, [(t0, (state, label), "linear")])
        return self

    def wait(self, for_s: float) -> Timeline:
        """Nothing new happens for a while: time to read a label.

        Parameters
        ----------
        for_s
            How long, in seconds.

        Returns
        -------
        Timeline
            This timeline.
        """
        if for_s < 0:
            raise TimelineError(f"for_s can't be negative, not {for_s:g}.")
        self._cursor += for_s
        self._end = max(self._end, self._cursor)
        return self

    # --- callouts ------------------------------------------------------------------------------

    def point_at(self, *ids: str, to: Point | None = None, text: str = "", side: str = "",
                 length: float | None = None, size: float | None = None, color: str = CALLOUT,
                 name: str = "", kind: str = "", style: str = "", layer: str = "",
                 at_s: float | None = None, for_s: float = 0.6, each_s: float = 0.0,
                 stay_s: float | None = 2.0) -> Timeline:  # fmt: skip
        """An arrow draws itself to each part, with words at its tail, stays and goes.

        It points at the part's edge, or half way along a part that is one line, and
        moves with a part that moves. It comes from the side that hides the least of the drawing.

        Parameters
        ----------
        *ids
            The parts, by id.
        to
            A point to aim at instead of a part.
        text
            The words at its tail.
        side
            Which side of the part it comes from: ``"top"``, ``"bottom"``, ``"left"``,
            ``"right"``, or a corner such as ``"top-left"``.
        length
            How long it is, in drawing units.
        size
            The size of its words, in drawing units; the rest follows it. By default it is taken
            from the drawing's size.
        color
            Its color.
        name
            An id for it, so that ``hide`` can name it.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long the arrow takes to draw.
        each_s
            How long after one arrow the next starts.
        stay_s
            How long it stays once it is there; None is to the end.

        Returns
        -------
        Timeline
            This timeline.
        """
        if side and side not in _callouts.SIDES:
            raise TimelineError(f"side is one of {', '.join(_callouts.SIDES)}, not {side!r}.")
        if length is not None and length <= 0:
            raise TimelineError(f"length must be more than 0, not {length:g}.")
        for place, t0, part in self._places(ids, to, kind, style, layer, at_s, each_s):
            ride, seen = self._ride(part, t0, for_s, stay_s), self._seen(t0 + for_s)
            em = self._size(size, seen)
            shapes = _callouts.arrow(seen, place, text, side=side, length=length, size=em,
                                     color=color, **ride)  # fmt: skip
            self._callout(shapes, name, t0, for_s, stay_s, part)
        return self

    def ring(self, *ids: str, shape: str = "", size: float | None = None, color: str = CALLOUT,
             name: str = "", kind: str = "", style: str = "", layer: str = "",
             at_s: float | None = None, for_s: float = 0.6, each_s: float = 0.0,
             stay_s: float | None = 2.0) -> Timeline:  # fmt: skip
        """A line draws itself around each part, stays and goes.

        Parameters
        ----------
        *ids
            The parts, by id.
        shape
            ``"circle"`` or ``"box"``; by default a circle, or a box for a long part.
        size
            The size of a callout's words, in drawing units, which its width and gap follow. By
            default it is taken from the drawing's size.
        color
            Its color.
        name
            An id for it, so that ``hide`` can name it.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long the line takes to draw.
        each_s
            How long after one part the next starts.
        stay_s
            How long it stays once it is there; None is to the end.

        Returns
        -------
        Timeline
            This timeline.
        """
        if shape not in ("", "circle", "box"):
            raise TimelineError(f'shape is "circle" or "box", not {shape!r}.')
        for place, t0, part in self._places(
            ids, None, kind, style, layer, at_s, each_s, whole=True
        ):
            seen = self._seen(t0 + for_s)
            left, top, wide, high = seen.view
            view = (left, top, left + wide, top + high)
            line = _callouts.ring(place, shape, self._size(size, seen), color, view)
            self._callout([line], name, t0, for_s, stay_s, part)
        return self

    def label(self, *ids: str, text: str, spot: Point | None = None, side: str = "",
              size: float | None = None, color: str = CALLOUT, name: str = "", kind: str = "",
              style: str = "", layer: str = "", at_s: float | None = None, for_s: float = 0.5,
              each_s: float = 0.0, stay_s: float | None = 2.0) -> Timeline:  # fmt: skip
        """Words on a leader from a dot on a part, that go wherever the part goes, as a car's
        features are named while it drives.

        Parameters
        ----------
        *ids
            The parts, by id.
        text
            The words.
        spot
            Where on the part the dot is, as a point of the finished drawing. By default the
            part's middle.
        side
            Which way the words are from the dot: ``"top-right"``, ``"top-left"``,
            ``"bottom-right"`` or ``"bottom-left"``; by default where they hide the least of the
            drawing as they come.
        size
            The size of its words, in drawing units; the rest follows it. By default it is taken
            from the drawing's size.
        color
            Its color.
        name
            An id for it, so that ``hide`` can name it.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long the leader takes to draw.
        each_s
            How long after one label the next starts.
        stay_s
            How long it stays once it is there; None is to the end.

        Returns
        -------
        Timeline
            This timeline.
        """
        if side and side not in _callouts.CORNERS:
            raise TimelineError(f"side is one of {', '.join(_callouts.CORNERS)}, not {side!r}.")
        for place, t0, part in self._places(ids, None, kind, style, layer, at_s, each_s):
            if spot is not None:
                dx, dy = self._moved(part, t0)
                x, y = spot[0] + dx, spot[1] + dy
                place = (x, y, x, y)
            seen = self._seen(t0 + for_s)
            em = self._size(size, seen)
            shapes = _callouts.label(seen, place, text, side=side, size=em, color=color,
                                     **self._ride(part, t0, for_s, stay_s))  # fmt: skip
            self._callout(shapes, name, t0, for_s, stay_s, part)
        return self

    def tour(self, part: str, *, along: Sequence[Point], notes: Mapping[int, str],
             stop_s: float = 1.5, spot: Point | None = None, side: str = "",
             size: float | None = None, color: str = CALLOUT, at_s: float | None = None,
             for_s: float = 6.0, ease: str = "ease-in-out",
             into_place: bool = False) -> Timeline:  # fmt: skip
        """A part is carried along a path (``travel``) and labeled as it goes: at each point
        that has a note it stops, and its label then rides with it until the next one.

        Parameters
        ----------
        part
            The part, by id.
        along
            The path's points, two or more, as ``travel`` takes them.
        notes
            The words for each point that has some, by its place in ``along``: 0 is the first
            point and -1 the last.
        stop_s
            How long it stops at a note; with 0 it goes by without stopping.
        spot
            Where on the part the labels' dot is, as ``label`` takes it.
        side
            Which way the labels are from it, as ``label`` takes it.
        size
            The size of the words, in drawing units.
        color
            The labels' color.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it moves, without its stops.
        ease
            How its speed changes on the way from one stop to the next.
        into_place
            Whether the path ends, not starts, where the part is drawn.

        Returns
        -------
        Timeline
            This timeline.
        """
        points = [(float(x), float(y)) for x, y in along]
        length = line_length(points) if len(points) > 1 else 0.0
        if not length or for_s <= 0 or stop_s < 0:
            raise TimelineError("tour takes a path with some length, some time, and a stop_s of "
                                "0 or more.")  # fmt: skip
        found = self._find((part,), "", "", "")
        if len(found) != 1:
            raise TimelineError(f"tour takes one part, and {part!r} is several.")
        said: dict[int, str] = {}
        for i, words in notes.items():
            if not -len(points) <= i < len(points):
                raise TimelineError(f"The path has points 0 to {len(points) - 1}, not {i}.")
            said[i % len(points)] = words
        # Where each leg ends, and the time at each note
        start = t = self._start(at_s, for_s)
        times: dict[int, float] = {}
        if into_place:
            self._bring(self._parts.setdefault(found[0], _Part()), points, t)
        if stop_s:
            a = 0
            for b in sorted({*said, len(points) - 1}):
                leg = points[a : b + 1]
                far = line_length(leg) if b > a else 0.0
                if far:
                    took = for_s * far / length
                    self.travel(part, along=leg, at_s=t, for_s=took, ease=ease)
                    t += took
                if b in said:
                    times[b] = t
                    t += stop_s
                a = b
        else:
            self.travel(part, along=points, at_s=t, for_s=for_s, ease=ease)
            ways = _shares(points, length, ease)
            for i in said:
                way = line_length(points[: i + 1]) / length if i else 0.0
                times[i] = start + for_s * min(ways, key=lambda w: abs(w[1] - way))[0]
            t += for_s
        order = sorted(times)
        for i, after in itertools.zip_longest(order, order[1:]):
            t0 = times[i]
            until = max(t, t0 + 2.0) if after is None else times[after]
            draw = min(0.5, max(until - t0 - _GONE_S, 0.1))
            stay = max(until - t0 - draw - _GONE_S, 0.0)
            self.label(part, text=said[i], spot=spot, side=side, size=size, color=color, at_s=t0,
                       for_s=draw, stay_s=stay)  # fmt: skip
        self._until(max(t, self._cursor))
        return self

    def caption(self, text: str, *, at: Point | None = None, size: float | None = None,
                color: str = "#0b0b0b", name: str = "", at_s: float | None = None,
                for_s: float = 0.4, stay_s: float | None = 2.0) -> Timeline:  # fmt: skip
        """Words fade in, stay and go, to say what is happening.

        Parameters
        ----------
        text
            The words; a newline starts a new line.
        at
            The middle of their last line's foot; by default at the foot of the drawing. Leave
            room for them there.
        size
            The size of the words, in drawing units. By default it is taken
            from the drawing's size.
        color
            Their color.
        name
            An id for them, so that ``hide`` can name them.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long the words take to fade in.
        stay_s
            How long they stay once they are there; None is to the end.

        Returns
        -------
        Timeline
            This timeline.
        """
        em = self._size(size)
        x, y, w, h = self.drawing.view
        px, py = at or (x + w / 2, y + h - 0.6 * em)
        start = self._start(at_s, 0.0)
        words = _callouts.words(text, px, py, em, color)
        self._still.add(len(self.drawing.items))
        self._callout([words], name, start, for_s, stay_s)
        return self

    def zoom(self, *ids: str, to: tuple[Point, Point] | None = None, margin: float = 0.15,
             kind: str = "", style: str = "", layer: str = "", at_s: float | None = None,
             for_s: float = 1.2, ease: str = "ease-in-out") -> Timeline:  # fmt: skip
        """The camera moves to show these parts as large as they fit, and stays there. With no
        parts it goes back to the whole drawing.

        It never shows more than the drawing, so near an edge a part is off the middle.

        Parameters
        ----------
        *ids
            The parts, by id.
        to
            Two opposite corners of an area to show instead.
        margin
            How much room to leave on each side of the parts, as a share of their size. An area
            given by its corners gets none.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long it takes. 0 is a cut.
        ease
            How its speed changes on the way.

        Returns
        -------
        Timeline
            This timeline.

        Raises
        ------
        TimelineError
            If both parts and corners are given, the area is empty, or the camera is still moving.
        """
        start = self._start(at_s, for_s)
        if ease not in EASES:
            raise TimelineError(f"Unknown ease {ease!r}; use one of {', '.join(EASES)}.")
        if margin < 0:
            raise TimelineError(f"margin can't be negative, not {margin:g}.")
        x, y, w, h = self._frame
        box = (x, y, x + w, y + h)
        if to is not None:
            if ids or kind or style or layer:
                raise TimelineError("Zoom to parts or to an area, not both.")
            (ax, ay), (bx, by) = to
            box, margin = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)), 0.0
        elif ids or kind or style or layer:
            boxes = []
            for path in self._find(ids, kind, style, layer):
                move = translate(*self._moved(path, start + for_s)) @ self._around(path)
                boxes.append(_callouts.bounds(self.drawing, self._item(path), move))
            seen = [b for b in boxes if b]
            box = (
                min((b[0] for b in seen), default=0.0),
                min((b[1] for b in seen), default=0.0),
                max((b[2] for b in seen), default=0.0),
                max((b[3] for b in seen), default=0.0),
            )
        wide, high = box[2] - box[0], box[3] - box[1]
        if max(wide / w, high / h) <= EPS:
            raise TimelineError("There is nothing to zoom to: that area is empty.")
        room = 1 + 2 * margin
        scale = max(1.0, 1 / (room * max(wide / w, high / h)))
        # What it shows stays within the frame
        left = min(max((box[0] + box[2]) / 2 - w / scale / 2, x), x + w - w / scale)
        top = min(max((box[1] + box[3]) / 2 - h / scale / 2, y), y + h - h / scale)
        there = (x - scale * left, y - scale * top, scale)
        self._camera = self._camera or _Track((0.0, 0.0, 1.0))
        self._camera.add("zoom", start, [(start, self._camera.last, ease),
                                         (start + for_s, there, "linear")])  # fmt: skip
        self._until(start + for_s)
        return self

    def spotlight(self, *ids: str, dim: float = 0.15, kind: str = "", style: str = "",
                  layer: str = "", at_s: float | None = None, for_s: float = 0.4,
                  stay_s: float | None = 2.0) -> Timeline:  # fmt: skip
        """Everything but these parts dims, stays so and comes back. A background that fills the
        view, and callouts, keep their look.

        With ``stay_s=None`` the rest stays dim until the next ``spotlight``, which moves the
        light to its own parts; one that names no parts lights everything again.

        Parameters
        ----------
        *ids
            The parts, by id.
        dim
            How opaque the rest is meanwhile, from 0 to 1.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long the light takes to change.
        stay_s
            How long the rest stays dim; None is until the next ``spotlight``.

        Returns
        -------
        Timeline
            This timeline.
        """
        if not 0 <= dim < 1:
            raise TimelineError(f"dim is from 0 up to 1, not {dim:g}.")
        if stay_s is not None and stay_s < 0:
            raise TimelineError("stay_s can't be negative.")
        start, rest = self._start(at_s, for_s), set()
        if ids or kind or style or layer:
            found = self._find(ids, kind, style, layer)
            rest = self._others({*found, *self._along(found)})
        lit = start + for_s
        for path in {*rest, *(p for p, part in self._parts.items() if part.light)}:
            part = self._parts.setdefault(path, _Part())
            part.light = part.light or _Track(1.0)
            before, after = part.light.last, dim if path in rest else 1.0
            if before != after:
                part.light.add("spotlight", start, [(start, before, "ease-in-out"),
                                                    (lit, after, "linear")])  # fmt: skip
            if stay_s is not None and after < 1:
                off = lit + stay_s
                back = [(off, after, "ease-in-out"), (off + for_s, 1.0, "linear")]
                part.light.add("spotlight", lit, back)
        self._until(lit if stay_s is None or not rest else lit + stay_s + for_s)
        return self

    def pulse(self, *ids: str, times: int = 3, low: float = 0.2, kind: str = "",
              style: str = "", layer: str = "", at_s: float | None = None, for_s: float = 0.7,
              each_s: float = 0.0) -> Timeline:  # fmt: skip
        """Parts dim and come back a few times.

        Parameters
        ----------
        *ids
            The parts, by id.
        times
            How many times.
        low
            How opaque a part is at its dimmest, from 0 to 1.
        kind
            The parts of this kind.
        style
            The shapes in this named style.
        layer
            What is on this layer.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long each time takes. Keep it above a third of a second: faster flashes can
            harm people with photosensitive epilepsy.
        each_s
            How long after one part the next starts.

        Returns
        -------
        Timeline
            This timeline.
        """
        if times < 1 or not 0 <= low < 1:
            raise TimelineError("pulse takes times of 1 or more, and a low from 0 up to 1.")
        if for_s < 1 / 3:
            raise TimelineError(f"for_s must be at least a third of a second, not {for_s:g}: "
                                "faster flashes can harm people.")  # fmt: skip
        total = times * for_s
        timed = self._timed(ids, kind, style, layer, at_s, total, each_s, "linear")
        also = [(self._parts.setdefault(own, _Part()), t0)
                for path, _, t0, _ in timed for own in self._along([path])]  # fmt: skip
        for part, t0 in [*((part, t0) for _, part, t0, _ in timed), *also]:
            part.light = part.light or _Track(1.0)
            full = part.light.last
            keys = []
            for n in range(times):
                keys += [(t0 + n * for_s, full, "ease-in-out"),
                         (t0 + (n + 0.5) * for_s, full * low, "ease-in-out")]  # fmt: skip
            part.light.add("pulse", t0, [*keys, (t0 + total, full, "linear")])
        return self

    def restyle(self, sheet: StyleSheet | None,
                data: Mapping[str, Mapping[str, object]] | None = None, *,
                at_s: float | None = None, for_s: float = 0.6) -> Timeline:  # fmt: skip
        """The whole drawing takes the look of a style sheet, until the next ``restyle``: trays
        turn the color of their fill, or the cables that are not in question turn gray. What is
        still hidden comes in with that look.

        The sheet is laid over the drawing's own look, not over that of an earlier ``restyle``.
        Its label rules are left out, for a label would show before its part does: use ``label``,
        or ``draw.styles.apply_style`` on the drawing first.

        Parameters
        ----------
        sheet
            The style sheet (``draw.styles``); None for the look the drawing has by itself.
        data
            More attributes for its rules to test, by a part's id.
        at_s
            When it starts; by default when the step before it ends.
        for_s
            How long the new look takes to fade in; 0 is at once.

        Returns
        -------
        Timeline
            This timeline.

        Raises
        ------
        TimelineError
            If a ``restyle`` before it ends after it starts.
        """
        start = self._start(at_s, for_s)
        own = self.drawing.items[: self._own]
        worn = own if sheet is None else self._in_look(own, sheet, data)

        def visit(items: Sequence[Any], new: Sequence[Any], path: Path) -> None:
            for i, (it, now) in enumerate(zip(items, new, strict=True)):
                here = (*path, i)
                if isinstance(it, Group):
                    visit(it.items, now.items, here)
                    continue
                shapes = (it,) if sheet is None else now.items
                part = self._parts.get(here)
                last = part.looks[-1].shapes if part and part.looks else (it,)
                if shapes == last:
                    continue
                part = self._parts.setdefault(here, _Part())
                if part.looks and start < part.looks[-1].there_s:
                    raise TimelineError(f"restyle at {start:g} s starts before the one before it "
                                        f"ends, at {part.looks[-1].there_s:g} s.")  # fmt: skip
                part.looks.append(_Look(start, start + for_s, shapes))

        visit(own, worn, ())
        self._until(start + for_s)
        return self

    def _in_look(self, items: Sequence[Any], sheet: StyleSheet,
                 data: Mapping[str, Mapping[str, object]] | None) -> Sequence[Any]:  # fmt: skip
        """Parts as a style sheet draws them, each shape in a group of its own, for a sheet can
        draw one as several. The styles it changes are added to the drawing under new names."""

        def boxed(items: Iterable[Any]) -> list[Any]:
            return [replace(it, items=tuple(boxed(it.items))) if isinstance(it, Group)
                    else Group((it,)) for it in items]  # fmt: skip

        d = self.drawing
        plain = replace(sheet, labels=(), clear_labels=())
        new = apply_style(replace(d, items=boxed(items)), plain, data)
        self._sheets += 1
        styles = dict(d.styles)
        changed = {name.split(STATE_SEP, 1)[0] for name in {*d.styles, *new.styles}
                   if d.styles.get(name) != new.styles.get(name)}  # fmt: skip
        for name, style in new.styles.items():
            base, sep, state = name.partition(STATE_SEP)
            if base in changed:
                styles[f"{base}~{self._sheets}{sep}{state}"] = style
        self.drawing = replace(d, styles=styles)
        mine = {c.name: c for c in d.components()}
        parts: dict[Component, Component] = {}

        def named(it: Any) -> Any:
            if isinstance(it, Group):
                return replace(it, items=tuple(named(i) for i in it.items))
            if isinstance(it, Use):
                c = it.component
                if c not in parts:
                    inside = tuple(named(i) for i in c.items)
                    same = inside == c.items and mine.get(c.name) == c
                    parts[c] = c if same else replace(
                        c, name=f"{c.name}~{self._sheets}", items=inside)  # fmt: skip
                return it if parts[c] is c else replace(it, component=parts[c])
            if getattr(it, "style", "") in changed:
                return replace(it, style=f"{it.style}~{self._sheets}")
            return it

        return [named(it) for it in new.items]

    # --- what it gives -------------------------------------------------------------------------

    def at(self, t_s: float) -> Drawing:
        """The drawing as it is at a moment, for any output.

        Parameters
        ----------
        t_s
            Seconds from the start; past the end, the finished drawing.

        Returns
        -------
        Drawing
            A drawing of its own.
        """

        def shown(path: Path, it: Any, part: _Part, _layer: str) -> list[Any]:
            opacity = part.opacity.at(t_s) if part.opacity else 1.0
            if opacity <= 0:
                return []
            out = _worn(it, part, t_s)
            if part.state:
                state, label = part.state.at(t_s)
                out = [_in_state(i, state, label, bool(part.looks)) for i in out]
            if part.drawn:
                done = part.drawn.at(t_s)
                out = [x for i in out for x in _drawn(i, done, part.back)]
            for f in part.flows:
                if f.shown.at(t_s) > 0:
                    head = f.head.at(t_s)
                    out += self._over(it, f, partial(_cut, a=head - f.share, b=head))
            opacity *= part.light.at(t_s) if part.light else 1.0
            offset = part.offset.at(t_s) if part.offset else self._moved(part.follows, t_s)
            if opacity < 1 or offset != (0.0, 0.0):
                move = translate(*offset) if offset != (0.0, 0.0) else IDENTITY
                out = [Group(tuple(out), move, opacity=opacity if opacity < 1 else None)]
            return out

        def seen(items: list[Any]) -> list[Any]:
            dx, dy, scale = self._camera.at(t_s) if self._camera else (0.0, 0.0, 1.0)
            if (dx, dy, scale) == (0.0, 0.0, 1.0):
                return items
            move = Transform(scale, 0.0, 0.0, scale, dx, dy)
            return [Group((Group(tuple(items), move),), meta=_SHOT, clip=self._frame)]

        d = self._rebuilt(shown, seen)
        if any(s.animation for s in d.styles.values()):
            d.items = _lit(d, d.items, "", t_s)
        return d

    def frame_times(self, fps: float) -> list[float]:
        """When each frame of a video at ``fps`` frames a second is, through the hold.

        Parameters
        ----------
        fps
            Frames a second.

        Returns
        -------
        list[float]
            The times, in seconds, from 0.
        """
        if fps <= 0:
            raise TimelineError(f"fps must be more than 0, not {fps:g}.")
        return [i / fps for i in range(max(1, round(self.duration_s * fps)))]

    def svg(self, theme: dict[str, Style] | None = None, *, loops: int | None = None,
            still_s: float | None = None, metadata: str | dict[str, str] = "",
            fonts: bool = True, full_size: bool = True) -> bytes:  # fmt: skip
        """A standalone SVG file that plays the timeline, with CSS and no script, wherever an
        image is shown. A viewer that prefers reduced motion, or has no CSS, shows it still.

        Parameters
        ----------
        theme
            Named styles that override the drawing's.
        loops
            How many times it plays, then stays on its last moment; None plays on and on.
        still_s
            The moment a still view shows; by default the end.
        metadata
            The file's metadata, as ``svg_file`` takes it.
        fonts
            Whether to embed the characters it uses.
        full_size
            Whether the file has the drawing's size, in millimeters. Without it the drawing fills
            the window it is opened in, which a hall at full size is far too large for.

        Returns
        -------
        bytes
            The SVG file's bytes. ``draw.svg.style_hashes`` has what a site with a strict
            Content-Security-Policy needs to let it play.

        Raises
        ------
        TimelineError
            If the timeline has no steps, or ``loops`` is less than 1.
        """
        from .states import state_css

        if not (self._parts or self._camera) or not self.duration_s:
            raise TimelineError("The timeline has no steps yet: add one, such as show().")
        if loops is not None and loops < 1:
            raise TimelineError(f"loops must be 1 or more, or None for no end, not {loops}.")
        css = _Css(self.duration_s, self._end if still_s is None else still_s, loops)

        def moving(path: Path, it: Any, part: _Part, layer: str) -> list[Any]:
            out = [it]
            if part.looks:  # one copy for each look, over the one before it
                shown = [_Look(0.0, 0.0, (it,)), *part.looks]
                shown = shown[sum(look.there_s <= 0 for look in shown) - 1 :]
                out = [_Motion(look.shapes, css=css.of({"opacity": _wears(shown, i)}))
                       for i, look in enumerate(shown)]  # fmt: skip
            if part.state:  # one copy for each state it is in, shown in its turn
                states = list(dict.fromkeys([part.state.first, *(k[1] for k in part.state.keys)]))
                out = [
                    _Motion(tuple(_in_state(i, s, label, bool(part.looks)) for i in out),
                            css=css.of({"visibility": _is(part.state, (s, label))}))
                    for s, label in states
                ]  # fmt: skip
            if part.drawn:
                out = [self._tracing(i, part, css, layer) for i in out]
            for f in part.flows:
                cls = css.of({"flow": f.head, "opacity": f.shown}, share=f.share)
                out += [_Motion((ln,), css=cls, trace=True)
                        for ln in self._over(it, f, lambda ln: ln)]  # fmt: skip
            tracks = {k: v for k, v in (("opacity", part.opacity), ("offset", part.offset)) if v}
            if tracks:
                out = [_Motion(tuple(out), css=css.of(tracks))]
            for track in self._moves(part.follows):  # as the part that a callout belongs to
                out = [_Motion(tuple(out), css=css.of({"offset": track}))]
            if part.light:  # apart, so that it dims a part that is still fading in
                out = [_Motion(tuple(out), css=css.of({"opacity": part.light}))]
            return out

        def seen(items: list[Any]) -> list[Any]:
            if not self._camera:
                return items
            shot = _Motion(tuple(items), css=css.of({"camera": self._camera}))
            return [Group((shot,), meta=_SHOT, clip=self._frame)]

        d = self._rebuilt(moving, seen)
        pieces, r = _write(d, "", True, theme, "", True, "d-", False, True)
        words = font_css(r.used) if fonts else ""
        rules = "\n".join(filter(None, [state_css(d, theme), css.text()]))
        text = "".join(pieces)
        if not full_size:
            text = re.sub(r' width="[\d.]+mm" height="[\d.]+mm"', "", text, count=1)
        return _file(_with_style(text, words + rules), metadata)

    def save(self, path: str, **options: Any) -> None:
        """The animation as a file of the kind its name says: ``.svg`` (``svg``), or ``.gif``,
        ``.png``, ``.webp``, ``.mp4``, ``.mov`` or ``.webm`` (``draw.movie.save``).

        Parameters
        ----------
        path
            The file to write.
        **options
            Options for ``svg`` or ``draw.movie.save``.
        """
        from pathlib import Path as File

        if File(path).suffix.lower() == ".svg":
            File(path).write_bytes(self.svg(**options))
        else:
            from .movie import save

            save(self, path, **options)

    # --- how it works --------------------------------------------------------------------------

    def _steps(self, *step: Any) -> Iterator[tuple[_Part, float, float]]:
        for _, part, t0, t1 in self._timed(*step):
            yield part, t0, t1

    def _timed(self, ids: tuple[str, ...], kind: str, style: str, layer: str, at_s: float | None,
               for_s: float, each_s: float, how: str
               ) -> list[tuple[Path, _Part, float, float]]:  # fmt: skip
        """The parts a step takes, each with its start and end, and the clock moved on."""
        start = self._cursor if at_s is None else float(at_s)
        if start < 0 or for_s < 0 or each_s < 0:
            raise TimelineError("at_s, for_s and each_s can't be negative.")
        ease(how, 0)  # an unknown name says so here
        found = self._find(ids, kind, style, layer)
        out = [
            (path, self._parts.setdefault(path, _Part()), start + i * each_s,
             start + i * each_s + for_s)
            for i, path in enumerate(found)
        ]  # fmt: skip
        self._cursor = out[-1][3]
        self._end = max(self._end, self._cursor)
        return out

    def _start(self, at_s: float | None, for_s: float) -> float:
        start = self._cursor if at_s is None else float(at_s)
        if start < 0 or for_s < 0:
            raise TimelineError("at_s and for_s can't be negative.")
        return start

    def _until(self, t: float) -> None:
        self._cursor = t
        self._end = max(self._end, t)

    def _size(self, size: float | None, seen: Drawing | None = None) -> float:
        if size is not None and size <= 0:
            raise TimelineError(f"size must be more than 0, not {size:g}.")
        return _callouts.text_size(seen or self.drawing) if size is None else float(size)

    def _seen(self, t_s: float) -> Drawing:
        """The drawing with the view that the camera has of it at a moment."""
        if not self._camera:
            return self.drawing
        dx, dy, scale = self._camera.at(t_s)
        x, y, w, h = self._frame
        return replace(self.drawing, view=((x - dx) / scale, (y - dy) / scale,
                                           w / scale, h / scale))  # fmt: skip

    def _callout(self, shapes: list[Any], name: str, t0: float, for_s: float,
                 stay_s: float | None, on: Path = ()) -> None:  # fmt: skip
        """Add a callout to the drawing: its line draws itself, and the rest follows."""
        if for_s <= 0 or (stay_s is not None and stay_s < 0):
            raise TimelineError("A callout takes a for_s above 0, and a stay_s of 0 or more.")
        there, n = t0 + for_s, len(self.drawing.items)
        self.drawing.items.append(_callouts.marked(shapes, name, self._moved(on, t0)))
        whole = self._parts[(n,)] = _Part(follows=on)
        for i, it in enumerate(shapes):
            part = self._parts[n, i] = _Part()
            if isinstance(it, _LINES):
                self._enter(part, t0)
                part.drawn = _Track(0.0, [(t0, 0.0, "ease-in-out"), (there, 1.0, "linear")])
            elif isinstance(it, Text) and len(shapes) == 1:  # words alone
                part.opacity = _Track(0.0, [(t0, 0.0, "ease-in-out"), (there, 1.0, "linear")])
            elif isinstance(it, Text):  # the words come with the second half of the arrow
                part.opacity = _Track(0.0, [((t0 + there) / 2, 0.0, "ease-in-out"),
                                            (there, 1.0, "linear")])  # fmt: skip
            else:  # a dot comes first, an arrow's head last
                first = isinstance(it, Circle)
                part.opacity = _Track(0.0, [(t0 if first else there, 1.0, "linear")])
        if stay_s is not None:
            gone = there + stay_s
            there = gone + _GONE_S
            keys = [(gone, 1.0, "ease-in-out"), (there, 0.0, "linear")]
            self._opacity(whole, 1.0).add("a callout", gone, keys)
        self._until(there)

    def _places(self, ids: tuple[str, ...], to: Point | None, kind: str, style: str, layer: str,
                at_s: float | None, each_s: float, *, whole: bool = False
                ) -> list[tuple[_callouts.Box, float, Path]]:  # fmt: skip
        """Where each part is when its callout comes, with that time and the part."""
        start = self._start(at_s, each_s)
        if to is not None:
            if ids or kind or style or layer:
                raise TimelineError("Point at parts or at a point, not both.")
            return [((float(to[0]), float(to[1]), float(to[0]), float(to[1])), start, ())]
        out = []
        for i, path in enumerate(self._find(ids, kind, style, layer)):
            t0 = start + i * each_s
            it, t = self._item(path), translate(*self._moved(path, t0)) @ self._around(path)
            line = [] if whole else _callouts.only_line(it, t)
            if line:
                x, y = _callouts.half_way(line)
                box: _callouts.Box | None = (x, y, x, y)
            else:
                box = _callouts.bounds(self.drawing, it, t)
            if box is None:
                raise TimelineError("There is nothing to see in that part.")
            out.append((box, t0, path))
        return out

    def _around(self, path: Path) -> Transform:
        """How the groups that a part is in place it."""
        t = IDENTITY
        for i in range(1, len(path)):
            t = t @ self._item(path[:i]).transform
        return t

    def _moves(self, path: Path) -> list[_Track]:
        """The ways a part moves, itself and with the groups it is in, on the drawing."""
        out = []
        owner = self._ties.owner
        for i in range(1, len(path) + 1):
            part = self._parts.get(path[:i])
            if not (part and part.offset) and path[:i] in owner:
                part = self._parts.get(owner[path[:i]])
            if part and part.offset:
                t, own = self._around(path[:i]), part.offset
                keys = [(at, t.vector(*v), how) for at, v, how in own.keys]
                out.append(_Track(t.vector(*own.first), keys))
        return out

    def _moved(self, path: Path, t_s: float) -> Point:
        """How far a part is from its own place at a moment."""
        spots = [track.at(t_s) for track in self._moves(path)]
        return sum(x for x, _ in spots), sum(y for _, y in spots)

    def _ride(self, path: Path, t0: float, for_s: float, stay_s: float | None) -> dict[str, Any]:
        """Where a callout goes with its part while it stays, as far as the steps so far say."""
        x0, y0 = self._moved(path, t0)
        end = max(self._end, t0) if stay_s is None else t0 + for_s + stay_s
        spots = [self._moved(path, t0 + (end - t0) * k / 8) for k in range(9)]
        return {"ride": list(dict.fromkeys((x - x0, y - y0) for x, y in spots)),
                "mine": path[0] if len(path) == 1 else None}  # fmt: skip

    @property
    def _ties(self) -> _Ties:
        """Which parts are drawn for another, and which lines join some."""
        if self._known is None:
            self._known = _Ties.of(self.drawing.items[: self._own])
        return self._known

    def _along(self, found: Iterable[Path]) -> list[Path]:
        """What is drawn for some parts, without those already among them."""
        found = dict.fromkeys(found)
        owned = self._ties.owned
        return [own for path in found for own in owned.get(path, ()) if own not in found]

    def _played(self) -> dict[Path, _Part]:
        """What the steps do to each part, and through it to what is drawn for it and to the
        lines that join it."""
        out = dict(self._parts)
        for path, part in self._parts.items():
            for own in self._ties.owned.get(path, ()):
                mine = self._parts.get(own, _Part())
                seen = mine.opacity or mine.drawn
                out[own] = replace(
                    mine,
                    opacity=mine.opacity if seen else part.opacity or part.drawn,
                    offset=mine.offset or part.offset,
                )
        for line, ends in self._ties.joins.items():
            mine = self._parts.get(line, _Part())
            if mine.opacity or mine.drawn:
                continue
            away = [gap for end in ends for gap in self._away(end)]
            if track := _there(away):
                out[line] = replace(mine, opacity=track)
        return out

    def _away(self, path: Path) -> Iterator[tuple[float, float]]:
        """When a part is not in its place: hidden, or moved by itself or by what it is in."""
        owner = self._ties.owner
        for i in range(1, len(path) + 1):
            part = self._parts.get(path[:i])
            over = self._parts.get(owner.get(path[:i], ()))
            for name, home in (("opacity", 1.0), ("drawn", 1.0), ("offset", (0.0, 0.0))):
                track = getattr(part, name, None) or getattr(over, name, None)
                if track:
                    yield from _not_at(track, home)

    def _others(self, chosen: set[Path]) -> set[Path]:
        """The fewest parts that hold everything but the chosen ones, a page's background and
        the callouts."""
        around = {path[:i] for path in chosen for i in range(1, len(path))}
        page = replace(self.drawing, view=self._frame)  # without the band for a caption

        def visit(items: Iterable[Any], path: Path, t: Transform) -> Iterator[Path]:
            for i, it in enumerate(items):
                here = (*path, i)
                if here in around:
                    yield from visit(it.items, here, t @ it.transform)
                elif here not in chosen:
                    box = None if isinstance(it, (Group, Use)) else (
                        _callouts.bounds(self.drawing, it, t))  # fmt: skip
                    if not _callouts.is_page(page, box):
                        yield here

        return set(visit(self.drawing.items[: self._own], (), IDENTITY))

    def _find(self, ids: tuple[str, ...], kind: str, style: str, layer: str) -> list[Path]:
        """The outermost parts that match, by their place in the drawing, in drawing order; with
        ids, in the ids' order."""
        if not (ids or kind or style or layer):
            raise TimelineError("Say which parts: ids, or a kind, style or layer.")
        d = self.drawing

        def on(name: str) -> bool:
            return fnmatchcase(name, layer) or fnmatchcase(name, layer + SEP + "*")

        def visit(items: Iterable[Any], path: Path, inherited: str, wanted: str) -> Iterator[Path]:
            for i, it in enumerate(items):
                here, name = (*path, i), d.layer_of(it, inherited)
                meta = getattr(it, "meta", None) or Meta()
                group = isinstance(it, Group)
                if (
                    (not wanted or (meta.id and fnmatchcase(meta.id, wanted)))
                    and (not kind or (meta.kind and fnmatchcase(meta.kind, kind)))
                    and (not style or fnmatchcase(getattr(it, "style", ""), style))
                    and (not layer or (_all_on(d, it, inherited, on) if group else on(name)))
                    and (not style or not group)
                ):
                    yield here
                elif group:
                    yield from visit(it.items, here, name, wanted)

        found: dict[Path, None] = {}
        for wanted in ids or ("",):
            mine = dict.fromkeys(visit(d.items[: self._own], (), "0", wanted))
            mine |= {(i,): None for i in range(self._own, len(d.items))  # a callout, by its name
                     if wanted and d.items[i].meta.id == wanted}  # fmt: skip
            if not mine:
                asked = {"id": wanted, "kind": kind, "style": style, "layer": layer}
                said = ", ".join(f"{k} {v!r}" for k, v in asked.items() if v)
                raise TimelineError(f"No part of the drawing has {said}.")
            found |= mine
        return list(found)

    def _item(self, path: Path) -> Any:
        items: Sequence[Any] = self.drawing.items
        for i in path[:-1]:
            items = items[i].items
        return items[path[-1]]

    @staticmethod
    def _opacity(part: _Part, first: float) -> _Track:
        if part.opacity is None:
            part.opacity = _Track(first)
        return part.opacity

    def _enter(self, part: _Part, t0: float) -> None:
        """A part hidden until ``t0``, unless an earlier step has brought it in."""
        if part.opacity is None:
            part.opacity = _Track(0.0, [(t0, 1.0, "linear")])

    def _bring(self, part: _Part, points: Sequence[Point], t0: float) -> None:
        """Have a part come in at the start of a path that ends where it is drawn."""
        if part.offset is not None:
            raise TimelineError("into_place is for a part's first move.")
        self._enter(part, t0)
        (x0, y0), (x1, y1) = points[0], points[-1]
        part.offset = _Track((x0 - x1, y0 - y1))

    def _rebuilt(self, change: Callable[[Path, Any, _Part, str], list[Any]],
                 seen: Callable[[list[Any]], list[Any]]) -> Drawing:  # fmt: skip
        """The drawing with ``change`` made to each part that a step names, inside out, and
        ``seen`` to all that the camera moves."""
        played = self._played()
        around = {path[:i] for path in played for i in range(1, len(path))}
        d = self.drawing

        def visit(items: Iterable[Any], path: Path, inherited: str) -> list[Any]:
            out: list[Any] = []
            fixed: list[Any] = []
            for i, it in enumerate(items):
                here = (*path, i)
                if here in around:
                    it = replace(it, items=tuple(visit(it.items, here, d.layer_of(it, inherited))))
                part = played.get(here)
                on = fixed if not path and i in self._still else out
                on += [it] if part is None else change(here, it, part, inherited)
            return out if path else [*seen(out), *fixed]

        return replace(d, items=visit(d.items, (), "0"))

    def _over(self, it: Any, f: _Flow, cut: Callable[[Any], Any]) -> list[Any]:
        """The dash of a flow over each line of a part, as ``cut`` gives it."""
        d = self.drawing
        if isinstance(it, Group):
            inside = [x for sub in it.items for x in self._over(sub, f, cut)]
            return [replace(it, items=tuple(inside), title="", meta=Meta())] if inside else []
        if not isinstance(it, _LINES):
            return []
        own = d.style(it).width
        width = f.width if f.width is not None else (d.stroke if own is None else own) / 2
        plain = _plain(it, f.color or "#ffffff", width, d.layer_of(it))
        part = cut(plain)
        return [] if part is None else [part]

    def _tracing(self, it: Any, part: _Part, css: _Css, inherited: str) -> Any:
        """A part whose lines the file draws in, and whose other shapes it fades in."""
        d = self.drawing
        assert part.drawn is not None
        if isinstance(it, Group):  # a copy in a state is one too
            here = d.layer_of(it, inherited)
            return replace(it, items=tuple(self._tracing(i, part, css, here) for i in it.items))
        if not isinstance(it, _LINES):
            return _Motion((it,), css=css.of({"opacity": part.drawn}))
        cls = css.of({"back" if part.back else "drawn": part.drawn})
        s = d.style(it)
        if not (s.dash or s.linetype or s.pattern or s.symbol):
            done = part.drawn.keys[-1][0]
            tip = css.of({"opacity": _Track(0.0, [(done, 1.0, "linear")])}) if getattr(
                it, "arrow", "") else ""  # fmt: skip
            return _Motion((it,), css=cls, trace=True, tip=tip)
        # A dashed line, or one of several strokes, shows through a line that is drawn in
        ops = [op for op, _ in leaves(lower_items(d, [it]))]
        width = 2 * max([d.stroke, *(_reach(op) for op in ops)])
        box = shape_bounds(_plain(it, "#ffffff", width, "0"), IDENTITY, d.font)
        x0, y0, x1, y1 = box or (0.0, 0.0, 0.0, 0.0)
        guide = _plain(it, "#ffffff", width, d.layer_of(it, inherited))
        mask = (x0 - width, y0 - width, x1 - x0 + 2 * width, y1 - y0 + 2 * width)
        return _Motion((guide, it), css=cls, trace=True, mask=mask)


# --- what goes with a part -----------------------------------------------------------------------

_LETS_GO_S = 0.2  # how long a cord takes to fade, as an end of it leaves or lands


def _not_at(track: _Track, home: Any) -> Iterator[tuple[float, float]]:
    """The times from when a track leaves a value until it is back at it."""
    since = None if track.first == home else -math.inf
    for (t, v, _), after in itertools.zip_longest(track.keys, track.keys[1:]):
        goes = after is not None and after[1] != home
        if since is None and (v != home or goes):
            since = t
        elif since is not None and v == home and not goes:
            yield since, t
            since = None
    if since is not None:
        yield since, math.inf


def _there(away: list[tuple[float, float]]) -> _Track | None:
    """How a line shows whose ends are away at these times: it fades as the first one leaves, and
    is back when the last one lands."""
    gaps: list[tuple[float, float]] = []
    for start, end in sorted(away):
        if gaps and start <= gaps[-1][1]:
            gaps[-1] = gaps[-1][0], max(gaps[-1][1], end)
        else:
            gaps.append((start, end))
    if not gaps:
        return None
    track = _Track(0.0 if gaps[0][0] == -math.inf else 1.0)
    for start, end in gaps:
        fade = min(_LETS_GO_S, (end - start) / 2)
        if start > -math.inf:
            track.keys += [(start, 1.0, "linear"), (start + fade, 0.0, "linear")]
        if end < math.inf:
            track.keys += [(max(end - fade, 0.0), 0.0, "linear"), (end, 1.0, "linear")]
    return track


# --- the parts at a moment ---------------------------------------------------------------------


def _worn(it: Any, part: _Part, t_s: float) -> list[Any]:
    """A part in the look it has at a moment, or in two of them while one fades into the next."""
    past = [look for look in part.looks if look.start_s <= t_s]
    if not past:
        return [it]
    last = past[-1]
    if t_s >= last.there_s:
        return list(last.shapes)
    k = (t_s - last.start_s) / (last.there_s - last.start_s)
    before = past[-2].shapes if len(past) > 1 else (it,)
    return [*before, Group(last.shapes, opacity=k)] if k else list(before)


def _wears(looks: Sequence[_Look], i: int) -> _Track:
    """How opaque one of a part's looks is: it fades in over the one before it, and goes when the
    one after it is there."""
    look = looks[i]
    track = _Track(0.0 if i else 1.0)
    if i:
        track.keys += [(look.start_s, 0.0, "linear"), (look.there_s, 1.0, "linear")]
    if i + 1 < len(looks):
        gone = looks[i + 1].there_s
        track.keys += [(gone, 1.0, "linear"), (gone, 0.0, "linear")]
    return track


def _in_state(it: Any, state: str, label: str, deep: bool) -> Any:
    """A part in a state; ``deep`` for the group of shapes that a look draws it with."""
    if deep and isinstance(it, Group):
        return replace(it, items=tuple(_in_state(i, state, label, deep) for i in it.items))
    return replace(it, meta=replace(it.meta, state=state, state_label=label))


def _all_on(d: Drawing, it: Any, inherited: str, on: Callable[[str], bool]) -> bool:
    """Whether everything in a group is on a layer that ``on`` takes."""
    here = d.layer_of(it, inherited)
    return bool(it.items) and all(
        _all_on(d, i, here, on) if isinstance(i, Group) else on(d.layer_of(i, here))
        for i in it.items
    )


def _shares(points: list[Point], length: float, how: str) -> list[tuple[float, float]]:
    """(share of the time, share of the way) at each corner of a path, and often enough between
    them that straight steps follow the ease."""
    ways = [0.0]
    for a, b in itertools.pairwise(points):
        ways.append(ways[-1] + math.dist(a, b) / length)
    ways = [min(w, 1.0) for w in ways[:-1]] + [1.0]
    if how == "linear":
        return [(w, w) for w in dict.fromkeys(ways)]
    out = {i / 24: ease(how, i / 24) for i in range(25)}
    for w in ways[1:-1]:
        lo, hi = 0.0, 1.0
        for _ in range(50):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if ease(how, mid) < w else (lo, mid)
        out[(lo + hi) / 2] = w
    return sorted(out.items())


def _plain(it: Any, color: str, width: float, layer: str) -> Any:
    """A line in one solid stroke, with nothing else of its look."""
    arrow = {"arrow": ""} if isinstance(it, Line) else {}
    return replace(it, stroke=color, width=width, dash=False, style="", title="", meta=Meta(),
                   layer=layer, **arrow)  # fmt: skip


def _drawn(it: Any, done: float, back: bool) -> list[Any]:
    """A part with ``done`` of each of its lines drawn, and the rest faded in as far."""
    if done >= 1:
        return [it]
    if done <= 0:
        return []
    if isinstance(it, Group):
        return [replace(it, items=tuple(x for i in it.items for x in _drawn(i, done, back)))]
    if not isinstance(it, _LINES):
        return [Group((it,), opacity=done)]
    if isinstance(it, Line) and it.arrow:
        it = replace(it, arrow="")
    piece = _cut(it, 1 - done, 1.0) if back else _cut(it, 0.0, done)
    return [] if piece is None else [piece]


def _cut(it: Any, a: float, b: float) -> Any:
    """The piece of a line from ``a`` to ``b`` of its length, or None for nothing."""
    a, b = max(a, 0.0), min(b, 1.0)
    if a >= b:
        return None
    if isinstance(it, Line):
        dx, dy = it.x2 - it.x1, it.y2 - it.y1
        return replace(it, x1=it.x1 + dx * a, y1=it.y1 + dy * a,
                       x2=it.x1 + dx * b, y2=it.y1 + dy * b)  # fmt: skip
    if isinstance(it, Arc):
        return replace(it, start=it.start + it.sweep * a, end=it.start + it.sweep * b)
    if isinstance(it, Curve):
        return replace(it, points=_cut_curve(it.points, a, b))
    length = line_length(it.points)
    if not length:
        return None
    run, inside = 0.0, []
    for p, q in itertools.pairwise(it.points):
        run += math.dist(p, q)
        if a * length < run < b * length:
            inside.append(q)
    ends = [point_along(it.points, s * length)[0] for s in (a, b)]
    return replace(it, points=(ends[0], *inside, ends[1]))


def _cut_curve(points: Sequence[Point], a: float, b: float) -> tuple[Point, ...]:
    """A curve's points from ``a`` to ``b`` of its length, still a curve."""
    n, steps = (len(points) - 1) // 3, 48
    spots = [points[0]]
    for i in range(n):
        p = points[3 * i : 3 * i + 4]
        spots += [bezier(p[0], p[1], p[2], p[3], k / steps) for k in range(1, steps + 1)]
    runs = [0.0, *itertools.accumulate(math.dist(p, q) for p, q in itertools.pairwise(spots))]

    def where(share: float) -> float:  # as a piece and how far through it: 1.25
        want = share * runs[-1]
        k = min(max(bisect.bisect_left(runs, want), 1), len(runs) - 1)
        step = runs[k] - runs[k - 1]
        return (k - 1 + ((want - runs[k - 1]) / step if step else 0.0)) / steps

    ta, tb = where(a), where(b)
    out: list[Point] = []
    for i in range(n):
        lo, hi = max(ta - i, 0.0), min(tb - i, 1.0)
        if lo < hi:
            piece = _between(points[3 * i : 3 * i + 4], lo, hi)
            out += piece[1:] if out else piece
    return tuple(out) if out else tuple(points[:1]) * 4


def _between(p: Sequence[Point], lo: float, hi: float) -> list[Point]:
    """One cubic Bezier piece from ``lo`` to ``hi``: its blossom at each mix of the two."""

    def mix(u: Point, v: Point, t: float) -> Point:
        return u[0] + (v[0] - u[0]) * t, u[1] + (v[1] - u[1]) * t

    def blossom(*ts: float) -> Point:
        row = list(p)
        for t in ts:
            row = [mix(u, v, t) for u, v in itertools.pairwise(row)]
        return row[0]

    return [blossom(lo, lo, lo), blossom(lo, lo, hi), blossom(lo, hi, hi), blossom(hi, hi, hi)]


def _lit(d: Drawing, items: Iterable[Any], state: str, t_s: float) -> list[Any]:
    """Shapes whose look blinks or pulses (``Style.animation``) as they are at ``t_s``."""
    out: list[Any] = []
    for it in items:
        meta = getattr(it, "meta", None)
        mine = (meta.state if meta else "") or state
        if isinstance(it, Group):
            it = replace(it, items=tuple(_lit(d, it.items, mine, t_s)))
        elif isinstance(it, Use):
            inside = _lit(d, it.component.items, mine, t_s)
            if inside != list(it.component.items):
                it = Group(tuple(inside), it.transform, it.title or it.component.title, it.layer,
                           it.meta)  # fmt: skip
        elif getattr(it, "style", ""):
            name = d.style(it, state=mine).animation
            if name:
                period, low, smooth = ANIMATION_S[name]
                share = t_s % period / period
                if smooth:  # there in half its time and back in the other half, each eased
                    k = ease("ease-in-out", 2 * min(share, 1 - share))
                    if share > 0.5:
                        k = 1 - ease("ease-in-out", 2 * share - 1)
                else:
                    k = float(share >= 0.5)
                if k:
                    it = Group((it,), opacity=1 + (low - 1) * k)
        out.append(it)
    return out


def _reach(op: Any) -> float:
    """How far from its line a primitive of a line may reach."""
    if hasattr(op, "size"):  # the text of a line type
        return float(op.size)
    own = float(op.width) / 2
    line: Sequence[Point] = getattr(op.source, "points", ())
    if op.role != "symbol" and op.role != "arrow":
        return own
    if isinstance(op.source, Line):
        line = ((op.source.x1, op.source.y1), (op.source.x2, op.source.y2))
    elif isinstance(op.source, Arc):
        line = arc_points(op.source)
    from .lower import flatten

    far = 0.0
    for pts, _ in flatten(op.segments):
        for x, y in pts:
            far = max(far, min(_off(x, y, p, q) for p, q in itertools.pairwise(line)))
    return own + far


def _off(x: float, y: float, p: Point, q: Point) -> float:
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = dx * dx + dy * dy
    k = min(max(((x - p[0]) * dx + (y - p[1]) * dy) / n, 0.0), 1.0) if n else 0.0
    return math.hypot(x - p[0] - k * dx, y - p[1] - k * dy)


# --- the stylesheet ----------------------------------------------------------------------------


def _is(track: _Track, value: Any) -> _Track:
    """A track that is 1 while another has a value, and 0 otherwise."""
    return _Track(float(track.first == value),
                  [(t, float(v == value), "linear") for t, v, _ in track.keys],
                  steps=True)  # fmt: skip


class _Css:
    """The rules of a file: a class for each way its parts move, shared by parts that move
    alike, still unless the viewer allows motion."""

    def __init__(self, total_s: float, still_s: float, loops: int | None) -> None:
        self.total, self.still = total_s, still_s
        self.runs = "infinite" if loops is None else f"{loops} forwards"
        self.names: dict[tuple[Any, ...], str] = {}
        self.frames: list[str] = []
        self.rules: list[str] = []
        self.motion: list[str] = []

    def of(self, tracks: dict[str, _Track], share: float = 0.0) -> str:
        """The class of parts whose properties follow ``tracks``."""
        key = (share, *((k, v.first, *v.keys) for k, v in tracks.items()))
        if key in self.names:
            return self.names[key]
        name = self.names[key] = f"ictdraw-m{len(self.names)}"
        still, moves = [], []
        for i, (what, track) in enumerate(tracks.items()):
            still.append(_value(what, track.at(self.still), share))
            if what in ("drawn", "back"):  # a gap longer than the line, so its cap never shows
                still.append("stroke-dasharray: 1 2;")
            elif what == "flow":
                still.append(f"stroke-dasharray: {_n(share)} 3;")
            self.frames.append(f"@keyframes {name}-{i} {{ {self._keys(what, track, share)} }}")
            moves.append(f"{name}-{i} {_n(self.total)}s linear {self.runs}")
        self.rules.append(f".{name} {{ {' '.join(still)} }}")
        self.motion.append(f".{name} {{ animation: {', '.join(moves)}; }}")
        return name

    def _keys(self, what: str, track: _Track, share: float) -> str:
        keys = [(0.0, track.first, "hold"), *track.keys]
        out: dict[float, str] = {}
        for i, (t, v, how) in enumerate(keys):
            after = keys[i + 1] if i + 1 < len(keys) else None
            if after and after[0] <= t and t == 0:
                continue  # replaced as it starts
            at = 100 * t / self.total
            if after and after[0] <= t:  # a jump: the value before it, up to a hair short of it
                at -= 0.0005
            if after is None or after[1] == v or track.steps:
                how = "hold"
            timing = {"hold": " animation-timing-function: step-end;", "linear": ""}.get(
                how, f" animation-timing-function: {how};")  # fmt: skip
            out[round(at, 4)] = f"{{ {_value(what, v, share)}{timing} }}"
        if 100.0 not in out:
            out[100.0] = f"{{ {_value(what, keys[-1][1], share)} }}"
        return " ".join(f"{_n(at)}% {rule}" for at, rule in sorted(out.items()))

    def text(self) -> str:
        """The stylesheet."""
        moving = f"@media (prefers-reduced-motion: no-preference) {{ {' '.join(self.motion)} }}"
        return "\n".join([*self.frames, *self.rules, moving])


def _value(what: str, v: Any, share: float) -> str:
    if what == "opacity":
        return f"opacity: {_n(v)};"
    if what == "visibility":
        return f"visibility: {'inherit' if v else 'hidden'};"
    if what == "camera":
        # The scale has more digits than _n gives: far from the origin a small error shows
        return f"transform: translate({_n(v[0])}px, {_n(v[1])}px) scale({float(v[2]):.9g});"
    if what == "offset":
        return f"transform: translate({_n(v[0])}px, {_n(v[1])}px);"
    # A dash's offset is how far before the line's start it begins
    begins = {"drawn": v - 1, "back": 1 - v, "flow": v - share}[what]
    return f"stroke-dashoffset: {_n(-begins)};"


def _n(v: float) -> str:
    return f"{round(float(v), 4) + 0.0:.4f}".rstrip("0").rstrip(".")
