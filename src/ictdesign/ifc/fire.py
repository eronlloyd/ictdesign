"""The fire-rated walls of an architect's IFC model, as the rated barriers firestop needs.

A wall's rating is the ``FireRating`` of its ``Pset_WallCommon``, or of its type's. It is a label
that people type, so ``rating_h`` reads the usual ways to write one and nothing else:

>>> [rating_h(t) for t in ("1 HR", "2-hour", "1 1/2 h", "90 min", "REI 60", "NR")]
[1.0, 2.0, 1.5, 1.5, 1.0, 0.0]
>>> rating_h("60"), rating_h("per code")  # of what? it doesn't say
(None, None)

``fire_ratings`` gives each rated wall as a ``pathways.firestop.RatedBarrier``. Put them in a
layout's ``barriers`` and a floor plan flags them, and ``pathways.firestop`` finds each place a
pathway passes through one. What the model doesn't say is never taken as "not rated": those walls
are listed as ``unknown``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING

from .model import Element, IfcModel
from .site import _Shape, _unlike

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..pathways.firestop import RatedBarrier

__all__ = ["FireRatings", "fire_ratings", "rating_h"]

_WALL_CLASSES = ("IfcWall", "IfcWallStandardCase", "IfcWallElementedCase", "IfcCurtainWall")
_NOT_RATED = {"nr", "n r", "non rated", "not rated", "nonrated", "unrated", "none", "no", "0",
              "0 h", "0 hr", "0 hour"}  # fmt: skip
_NUMBER = r"(\d+(?:\.\d+)?|\d+ \d/\d|\d/\d)"
_HOURS = re.compile(rf"{_NUMBER} ?(?:h|hr|hrs|hour|hours)(?: rated| rating| fire rated)?")
_MINUTES = re.compile(r"(\d+) ?(?:m|min|mins|minute|minutes)(?: rated| rating| fire rated)?")
_EUROPEAN = re.compile(r"(?:rei|ei|ei1|ei2|re|r|e|f|frl|fd)[ -]?(\d{2,3})")
_STRAIGHT = 0.9  # a footprint that fills less than this of the box along it is no straight wall
_WORDS = (("cmu", "masonry"), ("masonry", "masonry"), ("concrete block", "masonry"),
          ("block", "masonry"), ("brick", "masonry"), ("concrete", "concrete"),
          ("gypsum", "gypsum"), ("gyp", "gypsum"), ("gwb", "gypsum"), ("stud", "gypsum"),
          ("drywall", "gypsum"), ("shaft wall", "gypsum"))  # fmt: skip


@dataclass(frozen=True, slots=True)
class FireRatings:
    """The rated walls of a model as ``barriers``, the names of the walls it says are
    ``not_rated`` and of those it says nothing about (``unknown``), and what a person has
    ``to_verify``."""

    barriers: tuple[RatedBarrier, ...]
    not_rated: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    to_verify: tuple[str, ...] = ()


def rating_h(label: str) -> float | None:
    """The hours a fire rating's label says.

    Parameters
    ----------
    label
        The label, such as ``"1 HR"``, ``"90 min"`` or ``"EI 60"``, whose number is minutes.

    Returns
    -------
    float | None
        The hours, 0 when it says the wall is not rated, and None when it can't be told.
    """
    text = " ".join(label.lower().replace("½", " 1/2").replace("-", " ").replace("/a", "").split())
    text = text.strip(" .")
    if text in _NOT_RATED:
        return 0.0
    if m := _HOURS.fullmatch(text.replace(".", "") if text.endswith(".") else text):
        try:
            return float(sum(Fraction(p) for p in m[1].split()))
        except ZeroDivisionError:
            return None
    if m := _MINUTES.fullmatch(text) or _EUROPEAN.fullmatch(text):
        return int(m[1]) / 60
    return None


def fire_ratings(model: IfcModel) -> FireRatings:
    """The rated walls of one story of a model.

    Parameters
    ----------
    model
        The model, from ``ifc.read``.

    Returns
    -------
    FireRatings
        The barriers, each a line along the middle of its wall in the layout's frame, and what
        the model leaves open.
    """
    from ..pathways.firestop import RatedBarrier

    types = {t.key: t for t in model.types}
    walls = [e for e in model.elements if e.ifc_class in _WALL_CLASSES]
    barriers: list[RatedBarrier] = []
    not_rated: list[str] = []
    unknown: list[str] = []
    to_verify: list[str] = []
    for e, name in zip(walls, _unlike([e.name or "Wall" for e in walls]), strict=True):
        t = types.get(e.type_key)
        label = _label(e.psets) or (_label(t.psets) if t is not None else "")
        if not label:
            unknown.append(name)
            continue
        hours = rating_h(label)
        if hours is None:
            to_verify.append(f"{name}: its fire rating, “{label}”, can't be read as hours.")
            continue
        if not hours:
            not_rated.append(name)
            continue
        shape = _Shape(e, e.geometry or (t.geometry if t is not None else ()))
        line = _middle(e, shape) if shape else None
        if line is None:
            why = "isn't one straight wall" if shape else "has no shape"
            to_verify.append(f"{name} is rated {hours:g} h and {why}: add its barrier by hand.")
            continue
        said = f"{e.name} {e.object_type} {e.description} {t.name if t is not None else ''}".lower()
        built = next((c for w, c in _WORDS if w in said), "")
        if not built:
            to_verify.append(f"{name} is taken as framed gypsum board: the model doesn't say.")
        barriers.append(RatedBarrier(name, line, hours, built))
    return FireRatings(tuple(barriers), tuple(not_rated), tuple(unknown), tuple(to_verify))


def _label(psets) -> str:
    """The ``FireRating`` of a common property set, before one in a tool's own set."""
    found = [(name.endswith("Common"), str(v[1]).strip()) for name, props in psets
             for k, v in props if k.replace(" ", "").lower() == "firerating" and v[1]]  # fmt: skip
    return next((text for _, text in sorted(found, key=lambda f: not f[0]) if text), "")


def _middle(e: Element, s: _Shape) -> tuple[tuple[float, float], ...] | None:
    """The line along the middle of a straight wall, or None when it isn't one."""
    ux, uy = e.x_axis[0], -e.x_axis[1]  # the wall's x axis in the layout frame (y south)
    along = [x * ux + y * uy for x, y in s.outline]
    across = [-x * uy + y * ux for x, y in s.outline]
    a0, a1, c0, c1 = min(along), max(along), min(across), max(across)
    ring = zip(s.outline, (*s.outline[1:], s.outline[0]), strict=True)
    area = abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in ring)) / 2
    if area < _STRAIGHT * (a1 - a0) * (c1 - c0):
        return None
    if c1 - c0 > a1 - a0:
        ux, uy, a0, a1, c0, c1 = -uy, ux, c0, c1, -a1, -a0
    mid = (c0 + c1) / 2
    return tuple((round(a * ux - mid * uy, 1) + 0.0, round(a * uy + mid * ux, 1) + 0.0)
                 for a in (a0, a1))  # fmt: skip
