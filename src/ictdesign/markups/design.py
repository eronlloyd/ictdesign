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

This module is provisional: names may change before it is released.
"""

from dataclasses import dataclass
from typing import Literal

from ..errors import ICTDesignError

__all__ = ["Anchor", "DesignMarkup", "DesignMarkupError", "DesignMarkups", "MarkupReply"]

# How many points a kind has, at least and at most.
_ONE, _TWO, _PATH = (1, 1), (2, 2), (2, None)
_POINTS: dict[str, tuple[int, int | None]] = {
    "dot": _ONE, "cloud": _TWO, "rectangle": _TWO, "highlight": _TWO, "callout": _TWO,
    "arrow": _TWO, "dimension": _TWO, "pen": _PATH,
}  # fmt: skip


class DesignMarkupError(ICTDesignError):
    """A markup that can't be: too few points for its kind, or a number used twice."""


@dataclass(frozen=True, slots=True)
class MarkupReply:
    """An answer to a markup: who it is ``by`` and its ``text``."""

    by: str
    text: str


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
    without a ``rack`` it is on the drawing of the whole design.

    ``parts`` are what it is about and ``tail`` what an arrow or a dimension starts on, each as
    the drawing told it (a ``kind`` and its data) at the design's ``revision``. ``anchors`` holds
    one for the whole markup, or one for each end of an arrow or a dimension; None stands for a
    point on nothing."""

    number: int
    kind: Literal["dot", "cloud", "rectangle", "highlight", "callout", "arrow", "dimension", "pen"]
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

    def __post_init__(self):
        least, most = _POINTS[self.kind]
        if len(self.points_mm) < least or (most and len(self.points_mm) > most):
            need = {1: "one point", 2: "two points"}[least] if most else "two points or more"
            raise DesignMarkupError(f"A {self.kind} takes {need}.")
        ends = 2 if self.kind in ("arrow", "dimension") else 1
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
