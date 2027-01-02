"""Direct an animation: what a mark on the drawing means as a step, and changes to the steps.

A person who circles a rack or draws an arrow to it says what the animation should show there.
``meant`` gives the parts that such a mark could be about, the likeliest first, and ``mark`` the
``draw.sequence.Action`` it stands for. ``place`` says where in the steps it goes when it was
drawn at a moment of the animation, and ``edit`` changes a sequence, all or nothing, the same way
for a page, an agent and a script. On a timeline, ``insert`` puts an action at a moment, and
``retime`` and ``retime_step`` move and stretch what is there and leave the rest where it is.

>>> from ictdesign.draw import Drawing, Meta, Rect
>>> d = Drawing(view=(0, 0, 60, 20)).add(Rect(2, 5, 10, 10, meta=Meta("a")),
...     Rect(48, 5, 10, 10, meta=Meta("b")))
>>> meant("arrow", [(30, 2), (50, 8)], d)  # from its tail to its head
('b',)
>>> arrow = mark("arrow", [(30, 2), (50, 8)], d, text="Port 12")
>>> arrow.do, arrow.parts, arrow.side
('point_at', ('b',), 'left')
>>> s = edit(Sequence(), [{"op": "add-step", "name": "ends", "caption": "The two ends"},
...                       {"op": "add-action", "step": "ends", "action": arrow}])
>>> s = edit(s, [{"op": "change-action", "step": "ends", "index": 0, "to": {"for_s": 2}}])  # slower
>>> s.step("ends").actions[0].for_s
2
>>> place(s, d, 1.0)  # an action drawn at 1 s goes after the first one of that step
('ends', 1)

This module is provisional: names may change before it is stable.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping
from collections.abc import Sequence as Items
from dataclasses import dataclass, fields, replace
from inspect import signature
from itertools import pairwise
from typing import Any

from .. import serialize
from ..precision import at_least, round_down, round_up
from ._callouts import SIDES, bounds, is_page, line_points
from .animate import Timeline
from .drawing import Drawing
from .sequence import (
    _GONE_S,
    _HELD_S,
    _TAKES,
    Action,
    Moment,
    Sequence,
    SequenceError,
    Step,
    View,
    Waypoint,
    moments,
)
from .shapes import Arc, Curve, Group, Line, Polyline
from .transform import IDENTITY, Transform

__all__ = ["MARKS", "OPS", "edit", "insert", "mark", "meant", "place", "retime", "retime_step",
           "say"]  # fmt: skip

Point = tuple[float, float]
Box = tuple[float, float, float, float]

# What a person draws, and the action it stands for
MARKS = {"arrow": "point_at", "circle": "ring", "label": "label", "box": "zoom", "path": "travel"}
_REACH = 0.01  # how near a line a mark must be to mean it, as a share of the drawing's size
_BEND = 0.005  # how far a path may be from the one drawn, once its small shakes are out
_LINES = (Line, Polyline, Curve, Arc)
_SAID = {
    "show": "Show", "hide": "Hide", "draw_in": "Draw", "slide_in": "Slide in", "travel": "Move",
    "flow": "Light along", "set_state": "Change", "point_at": "Arrow to", "ring": "Ring around",
    "label": "Label on", "spotlight": "Light up", "pulse": "Pulse", "tour": "Follow",
    "zoom": "Zoom to",
}  # fmt: skip


def meant(kind: str, points: Items[Point], drawing: Drawing) -> tuple[str, ...]:
    """The parts that a mark could be about, by id, the likeliest first.

    An arrow and a label mean the smallest part at their point, then what holds it. A line counts
    as being where it runs, and comes first. A circle and a box mean the part they fit best.
    A path means the parts where it starts, then those where it ends.

    Parameters
    ----------
    kind
        What was drawn: ``"arrow"``, ``"circle"``, ``"label"``, ``"box"`` or ``"path"``.
    points
        Where, in the drawing's units: the tail and head of an arrow, two opposite corners of the
        box or of that around a circle, the point of a label, or the points of a path.
    drawing
        The drawing it is on.

    Returns
    -------
    tuple[str, ...]
        The ids; empty when there is no part there.

    Raises
    ------
    SequenceError
        There is no such mark, or it has too few points.
    """
    _checked(kind, points)
    if kind == "path":
        return _once(name for p in (points[0], points[-1]) for name in meant("label", [p], drawing))
    parts = list(_parts(drawing))
    if kind in ("circle", "box"):
        (ax, ay), (bx, by) = points[0], points[-1]
        around = min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)
        shared = [(_overlap(around, box), -n, name) for n, (name, box, _) in enumerate(parts)]
        return _once(name for share, _, name in sorted(shared, reverse=True) if share > 0)
    x, y = points[-1]
    reach = _REACH * math.sqrt(drawing.view[2] * drawing.view[3])
    on, under = [], []
    for n, (name, (x0, y0, x1, y1), line) in enumerate(parts):
        if line:
            if (away := min(_away((x, y), a, b) for a, b in pairwise(line))) <= reach:
                on.append((away, n, name))
        elif x0 <= x <= x1 and y0 <= y <= y1:
            under.append(((x1 - x0) * (y1 - y0), -n, name))
    return _once(name for _, _, name in [*sorted(on), *sorted(under)])


def mark(kind: str, points: Items[Point], drawing: Drawing, *, text: str = "",
         part: str = "") -> Action:  # fmt: skip
    """The action that a mark stands for: ``point_at`` for an arrow, ``ring`` for a circle and
    ``label`` for a label, which stay until their step ends, and ``zoom`` for a box, to the area
    drawn unless a ``part`` is named. A path is a ``travel`` of the part it starts on, or of the
    one it ends on, which then comes in along it to its place; with words it is a ``tour``, which
    shows them where it ends.

    Parameters
    ----------
    kind
        What was drawn, as in ``meant``.
    points
        Where, as in ``meant``. An arrow comes from the side that it was drawn from.
    drawing
        The drawing it is on.
    text
        Words for it. A label needs them, and a circle and a box take none.
    part
        The id of the part it is about, when that is not the likeliest one.

    Returns
    -------
    Action
        The action.

    Raises
    ------
    SequenceError
        There is no part there, or the words don't fit the mark.
    """
    found = meant(kind, points, drawing)
    if part and part not in {name for name, _, _ in _parts(drawing)}:
        raise SequenceError(f"No part of the drawing has id {part!r}.")
    if kind == "box":
        if text:
            raise SequenceError("zoom takes no text.")
        if part:
            return Action("zoom", (part,))
        return Action("zoom", path=tuple(Waypoint(*p) for p in (points[0], points[-1])))
    if not (part or found):
        raise SequenceError("There is no part there. Mark one that the drawing names.")
    if kind == "path":
        name = part or found[0]
        starts = meant("label", points[:1], drawing)
        ends = meant("label", points[-1:], drawing)
        near = _BEND * math.sqrt(drawing.view[2] * drawing.view[3])
        way = _smooth(points, near)
        if len(way) < 2 or (way[0] == way[-1] and len(way) == 2):
            raise SequenceError("Draw a path with some length.")
        stops = [Waypoint(round(x, 1), round(y, 1)) for x, y in way]
        if text:
            stops[-1] = replace(stops[-1], note=text)
        return Action("tour" if text else "travel", (name,), path=tuple(stops),
                      into_place=name in ends and name not in starts)  # fmt: skip
    more: dict[str, Any] = {"text": text} if text else {}
    if kind == "arrow":
        (ax, ay), (bx, by) = points[0], points[-1]
        dx, dy = ax - bx, ay - by
        if long := math.hypot(dx, dy):  # towards the tail
            more["side"] = max(SIDES, key=lambda s: (SIDES[s][0] * dx + SIDES[s][1] * dy) / long)
    return Action(MARKS[kind], (part or found[0],), stay="step", **more)  # type: ignore[arg-type]


def place(sequence: Sequence, drawing: Drawing, at_s: float) -> tuple[str, int]:
    """Where an action goes that was drawn at a moment: the step that plays then, and the index in
    its actions, after those that have started.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The drawing it explains.
    at_s
        The moment, in seconds from the start of the animation.

    Returns
    -------
    tuple[str, int]
        The step's name and the index.

    Raises
    ------
    SequenceError
        The sequence has no steps, or an action can't be done.
    """
    when = _when(sequence, drawing)
    if not when:
        raise SequenceError("The sequence has no steps yet.")
    now = next((m for m in when if at_s <= m.end_s), when[-1])
    return now.step, sum(start <= at_s for start in now.starts_s)


def say(action: Action, names: Mapping[str, str] | None = None) -> str:
    """An action in a few words, for a list of them.

    Parameters
    ----------
    action
        The action.
    names
        What to call a part instead of its id, by its id.

    Returns
    -------
    str
        What it does, to which parts, with its text.

    Examples
    --------
    >>> say(Action("point_at", ("rack:A",), text="Start here"))
    'Arrow to rack:A: “Start here”'
    >>> say(Action("ring", ("rack:A",)), {"rack:A": "Rack A"})
    'Ring around Rack A'
    >>> say(Action("show", kind="device"))
    'Show every device'
    >>> say(Action("zoom"))
    'Zoom to the whole drawing'
    """
    if action.do == "zoom" and not (action.parts or action.kind or action.style or action.layer):
        return f"Zoom to {'an area' if action.path else 'the whole drawing'}"
    named = [
        ", ".join((names or {}).get(part, part) for part in action.parts),
        action.kind and f"every {action.kind}",
        action.style and f"style {action.style}",
        action.layer and f"layer {action.layer}",
    ]
    out = f"{_SAID[action.do]} {', '.join(filter(None, named))}"
    if action.state:
        out += f" to {action.state}"
    return f"{out}: “{action.text}”" if action.text else out


# --- changes --------------------------------------------------------------------------------------

# Each change, with the keys it needs and those it may have
OPS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "add-step": (("name",), ("caption", "pause_s", "cites", "before")),
    "change-step": (("name",), ("to", "caption", "pause_s", "cites")),
    "move-step": (("name",), ("before",)),
    "remove-step": (("name",), ()),
    "add-action": (("step", "action"), ("index",)),
    "change-action": (("step", "index", "to"), ()),
    "remove-action": (("step", "index"), ()),
    "change": ((), ("name", "hold_s")),
    "add-view": (("name", "x_mm", "y_mm", "width_mm", "height_mm"), ()),
    "remove-view": (("name",), ()),
}


def edit(sequence: Sequence, edits: Iterable[Mapping[str, Any]]) -> Sequence:
    """A sequence with changes made to it, all or none.

    Parameters
    ----------
    sequence
        The sequence. It is left unchanged.
    edits
        The changes, in order, each a mapping with an ``op``:

        - ``add-step``: a ``name``, and its ``caption``, ``pause_s`` and ``cites``; ``before``
          another step, or last
        - ``change-step``: the ``name`` of the step, and what changes of it; ``to`` is a new name
        - ``move-step``: the ``name`` of the step, ``before`` another, or last
        - ``remove-step``: its ``name``
        - ``add-action``: the ``step``, and the ``action``, an ``Action`` or its fields; at an
          ``index``, or last
        - ``change-action``: the ``step``, the ``index`` of the action in it, and ``to``, the
          fields that change
        - ``remove-action``: the ``step`` and the ``index``
        - ``change``: the ``name`` of the sequence or its ``hold_s``
        - ``add-view``: a ``name`` for a place of the camera, and its ``x_mm``, ``y_mm``,
          ``width_mm`` and ``height_mm``; one of that name is replaced
        - ``remove-view``: its ``name``

    Returns
    -------
    Sequence
        The changed sequence.

    Raises
    ------
    SequenceError
        A change can't be made, with which one it is.
    """
    for n, e in enumerate(edits, 1):
        try:
            sequence = _edited(sequence, dict(e))
        except (SequenceError, serialize.SerializationError, TypeError) as x:
            raise SequenceError(f"Edit {n}: {x}") from None
    return sequence


def _edited(s: Sequence, e: dict[str, Any]) -> Sequence:
    op = e.pop("op", "")
    if op not in OPS:
        raise SequenceError(f"There is no op {op!r}; use one of {', '.join(OPS)}.")
    needs, takes = OPS[op]
    if lacking := [k for k in needs if k not in e]:
        raise SequenceError(f"{op} needs {', '.join(lacking)}.")
    if extra := [k for k in e if k not in (*needs, *takes)]:
        raise SequenceError(f"{op} takes no {', '.join(extra)}.")
    if op == "change":
        return _read(Sequence, s, e)
    if op in ("add-view", "remove-view"):
        kept = [v for v in s.views if v.name != e["name"]]
        if op == "add-view":
            kept.append(_read(View, None, e))
        elif len(kept) == len(s.views):
            raise SequenceError(f"There is no view {e['name']!r} in this sequence.")
        return replace(s, views=tuple(kept))
    steps = list(s.steps)
    if op == "add-step":
        before = e.pop("before", "")
        return _put(s, steps, _read(Step, None, e), before)
    step = s.step(e.pop("step", "") or e.pop("name", ""))
    at = steps.index(step)
    if op == "remove-step":
        del steps[at]
    elif op == "move-step":
        if e.get("before", "") != step.name:
            del steps[at]
            return _put(s, steps, step, e.get("before", ""))
    elif op == "change-step":
        steps[at] = _read(Step, step, {"name": e.pop("to", step.name), **e})
    else:
        actions = list(step.actions)
        index = e.get("index", len(actions))
        most = len(actions) - (op != "add-action")
        if not isinstance(index, int) or not 0 <= index <= most:
            raise SequenceError(f"Step {step.name!r} has no action {index}.")
        if op == "add-action":
            new = e["action"]
            actions.insert(index, new if isinstance(new, Action) else _read(Action, None, new))
        elif op == "change-action":
            actions[index] = _read(Action, actions[index], e["to"])
        else:
            del actions[index]
        steps[at] = replace(step, actions=tuple(actions))
    return replace(s, steps=tuple(steps))


def _put(s: Sequence, steps: list[Step], step: Step, before: str) -> Sequence:
    """The sequence with ``steps`` and one more, before another or last."""
    names = [i.name for i in steps]
    if before and before not in names:
        raise SequenceError(f"There is no step {before!r} in this sequence.")
    steps.insert(names.index(before) if before else len(steps), step)
    return replace(s, steps=tuple(steps))


def _read[T: (Sequence, Step, Action, View)](
    kind: type[T], was: T | None, said: Mapping[str, Any]
) -> T:
    """A piece of a sequence, with the fields ``said``, as plain data or not, put over ``was``."""
    if not isinstance(said, Mapping):
        raise SequenceError(f"Give the fields of the {kind.__name__.lower()} by their names.")
    known = {f.name for f in fields(kind)}
    if wrong := [k for k in said if k not in known]:
        raise SequenceError(f"There is no field {', '.join(wrong)}.")
    data = {**(serialize._encode(was) if was else {}), **serialize._encode(dict(said))}
    out: T = serialize.decode({k: v for k, v in data.items() if v is not None}, kind)
    return out


# --- on a timeline --------------------------------------------------------------------------------

_LEAST_S = 0.1  # the shortest that stretching makes an action
_PAUSE_S = Step("s").pause_s
_FLASH_S = 1 / 3  # a pulse is no faster, as ``Timeline.pulse`` says
_CALLS = ("point_at", "ring", "label", "spotlight")  # they come, stay a while and go


@dataclass
class _Bar:
    """An action on a timeline: where it was in its step, when it starts and when the action after
    it can start."""

    action: Action
    start_s: float
    free_s: float


def _when(sequence: Sequence, drawing: Drawing) -> list[Moment]:
    """When each step plays. Looks and the values in captions take no time, and can need style
    sheets and data that only the caller has, so they are left out."""
    plain = (replace(step, look="", values=()) for step in sequence.steps)
    return moments(replace(sequence, steps=tuple(plain)), drawing)


def insert(sequence: Sequence, drawing: Drawing, action: Action, at_s: float
           ) -> tuple[Sequence, str, int]:  # fmt: skip
    """A sequence with an action that starts at a moment, in the step that plays then. What is
    there already stays where it is, unless the step has to last longer.

    Parameters
    ----------
    sequence
        The sequence, with a step or more.
    drawing
        The drawing it explains.
    action
        The action.
    at_s
        When it starts, in seconds from the start of the animation.

    Returns
    -------
    tuple[Sequence, str, int]
        The changed sequence, and the step and the index that the action has in it.

    Raises
    ------
    SequenceError
        The sequence has no steps, or an action can't be done.
    """
    was = _when(sequence, drawing)
    step = _at(was, at_s).step
    tried = _with_step(sequence, step, actions=(*sequence.step(step).actions, action))
    now = next(m for m in _when(tried, drawing) if m.step == step)
    return _timed(sequence, was, _Bar(action, at_s, at_s + _free(action, now, -1)))


def retime(sequence: Sequence, drawing: Drawing, step: str, index: int, *,
           start_s: float | None = None, end_s: float | None = None
           ) -> tuple[Sequence, str, int]:  # fmt: skip
    """Move an action on the timeline, or stretch it, and leave the others where they are. Moved
    past the end of its step, it goes into the step that plays then. A step's pause takes up the
    difference, so the steps after it stay too, unless the step has to last longer.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The drawing it explains.
    step
        The step the action is in.
    index
        Its place among the step's actions.
    start_s
        When it starts, in seconds from the start of the animation; by default as now.
    end_s
        When it ends. By default it takes as long as it does now. A callout that ends with its
        step or later stays until the step's end.

    Returns
    -------
    tuple[Sequence, str, int]
        The changed sequence, and the step and the index that the action has in it now.

    Raises
    ------
    SequenceError
        There is no such action, or it can't be done then.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Meta, Rect
    >>> d = Drawing(view=(0, 0, 60, 20)).add(Rect(2, 5, 10, 10, meta=Meta("a")),
    ...     Rect(48, 5, 10, 10, meta=Meta("b")))
    >>> s = Sequence(steps=(Step("ends", actions=(Action("show", ("a",), for_s=1),
    ...                                           Action("show", ("b",), for_s=1))),))
    >>> [(m.starts_s, m.ends_s) for m in moments(s, d)]
    [((0.0, 1.0), (1.0, 2.0))]
    >>> s, step, index = retime(s, d, "ends", 0, start_s=0.5, end_s=3)
    >>> [(m.starts_s, m.ends_s) for m in moments(s, d)]
    [((0.5, 1.0), (3.0, 2.0))]
    """
    action = _action(sequence, step, index)
    was = _when(sequence, drawing)
    now = next(m for m in was if m.step == step)
    lasts = _free(action, now, index)
    start = now.starts_s[index] if start_s is None else max(start_s, 0.0)
    if end_s is not None:
        action = _stretched(action, now, index, start, end_s)
        tried = list(sequence.step(step).actions)
        tried[index] = action
        when = _when(_with_step(sequence, step, actions=tuple(tried)), drawing)
        lasts = _free(action, next(m for m in when if m.step == step), index)
    return _timed(sequence, was, _Bar(action, start, start + lasts), (step, index))


def retime_step(sequence: Sequence, drawing: Drawing, step: str, end_s: float) -> Sequence:
    """A sequence whose step ends at a moment, or when its last action is done if that is later.
    The steps after it move along.

    Parameters
    ----------
    sequence
        The sequence.
    drawing
        The drawing it explains.
    step
        The step.
    end_s
        When it ends, in seconds from the start of the animation.

    Returns
    -------
    Sequence
        The changed sequence.

    Raises
    ------
    SequenceError
        There is no such step, or an action can't be done.
    """
    sequence.step(step)
    now = next(m for m in _when(sequence, drawing) if m.step == step)
    return _with_step(sequence, step, pause_s=_tidy(max(end_s - now.free_s, 0.0)))


def _timed(s: Sequence, was: list[Moment], new: _Bar, old: tuple[str, int] | None = None
           ) -> tuple[Sequence, str, int]:  # fmt: skip
    """The sequence with an action where its bar is, in place of the ``old`` one, a step and an
    index, and all others when they play now (``was``)."""
    to = _at(was, new.start_s)
    new.free_s += max(to.start_s - new.start_s, 0.0)
    new.start_s = max(new.start_s, to.start_s)
    at = 0
    for m in was:
        if m is not to and not (old and m.step == old[0]):
            continue
        line = [_Bar(a, t, t + _free(a, m, i))
                for i, (a, t) in enumerate(zip(s.step(m.step).actions, m.starts_s, strict=True))
                if (m.step, i) != old]  # fmt: skip
        line.sort(key=lambda b: b.start_s)
        if m is to:
            at = sum(b.start_s <= new.start_s for b in line)
            line.insert(at, new)
        actions, free = _in_turn(line, m.start_s)
        # A step that an added action makes longer pauses again, for time to read it.
        most = _PAUSE_S if old is None and free > m.end_s else 0.0
        s = _with_step(s, m.step, actions=actions, pause_s=_tidy(max(m.end_s - free, most)))
    return s, to.step, at


def _in_turn(line: list[_Bar], began: float) -> tuple[tuple[Action, ...], float]:
    """Actions that start when their bars do: after all before them where they did that and still
    can, else so long after the one before; and when the last one is done."""
    last = free = began
    out = []
    for b in line:
        after = b.action.start == "after" and at_least(b.start_s, free)
        delay = _tidy(max(b.start_s - (free if after else last), 0.0))
        out.append(replace(b.action, start="after" if after else "with", delay_s=delay))
        last, free = b.start_s, max(free, b.free_s)
    return tuple(out), free


def _free(a: Action, m: Moment, index: int) -> float:
    """How long after an action starts the next one can: it waits for no callout that stays."""
    if a.stay:
        return _for_s(a)
    return m.ends_s[index] - m.starts_s[index]


def _for_s(a: Action) -> float:
    """How long an action takes, for each part and time, when it doesn't say."""
    if a.for_s is not None:
        return a.for_s
    usual: float = signature(getattr(Timeline, a.do)).parameters["for_s"].default
    return _HELD_S if a.stay else usual


