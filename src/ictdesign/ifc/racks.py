"""A rack-scale part, or a whole fitted rack, as an IFC model (#519, phase 5).

``equipment_model(part)`` and ``rack_model(rack)`` give the same plain ``ifc.model.IfcModel`` a
floor layout gives, for a part of ``spaces.rack_equipment`` or a rack of ``spaces.fitted_racks``.
Its boxes are at the sizes their documents publish. ``ifc.write.model_to_ifc`` writes the IFC
file, ``ifc.igz`` an IngeTrazo document and ``ifc.mesh`` a mesh for other programs;
``write_rack_ifc`` makes the model and the IFC file in one step.

* the rack is an ``IfcFurniture`` ``TECHNICALCABINET`` and everything in it is part of it: its
  own uprights, base and top, each an ``IfcMember``, and its equipment;
* power shelves and their modules are ``IfcTransformer`` ``RECTIFIER``, battery shelves
  ``IfcElectricFlowStorageDevice`` ``BATTERY``, compute trays
  ``IfcCommunicationsAppliance`` ``COMPUTER``, switches ``NETWORKAPPLIANCE``;
* a coolant distribution unit and a rear door are ``IfcHeatExchanger``, a manifold an
  ``IfcPipeFitting`` and a busbar an ``IfcCableSegment`` ``BUSBARSEGMENT``;
* power inlets and coolant couplings are ports on the rear of their part, and network ports
  on its front, where its ``spaces.device_faces`` layout has them;
* a transceiver is an ``IfcCommunicationsAppliance`` with object type ``TRANSCEIVER``, part of the
  tray it is seated in, and a cable an ``IfcCableSegment`` along its path in the rack, connected
  to the ports at its ends; an interconnect cartridge is an ``IfcCableSegment`` with object type
  ``CARTRIDGE``.

A part placed many times is one type with one shape. What each part is, its power and its weight
are in property set ``ICT_RackEquipment``; a value that is not known is left out. The type also
has ``details``: every port, bay, vent and handle that ``spaces.device_faces`` puts on it, which
``ifc.igz`` draws. Keys are those of the drawings (``draw.parts``), so a port has one id in both.

>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> m = rack_model(fitted_rack("mgx-1.2-example"))
>>> rack = m.elements[0]
>>> rack.ifc_class, rack.predefined, rack.name
('IfcFurniture', 'TECHNICALCABINET', 'MGX 1.2 example rack, 490 kW')
>>> from collections import Counter
>>> for (cls, kind), n in Counter((e.ifc_class, e.predefined) for e in m.elements[1:]).items():
...     print(n, cls, kind)
4 IfcMember USERDEFINED
12 IfcTransformer RECTIFIER
18 IfcCommunicationsAppliance COMPUTER
11 IfcCommunicationsAppliance NETWORKAPPLIANCE
1 IfcCableSegment BUSBARSEGMENT
2 IfcPipeFitting USERDEFINED
"""

from __future__ import annotations

import math
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..parts.assembly import part_key
from ..parts.formfactors import form_factor
from ..spaces.device_faces import SIDES, FacePart, FacePlace, bay_module_key, face_layout, face_tree
from ..spaces.fitted_racks import frame_parts
from ..spaces.module_bays import seated_modules
from ..spaces.rack_cabling import link_path
from ..spaces.rack_equipment import busbar_clip_mm, port_places
from .mapping import SCHEMAS, resolve
from .model import (
    Detail,
    Element,
    ElementType,
    Geometry,
    IfcModel,
    IfcModelError,
    Port,
    System,
    _cable_look,
    _label,
    _pset,
    _r,
)

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..optical.transceivers import Transceiver
    from ..spaces.fitted_racks import FittedRack
    from ..spaces.rack_equipment import Equipment

__all__ = ["equipment_model", "rack_model", "write_rack_ifc"]

