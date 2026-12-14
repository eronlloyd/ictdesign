"""Modules: repeatable infrastructure defined once and stamped many times (#548).

Data centers are moving to modular design: a row, a pod, a power block or a prefabricated hall
block is designed once and built again and again. A module here is that unit: a named
collection of placed elements (racks, the equipment that comes with them, pathways, spaces and
smaller modules), stamped on a floor as many times as the design needs, turned and mirrored.

* ``stamps``: ``Module`` and its members, ``stamp``, ``array`` and ``grid`` to place copies,
  and ``flatten`` to put the copies' members into a ``spaces.floor.Layout``, so every check,
  drawing and export of a layout works on them.

What a module declares and rolls up (area, power, cooling, connectivity, weight), the checks
that run on one module and on its copies, its interfaces, sheets and IFC mapping come in the
next phases of #548.
"""

from .stamps import (
    Module,
    ModuleError,
    ModuleRack,
    SubModule,
    array,
    flatten,
    footprint,
    grid,
    name_of,
    row,
    stamp,
)

__all__ = ["Module", "ModuleError", "ModuleRack", "SubModule", "array", "flatten", "footprint",
           "grid", "name_of", "row", "stamp"]  # fmt: skip