def _stretched(a: Action, m: Moment, index: int, start: float, end: float) -> Action:
    """An action that takes from a start to an end."""
    if "for_s" not in _TAKES[a.do]:
        return a  # a change of state takes no time
    wanted = max(end - start, _LEAST_S)
    if a.do in _CALLS:
        if end >= m.end_s - 0.05:
            return replace(a, stay="step", stay_s=None)
        come = min(_for_s(a), wanted / 3)
        go = come if a.do == "spotlight" else _GONE_S
        return replace(a, for_s=_tidy(come), stay="", stay_s=_tidy(max(wanted - come - go, 0.0)))
    was = m.ends_s[index] - m.starts_s[index]
    if a.do == "pulse":
        times = a.times or signature(Timeline.pulse).parameters["times"].default
        # With less room for them, there are fewer pulses, not faster ones.
        most = max(min(times, round_down(wanted / _FLASH_S)), 1)
        return replace(a, times=most, for_s=_up(max(wanted / most, _FLASH_S)))
    return replace(a, for_s=_tidy(max(_for_s(a) + wanted - was, _LEAST_S)))


def _at(when: list[Moment], at_s: float) -> Moment:
    """The step that plays at a moment."""
    if not when:
        raise SequenceError("The sequence has no steps yet.")
    return [m for m in when if m.start_s <= max(at_s, 0.0)][-1]


