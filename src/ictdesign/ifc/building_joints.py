"""Where a building model has, or seems to have, an expansion joint.

IFC has no class for an expansion joint: IFC 4.3 has a type for the device that covers one, and
earlier versions have nothing. ``find_joints`` looks for one in four ways, the surest first:

* an element **named** as one (*Expansion joint 2*, *Movement joint*, *EJ-1*) or typed as one
  (``EXPANSION_JOINT_DEVICE``), such as its cover. It is a joint. So is one that Revit has in its
  category *Expansion Joints*: that comes out as an ``IfcBuildingElementProxy``, under whatever name
  its family has, and the file says the category only when it was exported with Revit's own
  properties;
* a long, narrow element **named as a gap** (*Gap 50*): what kind of gap isn't said;
* a **gap in the slab**: two slabs side by side, at one height, with a narrow gap between their
  edges;
* two **lines of columns** close together, each column of one beside a column of the other, as where
  one part of a building ends and the next begins.

The last three are only likely: a gap may be a pour strip, and the columns may hold up a wall.
They count for nothing until somebody confirms them (``spaces.building_joints``).

A part of a pipe, duct or tray that is called an expansion joint is not one of the building's, and
is left out.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import combinations, pairwise
from typing import TYPE_CHECKING

from ..geometry.plan import bounding_box
from ..precision import fmt
from ..spaces.building_joints import BuildingJoint
from .model import Element

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..geometry.plan import Box, Point

__all__ = ["JOINT_CLASSES", "Footprint", "find_joints"]

JOINT_CLASSES = ("IfcDiscreteAccessory", "IfcBuildingElementProxy", "IfcCovering", "IfcMember",
                 "IfcPlate", "IfcOpeningElement", "IfcElementAssembly", "IfcSlab")  # fmt: skip
"""The IFC classes tools write an expansion joint, or the cover over one, as."""

_NAMED = re.compile(r"\b(expansion|movement|seismic)[ _-]*(joints?|gaps?)\b|"
                    r"\bexp\.?[ _-]*(joint|jt)\b|\bEJ[ _-]?\d*\b|EXPANSION_?JOINT",
                    re.IGNORECASE)  # fmt: skip
_CATEGORY = re.compile(r"\bexpansion joints?\b", re.IGNORECASE)  # Revit's, in "Category"
_GAP = re.compile(r"(?<!air )\bgaps?\b", re.IGNORECASE)
_REVIT_ID = re.compile(r":\d+$")  # a Revit name is family:type:id
_LONG_MM = 1000.0  # shorter than this, it is a cover in a wall or a doorway
_SLIM = 4.0  # a joint is at least so many times longer than it is wide
_GAP_MM = (10.0, 300.0)  # between two slabs: less is a pour joint, more is an opening
_LEVEL_MM = 50.0  # two slabs this close in height are one floor
_EDGE_MM = 3000.0  # how far two slabs' edges have to run side by side
_APART_MM = 1500.0  # the farthest apart two lines of columns at a joint stand
_IN_LINE_MM = 100.0  # columns this near one line are in it
_SAME_MM = 1000.0  # two finds this close together are one joint
_BREAK_MM = 1000.0  # pieces of one cover may lie this far apart


@dataclass(frozen=True, slots=True)
class Footprint:
    """An element of a model with the outline of its shape in plan, and how high its top is."""

    of: Element
    outline: tuple[Point, ...]
    top_mm: float = 0.0


@dataclass(frozen=True, slots=True)
class _Find:
    """A straight joint: the axis it runs along (0 for x), where it is across that, and from where
    to where it runs."""

    axis: int
    at_mm: float
    start: float
    end: float
    width_mm: float | None
    name: str
    found: str
    keys: tuple[str, ...]

    def joint(self) -> BuildingJoint:
        ends = ((v, self.at_mm) if self.axis == 0 else (self.at_mm, v)
                for v in (self.start, self.end))  # fmt: skip
        return BuildingJoint(self.name, tuple(ends), self.width_mm, found=self.found,
                             source_id="+".join(self.keys))  # fmt: skip


def named(e: Element) -> bool:
    """Whether an element's name or type says that it is an expansion joint of the building."""
    if e.ifc_class not in JOINT_CLASSES:
        return False
    return bool(_NAMED.search(_said(e))) or any(
        k == "Category" and _CATEGORY.search(str(v[1])) for _, props in e.psets for k, v in props
    )


def named_gap(e: Element) -> bool:
    """Whether an element's name or type says that it is a gap, and not which kind."""
    return e.ifc_class in JOINT_CLASSES and not named(e) and bool(_GAP.search(_said(e)))


def _said(e: Element) -> str:
    return " ".join((e.name, e.object_type, e.predefined, e.description)).replace("_", " ")


def _called(e: Element) -> str:
    """What to call an element: its ``Mark``, or its name without the number Revit ends it with."""
    mark = next((str(v[1]) for _, props in e.psets for k, v in props if k == "Mark" and v[1]), "")
    return mark or _REVIT_ID.sub("", e.name) or e.object_type


def _along(box: Box) -> tuple[int, float, float, float, float]:
    """The way a long box runs, where its middle is across that, its ends and its width."""
    x0, y0, x1, y1 = box
    if x1 - x0 >= y1 - y0:
        return 0, (y0 + y1) / 2, x0, x1, y1 - y0
    return 1, (x0 + x1) / 2, y0, y1, x1 - x0


