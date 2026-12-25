"""The furniture in an architect's IFC model, to make work areas from (``cabling.work_areas``).

``furniture`` reads the desks, tables, chairs and the rest of one story as outlines in the frame
``ifc.site`` gives the layout. Its predefined type says what a piece is, or else its name does. A
cabinet or a rack is written with the same IFC classes, and is left to ``ifc.site``. A piece that
can't be told is given with no kind, so that a person sees it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .model import IfcModel
from .site import RACK_WORDS, _Shape

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.work_areas import Furniture

__all__ = ["FURNITURE_CLASSES", "furniture"]

FURNITURE_CLASSES = ("IfcFurniture", "IfcFurnishingElement", "IfcSystemFurnitureElement")
"""The IFC classes furniture is written as."""


def furniture(model: IfcModel) -> tuple[Furniture, ...]:
    """The furniture of one story of a model.

    Parameters
    ----------
    model
        The model, from ``ifc.read``. Furniture is often a mesh, so read it with
        ``kernel=True``.

    Returns
    -------
    tuple[Furniture, ...]
        Each piece that has a shape, but the racks.
    """
    from ..cabling.work_areas import Furniture, kind_of

    types = {t.key: t for t in model.types}
    out = []
    for e in model.elements:
        if e.ifc_class not in FURNITURE_CLASSES:
            continue
        t = types.get(e.type_key)
        said = f"{e.name} {e.object_type} {e.description} {t.name if t is not None else ''}"
        predefined = e.predefined or (t.predefined if t is not None else "")
        kind = kind_of(said, predefined)
        # "File cabinet" is furniture; "network cabinet" and "42U" are not.
        rack = re.search(RACK_WORDS, said.replace("_", " "), re.IGNORECASE)
        if predefined == "TECHNICALCABINET" or (rack and not kind):
            continue
        shape = _Shape(e, e.geometry or (t.geometry if t is not None else ()))
        if shape:
            out.append(Furniture(kind, shape.outline, e.name, e.key))
    return tuple(out)
