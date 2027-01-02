"""Sequences: how to explain a drawing step by step, kept as data beside the design.

A ``Sequence`` says what an animation shows, in steps that a person or an agent can read and
change: each ``Step`` has a caption, the clauses behind it and the ``Action`` that parts of the
drawing take. It names parts by id, kind, style or layer, so it holds when the design changes, and
it is a record of its own (``ictdesign.serialize``, format ``ictdesign.sequence``): deleting it
changes nothing in the design.

``timeline`` turns one into a ``draw.animate.Timeline`` of a drawing, for an SVG, a GIF or a video;
``stills`` gives the drawing as each step leaves it, ``script`` the steps as text, and ``check``
the steps that name parts the drawing doesn't have.

>>> from ictdesign import serialize
>>> from ictdesign.draw import Drawing, Line, Meta, Rect
>>> d = Drawing(view=(0, 0, 60, 20)).add(Rect(2, 5, 10, 10, meta=Meta("a")),
...     Rect(48, 5, 10, 10, meta=Meta("b")), Line(12, 10, 48, 10, meta=Meta("cord")))
>>> s = Sequence("A link", (
...     Step("ends", "Start with the two ends", (Action("show", ("a", "b")),)),
...     Step("cord", "Run the cord", (Action("draw_in", ("cord",), for_s=2),
...                                   Action("point_at", ("b",), text="Port 12"))),
... ))
>>> check(s, d)
[]
>>> print(script(s))
1. Start with the two ends
2. Run the cord
>>> timeline(s, d).end_s > 4
True
>>> serialize.loads(serialize.dumps(s)) == s
True

Actions follow one another. One with ``start="with"`` starts together with the action before it,
and ``delay_s`` waits first, so changing how long one takes moves everything after it.

A caption can take its numbers from the parts, as they are when it is drawn: a ``Value`` has a name
and says which parts and which of their data, and ``{name}`` in the step's words stands for it.

>>> d = Drawing(view=(0, 0, 60, 20)).add(
...     Rect(2, 5, 50, 4, meta=Meta.of("T-1", "tray", fill_pct=31, limit_pct=40)),
...     Rect(2, 12, 50, 4, meta=Meta.of("T-2", "tray", fill_pct=18, limit_pct=40)))
>>> s = Sequence(steps=(Step("fill", "The fullest tray is {fill} % full, of {limit} % allowed",
...     values=(Value("fill", "fill_pct", kind="tray", of="max"),
...             Value("limit", "limit_pct", kind="tray"))),))
>>> print(script(s, d))
1. The fullest tray is 31 % full, of 40 % allowed

A step can also change the ``look`` of the whole drawing, to a style sheet by its name: the rules
stay in the style file (``draw.styles``), and the sequence says only when they apply.

This module is provisional: names may change before it is stable.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

from ..errors import ICTDesignError
from ..problems import Problem
from ._callouts import LAYER, text_size
from .animate import EASES, Timeline, TimelineError
from .drawing import Drawing
from .expressions import Expression, ExpressionError, joined, parse
from .shapes import Meta, Rect
from .styles import StyleFileError, StyleSheet, builtin_style
from .text import LINE_SPACING, wrap

__all__ = ["OWN_LOOK", "Action", "Cite", "Moment", "Sequence", "SequenceError", "Step", "Value",
           "Waypoint", "check", "moments", "script", "stills", "timeline"]  # fmt: skip

OWN_LOOK = "own"
"""The ``look`` of a step that goes back to the drawing's own."""

Data = Mapping[str, Mapping[str, object]]  # more attributes of the parts, by their ids
Looks = Mapping[str, StyleSheet]

Do = Literal[
    "show", "hide", "draw_in", "slide_in", "travel", "flow", "set_state", "point_at", "ring",
    "label", "spotlight", "pulse", "tour", "zoom",
]  # fmt: skip
Side = Literal[
    "", "top", "bottom", "left", "right", "top-left", "top-right", "bottom-left", "bottom-right"
]
Ease = Literal["linear", "ease-in", "ease-out", "ease-in-out"]

