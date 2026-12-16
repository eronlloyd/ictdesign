"""Modules: repeatable infrastructure defined once and stamped many times (#548).

Data centers are moving to modular design: a row, a pod, a power block or a prefabricated hall
block is designed once and built again and again. A module here is that unit: a named
collection of placed elements (racks, the equipment that comes with them, pathways, spaces and
smaller modules), stamped on a floor as many times as the design needs, turned and mirrored.

* ``stamps``: ``Module`` and its members, ``stamp``, ``array`` and ``grid`` to place copies,
  ``Override`` to change one copy, and ``flatten`` to put the copies' members into a
  ``spaces.floor.Layout``, so every check, drawing and export of a layout works on them.
* ``rollup``: what a module supplies (``Supply``: power on each path, cooling, uplinks, floor
  rating) against what its racks need, for each copy and in total, through
  ``spaces.capacity``.
* ``checks``: a module type's own problems, copies that overlap, leave the floor, stand on a
  keepout or blow exhaust into each other's intakes, supply shortfalls, and ``fit``: how many
  copies a floor takes and which check stops the next one.

* ``interfaces``: where services cross a module's boundary (power, liquid, air, network,
  structure, controls, life safety), declared with ratings; ``Link``s between copies and
  ``check_links``.
* ``transport``: whether a prefab module ships by road without a permit (``Route`` and
  ``Trailer`` limits from ``data/transport.toml``, the US federal envelope first) and passes
  the ``Opening``s and the lift on its way to its place.

* ``drawings``: the module type's plan with its interfaces, the stamped plan of a floor with
  its copies and links, the interface, roll-up and BOM schedules, and the module type sheet
  and the stamped plan sheet.

* ``catalog``: modules as data: generic types in ``data/modules.toml`` (rows, pods, power and
  cooling blocks, a network room, a prefab hall block), ``module(slug)``, and ``loads``,
  ``dumps`` and ``load`` to keep a project's own modules in TOML.
* ``halls``: ``plan_halls``, the planner's halls for a compute requirement built of copies
  of one module, with each hall's copies and floor.
* ``ifc``: ``module_ifc``, the IFC model of a floor with copies: a prefab copy as an
  ``IfcElementAssembly`` of its parts, typed by its module, a logical one as an ``IfcGroup``,
  each with its roll-up in ``ICT_Module``.
"""

from .catalog import catalog, module
from .checks import KINDS, ModuleFit, Problem, check, check_module, fit
from .drawings import (
    KIND_COLORS,
    bom_table,
    interface_table,
    module_layout,
    module_plan,
    module_sheet,
    rollup_record,
    rollup_table,
    stamped_plan,
    stamped_sheet,
)
from .halls import ModuleHalls, plan_halls
from .ifc import module_ifc
from .interfaces import (
    INTERFACE_KINDS,
    POWER_SYSTEMS,
    Interface,
    Link,
    PlacedInterface,
    check_interfaces,
    check_links,
    placed,
)
from .rollup import (
    SERVICES,
    Balance,
    CopyRollup,
    Rollup,
    Supply,
    capacity_plan,
    rollup,
    rollup_rows,
)
from .stamps import (
    Module,
    ModuleError,
    ModuleRack,
    Override,
    SubModule,
    array,
    flatten,
    footprint,
    grid,
    name_of,
    row,
    stamp,
)
from .transport import Haul, Opening, Route, Trailer, routes, trailers, transport

__all__ = ["Module", "ModuleError", "ModuleRack", "Override", "SubModule", "array", "flatten",
           "footprint", "grid", "name_of", "row", "stamp", "SERVICES", "Supply", "Balance",
           "CopyRollup", "Rollup", "capacity_plan", "rollup", "rollup_rows", "KINDS", "Problem",
           "ModuleFit", "check", "check_module", "fit", "INTERFACE_KINDS", "POWER_SYSTEMS",
           "Interface", "Link", "PlacedInterface", "check_interfaces", "check_links",
           "placed", "Route", "Trailer", "Opening", "Haul", "routes", "trailers",
           "transport", "KIND_COLORS", "module_layout", "module_plan", "stamped_plan",
           "interface_table", "rollup_table", "rollup_record", "bom_table", "module_sheet",
           "stamped_sheet", "module_ifc", "catalog", "module", "ModuleHalls",
           "plan_halls"]  # fmt: skip