Point3 = tuple[float, float, float]
# Each kind of part: its IFC class, its predefined type, the object type a USERDEFINED one
# needs, and the look (data/styles/ifc.toml).
_CLASSES = {
    "psu": ("IfcTransformer", "RECTIFIER", "", "power"),
    "power-shelf": ("IfcTransformer", "RECTIFIER", "", "power"),
    "power-rack": ("IfcTransformer", "RECTIFIER", "", "power"),
    "bbu": ("IfcElectricFlowStorageDevice", "BATTERY", "", "battery"),
    "battery-shelf": ("IfcElectricFlowStorageDevice", "BATTERY", "", "battery"),
    "monitor": ("IfcController", "PROGRAMMABLE", "", "device"),
    "compute": ("IfcCommunicationsAppliance", "COMPUTER", "", "server"),
    "switch": ("IfcCommunicationsAppliance", "NETWORKAPPLIANCE", "", "network"),
    "drive": ("IfcCommunicationsAppliance", "USERDEFINED", "DRIVE", "device"),
    "card": ("IfcCommunicationsAppliance", "USERDEFINED", "INTERFACECARD", "network"),
    "cdu": ("IfcHeatExchanger", "PLATE", "", "cooling"),
    "rear-door": ("IfcHeatExchanger", "USERDEFINED", "REARDOOR", "cooling"),
    "manifold": ("IfcPipeFitting", "USERDEFINED", "MANIFOLD", "cooling"),
}
_CLOSED = ("manifold", "cartridge", "cdu", "rear-door")  # no module goes in
_SHEET_MM = 1.5  # a shelf's sheet steel, for drawing: thin enough to leave its modules room
_SYSTEMS = {
    "system:electrical": System("system:electrical", "Electrical", "ELECTRICAL"),
    "system:communication": System("system:communication", "Telecommunications", "COMMUNICATION"),
    "system:coolant": System("system:coolant", "Technology cooling", "CHILLEDWATER"),
}
_SYSTEM_OF = {"power": "system:electrical", "battery": "system:electrical",
              "cooling": "system:coolant"}  # fmt: skip


def _box(x: float, y: float, z: float, w: float, d: float, h: float) -> Geometry:
    return Geometry("box", (_r(x), _r(y), _r(z), _r(w), _r(d), _r(h)))


def _around_bays(e: Equipment) -> tuple[Geometry, ...]:
    """A part's box, open where it has a bay with a depth. A bay with ports on it is no opening."""
    w, h, d = e.size_mm()
    every = list(face_layout(e).places().values()) if e.kind not in _CLOSED else []

    def inside(p: FacePlace, q: FacePlace) -> bool:
        a, b = p.box_mm, q.box_mm
        return p is not q and a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]

    clear = [q for q in every if q.kind == "bay" and q.depth_mm
             and all(p.module for p in every if inside(p, q))]  # fmt: skip
    bays = [p for p in clear if not any(inside(p, q) for q in clear)]
    if not bays:
        return (_box(0, 0, 0, w, d, h),)
    deep = max(p.depth_mm for p in bays)
    out = [_box(0, deep, 0, w, d - deep, h)] if d > deep else []
    levels = sorted({0.0, h, *(v for p in bays for v in (p.box_mm[1], p.box_mm[3]))})
    for low, high in pairwise(levels):
        at = 0.0
        for p in sorted((p for p in bays if p.box_mm[1] < (low + high) / 2 < p.box_mm[3]),
                        key=lambda p: p.x_mm):  # fmt: skip
            left, _, right, _ = p.box_mm
            if left > at:
                out.append(_box(at, 0, low, left - at, deep, high - low))
            if p.depth_mm < deep:
                out.append(_box(left, p.depth_mm, low, right - left, deep - p.depth_mm,
                                high - low))  # fmt: skip
            at = right
        if at < w:
            out.append(_box(at, 0, low, w - at, deep, high - low))
    return tuple(out)


def _shape(e: Equipment) -> tuple[Geometry, ...]:
    """A part's box, or for a shelf with modules its sheet: bottom, top, sides and rear."""
    w, h, d = e.size_mm()
    if not e.holds:
        return _around_bays(e)
    t, inner = _SHEET_MM, h - 2 * _SHEET_MM
    return (
        _box(0, 0, 0, w, d, t),
        _box(0, 0, h - t, w, d, t),
        _box(0, 0, t, t, d, inner),
        _box(w - t, 0, t, t, d, inner),
        _box(t, d - t, t, w - 2 * t, t, inner),
    )