_CALLOUTS = ("point_at", "ring", "label")
_STAYS = (*_CALLOUTS, "spotlight")
_EASED = ("show", "hide", "draw_in", "slide_in", "travel", "tour", "zoom")
_PATHS = ("travel", "tour")
_PICKS = frozenset({"parts", "kind", "style", "layer"})
_TIMES = frozenset({"start", "delay_s", "for_s"})
# The fields each action takes, besides what it does
_TAKES: dict[str, frozenset[str]] = {
    "show": _PICKS | _TIMES | {"each_s", "ease"},
    "hide": _PICKS | _TIMES | {"each_s", "ease"},
    "draw_in": _PICKS | _TIMES | {"each_s", "ease", "reverse"},
    "slide_in": _PICKS | _TIMES | {"each_s", "ease", "dx_mm", "dy_mm"},
    "travel": _PICKS | _TIMES | {"each_s", "ease", "path", "into_place"},
    "flow": _PICKS | _TIMES | {"each_s", "reverse", "color"},
    "set_state": (_PICKS | _TIMES | {"each_s", "state", "text"}) - {"for_s"},
    "point_at": _PICKS | _TIMES | {"each_s", "stay", "stay_s", "text", "side", "color", "name"},
    "ring": _PICKS | _TIMES | {"each_s", "stay", "stay_s", "color", "name"},
    "label": _PICKS | _TIMES | {"each_s", "stay", "stay_s", "text", "side", "color", "name"},
    "spotlight": _PICKS | _TIMES | {"stay", "stay_s"},
    "pulse": _PICKS | _TIMES | {"each_s", "times"},
    "tour": _PICKS | _TIMES | {"ease", "path", "into_place", "stop_s", "side", "color"},
    "zoom": _PICKS | _TIMES | {"ease", "path"},
}


class SequenceError(ICTDesignError):
    """A sequence that can't be: two steps of one name, or an action with a field it doesn't
    take."""


@dataclass(frozen=True, slots=True)
class Cite:
    """A clause that a step rests on: the document's ``reference`` (``"ANSI/TIA-569-E"``) and the
    ``clause`` in it."""

    reference: str
    clause: str = ""


@dataclass(frozen=True, slots=True)
class Waypoint:
    """A point of a path in the drawing, x to the right and y down, with the ``note`` that a
    ``tour`` shows there."""

    x_mm: float
    y_mm: float
    note: str = ""


@dataclass(frozen=True, slots=True)
class Action:
    """What some parts do in a step: one step of a ``Timeline``, whose method of the same name
    says what it does.

    ``parts`` are ids, where ``*`` stands for any characters; ``kind``, ``style`` and ``layer``
    pick parts too. ``start`` is ``"after"`` everything before it in the step has ended, or
    ``"with"`` the action before it, and ``delay_s`` waits first. ``for_s`` is how long it takes,
    or None for the usual time, and ``each_s`` starts the parts one after another.

    A callout or a spotlight stays for ``stay_s`` seconds, or None for the usual time; with
    ``stay="step"`` it stays until its step ends, and the next action starts as soon as it is
    there. ``name`` gives a callout an id.

    ``text`` is a callout's words, or the new state in words. ``path`` is where a part goes, with
    the notes of a ``tour``; ``into_place`` ends it where the part is drawn. ``dx_mm`` and
    ``dy_mm`` are how far from its place a part slides in. The other fields are those of the
    ``Timeline`` method.

    ``zoom`` moves the camera to its parts, or to the area between the two points of its ``path``,
    or with neither back to the whole drawing; it stays there, through later steps too, until the
    next ``zoom``. An action refuses a field that it doesn't take."""

    do: Do
    parts: tuple[str, ...] = ()
    kind: str = ""
    style: str = ""
    layer: str = ""
    start: Literal["after", "with"] = "after"
    delay_s: float = 0.0
    for_s: float | None = None
    each_s: float = 0.0
    ease: Ease | None = None
    stay: Literal["", "step"] = ""
    stay_s: float | None = None
    text: str = ""
    state: str = ""
    side: Side = ""
    color: str = ""
    name: str = ""
    path: tuple[Waypoint, ...] = ()
    into_place: bool = False
    stop_s: float | None = None
    dx_mm: float = 0.0
    dy_mm: float = 0.0
    times: int | None = None
    reverse: bool = False

    def __post_init__(self) -> None:
        if self.do not in _TAKES:
            raise SequenceError(f"There is no action {self.do!r}; use one of {', '.join(_TAKES)}.")
        for name, default in _DEFAULTS.items():
            if getattr(self, name) != default and name not in _TAKES[self.do]:
                raise SequenceError(f"{self.do} takes no {name}.")
        picks = bool(self.parts or self.kind or self.style or self.layer)
        if self.do == "zoom":
            if self.path and (picks or len(self.path) != 2 or any(p.note for p in self.path)):
                raise SequenceError("zoom takes parts, or a path of two corners without notes.")
        elif not picks:
            raise SequenceError(f"{self.do} needs its parts: ids, or a kind, style or layer.")
        for name in ("delay_s", "for_s", "each_s", "stay_s", "stop_s"):
            if (value := getattr(self, name)) is not None and value < 0:
                raise SequenceError(f"{name} can't be negative, not {value:g}.")
        if self.stay and self.stay_s is not None:
            raise SequenceError('Give stay="step" or a stay_s, not both.')
        if self.ease is not None and self.ease not in EASES:
            raise SequenceError(f"Unknown ease {self.ease!r}; use one of {', '.join(EASES)}.")
        if self.do in _PATHS and len(self.path) < 2:
            raise SequenceError(f"{self.do} needs a path of two points or more.")
        if self.do == "travel" and any(p.note for p in self.path):
            raise SequenceError("travel shows no notes; use tour.")
        if self.do == "tour" and len(self.parts) != 1:
            raise SequenceError("tour takes one part, by its id.")
        if self.do == "label" and not self.text:
            raise SequenceError("label needs its text.")
        if self.do == "set_state" and not self.state:
            raise SequenceError("set_state needs a state.")


