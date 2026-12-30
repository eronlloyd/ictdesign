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

>>> from ictdesign.draw import Drawing, Line, Meta, Rect
>>> d = Drawing(view=(0, 0, 60, 20))
>>> _ = d.add(Rect(2, 5, 10, 10, meta=Meta("a")), Rect(48, 5, 10, 10, meta=Meta("b")),
...           Line(12, 10, 48, 10, stroke="#2a78d6", meta=Meta("cord")))
>>> story = Timeline(d).show("a", "b", for_s=0.5).draw_in("cord", for_s=1)
>>> story.end_s
1.5
>>> story.at(1.0).items[-1].x2  # the cord, half drawn
30.0
>>> b"@keyframes" in story.svg()
True
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import partial
from typing import Any

from ..errors import ICTDesignError
from ..geometry.plan import line_length, point_along
from .drawing import SEP, Drawing, arc_points, bezier, shape_bounds
from .lower import leaves, lower_items
from .shapes import Arc, Curve, Group, Line, Meta, Polyline, Style, Use
from .states import ANIMATION_S
from .svg import _file, _Motion, _with_style, _write, font_css
from .transform import IDENTITY, translate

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
    flows: list[_Flow] = field(default_factory=list)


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
               each_s: float = 0.0, ease: str = "ease-in-out") -> Timeline:  # fmt: skip
        """Parts are carried along a path and stay where it ends: a pulling head through a
        tray, a rack on its way to its place.

        Parameters
        ----------
        *ids
            The parts, by id.
        along
            The path's points, two or more. A part goes as far as the path does from its first
            point, so draw it there.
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
        points = [(float(x), float(y)) for x, y in along]
        length = line_length(points) if len(points) > 1 else 0.0
        if not length or for_s <= 0:
            raise TimelineError("travel takes a path with some length, and some time.")
        shares = _shares(points, length, ease)
        for part, t0, t1 in self._steps(ids, kind, style, layer, at_s, for_s, each_s, ease):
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
            if part.state:
                state, label = part.state.at(t_s)
                it = replace(it, meta=replace(it.meta, state=state, state_label=label))
            out = [it]
            if part.drawn:
                done = part.drawn.at(t_s)
                out = [x for i in out for x in _drawn(i, done, part.back)]
            for f in part.flows:
                if f.shown.at(t_s) > 0:
                    head = f.head.at(t_s)
                    out += self._over(it, f, partial(_cut, a=head - f.share, b=head))
            offset = part.offset.at(t_s) if part.offset else (0.0, 0.0)
            if opacity < 1 or offset != (0.0, 0.0):
                move = translate(*offset) if offset != (0.0, 0.0) else IDENTITY
                out = [Group(tuple(out), move, opacity=opacity if opacity < 1 else None)]
            return out

        d = self._rebuilt(shown)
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
            fonts: bool = True) -> bytes:  # fmt: skip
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

        Returns
        -------
        bytes
            The SVG file's bytes.

        Raises
        ------
        TimelineError
            If the timeline has no steps, or ``loops`` is less than 1.
        """
        from .states import state_css

        if not self._parts or not self.duration_s:
            raise TimelineError("The timeline has no steps yet: add one, such as show().")
        if loops is not None and loops < 1:
            raise TimelineError(f"loops must be 1 or more, or None for no end, not {loops}.")
        css = _Css(self.duration_s, self._end if still_s is None else still_s, loops)

        def moving(path: Path, it: Any, part: _Part, layer: str) -> list[Any]:
            out = [it]
            if part.state:  # one copy for each state it is in, shown in its turn
                states = list(dict.fromkeys([part.state.first, *(k[1] for k in part.state.keys)]))
                out = [
                    _Motion((replace(it, meta=replace(it.meta, state=s, state_label=label)),),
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
            return out

        d = self._rebuilt(moving)
        pieces, r = _write(d, "", True, theme, "", True, "d-", False, True)
        words = font_css(r.used) if fonts else ""
        rules = "\n".join(filter(None, [state_css(d, theme), css.text()]))
        return _file(_with_style("".join(pieces), words + rules), metadata)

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
            mine = dict.fromkeys(visit(d.items, (), "0", wanted))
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

    def _rebuilt(self, change: Callable[[Path, Any, _Part, str], list[Any]]) -> Drawing:
        """The drawing with ``change`` made to each part that a step names, inside out."""
        around = {path[:i] for path in self._parts for i in range(1, len(path))}
        d = self.drawing

        def visit(items: Iterable[Any], path: Path, inherited: str) -> list[Any]:
            out: list[Any] = []
            for i, it in enumerate(items):
                here = (*path, i)
                if here in around:
                    it = replace(it, items=tuple(visit(it.items, here, d.layer_of(it, inherited))))
                part = self._parts.get(here)
                out += [it] if part is None else change(here, it, part, inherited)
            return out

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


# --- the parts at a moment ---------------------------------------------------------------------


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
    if what == "offset":
        return f"transform: translate({_n(v[0])}px, {_n(v[1])}px);"
    # A dash's offset is how far before the line's start it begins
    begins = {"drawn": v - 1, "back": 1 - v, "flow": v - share}[what]
    return f"stroke-dashoffset: {_n(-begins)};"


def _n(v: float) -> str:
    return f"{round(float(v), 4) + 0.0:.4f}".rstrip("0").rstrip(".")