def _type(e: Equipment, schema: str) -> ElementType:
    cls, pre, obj, look = _CLASSES.get(e.kind, ("IfcBuildingElementProxy", "ELEMENT", "", "device"))
    pre, obj = resolve(schema, cls, pre, object_type=obj)

    def power(v: float | None):
        return None if v is None else ("IfcPowerMeasure", v)

    def mass(v: float | None):
        return None if v is None else ("IfcMassMeasure", v)

    psets = (
        _pset("Pset_ManufacturerTypeInformation", ("Manufacturer", _label("Generic")),
              ("ModelLabel", _label(e.name)), ("ModelReference", _label(e.slug))),
        _pset("ICT_RackEquipment", ("Kind", _label(e.kind)),
              ("Slug", ("IfcIdentifier", e.slug)),
              ("Weight", mass(e.weight_kg)), ("ShippingWeight", mass(e.shipping_kg)),
              ("Supply", power(e.supply_w)), ("InputLimit", power(e.input_w)),
              ("Backup", power(e.backup_w)), ("Load", power(e.load_w)),
              ("HeatRemoved", power(e.cooling_w)), ("Source", ("IfcText", e.source))),
    )  # fmt: skip
    return ElementType(f"type:rack-equipment:{e.slug}", f"{cls}Type", pre, obj, e.name, psets,
                       _shape(e), look, _details(e, f"type:rack-equipment:{e.slug}"))  # fmt: skip


_THICK_MM = {"port": 0.4, "inlet": 0.4, "connector": 0.4, "bay": 0.2, "vent": 0.3, "handle": 12.0,
             "latch": 1.5, "light": 0.8, "button": 1.0, "label": 0.3}  # fmt: skip
"""How far what is on a face stands out, so that it is seen: drawn, not measured."""


def _details(e: Equipment, key: str) -> tuple[Detail, ...]:
    """What is on a part's front and rear, each thing in the bay it is in."""
    w, _, d = e.size_mm()

    def detail(part: FacePart, rear: bool) -> Detail:
        p = part.place
        left, low, right, _ = p.box_mm
        out = _THICK_MM[p.kind]
        is_open = p.kind == "bay" and bool(p.depth_mm or p.module or e.holds)
        at = (w - right, d, low) if rear else (left, 0.0 if is_open else -out, low)
        return Detail(part.key, p.kind, p.name, _three(at), _three((p.width_mm, out, p.height_mm)),
                      is_open, tuple(detail(i, rear) for i in part.parts))  # fmt: skip

    out = [detail(part, side == "rear") for side in SIDES
           for part in face_tree(face_layout(e, side), key)]  # fmt: skip
    if any(c.kind == "busbar" and c.face == "rear" for c in e.connections):
        left, low, wide, high = busbar_clip_mm(e)
        out.append(Detail(part_key(key, "busbar-clip", 1), "busbar-clip", "busbar clip",
                          _three((left, d, low)), _three((wide, 0.4, high))))  # fmt: skip
    return tuple(out)


def _three(p: tuple[float, float, float]) -> Point3:
    return _r(p[0]), _r(p[1]), _r(p[2])


def _ports(e: Equipment, key: str) -> tuple[Port, ...]:
    """The power inlets and coolant couplings on a part's rear, spread evenly across it."""
    w, _, d = e.size_mm()
    out = []
    for name, p in face_layout(e, "rear").places("inlet").items():
        kind, _, n = name.rpartition(" ")
        pipe = kind == "liquid"
        out.append(Port(f"port:{key}:{kind}:{n}", name,
                        "PIPE" if pipe else "CABLE", "SOURCEANDSINK" if pipe else "SINK",
                        "CHILLEDWATER" if pipe else "ELECTRICAL",
                        (_r(w - p.x_mm), _r(d), _r(p.z_mm)), "Position schematic"))  # fmt: skip
    front = face_layout(e)
    spots = front.places("port")
    for t in e.ports:
        for name in t.names():
            p = spots[t.cage_of(name) or name]
            note = "Position schematic" if front.schematic or p.assumed else ""
            out.append(Port(f"port:{key}:{name}", name, "CABLE", "SOURCEANDSINK",
                            "COMMUNICATION", (_r(p.x_mm), 0.0, _r(p.z_mm)), note))  # fmt: skip
    return tuple(out)