_DEFAULTS: dict[str, Any] = {
    name: f.default for name, f in Action.__dataclass_fields__.items() if name != "do"
}


@dataclass(frozen=True, slots=True)
class Value:
    """Something a step says that comes from the drawing's parts: ``{name}`` in its caption, or in
    the text of its actions, stands for it.

    ``parts``, ``kind``, ``style`` and ``layer`` pick the parts, as for an ``Action``, and ``text``
    is an expression over the data of each (``draw.expressions``), such as ``fill_pct`` or
    ``a || ' to ' || b``. ``of`` makes one value of them: ``one`` is what they all have, ``sum``,
    ``min`` and ``max`` take numbers, and ``count`` is how many parts there are and takes no
    ``text``. A number is rounded to ``digits`` after its point when that is given, and written with
    thousands separators; ``to_string(...)`` leaves it as it is."""

    name: str
    text: str = ""
    parts: tuple[str, ...] = ()
    kind: str = ""
    style: str = ""
    layer: str = ""
    of: Literal["one", "count", "sum", "min", "max"] = "one"
    digits: int | None = None

    def __post_init__(self) -> None:
        if not self.name.isidentifier():
            raise SequenceError(f"A value's name is a word of letters, digits and _, not "
                                f"{self.name!r}.")  # fmt: skip
        if not (self.parts or self.kind or self.style or self.layer):
            raise SequenceError(f"Value {self.name!r} needs its parts: ids, or a kind, style or "
                                "layer.")  # fmt: skip
        if self.of not in ("one", "count", "sum", "min", "max"):
            raise SequenceError(f"Value {self.name!r}: of is one, count, sum, min or max, not "
                                f"{self.of!r}.")  # fmt: skip
        if self.of == "count" and self.text:
            raise SequenceError(f"Value {self.name!r}: count takes no text.")
        if self.of != "count" and not self.text:
            raise SequenceError(f"Value {self.name!r} needs its text, an expression.")
        if self.digits is not None and self.digits < 0:
            raise SequenceError(f"Value {self.name!r}: digits can't be negative.")
        if self.text:
            self._parsed()

    def _parsed(self) -> Expression:
        try:
            return parse(self.text)
        except ExpressionError as e:
            raise SequenceError(f"Value {self.name!r}: {e}") from None