def _by_name(shapes: Iterable[Footprint]) -> list[_Find]:
    """The joints that are elements of the model, the pieces of one in one line put together."""
    out: list[_Find] = []
    for s in shapes:
        axis, at, start, end, wide = _along(bounding_box(s.outline))
        if end - start < _LONG_MM or end - start < _SLIM * wide:
            continue
        here = _Find(axis, at, start, end, round(wide, 1) or None,
                     _called(s.of) or "Expansion joint",
                     "its name in the model", (s.of.key,))  # fmt: skip
        for n, f in enumerate(out):
            if (f.axis == axis and abs(f.at_mm - at) <= _IN_LINE_MM
                    and start - f.end <= _BREAK_MM and f.start - end <= _BREAK_MM):  # fmt: skip
                out[n] = replace(f, start=min(f.start, start), end=max(f.end, end),
                                 width_mm=max(f.width_mm or 0.0, wide) or None)  # fmt: skip
                break
        else:
            out.append(here)
    return out


def _edges(outline: Sequence[Point]) -> Iterator[tuple[int, float, float, float]]:
    """The straight sides of an outline along x or y: the way, where, from and to."""
    for a, b in pairwise((*outline, outline[0])):
        for axis in (0, 1):
            if abs(a[1 - axis] - b[1 - axis]) < 1.0 <= abs(a[axis] - b[axis]):
                yield axis, a[1 - axis], min(a[axis], b[axis]), max(a[axis], b[axis])


def _by_slabs(slabs: Sequence[Footprint]) -> list[_Find]:
    """The narrow gaps between slabs of one floor."""
    out = []
    for p, q in combinations(slabs, 2):
        if abs(p.top_mm - q.top_mm) > _LEVEL_MM:
            continue
        for axis, at, start, end in _edges(p.outline):
            for other, there, a, b in _edges(q.outline):
                gap, lo, hi = abs(at - there), max(start, a), min(end, b)
                if other == axis and _GAP_MM[0] <= gap <= _GAP_MM[1] and hi - lo >= _EDGE_MM:
                    out.append(_Find(axis, (at + there) / 2, lo, hi, round(gap, 1), "",
                                     f"a gap of {fmt(gap, 'gap_mm', places=0)} in the slab",
                                     (p.of.key, q.of.key)))  # fmt: skip
    return out


def _by_columns(columns: Sequence[Footprint]) -> list[_Find]:
    """The places where two lines of columns stand close together."""
    middles = []
    for c in columns:
        x0, y0, x1, y1 = bounding_box(c.outline)
        middles.append(((x0 + x1) / 2, (y0 + y1) / 2, c.of.key))
    out = []
    for axis in (0, 1):  # the way the lines run
        lines: list[list[tuple[float, float, str]]] = []  # each column: across, along, key
        turned = [(y, x, key) if axis == 0 else (x, y, key) for x, y, key in middles]
        for across, along, key in sorted(turned):
            if lines and across - lines[-1][0][0] <= _IN_LINE_MM:
                lines[-1].append((across, along, key))
            else:
                lines.append([(across, along, key)])
        lines = [x for x in lines if len(x) > 1]
        for one, two in pairwise(lines):
            apart = two[0][0] - one[0][0]
            pairs = [(p, q) for p in one for q in two if abs(p[1] - q[1]) <= _IN_LINE_MM]
            if apart > _APART_MM or len(pairs) < 2:
                continue
            at = [p[1] for p, _ in pairs]
            if max(at) - min(at) < _EDGE_MM:
                continue
            out.append(_Find(axis, (one[0][0] + two[0][0]) / 2, min(at), max(at), None, "",
                             f"two lines of columns {fmt(apart, 'apart_mm', places=0)} apart",
                             (pairs[0][0][2], pairs[0][1][2])))  # fmt: skip
    return out


def find_joints(shapes: Iterable[Footprint], slabs: Sequence[Footprint] = (),
                columns: Sequence[Footprint] = ()) -> tuple[BuildingJoint, ...]:  # fmt: skip
    """The expansion joints of a floor, sure and likely.

    Parameters
    ----------
    shapes
        The elements named as a joint (``named``) or as a gap (``named_gap``).
    slabs
        The floor's slabs.
    columns
        Its columns.

    Returns
    -------
    tuple[BuildingJoint, ...]
        The joints, the sure ones first. A place found in two ways is in it once, as the surer; a
        likely one is named ``Likely joint 1`` and on.
    """
    kept: list[_Find] = []
    every = list(shapes)
    sure = _by_name(s for s in every if named(s.of))
    gaps = [replace(f, name="", found=f"an element named “{f.name}”")
            for f in _by_name(s for s in every if not named(s.of))]  # fmt: skip
    for f in (*sure, *gaps, *_by_slabs(slabs), *_by_columns(columns)):
        if not any(k.axis == f.axis and abs(k.at_mm - f.at_mm) <= _SAME_MM
                   and min(k.end, f.end) > max(k.start, f.start) for k in kept):  # fmt: skip
            kept.append(f)
    out, n = [], 0
    for f in kept:
        j = f.joint() if f.name else None
        if j is None:
            n += 1
            j = replace(replace(f, name=f"Likely joint {n}").joint(), status="likely")
        out.append(j)
    return tuple(out)
