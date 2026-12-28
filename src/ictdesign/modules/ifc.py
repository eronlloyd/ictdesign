"""Modules in IFC: each copy as an element assembly when it is built as one piece, else a group.

``module_ifc`` flattens the copies onto a copy of the floor, builds the floor's IFC model
(``ifc.model.ifc_model``: racks, devices, pathways, spaces, keepouts) and then writes what
the copies are:

* a **prefab** copy (``Module(prefab=True)``: a skid, a container, a prefab hall block) is an
  ``IfcElementAssembly`` placed at the copy's origin and turned with it, typed by one
  ``IfcElementAssemblyType`` per module, with the copy's racks, keepouts and pathway pieces
  aggregated under it (``IfcRelAggregates``), as one ships and is set;
* a **logical** copy (the default: a row or pod built in place) is an ``IfcGroup``, its
  members assigned to it (``IfcRelAssignsToGroup``) and still contained in the story.

A sub-module nests the same way: a prefab one inside its parent's assembly, a logical one
as a group inside its parent's group. Every copy carries the ``ICT_Module`` property set:
the module's slug, name and kind, the copy's name, turn and mirror, and its roll-up (racks,
area, IT load, heat to air and to liquid, weight). Keys are stable (``module:POD-3``,
``module-type:pod``), so the same copies always give the same GlobalIds.

>>> from ictdesign.modules import Module, grid, row
>>> from ictdesign.spaces.capacity import RackProfile
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> ai = RackProfile("ai-40", it_kw=40, liquid_fraction=0.75, weight_kg=1400, depth_mm=1070)
>>> skid = Module("skid", "Compute skid", row([Rack(cab, name=f"R{i}") for i in range(1, 5)],
...               (0, 0), profile=ai), size_mm=(2400, 1070), prefab=True)
>>> hall = Layout(Floor("Hall", rect(0, 0, 8000, 4000)))
>>> m = module_ifc(hall, grid(skid, 1, 2, start=(500, 500), pitch_mm=(3000, 0),
...                           names="SKID-{n}"))
>>> [(e.ifc_class, e.key, e.type_key) for e in m.elements if e.key.startswith("module:")]
[('IfcElementAssembly', 'module:SKID-1', 'module-type:skid'), \
('IfcElementAssembly', 'module:SKID-2', 'module-type:skid')]
>>> m.element("rack:SKID-2/R1").parent
'module:SKID-2'
>>> dict(m.element("module:SKID-1").psets[0][1])["ITLoad"]
('IfcPowerMeasure', 160000.0)
"""

from __future__ import annotations

import copy as _copy
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ..ifc.mapping import resolve
from ..ifc.model import Element, ElementType, Group, IfcModel, ifc_model
from ..parts.assembly import Occurrence, Placement
from ..precision import IFC_DIGITS
from .rollup import rollup
from .stamps import Module, ModuleError, SubModule, flatten, name_of

if TYPE_CHECKING:
    from ..cabling.connections import Plant
    from ..spaces.floor import Layout

__all__ = ["PSET", "module_ifc"]

PSET = "ICT_Module"


@dataclass(frozen=True, slots=True)
class _Copy:
    path: str  # POD-1, or POD-1/SUB for a sub-module's copy
    module: Module
    at: Placement
    parent: str  # the path of the copy it is in, "" at the top


def _copies(path: str, module: Module, at: Placement, parent: str = "") -> list[_Copy]:
    out = [_Copy(path, module, at, parent)]
    for m in module.members:
        if isinstance(m, SubModule):
            out += _copies(f"{path}/{m.name}", m.module, at.then(m.placement), path)
    return out


def _xyz(x: float, y: float, z: float) -> tuple[float, float, float]:
    """A plan point in the model's frame (y north), rounded as the IFC model rounds."""
    return round(x, IFC_DIGITS) + 0.0, round(-y, IFC_DIGITS) + 0.0, round(z, IFC_DIGITS) + 0.0


def _dir(dx: float, dy: float) -> tuple[float, float]:
    """A plan direction (y south) in the model's frame (y north)."""
    return round(dx, 9) + 0.0, round(-dy, 9) + 0.0


def _owner(name: str, paths: list[str]) -> str:
    """The deepest copy a flattened member's name is under."""
    return max((p for p in paths if name.startswith(p + "/")), key=len, default="")


def _value(kind: str, v) -> tuple[str, object]:
    return (kind, v)


def _type_psets(module: Module) -> tuple:
    props = [("Slug", _value("IfcIdentifier", module.slug)),
             ("Kind", _value("IfcLabel", module.kind)),
             ("Prefab", _value("IfcBoolean", module.prefab))]  # fmt: skip
    if module.size_mm is not None:
        w, d = module.size_mm
        props += [("Width", _value("IfcPositiveLengthMeasure", float(w))),
                  ("Depth", _value("IfcPositiveLengthMeasure", float(d)))]  # fmt: skip
    if module.source:
        props.append(("Source", _value("IfcText", module.source)))
    if module.interfaces:
        props.append(("Interfaces", _value("IfcText", ", ".join(
            f"{i.name} ({i.kind} {i.direction})" for i in module.interfaces))))  # fmt: skip
    return ((PSET, tuple(props)),)