@dataclass(frozen=True, slots=True)
class Step:
    """One step of a sequence, by its ``name`` in it: a ``caption`` that says what happens, the
    ``cites`` it rests on, and the ``actions`` that show it. Its caption stays until the step ends,
    ``pause_s`` after its last action, for time to read.

    ``values`` are what ``{name}`` stands for in its caption and in its actions' texts. ``look`` is
    the name of the style sheet that the whole drawing takes as the step starts, and keeps until a
    step with another; ``"own"`` goes back to the drawing's own, and without one nothing changes."""

    name: str
    caption: str = ""
    actions: tuple[Action, ...] = ()
    cites: tuple[Cite, ...] = ()
    pause_s: float = 1.5
    values: tuple[Value, ...] = ()
    look: str = ""

    def __post_init__(self) -> None:
        if not self.name:
            raise SequenceError("A step needs a name.")
        names = [v.name for v in self.values]
        words = " ".join([self.caption, *(a.text for a in self.actions)])
        for name in names:
            if names.count(name) > 1:
                raise SequenceError(f"Step {self.name!r} has two values named {name!r}.")
            if f"{{{name}}}" not in words:
                raise SequenceError(f"Step {self.name!r} says {{{name}}} nowhere.")
        if self.pause_s < 0:
            raise SequenceError(f"pause_s can't be negative, not {self.pause_s:g}.")


@dataclass(frozen=True, slots=True)
class View:
    """A place that the camera can go back to, by its ``name``: the left and top of an area of the
    drawing, and its width and height."""

    name: str
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float

    def __post_init__(self) -> None:
        if not self.name:
            raise SequenceError("A view needs a name.")
        if self.width_mm <= 0 or self.height_mm <= 0:
            raise SequenceError(f"The view {self.name!r} needs a width and a height.")

    @property
    def corners(self) -> tuple[Waypoint, Waypoint]:
        """Its left top and right bottom, as the ``path`` of a ``zoom``."""
        return (Waypoint(self.x_mm, self.y_mm),
                Waypoint(self.x_mm + self.width_mm, self.y_mm + self.height_mm))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Sequence:
    """An explanation of a drawing, by its ``name``: its ``steps`` in order, and ``hold_s``, how
    long the finished drawing stays before it starts again. ``views`` are places kept for the
    camera; they show nothing until an action goes there."""

    name: str = ""
    steps: tuple[Step, ...] = ()
    hold_s: float = 2.0
    views: tuple[View, ...] = ()

    def __post_init__(self) -> None:
        names = [s.name for s in self.steps]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise SequenceError(f"Two steps are named {', '.join(twice)}.")
        kept = [v.name for v in self.views]
        if twice := sorted({n for n in kept if kept.count(n) > 1}):
            raise SequenceError(f"Two views are named {', '.join(twice)}.")
        if self.hold_s < 0:
            raise SequenceError(f"hold_s can't be negative, not {self.hold_s:g}.")

    def step(self, name: str) -> Step:
        """A step by its name.

        Parameters
        ----------
        name
            The name.

        Returns
        -------
        Step
            The step.

        Raises
        ------
        SequenceError
            If there is none.
        """
        for s in self.steps:
            if s.name == name:
                return s
        raise SequenceError(f"There is no step {name!r} in this sequence.")


@dataclass(frozen=True, slots=True)
class Moment:
    """When a ``step`` plays: from ``start_s`` to ``end_s``, and when each of its actions starts
    and ends, ``starts_s`` and ``ends_s``, all in seconds from the start of the animation. What
    stays until the step's end ends there. ``free_s`` is when the last action is done, and the
    step's pause starts."""

    step: str
    start_s: float
    end_s: float
    starts_s: tuple[float, ...] = ()
    ends_s: tuple[float, ...] = ()
    free_s: float = 0.0


def timeline(sequence: Sequence, drawing: Drawing, *, captions: bool = True,
             data: Data | None = None, looks: Looks | None = None) -> Timeline:  # fmt: skip
    """The animation of a drawing that a sequence describes.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The finished drawing, in the look it should have. It is left unchanged.
    captions
        Whether to write each step's caption on a white band added under the drawing. Leave them
        out on a page that shows them beside it.
    data
        More attributes of the parts, by their ids, for the steps' values and looks. Those of a
        layout are ``spaces.attributes.attributes(layout)``.
    looks
        The style sheets that steps name as their ``look``. A name that isn't here is one of
        ``draw.styles.builtin_styles``.

    Returns
    -------
    Timeline
        The animation.

    Raises
    ------
    SequenceError
        An action can't be done: it names a part that the drawing doesn't have, for example.
    """
    return _played(sequence, drawing, captions, data, looks)[0]


