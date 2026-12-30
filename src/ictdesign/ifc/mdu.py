"""A sample multi-dwelling unit (``pathways.mdu``) as the parts of an IFC model: its floors, the
closet's hub and boxes, the riser tube cables, the drops and the framed partitions.

>>> from ictdesign.pathways.mdu import Mdu
>>> parts = mdu_elements(Mdu(floors=2, homes=4))
>>> sum(p.name.startswith("D-") and "coupler" not in p.name for p in parts)
8
"""

from __future__ import annotations

from collections.abc import Collection
from itertools import pairwise

from ..pathways.mdu import CLOSET_MM, HUB_TOP_MM, DistributionBox, Mdu, distribution_box
from ..pathways.tube_runs import TubeRun, centerline
from .framing import WALL_MM, _block, _rect, _round, framing_elements
from .mapping import resolve
from .model import Element, Geometry
from .tubes import tube_elements

__all__ = ["mdu_elements"]

_HUB_MM = (900.0, 600.0, 250.0)  # the hub's width, height and depth, for drawing
_COUPLER_MM = (13.0, 40.0)  # a coupler's diameter and length, for drawing
_CORE_MM = 100.0  # the hole in a floor for a riser tube cable, for drawing
STEEL, _COUPLER = "#ced4da", "#212529"


def mdu_elements(mdu: Mdu, *, homes: Collection[str] | None = None, slabs: bool = True,
                 boards: str = "", lines_mm: float = 0.0,
                 schema: str = "IFC4") -> list[Element]:  # fmt: skip
    """The parts of the building, to add to a model's ``elements``.

    Parameters
    ----------
    mdu
        The building.
    homes
        The homes whose partition is drawn; all of them when None.
    slabs
        Whether to draw the floors.
    boards
        The sides of the partitions that are closed, as ``framing_elements`` takes them.
    lines_mm
        Draw the tubes as plain lines this wide instead, for a view of the whole building.
    schema
        The IFC schema.

    Returns
    -------
    list[Element]
        The parts, from the floors to the partitions.
    """
    out: list[Element] = []

    def add(key: str, ifc_class: str, kind: str, name: str, shapes: tuple[Geometry, ...],
            color: str) -> None:  # fmt: skip
        predefined, other = resolve(schema, ifc_class, kind, object_type="")
        out.append(Element(f"mdu:{key}", ifc_class, predefined, other, name, (0.0, 0.0, 0.0),
                           geometry=shapes, style=color))  # fmt: skip

    if slabs:
        half = mdu.corridor_mm / 2 + mdu.home_deep_mm
        for floor in range(1, mdu.floors + 1):
            top = mdu.level_mm(floor)
            cores = [_round(p[0], -p[1], _CORE_MM) for r in mdu.risers
                     if (p := _through(r, top - mdu.slab_mm / 2)) is not None]  # fmt: skip
            spans = ((-CLOSET_MM, mdu.length_mm), (-half, half), (top - mdu.slab_mm, top))
            add(f"slab:{floor}", "IfcSlab", "FLOOR", f"Floor {floor}",
                (_block(spans, 2, cores),), "space")  # fmt: skip
    wide, tall, deep = _HUB_MM
    add("hub", "IfcJunctionBox", "DATA", "Hub",
        (_block(((-CLOSET_MM, -CLOSET_MM + deep), (-wide / 2 + 60, wide / 2 + 60),
                 (HUB_TOP_MM - tall, HUB_TOP_MM)), 2, ()),), STEEL)  # fmt: skip
    for box in mdu.boxes:
        add(f"box:{box.name}", "IfcJunctionBox", "DATA", box.name, _open_box(box), STEEL)
    out += tube_elements(mdu.runs, schema, lines_mm=lines_mm)
    for run in mdu.runs:
        if run.name.startswith("D-"):
            x, y, z = run.points[0]
            dia, long = _COUPLER_MM
            shape = Geometry("prism", outline=tuple(_round(x, -y, dia)), z0=z - long / 2, dz=long)
            add(f"coupler:{run.name}", "IfcCableCarrierFitting", "CONNECTOR",
                f"{run.name}, coupler", (shape,), _COUPLER)  # fmt: skip
    for home, (wall, holes) in mdu.walls.items():
        if homes is None or home in homes:
            out += framing_elements(wall, holes, boards=boards, schema=schema)
    return out


def _open_box(box: DistributionBox) -> tuple[Geometry, ...]:
    """A box on a wall that faces along x, without its cover: its back and its four sides."""
    wide, tall, deep = distribution_box()
    x, y, z = box.at
    ys, zs = (-y - wide / 2, -y + wide / 2), (z, z + tall)
    inner = _rect((ys[0] + WALL_MM, ys[1] - WALL_MM), (zs[0] + WALL_MM, zs[1] - WALL_MM))
    return (_block(((x, x + WALL_MM), ys, zs), 0, ()),
            _block(((x + WALL_MM, x + deep), ys, zs), 0, [inner]))  # fmt: skip


def _through(run: TubeRun, z: float) -> tuple[float, float] | None:
    """Where a run crosses a height, on the plan."""
    for a, b in pairwise(centerline(run)):
        if min(a[2], b[2]) <= z < max(a[2], b[2]):
            k = (z - a[2]) / (b[2] - a[2])
            return a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])
    return None