def _copy_psets(c: _Copy, module: Module, totals) -> tuple:
    props = [*_type_psets(module)[0][1],
             ("Copy", _value("IfcLabel", c.path)),
             ("Rotation", _value("IfcPlaneAngleMeasure", float(c.at.rotation_deg))),
             ("Mirrored", _value("IfcBoolean", c.at.mirror))]  # fmt: skip
    if totals is not None:
        props += [("Racks", _value("IfcInteger", totals.racks)),
                  ("GrossArea", _value("IfcAreaMeasure", round(totals.area_m2, 3))),
                  ("ITLoad", _value("IfcPowerMeasure", round(totals.it_kw * 1000, 3))),
                  ("HeatToAir", _value("IfcPowerMeasure", round(totals.air_kw * 1000, 3))),
                  ("HeatToLiquid", _value("IfcPowerMeasure", round(totals.liquid_kw * 1000, 3))),
                  ("Weight", _value("IfcMassMeasure", round(totals.weight_kg, 3))),
                  ("Passes", _value("IfcBoolean", totals.passes))]  # fmt: skip
    return ((PSET, tuple(props)),)


def _member_keys(layout: Layout, flat: dict[str, object], model: IfcModel) -> dict[str, list[str]]:
    """Each flattened member's name, and the keys of the top-level IFC elements it became."""
    from ..spaces.floor import Keepout, Pathway, PlacedRack
    from ..spaces.floor import Space as FloorSpace
    from ..spaces.keys import keepout_key, pathway_key, rack_key, space_key

    out: dict[str, list[str]] = {}
    keys = [e.key for e in model.elements if not e.parent]
    for name, obj in flat.items():
        if isinstance(obj, PlacedRack):
            out[name] = [rack_key(layout, obj)]
        elif isinstance(obj, Keepout):
            out[name] = [keepout_key(obj)]
        elif isinstance(obj, FloorSpace):
            out[name] = [space_key(obj)]
        elif isinstance(obj, Pathway):
            k = pathway_key(obj)
            out[name] = [e for e in keys if e == k or e.startswith(k + ":")]
    return out


def module_ifc(layout: Layout, copies: Iterable[Occurrence], *, plant: Plant | None = None,
               schema: str = "IFC4X3_ADD2", project: str = "", site: str = "",
               building: str = "", basis: Any = None) -> IfcModel:  # fmt: skip
    """The IFC model of a floor with copies of modules on it.

    Parameters
    ----------
    layout
        The floor, without the copies (it is left as it is).
    copies
        The copies (``stamp``, ``array``, ``grid``).
    plant
        The plant of the devices and cables, as ``ifc_model`` takes it.
    schema
        The IFC schema.
    project
        The project's name.
    site
        The site's name.
    building
        The building's name.
    basis
        The design basis for the roll-up each copy records.

    Returns
    -------
    IfcModel
        The model, with an assembly or a group for every copy.

    Raises
    ------
    ModuleError
        A copy is not a copy of a module.
    """
    copies = list(copies)
    lo = _copy.deepcopy(layout)
    flat = flatten(lo, copies)
    model = ifc_model(lo, plant, schema=schema, project=project, site=site, building=building)
    totals = {c.name: c for c in rollup(copies, basis=basis).copies} if copies else {}
    every: list[_Copy] = []
    for occ in copies:
        if not isinstance(occ.type, Module):
            raise ModuleError(f"{occ.key} is not a copy of a module.")
        every += _copies(name_of(occ), occ.type, occ.at)
    by_path = {c.path: c for c in every}
    paths = list(by_path)

    def prefab_above(path: str) -> str:
        """The nearest prefab copy at or above ``path``; "" for none."""
        while path:
            if by_path[path].module.prefab:
                return path
            path = by_path[path].parent
        return ""

    # one assembly type per prefab module
    types: dict[str, ElementType] = {}
    for c in every:
        if c.module.prefab and c.module.slug not in types:
            p, o = resolve(schema, "IfcElementAssembly", "USERDEFINED", object_type="MODULE")
            types[c.module.slug] = ElementType(
                f"module-type:{c.module.slug}", "IfcElementAssemblyType", p, o, c.module.name,
                psets=_type_psets(c.module))  # fmt: skip
    model.types += types.values()

    # each copy: an assembly placed at its origin, or a group
    assemblies: list[Element] = []
    groups: dict[str, list[str]] = {}
    for c in every:
        key = f"module:{c.path}"
        mine = totals.get(c.path)
        psets = _copy_psets(c, c.module, mine)
        if c.module.prefab:
            p, o = resolve(schema, "IfcElementAssembly", "USERDEFINED", object_type="MODULE")
            x, y = c.at.point(0, 0)
            assemblies.append(Element(key, "IfcElementAssembly", p, o, c.path, _xyz(x, y, 0.0),
                                      _dir(*c.at.direction((1.0, 0.0))),
                                      description=c.module.name, tag=c.module.slug,
                                      type_key=f"module-type:{c.module.slug}", psets=psets,
                                      parent=f"module:{prefab_above(c.parent)}"
                                      if c.parent and prefab_above(c.parent) else ""))  # fmt: skip
        else:
            groups[key] = []
            model.groups.append(Group(key, c.path, object_type="MODULE",
                                      description=c.module.name, psets=psets))  # fmt: skip
        if c.parent and not by_path[c.parent].module.prefab:
            groups.setdefault(f"module:{c.parent}", []).append(key)

    # members: aggregated under the nearest prefab copy, assigned to their logical copy
    parent_of: dict[str, str] = {}
    for name, keys in _member_keys(lo, flat, model).items():
        owner = _owner(name, paths)
        if not owner:
            continue
        if not by_path[owner].module.prefab:
            groups[f"module:{owner}"] += keys
        top = prefab_above(owner)
        if top:
            parent_of.update(dict.fromkeys(keys, f"module:{top}"))
    elements = [replace(e, parent=parent_of[e.key]) if e.key in parent_of else e
                for e in model.elements]  # fmt: skip
    model.elements = assemblies + elements  # an assembly before the parts placed in it
    model.groups = [replace(g, members=tuple(groups.get(g.key, g.members))) for g in model.groups]
    return model
