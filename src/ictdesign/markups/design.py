"""Markups on a design itself: the clouds, callouts, arrows and notes a reviewer leaves on its
drawing before there is a PDF to mark.

A ``DesignMarkup`` says which part of the design it is about, by name, so a program reads "a
cloud on R2" and not a picture, and it keeps where that part was (its ``Anchor``), so it can
move with the part when the design changes. ``DesignMarkups`` holds all of a design's markups as
one record (``ictdesign.serialize``, format ``ictdesign.markups``), kept beside the design and
never part of it: closing a markup changes nothing in the design.

Markups read from a PDF are ``markups.read.Markup``, in the page's points.

>>> from ictdesign import serialize
>>> cloud = DesignMarkup(1, "cloud", ((700, 580), (1500, 1020)), comment="Room for a third rack?",
...                      by="Sam", parts=({"kind": "item", "name": "R2"},),
...                      anchors=(Anchor(("item", "R2"), 762, 609.6),))
>>> kept = DesignMarkups((cloud,))
>>> serialize.loads(serialize.dumps(kept)) == kept
True
>>> [m.number for m in kept.markups if m.open]
[1]

A markup's ``status`` says how far it is: whoever does the work marks it ``done``, and ``closed``
is for its author to say. ``to`` says who it is for.

This module is provisional: names may change before it is released.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from math import hypot, pi, sqrt
from typing import Literal

from ..errors import ICTDesignError

__all__ = ["Anchor", "DesignMarkup", "DesignMarkupError", "DesignMarkups", "MarkupReply",
           "SETTLED", "area_m2", "length_mm"]  # fmt: skip

# How many points a kind has, at least and at most.
_ONE, _TWO, _PATH = (1, 1), (2, 2), (2, None)
_POINTS: dict[str, tuple[int, int | None]] = {
    "dot": _ONE, "cloud": _TWO, "rectangle": _TWO, "highlight": _TWO, "callout": _TWO,
    "arrow": _TWO, "dimension": _TWO, "pen": _PATH, "text": _ONE, "stamp": _ONE, "line": _TWO,
    "ellipse": _TWO, "polyline": _PATH, "polygon": (3, None), "count": (1, None),
}  # fmt: skip
_BOXES = ("cloud", "rectangle", "highlight", "ellipse")  # two corners

Status = Literal["open", "waiting", "done", "closed", "declined"]
SETTLED = ("closed", "declined")  # the statuses that need nothing more from anyone


class DesignMarkupError(ICTDesignError):
    """A markup that can't be: too few points for its kind, or a number used twice."""


@dataclass(frozen=True, slots=True)
class MarkupReply:
    """An answer to a markup: who it is ``by`` and its ``text``. One that changed the markup's
    ``status`` says to what, and may have no text. ``date`` is when, as ISO 8601."""

    by: str
    text: str
    status: Status | Literal[""] = ""
    date: str = ""


@dataclass(frozen=True, slots=True)
class Anchor:
    """What a point of a markup moves with. ``part`` is the part's kind, then what names it: the
    name of an item, rack, device or guide; the device, side and number of a port. ``x_mm`` and
    ``y_mm`` are the top left corner of the part's box in the drawing when the points were
    right."""

    part: tuple[str, ...]
    x_mm: float
    y_mm: float


