"""Framed walls as the parts of an IFC model: studs and plates with their holes bored, the outlet
boxes, and the boards that close them.

>>> from ictdesign.spaces.framing import Box, FramedWall, bore
>>> wall = FramedWall("W1", (0, 0), (2400, 0), 2700, boxes=(Box("O1", 600, 400),))
>>> holes = bore(wall, {"D1": ((600, 0, 3000), (600, 0, 460))})
>>> [h.member for h in holes]
['top plate']
>>> parts = framing_elements(wall, holes, boards="right")
>>> sorted({p.ifc_class for p in parts}), len(parts)
(['IfcCovering', 'IfcJunctionBox', 'IfcMember'], 12)
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from ..spaces.framing import FramedWall, FramingError, Hole, framing_rule
from .mapping import resolve
from .model import Element, Geometry, Point3

__all__ = ["framing_elements"]

SIDES = 24  # of a hole drawn round
WALL_MM = 2.0  # the thickness of a box's plastic, for drawing
WOOD, BOARD, BOX = "#e3c08f", "#f1f3f5", "#4c86c6"

Loop = Sequence[tuple[float, float]]
Span = tuple[float, float]


def framing_elements(wall: FramedWall, holes: Iterable[Hole] = (), *, boards: str = "",
                     schema: str = "IFC4") -> list[Element]:  # fmt: skip
    """The parts of a framed wall, to add to a model's ``elements``.

    Parameters
    ----------
    wall
        The wall.
    holes
        The holes bored in it (``spaces.framing.bore``).
    boards
        The sides that have their board on: ``left``, ``right``, ``both``, or none while the wall
        is open.
    schema
        The IFC schema.

    Returns
    -------
    list[Element]
        An ``IfcMember`` for each stud and plate, an ``IfcJunctionBox`` for each box and an
        ``IfcCovering`` for each board.
    """
    if boards not in ("", "left", "right", "both"):
        raise FramingError("Put boards on the left, the right, both or neither.")
    t, deep, long, high = wall.thick_mm, wall.deep_mm, wall.length_mm, wall.height_mm
    bored: dict[str, list[Hole]] = {}
    for h in holes:
        bored.setdefault(h.member, []).append(h)
    out: list[Element] = []

    def add(key: str, ifc_class: str, kind: str, name: str, shapes: Sequence[Geometry],
            color: str) -> None:  # fmt: skip
        predefined, other = resolve(schema, ifc_class, kind, object_type="")
        u, v = wall.way
        out.append(Element(f"framing:{wall.name}:{key}", ifc_class, predefined, other,
                           f"{wall.name}, {name}", (wall.start[0], -wall.start[1], wall.base_mm),
                           (u, -v), geometry=tuple(shapes), style=color))  # fmt: skip

    for name, low in (("bottom plate", 0.0), ("top plate", high - 2 * t)):
        for i in range(1 if name.startswith("bottom") else 2):
            loops = [_round(h.along_mm, -h.off_mm, h.dia_mm) for h in bored.get(name, ())]
            spans = ((0.0, long), (-deep / 2, deep / 2), (low + i * t, low + (i + 1) * t))
            add(f"{name}:{i + 1}", "IfcMember", "PLATE", name, [_block(spans, 2, loops)], WOOD)
    for i, at in enumerate(wall.studs, 1):
        loops = [_round(-h.off_mm, h.height_mm, h.dia_mm) for h in bored.get(f"stud {i}", ())]
        spans = ((at - t / 2, at + t / 2), (-deep / 2, deep / 2), (t, high - 2 * t))
        add(f"stud:{i}", "IfcMember", "STUD", f"stud {i}", [_block(spans, 0, loops)], WOOD)
    thick = framing_rule("board-in")
    for box in wall.boxes:
        wide, tall, into = box.size_mm
        face = 1.0 if box.side == "left" else -1.0
        front, back = face * (deep / 2 + thick), face * (deep / 2 + thick - into)
        x, z = _about(box.along_mm, wide), _about(box.height_mm, tall)
        inner = _rect((x[0] + WALL_MM, x[1] - WALL_MM), (z[0] + WALL_MM, z[1] - WALL_MM))
        rim = _block((x, _span(front, back + face * WALL_MM), z), 1, [inner])
        plate = _block((x, _span(back + face * WALL_MM, back), z), 1, [])
        add(f"box:{box.name}", "IfcJunctionBox", "DATA", box.name, [rim, plate], BOX)
    for side, face in (("left", 1.0), ("right", -1.0)):
        if boards not in (side, "both"):
            continue
        loops = []
        for box in wall.boxes:
            if box.side == side:
                wide, tall, _ = box.size_mm
                loops.append(_rect(_about(box.along_mm, wide), _about(box.height_mm, tall)))
        spans = ((0.0, long), _span(face * deep / 2, face * (deep / 2 + thick)), (0.0, high))
        add(f"board:{side}", "IfcCovering", "CLADDING", f"board on the {side}",
            [_block(spans, 1, loops)], BOARD)  # fmt: skip
    return out


def _span(a: float, b: float) -> Span:
    return min(a, b), max(a, b)


def _about(middle: float, size: float) -> Span:
    return middle - size / 2, middle + size / 2


def _rect(x: Span, y: Span) -> Loop:
    return [(x[0], y[0]), (x[1], y[0]), (x[1], y[1]), (x[0], y[1])]


def _round(x: float, y: float, dia: float) -> Loop:
    turns = [2 * math.pi * k / SIDES for k in range(SIDES)]
    return [(x + dia / 2 * math.cos(a), y + dia / 2 * math.sin(a)) for a in turns]


def _block(spans: tuple[Span, Span, Span], axis: int, holes: Sequence[Loop]) -> Geometry:
    """A box between ``spans`` (x, y and z) with holes through it along one axis. The holes are
    given in the other two, in the order x, y, z, and counterclockwise."""
    others = [i for i in range(3) if i != axis]
    loops = [_rect(spans[others[0]], spans[others[1]]), *holes]
    points: list[Point3] = []
    for level in spans[axis]:
        for loop in loops:
            for a, b in loop:
                p = [0.0, 0.0, 0.0]
                p[axis], p[others[0]], p[others[1]] = level, a, b
                points.append((round(p[0], 3), round(p[1], 3), round(p[2], 3)))
    ring = sum(map(len, loops))
    first = 0
    low: list[tuple[int, ...]] = []
    faces: list[tuple[tuple[int, ...], tuple[tuple[int, ...], ...]]] = []
    for k, loop in enumerate(loops):
        n = len(loop)
        ids = tuple(range(first, first + n))
        low.append(ids)
        for i in range(n):
            a, b = first + i, first + (i + 1) % n
            face = (a, b, b + ring, a + ring)
            faces.append((face if k == 0 else face[::-1], ()))
        first += n
    top = tuple(tuple(i + ring for i in ids) for ids in low)
    faces.append((top[0], tuple(ids[::-1] for ids in top[1:])))
    faces.append((low[0][::-1], tuple(low[1:])))
    if axis == 1:  # x to z turns the other way about y
        faces = [(outer[::-1], tuple(h[::-1] for h in inner)) for outer, inner in faces]
    return Geometry("mesh", points=tuple(points), faces=tuple(faces))