def stills(sequence: Sequence, drawing: Drawing, *, captions: bool = True,
           data: Data | None = None, looks: Looks | None = None
           ) -> list[tuple[Step, Drawing]]:  # fmt: skip
    """The drawing as each step leaves it, with its callouts, for print and for a reader who
    prefers no motion.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The finished drawing.
    captions
        Whether to write each step's caption on it.
    data
        More attributes of the parts, by their ids, for the steps' values and looks. Those of a
        layout are ``spaces.attributes.attributes(layout)``.
    looks
        The style sheets that steps name as their ``look``. A name that isn't here is one of
        ``draw.styles.builtin_styles``.

    Returns
    -------
    list[tuple[Step, Drawing]]
        Each step and its drawing.

    Raises
    ------
    SequenceError
        An action can't be done.
    """
    played, when = _played(sequence, drawing, captions, data, looks)
    return [(step, played.at(m.end_s)) for step, m in zip(sequence.steps, when, strict=True)]


def moments(sequence: Sequence, drawing: Drawing, *, data: Data | None = None,
            looks: Looks | None = None) -> list[Moment]:  # fmt: skip
    """When each step plays in the animation that ``timeline`` makes.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The finished drawing.
    data
        More attributes of the parts, by their ids, for the steps' values and looks. Those of a
        layout are ``spaces.attributes.attributes(layout)``.
    looks
        The style sheets that steps name as their ``look``. A name that isn't here is one of
        ``draw.styles.builtin_styles``.

    Returns
    -------
    list[Moment]
        One for each step, in order.

    Raises
    ------
    SequenceError
        An action can't be done.
    """
    return _played(sequence, drawing, True, data, looks)[1]


def script(sequence: Sequence, drawing: Drawing | None = None, data: Data | None = None) -> str:
    """The steps as a numbered list, with their clauses, for print and for a screen reader.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The drawing it explains, for the values in its captions. Without it a caption keeps the
        names of its values, in braces.
    data
        More attributes of the parts, by their ids, for the steps' values. Those of a
        layout are ``spaces.attributes.attributes(layout)``.

    Returns
    -------
    str
        A line for each step.

    Raises
    ------
    SequenceError
        A value can't be worked out.

    Examples
    --------
    >>> print(script(Sequence(steps=(Step("a", "Leave room", cites=(Cite("TIA-569", "6.3"),)),))))
    1. Leave room (TIA-569, 6.3)
    """
    lines = []
    look_up = Timeline(drawing) if drawing else None
    for n, step in enumerate(sequence.steps, 1):
        if look_up:
            step = _said(step, look_up, data)
        cited = "; ".join(", ".join(filter(None, (c.reference, c.clause))) for c in step.cites)
        said = " ".join((step.caption or step.name).split())
        lines.append(f"{n}. {said}" + (f" ({cited})" if cited else ""))
    return "\n".join(lines)


def check(sequence: Sequence, drawing: Drawing, *, data: Data | None = None,
          looks: Looks | None = None) -> list[Problem]:  # fmt: skip
    """What a sequence names that a drawing doesn't have, after a part was renamed or removed: a
    part, something its parts should say, or the style sheet of a look.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The drawing it explains.
    data
        More attributes of the parts, by their ids, for the steps' values and looks. Those of a
        layout are ``spaces.attributes.attributes(layout)``.
    looks
        The style sheets that steps name as their ``look``. A name that isn't here is one of
        ``draw.styles.builtin_styles``.

    Returns
    -------
    list[Problem]
        A problem for each thing that is missing, with its step; empty when there is none. Its
        ``kind`` is ``sequence-part``, ``sequence-value`` or ``sequence-look``.
    """
    out = []
    marks: set[str] = set()  # callouts named so far, which a later action can take
    look_up = Timeline(drawing)
    find = look_up._find
    for step in sequence.steps:
        for v in step.values:
            try:
                _value(v, look_up, data)
            except SequenceError as e:
                out.append(Problem("sequence-value", f"Step {step.name!r}, {e}"))
        try:
            _sheet(step, looks)
        except SequenceError as e:
            out.append(Problem("sequence-look", str(e)))
        for a in step.actions:
            if a.do == "zoom" and not (a.parts or a.kind or a.style or a.layer):
                continue  # to an area, or the whole drawing
            for one in a.parts or ("",):
                if one in marks:
                    continue
                try:
                    find((one,) if one else (), a.kind, a.style, a.layer)
                except TimelineError as e:
                    out.append(Problem("sequence-part", f"Step {step.name!r}, {a.do}: {e}"))
            if a.name:
                marks.add(a.name)
    return out