@dataclass(frozen=True, slots=True)
class DesignMarkup:
    """One markup, by its ``number`` in the design.

    ``points_mm`` are in the drawing it is on, x to the right and y down: the point of a ``dot``;
    two opposite corners of a ``cloud``, ``rectangle`` or ``highlight``; what a ``callout`` is
    about, then the middle of its text; the tail and head of an ``arrow``; the ends of a
    ``dimension``; the path of a ``pen``. ``rack`` and ``face`` name the elevation it is on;
    without a ``rack`` it is on the drawing of the whole design. ``floor`` names the floor plan it
    is on instead, of the building in the file ``building`` whose model has the id
    ``building_id``.

    ``parts`` are what it is about and ``tail`` what an arrow or a dimension starts on, each as
    the drawing told it (a ``kind`` and its data) at the design's ``revision``. ``anchors`` holds
    one for the whole markup, or one for each end of an arrow or a dimension, or for each point of
    a count; None stands for a point on nothing.

    ``status`` is ``open`` until someone deals with it, ``waiting`` while its author owes an
    answer, ``done`` when whoever did the work says so, ``closed`` when its author agrees, or
    ``declined``. ``open`` follows from it: False once it is closed or declined. ``to`` says who it
    is for: the ``agent`` or colleague working on the design, its author (``self``), as a
    reminder, or ``others``, for a marked-up copy. ``date`` is when it was made, as ISO 8601.

    ``color`` and ``fill`` are as ``#1257a8``, or empty for what whoever draws it uses.
    ``weight`` is how many times as heavy as usual its lines are, and ``opacity``, from 0 to 1,
    is that of the fill."""

    number: int
    kind: Literal[
        "dot", "cloud", "rectangle", "highlight", "callout", "arrow", "dimension", "pen", "text",
        "stamp", "line", "ellipse", "polyline", "polygon", "count",
    ]  # fmt: skip
    points_mm: tuple[tuple[float, float], ...]
    comment: str = ""
    by: str = ""
    revision: int = 1
    rack: str = ""
    face: Literal["front", "rear"] = "front"
    parts: tuple[dict[str, str], ...] = ()
    tail: tuple[dict[str, str], ...] = ()
    anchors: tuple[Anchor | None, ...] = ()
    replies: tuple[MarkupReply, ...] = ()
    open: bool = True
    status: Status = "open"
    to: Literal["agent", "self", "others"] = "agent"
    date: str = ""
    floor: str = ""
    building: str = ""
    building_id: str = ""
    color: str = ""
    weight: float = 1.0
    fill: str = ""
    opacity: float = 0.25

    @property
    def length_mm(self) -> float:
        """How long it is: from end to end along its line, or round the outside of a closed
        shape. 0 for a kind that has no length, as a dot."""
        return length_mm(self.kind, self.points_mm)

    @property
    def area_m2(self) -> float:
        """The area of a closed shape; 0 for the rest."""
        return area_m2(self.kind, self.points_mm)

    def __post_init__(self):
        if not self.open and self.status == "open":  # only said to be closed
            object.__setattr__(self, "status", "closed")
        object.__setattr__(self, "open", self.status not in SETTLED)
        if self.floor and self.rack:
            raise DesignMarkupError("A markup is on a rack or on a floor, not both.")
        least, most = _POINTS[self.kind]
        if len(self.points_mm) < least or (most and len(self.points_mm) > most):
            words = {1: "one point", 2: "two points", 3: "three points"}[least]
            need = words if most else f"{words} or more"
            raise DesignMarkupError(f"A {self.kind} takes {need}.")
        ends = 2 if self.kind in ("arrow", "dimension") else 1
        ends = len(self.points_mm) if self.kind == "count" else ends  # each on its own part
        for color in filter(None, (self.color, self.fill)):
            if not re.fullmatch("#[0-9a-fA-F]{6}", color):
                raise DesignMarkupError(f"“{color}” is not a color as #1257a8.")
        if not (self.weight > 0 and 0 <= self.opacity <= 1):
            raise DesignMarkupError("A weight is over 0, and an opacity from 0 to 1.")
        if len(self.anchors) not in (0, 1, ends):
            raise DesignMarkupError(f"A {self.kind} has up to {ends} anchor(s).")
        if any("kind" not in p for p in (*self.parts, *self.tail)):
            raise DesignMarkupError("Each part of a markup needs its kind.")


@dataclass(frozen=True, slots=True)
class DesignMarkups:
    """The markups on one design, open and closed, each with a number of its own. ``last`` is
    the highest number given so far, so that the number of a deleted one is not used again; it
    is worked out when left at 0."""

    markups: tuple[DesignMarkup, ...] = ()
    last: int = 0

    def __post_init__(self):
        numbers = [m.number for m in self.markups]
        if twice := sorted({n for n in numbers if numbers.count(n) > 1}):
            raise DesignMarkupError(f"Two markups are number {twice[0]}.")
        if min(numbers, default=1) < 1:
            raise DesignMarkupError("Markups are numbered from 1.")
        object.__setattr__(self, "last", max([self.last, *numbers]))


def length_mm(kind: str, points_mm: Sequence[tuple[float, float]]) -> float:
    """The length of a kind of markup through some points: along a line, or round the outside of
    a closed shape.

    Parameters
    ----------
    kind
        One of the kinds of a `DesignMarkup`.
    points_mm
        Its points, as x and y.

    Returns
    -------
    float
        The length. 0 for a kind that has none, as a dot or a count. That of an ellipse is
        Ramanujan's approximation, within 0.5% however flat it is.

    Examples
    --------
    >>> length_mm("polyline", [(0, 0), (3000, 0), (3000, 4000)])
    7000.0
    """
    if kind in ("dot", "text", "stamp", "count"):
        return 0.0
    if kind in _BOXES:
        (x0, y0), (x1, y1) = points_mm
        w, h = abs(x1 - x0), abs(y1 - y0)
        if kind != "ellipse":
            return 2.0 * (w + h)
        a, b = w / 2, h / 2
        return pi * (3 * (a + b) - sqrt((3 * a + b) * (a + 3 * b)))
    ends = [*points_mm, points_mm[0]] if kind == "polygon" else points_mm
    return float(sum(hypot(c - a, d - b) for (a, b), (c, d) in pairwise(ends)))


def area_m2(kind: str, points_mm: Sequence[tuple[float, float]]) -> float:
    """The area that a kind of markup encloses. The sides of a polygon must not cross.

    Parameters
    ----------
    kind
        One of the kinds of a `DesignMarkup`.
    points_mm
        Its points, as x and y.

    Returns
    -------
    float
        The area; 0 for a kind that encloses none, as a line.

    Examples
    --------
    >>> area_m2("polygon", [(0, 0), (4000, 0), (4000, 3000)])
    6.0
    """
    if kind in _BOXES:
        (x0, y0), (x1, y1) = points_mm
        box = abs(x1 - x0) * abs(y1 - y0) / 1e6
        return box * pi / 4 if kind == "ellipse" else box
    if kind != "polygon":
        return 0.0
    ends = [*points_mm, points_mm[0]]
    return abs(sum(a * d - c * b for (a, b), (c, d) in pairwise(ends))) / 2e6
