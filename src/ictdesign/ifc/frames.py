"""Strut frames and brackets in IFC: each one an assembly of the channels, rods and posts it is made
of.

``frame_elements`` gives the elements of one, to add to any model, and ``frame_model`` a model of
its own, which ``ifc.view.model_view`` draws in 3D and ``ifc.write.model_to_ifc`` writes:

>>> from ictdesign.parts.assembly import Placement
>>> from ictdesign.supports.frames import Tier, stand
>>> m = frame_model([(stand("S1", [Tier(2400, 600)], braced=True), Placement(1000, 500))])
>>> [(e.ifc_class, e.name) for e in m.elements][:3]
[('IfcElementAssembly', 'S1'), ('IfcMember', 'tier-1'), ('IfcMember', 'post-1')]

The trapezes of a layout are already in its model (``ifc.model.ifc_model``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from ..parts.assembly import Placement
from ..supports.bars import Bar, bars
from ..supports.brackets import Bracket
from ..supports.frames import Frame
from .mapping import resolve
from .model import Element, Geometry, IfcModel, IfcModelError, _dir, _label, _pset, _r, _xyz

__all__ = ["frame_elements", "frame_model"]

_KINDS = {"rod": "Threaded rod", "post": "Post", "plate": "Plate", "brace": "Brace"}


def _solid(b: Bar) -> tuple[Geometry, ...]:
    """A bar's loops swept from end to end, in the model's axes."""
    out = []
    x0, y0, z0 = b.start[0], -b.start[1], b.start[2]
    for loop, (across, up, along) in b.solid(north_up=True):
        n = len(loop)
        pts = tuple((_r(x0 + a * across[0] + u * up[0] + t * along[0]),
                     _r(y0 + a * across[1] + u * up[1] + t * along[1]),
                     _r(z0 + a * across[2] + u * up[2] + t * along[2]))
                    for t in (0, 1) for a, u in loop)  # fmt: skip
        sides = [((i, (i + 1) % n, (i + 1) % n + n, i + n), ()) for i in range(n)]
        ends = [(tuple(reversed(range(n))), ()), (tuple(range(n, 2 * n)), ())]
        out.append(Geometry("mesh", points=pts, faces=(*ends, *sides)))
    return tuple(out)


def frame_elements(what: Frame | Bracket, at: Placement | None = None, *, key: str = "",
                   schema: str = "IFC4X3_ADD2") -> list[Element]:  # fmt: skip
    """A frame or bracket as an assembly and a member for each of its pieces.

    Parameters
    ----------
    what
        The frame or the bracket.
    at
        Where its origin is, in plan coordinates, and how it is turned; at 0, 0 when left out.
    key
        What its elements' ids are made from; ``frame:`` and its name when left out. Two in one
        model need different ones.
    schema
        The IFC schema.

    Returns
    -------
    list[Element]
        The assembly, then its members.
    """
    at = at or Placement(0, 0)
    if at.mirror:
        raise IfcModelError(f"{what.name}: a mirrored frame is not exported: draw it that way.")
    key = key or f"frame:{what.name}"
    turn = math.radians(at.rotation_deg)
    ax, origin = _dir(math.cos(turn), -math.sin(turn)), _xyz(at.x_mm, at.y_mm, at.z_mm)
    mount = "bracket" if isinstance(what, Bracket) else ("stand" if what.posts else "hung")
    p, o = resolve(schema, "IfcElementAssembly", "SUPPORTINGASSEMBLY", object_type="")
    out = [Element(key, "IfcElementAssembly", p, o, what.name, origin, ax,
                   psets=(_pset("ICT_Support", ("Mount", _label(mount))),))]  # fmt: skip
    for b in bars(what):
        mp, mo = resolve(schema, "IfcMember", "MEMBER", object_type="")
        out.append(Element(f"{key}:{b.name}", "IfcMember", mp, mo, b.name, origin, ax,
                           description=b.label if b.kind in ("channel", "rod")
                           else f"{_KINDS[b.kind]}: {b.label}",
                           geometry=_solid(b), style="support", parent=key))  # fmt: skip
    return out


def frame_model(frames: Iterable[tuple[Frame | Bracket, Placement]], *, name: str = "Supports",
                schema: str = "IFC4X3_ADD2") -> IfcModel:  # fmt: skip
    """A model of some frames and brackets and nothing else.

    Parameters
    ----------
    frames
        Each frame or bracket and where it is.
    name
        The model's name, for its project and its story.
    schema
        The IFC schema.

    Returns
    -------
    IfcModel
        The model, as ``ifc.view.model_view`` and ``ifc.write.model_to_ifc`` take it.
    """
    m = IfcModel(schema, name, name, name, name, f"story:{name}", 0.0)
    for i, (what, at) in enumerate(frames, 1):
        m.elements += frame_elements(what, at, key=f"frame:{i}:{what.name}", schema=schema)
    return m