def _action(s: Sequence, step: str, index: int) -> Action:
    actions = s.step(step).actions
    if not 0 <= index < len(actions):
        raise SequenceError(f"Step {step!r} has no action {index}.")
    return actions[index]


def _with_step(s: Sequence, name: str, **changes: Any) -> Sequence:
    return replace(s, steps=tuple(replace(i, **changes) if i.name == name else i
                                  for i in s.steps))  # fmt: skip


def _tidy(seconds: float) -> float:
    return round(seconds, 3)


def _up(seconds: float) -> float:
    return round_up(seconds * 1000) / 1000


# --- where the parts are --------------------------------------------------------------------------


def _checked(kind: str, points: Items[Point]) -> None:
    if kind not in MARKS:
        raise SequenceError(f"There is no mark {kind!r}; use one of {', '.join(MARKS)}.")
    if len(points) < (1 if kind == "label" else 2):
        raise SequenceError(f"A mark of kind {kind} takes two points.")


def _parts(d: Drawing) -> Iterator[tuple[str, Box, list[Point]]]:
    """Each part with an id, the box around it and, for a line, the points it runs through, from
    the outermost in."""

    def visit(items: Iterable[Any], t: Transform) -> Iterator[tuple[str, Box, list[Point]]]:
        for it in items:
            meta = getattr(it, "meta", None)
            line = line_points(it, t) if isinstance(it, _LINES) else []
            if meta and meta.id and (box := bounds(d, it, t)) and (line or not is_page(d, box)):
                yield meta.id, box, line
            if isinstance(it, Group):
                yield from visit(it.items, t @ it.transform)

    return visit(d.items, IDENTITY)


def _once(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(names))


def _overlap(a: Box, b: Box) -> float:
    """What two boxes share, as a part of what they cover together."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    both = sum((c[2] - c[0]) * (c[3] - c[1]) for c in (a, b)) - w * h
    return w * h / both


def _smooth(points: Items[Point], near: float) -> list[Point]:
    """The points of a line drawn by hand that matter: those farther than ``near`` from a straight
    line between the others (Ramer, Douglas and Peucker)."""
    keep = {0, len(points) - 1}
    todo = [(0, len(points) - 1)]
    while todo:
        a, b = todo.pop()
        far = max(range(a + 1, b), default=None,
                  key=lambda i: _away(points[i], points[a], points[b]))  # fmt: skip
        if far is not None and _away(points[far], points[a], points[b]) > near:
            keep.add(far)
            todo += [(a, far), (far, b)]
    return [points[i] for i in sorted(keep)]


def _away(p: Point, a: Point, b: Point) -> float:
    """How far a point is from a straight line between two others."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    long2 = dx * dx + dy * dy
    s = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / long2)) if long2 else 0.0
    return math.dist(p, (a[0] + s * dx, a[1] + s * dy))