# --- how it plays --------------------------------------------------------------------------------


def _value(v: Value, look_up: Timeline, data: Data | None) -> str:
    """What a value is on a drawing, in words."""
    try:
        found = look_up._find(v.parts, v.kind, v.style, v.layer)
    except TimelineError as e:
        raise SequenceError(f"value {v.name!r}: {e}") from None
    records: dict[object, dict[str, object]] = {}
    for path in found:
        for i in range(len(path), 0, -1):  # its own data, or that of the group it is in
            meta = getattr(look_up._item(path[:i]), "meta", None)
            if isinstance(meta, Meta) and meta:
                records.setdefault(meta.id or path, joined(meta, data))  # one part, many shapes
                break
        else:
            records[path] = {}
    if v.of == "count":
        return f"{len(records):,}"
    told = v._parsed()
    values = list(dict.fromkeys(told.evaluate(r) for r in records.values()))
    if None in values or "" in values:
        raise SequenceError(f"value {v.name!r}: a part has no {' or '.join(sorted(told.fields))}.")
    if v.of == "one":
        if len(values) > 1:
            raise SequenceError(f"value {v.name!r}: its parts differ, such as {values[0]} and "
                                f"{values[1]}; take their sum, min or max.")  # fmt: skip
        one = values[0]
    else:
        try:
            numbers = [float(told.evaluate(r)) for r in records.values()]  # type: ignore[arg-type]
        except ValueError:
            raise SequenceError(f"value {v.name!r}: {v.of} takes numbers.") from None
        one = (math.fsum if v.of == "sum" else min if v.of == "min" else max)(numbers)
    if isinstance(one, bool) or not isinstance(one, int | float):
        if v.digits is None or isinstance(one, bool):
            return str(one).lower() if isinstance(one, bool) else str(one)
        try:
            one = float(one or 0)
        except ValueError:
            raise SequenceError(f"value {v.name!r}: digits is for a number, not {one!r}."
                                ) from None  # fmt: skip
    if v.digits is not None:
        return f"{one:,.{v.digits}f}"
    return f"{one:,.6f}".rstrip("0").rstrip(".")


def _said(step: Step, look_up: Timeline, data: Data | None) -> Step:
    """A step with its values in its words."""
    if not step.values:
        return step
    told = {}
    for v in step.values:
        try:
            told[v.name] = _value(v, look_up, data)
        except SequenceError as e:
            raise SequenceError(f"Step {step.name!r}, {e}") from None

    def fill(text: str) -> str:
        return _NAMED.sub(lambda m: told.get(m[1], m[0]), text)

    return replace(step, caption=fill(step.caption),
                   actions=tuple(replace(a, text=fill(a.text)) for a in step.actions),
                   values=())  # fmt: skip


def _sheet(step: Step, looks: Looks | None) -> StyleSheet | None:
    """The style sheet a step's look names, None for the drawing's own."""
    if step.look == OWN_LOOK or not step.look:
        return None
    if looks and step.look in looks:
        return looks[step.look]
    try:
        return builtin_style(step.look)
    except StyleFileError:
        raise SequenceError(f"Step {step.name!r}: there is no style sheet {step.look!r}; give it "
                            "in looks.") from None  # fmt: skip