def _module_type(t: Transceiver, schema: str) -> ElementType:
    """A transceiver's type: its body, with its front end at y = 0."""
    ff = form_factor(t.form_factor)
    pre, obj = resolve(schema, "IfcCommunicationsAppliance", "USERDEFINED",
                       object_type="TRANSCEIVER")  # fmt: skip
    psets = (
        _pset("Pset_ManufacturerTypeInformation", ("Manufacturer", _label("Generic")),
              ("ModelLabel", _label(t.name)), ("ModelReference", _label(t.part_number))),
        _pset("ICT_Transceiver", ("FormFactor", _label(ff.name)),
              ("Connector", _label(t.connector.upper())), ("Polish", _label(t.polish.upper())),
              ("Source", ("IfcText", t.source))),
    )  # fmt: skip
    return ElementType(f"type:transceiver:{t.slug}", "IfcCommunicationsApplianceType", pre, obj,
                       t.name, psets,
                       (_box(0, 0, 0, ff.width_mm, ff.length_mm, ff.height_mm),),
                       "device")  # fmt: skip


def _module_elements(rack: FittedRack, schema: str, types: dict) -> list[Element]:
    out = []
    units = {str(p.unit): p for p in rack.placed}
    for s in rack.modules:
        unit, _, cage = s.cage.partition("/")
        p, t = units[unit], s.transceiver
        kind = types.setdefault(f"transceiver:{t.slug}", _module_type(t, schema))
        ff = form_factor(t.form_factor)
        px, pz, _, _ = port_places(p.item)[cage]
        x, y, z = rack.at_mm(p)
        at = (_r(x + px - ff.width_mm / 2), _r(y - (ff.length_mm - ff.in_cage_mm)),
              _r(z + pz - ff.height_mm / 2))  # fmt: skip
        key = part_key(f"port:{rack.key(p)}:{cage}", "module", 1)
        out.append(Element(key, "IfcCommunicationsAppliance", kind.predefined,
                           kind.object_type, f"{t.name} in {s.cage}", at, type_key=kind.key,
                           style=kind.style, parent=rack.key(p),
                           systems=("system:communication",)))  # fmt: skip
    return out


def _cables(rack: FittedRack, schema: str) -> tuple[list[Element], list[tuple[str, str]]]:
    """Every cable along its path, and which of its ends is connected to which port."""
    out, joined = [], []
    key = f"rack:{rack.slug}"
    units = {str(p.unit): p for p in rack.placed}
    for n, k in enumerate(rack.links):
        pre, obj, look, radius = _cable_look(k.assembly)
        pre, obj = resolve(schema, "IfcCableSegment", pre, object_type=obj)
        path = link_path(rack, n)
        ck, ports = f"{key}/cable:{n + 1}", []
        for side, ref, at in (("A", k.a, path[0]), ("B", k.b, path[-1])):
            port = Port(f"{ck}:port:{side.lower()}", f"End {side}", "CABLE", "SOURCEANDSINK",
                        "COMMUNICATION", at)  # fmt: skip
            ports.append(port)
            if ref:
                unit, _, name = ref.partition("/")
                joined.append((f"port:{rack.key(units[unit])}:{name}", port.key))
        length = sum(math.dist(a, b) for a, b in pairwise(path))
        out.append(Element(
            ck, "IfcCableSegment", pre, obj, k.name, (0.0, 0.0, 0.0), parent=key,
            geometry=(Geometry("disk", radius=_r(radius), path=path),), style=look,
            psets=(_pset("ICT_Cable", ("Type", _label(k.assembly.type)),
                         ("Assembly", _label(k.assembly.name)),
                         ("PartNumber", _label(k.assembly.part_number)),
                         ("Destination", _label(k.to)),
                         ("OrderedLength", ("IfcPositiveLengthMeasure",
                                            _r(k.assembly.length_m * 1000)))),),
            quantities=(("Qto_CableSegmentBaseQuantities",
                         (("Length", "IfcQuantityLength", _r(length)),)),),
            ports=tuple(ports), systems=("system:communication",)))  # fmt: skip
    return out, joined


