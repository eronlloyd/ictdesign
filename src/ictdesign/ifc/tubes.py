"""Tube cables and microducts as the parts of an IFC model: the oversheath in its true shape along
the run, the microducts where it is open, and those that leave it along their own way.

>>> from ictdesign.pathways.microducts import Product
>>> from ictdesign.pathways.tube_runs import TubeRun, peel
>>> seven = Product.make("fp", 7, microduct="8.5-6", jacket="riser")
>>> run = TubeRun("T1", seven, ((0, 0, 2700), (3000, 0, 2700)))
>>> run, drops = peel(run, 1000, (2,), ((1300, 0, 2700), (1300, 0, 1200)))
>>> parts = tube_elements([run, *drops])
>>> [p.name for p in parts][:2], len(parts)
(['T1, oversheath', 'T1, oversheath'], 10)
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from itertools import pairwise

from ..draw import circle_hull
from ..pathways.microducts import MICRODUCTS
from ..pathways.tube_runs import (
    Point3,
    TubeRun,
    between,
    centerline,
    frames,
    length_mm,
    tube_line,
)
from ..pathways.tube_shapes import places, tube_look
from ..precision import EPS
from .mapping import resolve
from .model import Element, Geometry

__all__ = ["tube_elements"]

SIDES = 12  # of a microduct drawn round, and of a round corner of an oversheath
LINE = "#d9480f"  # the color of a run drawn as a line
_STUB_MM = 40.0  # how much of a cut microduct shows at the far end of an opening: ours


def tube_elements(runs: Iterable[TubeRun], schema: str = "IFC4", *,
                  lines_mm: float = 0.0) -> list[Element]:  # fmt: skip
    """The parts of tube cables and microducts, to add to a model's ``elements``.

    Parameters
    ----------
    runs
        The runs (``pathways.tube_runs``), with the microducts that leave them.
    schema
        The IFC schema.
    lines_mm
        Draw each run as one plain line this wide in a strong color instead, for a view of a whole
        building, where its shape and its color don't show.

    Returns
    -------
    list[Element]
        The oversheath of each tube cable and the microducts that show; a part for each microduct
        by itself.
    """
    out: list[Element] = []
    for run in runs:
        if lines_mm:
            path = tuple((round(x, 3), round(-y, 3), round(z, 3)) for x, y, z in centerline(run))
            shape = Geometry("disk", radius=lines_mm / 2, path=path)
            out.append(_part(f"tube:{run.name}", run.name, shape, LINE, schema))
            continue
        out += _tube(run, schema) if run.product.kind == "md" else _cable(run, schema)
    return out


def _part(key: str, name: str, shape: Geometry, color: str, schema: str) -> Element:
    kind, other = resolve(schema, "IfcCableCarrierSegment", "CONDUITSEGMENT", object_type="")
    return Element(key, "IfcCableCarrierSegment", kind, other, name, (0.0, 0.0, 0.0),
                   geometry=(shape,), style=color)  # fmt: skip


def _tube(run: TubeRun, schema: str) -> list[Element]:
    color = tube_look(run.out_of or run.product, max(run.tube, 1))[0]
    shape = _pipe(centerline(run), run.product.microduct)
    return [_part(f"tube:{run.name}", run.name, shape, color, schema)]


def _cable(run: TubeRun, schema: str) -> list[Element]:
    line, long = centerline(run), length_mm(run)
    bare = [(0.0, run.bare_mm[0], ()), *((o.at_mm, o.at_mm + o.length_mm, o.tubes)
            for o in run.openings), (long - run.bare_mm[1], long, ())]  # fmt: skip
    out: list[Element] = []
    r = MICRODUCTS[run.product.microduct].od_mm / 2 + (run.product.spec.sheath_mm
                                                       if run.product.spec else 0.0)  # fmt: skip
    corners = circle_hull(((x, -y, r) for x, y in places(run.product).values()), SIDES)
    for i, ((_, start, _), (end, _, _)) in enumerate(pairwise(bare), 1):
        if end - start > EPS:
            out.append(_part(f"tube:{run.name}:sheath:{i}", f"{run.name}, oversheath",
                             _solid(between(line, start, end), corners),
                             tube_look(run.product)[0], schema))  # fmt: skip
    for i, (start, end, gone) in enumerate(bare):
        if end - start < EPS:
            continue
        for n in places(run.product):
            at = end - _STUB_MM if n in gone else start
            way = tube_line(run, n, between(line, at, end))
            out.append(_part(f"tube:{run.name}:{n}:bare:{i}", f"{run.name}, microduct {n}",
                             _pipe(way, run.product.microduct), tube_look(run.product, n)[0],
                             schema))  # fmt: skip
    return out


def _solid(line: Sequence[Point3], corners: Sequence[tuple[float, float]]) -> Geometry:
    """A closed shape swept along a line."""
    return _swept(line, [corners])


def _pipe(line: Sequence[Point3], microduct: str) -> Geometry:
    size = MICRODUCTS[microduct]
    turns = [2 * math.pi * k / SIDES for k in range(SIDES)]
    outer = [(size.od_mm / 2 * math.cos(a), size.od_mm / 2 * math.sin(a)) for a in turns]
    inner = [(size.id_mm / 2 * math.cos(a), size.id_mm / 2 * math.sin(a)) for a in turns]
    return _swept(line, [outer, inner[::-1]])


def _swept(line: Sequence[Point3], loops: Sequence[Sequence[tuple[float, float]]]) -> Geometry:
    """Loops (the first one round the shape, the others its bores) swept along a line of the plan,
    as a mesh in the model's axes, where y runs up the plan."""
    points: list[Point3] = []
    for (x, y, z), (right, up) in zip(line, frames(line), strict=True):
        for loop in loops:
            points += [(round(x + u * right[0] + v * up[0], 3),
                        round(-(y + u * right[1] + v * up[1]), 3),
                        round(z + u * right[2] + v * up[2], 3)) for u, v in loop]  # fmt: skip
    ring = sum(map(len, loops))
    faces: list[tuple[tuple[int, ...], tuple[tuple[int, ...], ...]]] = []
    first = 0
    ends = []
    for loop in loops:
        n = len(loop)
        ends.append(tuple(range(first, first + n)))
        for k in range(len(line) - 1):
            a, b = k * ring + first, (k + 1) * ring + first
            faces += [((a + i, b + i, b + (i + 1) % n, a + (i + 1) % n), ()) for i in range(n)]
        first += n
    last = (len(line) - 1) * ring
    faces.append((ends[0], tuple(ends[1:])))
    faces.append((tuple(last + i for i in ends[0][::-1]),
                  tuple(tuple(last + i for i in e[::-1]) for e in ends[1:])))  # fmt: skip
    return Geometry("mesh", points=tuple(points), faces=tuple(faces))