def _played(sequence: Sequence, drawing: Drawing, captions: bool, data: Data | None,
            looks: Looks | None) -> tuple[Timeline, list[Moment]]:  # fmt: skip
    """The timeline, and when each step plays, up to when its callouts go."""
    look_up = Timeline(drawing)
    steps = [_said(step, look_up, data) for step in sequence.steps]
    said = [" ".join(step.caption.split()) if captions else "" for step in steps]
    em = text_size(drawing)
    x, y, w, h = drawing.view
    lines = [wrap(words, em, 0.94 * w) if words else [] for words in said]
    if band := max(map(len, lines), default=0) * LINE_SPACING * em:
        band += 0.8 * em
        foot = Rect(x, y + h, w, band, fill="#ffffff", stroke="none", layer=LAYER)
        page = replace(drawing, view=(x, y, w, h + band), items=[*drawing.items, foot])
    t = Timeline(page if band else drawing, hold_s=sequence.hold_s)
    t._own = len(drawing.items)  # the band is no part of the drawing for a step to find
    t._frame = drawing.view  # and the camera leaves it alone
    if band:
        t._still.add(len(drawing.items))
    moments = []
    now = 0.0
    for step, words in zip(steps, lines, strict=True):
        began = last = now
        if step.look:
            try:
                t.restyle(_sheet(step, looks), data, at_s=now, for_s=_LOOK_S if now else 0.0)
            except StyleFileError as e:
                raise SequenceError(f"Step {step.name!r}, look {step.look!r}: {e}") from None
        starts, ends = [], list[float | None]()
        held: list[tuple[Action, float]] = []  # until the step's end, which isn't known yet
        for a in step.actions:
            start = (last if a.start == "with" else now) + a.delay_s
            last = start
            starts.append(start)
            if a.stay:
                held.append((a, start))
                now = max(now, start + (_HELD_S if a.for_s is None else a.for_s))
                ends.append(None)
            else:
                ends.append(_do(t, step, a, start))
                now = max(now, ends[-1] or 0.0)
        end = now + step.pause_s
        for a, start in held:
            _do(t, step, a, start, end)
        if words and end > began:
            fade = min(0.4, (end - began) / 2)
            at = (x + w / 2, y + h + (len(words) - 1) * LINE_SPACING * em + 1.2 * em)
            t.caption("\n".join(words), at=at, size=em, at_s=began, for_s=fade,
                      stay_s=end - began - fade)  # fmt: skip
        moments.append(Moment(step.name, began, end, tuple(starts),
                              tuple(end if e is None else e for e in ends), now))  # fmt: skip
        # A caption takes its time on a page too, so the steps play then with or without them drawn
        now = end + (_GONE_S if held or step.caption.strip() else 0.0)
    t._until(max(now, t.end_s))
    return t, moments


_HELD_S = 0.6  # how long a callout that stays with its step takes to come
_GONE_S = 0.3  # and to go
_LOOK_S = 0.6  # how long the look of a step takes to come
_NAMED = re.compile(r"\{(\w+)\}")


def _do(t: Timeline, step: Step, a: Action, start: float, until: float | None = None) -> float:
    """Add an action to a timeline, and give when it ends."""
    said: dict[str, Any] = {"at_s": start, "kind": a.kind, "style": a.style, "layer": a.layer}
    takes = _TAKES[a.do]
    if "each_s" in takes:
        said["each_s"] = a.each_s
    if until is not None:
        said["for_s"] = _HELD_S if a.for_s is None else a.for_s
        said["stay_s"] = max(until - start - said["for_s"], 0.0)
    for name in ("for_s", "ease", "stay_s", "stop_s", "times"):
        if (value := getattr(a, name)) is not None:
            said[name] = value
    for name in ("side", "color", "name", "state"):
        if value := getattr(a, name):
            said[name] = value
    if a.text:
        said["label" if a.do == "set_state" else "text"] = a.text
    if a.do == "slide_in":
        said |= {"dx": a.dx_mm, "dy": a.dy_mm}
    if "reverse" in takes:
        said["reverse"] = a.reverse
    parts = a.parts
    if a.do == "zoom" and a.path:
        (x0, y0), (x1, y1) = ((p.x_mm, p.y_mm) for p in a.path)
        said["to"] = ((x0, y0), (x1, y1))
    if a.do in _PATHS:
        said |= {"along": [(p.x_mm, p.y_mm) for p in a.path], "into_place": a.into_place}
    if a.do == "tour":
        said["notes"] = {i: p.note for i, p in enumerate(a.path) if p.note}
        for name in ("kind", "style", "layer"):
            del said[name]
    try:
        getattr(t, a.do)(*parts, **said)
    except TimelineError as e:
        raise SequenceError(f"Step {step.name!r}, {a.do}: {e}") from None
    return t._cursor