def _place(e: Equipment, key: str, name: str, at: Point3, schema: str, types: dict, *,
           parent: str = "", description: str = "", load_w: float | None = None,
           weight_kg: float | None = None) -> list[Element]:  # fmt: skip
    """A part at ``at`` (right, back and up from the model's origin) and the modules in it."""
    t = types.setdefault(e.slug, _type(e, schema))
    psets = (_pset("ICT_RackPosition",
                   ("Load", None if load_w is None else ("IfcPowerMeasure", load_w)),
                   ("Weight", None if weight_kg is None
                    else ("IfcMassMeasure", weight_kg))),)  # fmt: skip
    cls = t.ifc_class.removesuffix("Type")
    out = [Element(key, cls, t.predefined, t.object_type, name, at, description=description,
                   type_key=t.key, style=t.style, psets=psets, ports=_ports(e, key),
                   parent=parent,
                   systems=(_SYSTEM_OF.get(t.style, "system:communication"),))]  # fmt: skip
    if e.holds:
        modules = [(m, i) for m, n in e.holds for i in range(1, n + 1)]
        bays = face_layout(e).places("bay").values()
        for (m, i), p in zip(modules, bays, strict=False):
            mw, mh, _ = m.size_mm()
            spot = (_r(at[0] + p.x_mm - mw / 2), _r(at[1]), _r(at[2] + p.z_mm - mh / 2))
            out += _place(m, bay_module_key(key, p.name), f"{m.label} {i}", spot, schema, types,
                          parent=key)  # fmt: skip
    for p, m in seated_modules(e):
        left, low, _, _ = p.box_mm
        spot = (_r(at[0] + left), _r(at[1]), _r(at[2] + low))
        out += _place(m, bay_module_key(key, p.name), f"{m.label} {p.name}", spot, schema, types,
                      parent=key)  # fmt: skip
    return out


def _model(name: str, key: str, schema: str, project: str) -> IfcModel:
    if schema not in SCHEMAS:
        raise IfcModelError(f"Schema is one of {', '.join(SCHEMAS)}, not “{schema}”.")
    return IfcModel(schema, project or name, "Site", "Building", "Floor", f"story:{key}", 0.0)


def _finish(m: IfcModel, types: dict[str, ElementType], elements: list[Element]) -> IfcModel:
    m.types, m.elements = [*m.types, *types.values()], elements
    used = {s for e in elements for s in e.systems}
    m.systems = [s for k, s in _SYSTEMS.items() if k in used]
    return m


def equipment_model(e: Equipment, *, schema: str = "IFC4X3_ADD2", project: str = "") -> IfcModel:
    """One part as an IFC model, with the modules in it, its lower front left corner at the
    origin and its front to the south.

    Parameters
    ----------
    e
        A ``spaces.rack_equipment.Equipment`` with a published size.
    schema
        The IFC schema.
    project
        The project's name; the part's by default.

    Returns
    -------
    IfcModel
        The model.
    """
    types: dict[str, ElementType] = {}
    key = f"rack-equipment:{e.slug}"
    elements = _place(e, key, e.name, (0.0, 0.0, 0.0), schema, types)
    return _finish(_model(e.name, key, schema, project), types, elements)


def rack_model(rack: FittedRack, *, schema: str = "IFC4X3_ADD2", project: str = "") -> IfcModel:
    """A fitted rack as an IFC model, its lower front left corner at the origin and its front to
    the south.

    Parameters
    ----------
    rack
        A ``spaces.fitted_racks.FittedRack``.
    schema
        The IFC schema.
    project
        The project's name; the rack's by default.

    Returns
    -------
    IfcModel
        The model: the rack, then everything in it from the bottom up, then its busbar,
        manifolds and cartridges, its transceivers and its cables.
    """
    f, pitch = rack.product.frame, rack.product.frame.pitch(rack.unit)
    w, _, deep, side, post, base, units = rack.frame_sizes_mm()
    key = f"rack:{rack.slug}"
    m = _model(rack.name, key, schema, project)
    pre, obj = resolve(schema, "IfcFurniture", "TECHNICALCABINET")
    tkey = f"type:rack:{f.slug}"
    m.types = [ElementType(tkey, "IfcFurnitureType", pre, obj, f.name, (
        _pset("Pset_ManufacturerTypeInformation", ("Manufacturer", _label("Generic")),
              ("ModelLabel", _label(f.name)), ("ModelReference", _label(f.slug))),
        _pset("ICT_RackType", ("UHeight", ("IfcInteger", pitch.count)),
              ("Unit", _label(pitch.unit)),
              ("UnitHeight", ("IfcPositiveLengthMeasure", pitch.unit_mm)),
              ("FormFactor", _label(f.form_factor)),
              ("MaxWeight", ("IfcMassMeasure", f.load_kg)),
              ("Source", ("IfcText", f.source))),
    ), (), "rack")]  # fmt: skip
    out = [Element(key, "IfcFurniture", pre, obj, rack.name, (0.0, 0.0, 0.0), type_key=tkey,
                   psets=(_pset("ICT_Rack", ("Load", ("IfcPowerMeasure", rack.load_w())),
                                ("Supply", ("IfcPowerMeasure", rack.supply_w() or None)),
                                ("EquipmentWeight", ("IfcMassMeasure",
                                                     rack.gear_kg() or None))),))]  # fmt: skip
    pre, obj = resolve(schema, "IfcMember", "USERDEFINED", object_type="RACKFRAME")
    out += [Element(k, "IfcMember", pre, obj, name, (0.0, 0.0, 0.0), parent=key, style="rack",
                    geometry=tuple(_box(*at, *size) for at, size in boxes))
            for k, name, boxes in frame_parts(rack)]  # fmt: skip
    types: dict[str, ElementType] = {}
    for p in rack.placed:
        out += _place(p.item, rack.key(p), rack.label(p), rack.at_mm(p),
                      schema, types, parent=key, description=f"{pitch.unit} {p.unit}",
                      load_w=p.draws_w, weight_kg=p.weighs_kg)  # fmt: skip
    # The busbar and the manifolds stand behind the deepest piece; their places are schematic.
    behind = post + max((p.item.size_mm()[2] for p in rack.placed), default=0.0)
    if "busbar" in rack.product.options and behind < deep:
        pre, obj = resolve(schema, "IfcCableSegment", "BUSBARSEGMENT")
        thick = min(35.0, deep - behind)
        out.append(Element(f"{key}/busbar:1", "IfcCableSegment", pre, obj, "Busbar",
                           (_r(w / 2 - 17.5), _r(behind), _r(base)), parent=key, style="busbar",
                           geometry=(_box(0, 0, 0, 35, thick, units),),
                           systems=("system:electrical",)))  # fmt: skip
    pre, obj = resolve(schema, "IfcPipeFitting", "USERDEFINED", object_type="MANIFOLD")
    if behind + 56 <= deep:
        for i in range(min(rack.product.options.get("manifold", 0), 2)):
            x = side + 8 if i == 0 else w - side - 8 - 50.8
            out.append(Element(f"{key}/manifold:{i + 1}", "IfcPipeFitting", pre, obj,
                               f"Manifold {i + 1}", (_r(x), _r(behind), _r(base)), parent=key,
                               style="cooling", geometry=(_box(0, 0, 0, 50.8, 56, units),),
                               systems=("system:coolant",)))  # fmt: skip
    pre, obj = resolve(schema, "IfcCableSegment", "USERDEFINED", object_type="CARTRIDGE")
    for i, (x, y, z, cw, cd, ch) in enumerate(rack.cartridges_mm(), 1):
        out.append(Element(f"{key}/cartridge:{i}", "IfcCableSegment", pre, obj,
                           f"Interconnect cartridge {i}", (_r(x), _r(y), _r(z)), parent=key,
                           style="network", geometry=(_box(0, 0, 0, cw, cd, ch),),
                           systems=("system:communication",)))  # fmt: skip
    out += _module_elements(rack, schema, types)
    cables, joined = _cables(rack, schema)
    out += cables
    m.connections += joined
    return _finish(m, types, out)


def write_rack_ifc(what: FittedRack | Equipment, path: str | Path, *,
                   schema: str = "IFC4X3_ADD2", project: str = "", **kw: Any) -> None:  # fmt: skip
    """Write a part or a fitted rack to ``path`` (an ``.ifc`` file).

    Parameters
    ----------
    what
        A ``FittedRack`` or an ``Equipment``.
    path
        The ``.ifc`` file to write.
    schema
        The IFC schema.
    project
        The project's name.
    **kw
        ``ifc.write.model_to_ifc``'s keywords (``issued``, ``author``, ``notice``).
    """
    from ..spaces.rack_equipment import Equipment
    from .write import model_to_ifc

    if isinstance(what, Equipment):
        model = equipment_model(what, schema=schema, project=project)
    else:
        model = rack_model(what, schema=schema, project=project)
    model_to_ifc(model, **kw).write(str(path))
