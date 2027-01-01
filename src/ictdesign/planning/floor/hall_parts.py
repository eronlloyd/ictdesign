"""What hangs over a planned hall, as parts to buy and as a building model (#1155).

``hall_results.finish`` hangs the cameras, access points and lights that the hall's file asks for.
Here each is a part on its pole, or its strut and rods, for the bill of materials and for IFC,
beside the trays, the racking and the cabinets of its layout:

>>> from ictdesign.planning.floor.hang import Body, Spot
>>> camera = Hung("CAM-01", "camera", Body("camera", 150, 150, 150, 2.0, "pole"),
...               Spot((3000, 2000), 2600, rod_mm=1250), rack="MDA-1", cable_m=21.5)
>>> for quantity, unit, part, name, _ in parts([camera]):
...     print(quantity, unit, name)
1 each Camera
21.5 m Category 6A cable, from a device to its rack
1 each Telescopic ceiling pole
4 each Anchor for a ceiling pole's plate
>>> [e.name for e in elements([camera])]
['CAM-01', 'Support, CAM-01', 'Pole', 'Ceiling plate']

``materials`` and ``model`` do it for a whole layout. ``ictutils hall-plan --model`` writes both.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ...parts.assembly import AssemblyType, Line, Occurrence, PartType, Placement
from ...parts.assembly import bom as _bom
from ...pathways.services import service_parts
from ...security.doors import lock_function
from ...spaces.keys import rack_name
from ...supports.poles import Pole, choose, poles
from ...supports.strut import anchor_for
from ...units import in_to_mm
from .hang import Body, Spot, drop, hung_key
from .rows import _slug

if TYPE_CHECKING:
    from ...ifc.model import Element, IfcModel
    from ...spaces.floor import Layout
    from ...supports.frames import Frame
    from ..power_cooling import Gear
    from .hall_results import Finished

__all__ = ["Hung", "elements", "hung", "materials", "materials_by_phase", "model", "parts"]

# kind: its name, its IFC class, predefined type and object type
_KINDS = {
    "camera": ("Camera", "IfcAudioVisualAppliance", "CAMERA", ""),
    "access-point": ("Access point", "IfcCommunicationsAppliance", "NETWORKAPPLIANCE",
                     "WIRELESSACCESSPOINT"),
    "light": ("Light", "IfcLightFixture", "DIRECTIONSOURCE", ""),
}  # fmt: skip
# what each unit on the floor is in a building model: its class, predefined type and object type,
# and its look
_GEAR = {"cdu": ("IfcHeatExchanger", "PLATE", "", "cooling"),
         "air-handler": ("IfcUnitaryEquipment", "AIRHANDLER", "", "cooling"),
         "rear-door": ("IfcHeatExchanger", "USERDEFINED", "REARDOOR", "cooling"),
         "power-rack": ("IfcTransformer", "RECTIFIER", "", "power")}  # fmt: skip
_READER_MM = 1070.0  # a card reader above the floor: our default, within reach of a wheelchair
_PLATE_MM = 150.0, 150.0, 10.0  # a pole's ceiling plate as drawn: the makers' sheets give no size
_POLE_ANCHOR = PartType("generic:pole-anchor", "Anchor for a ceiling pole's plate", "anchor",
                        "hardware", source="Four a pole, as our default: the ceiling and the "
                                           "maker decide (needs validation, pending)")  # fmt: skip
_CABLE = PartType("generic:cat6a-device-cable", "Category 6A cable, from a device to its rack",
                  "cable", "accessory", "m",
                  source="Our default for a camera or an access point; the project decides "
                         "(needs validation, pending)")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Hung:
    """A device over the hall: its ``name``, its ``kind`` (``camera``, ``access-point`` or
    ``light``), what hangs, where, and the ``rack`` its cable goes to, ``cable_m`` away."""

    name: str
    kind: str
    body: Body
    spot: Spot
    anchor: str = ""
    rack: str = ""
    cable_m: float = 0.0

    @property
    def key(self) -> str:
        """Its id (``hang.hung_key``)."""
        return hung_key(self.kind, self.name)

    @property
    def frame(self) -> Frame | None:
        """The strut and rods that hold it; None for one on a pole or a closed aisle's roof."""
        return drop(f"{self.name} support", self.body, self.spot, anchor=self.anchor)

    @property
    def on_pole(self) -> bool:
        """Whether a pole from the building holds it."""
        return self.body.hold == "pole" and self.spot.on == "structure"

    @property
    def pole(self) -> Pole | None:
        """The pole that holds it; None when it is not on one, or none is made for it
        (``hang.check_drops`` says why)."""
        return choose(self.spot.rod_mm, self.body.weight_kg) if self.on_pole else None


def hung(made: Finished) -> list[Hung]:
    """The cameras, access points and lights of a finished layout.

    Parameters
    ----------
    made
        The layout, from ``hall_results.finish``: the best has them, when the hall's file asks.

    Returns
    -------
    list[Hung]
        The cameras, then the access points, then the lights.
    """
    out = []
    usual = anchor_for(made.layout.floor.structure.above)
    if c := made.cameras:
        out += [Hung(k.name, "camera", c.needs.body(), k.spot, usual, k.rack, k.cable_m)
                for k in c.cameras]  # fmt: skip
    if w := made.wireless:
        out += [Hung(k.name, "access-point", w.needs.body(), k.spot,
                     w.needs.anchor or usual, k.rack, k.cable_m) for k in w.points]  # fmt: skip
    if n := made.lights:
        out += [Hung(k.name, "light", n.needs.body(k.along_x), k.spot,
                     n.needs.anchor or usual)
                for k in n.lights]  # fmt: skip
    return out


def _occurrences(devices: Iterable[Hung]) -> list[Occurrence]:
    out = []
    for h in devices:
        lines = [Line(PartType(f"generic:{h.kind}", _KINDS[h.kind][0], h.kind))]
        if h.cable_m:
            lines.append(Line(_CABLE, h.cable_m))
        if frame := h.frame:
            lines += frame.parts()
        if pole := h.pole:
            lines += [Line(PartType(f"generic:{pole.slug}", pole.name, "pole", "accessory",
                                    source=pole.source)), Line(_POLE_ANCHOR, 4)]  # fmt: skip
        out.append(Occurrence(h.key, AssemblyType(h.key, h.name, h.kind,
                                                             tuple(lines)),
                              Placement(*h.spot.at, h.spot.z_mm)))  # fmt: skip
    return out


def parts(devices: Iterable[Hung]) -> list[tuple[Any, ...]]:
    """The bill of materials of the devices and what holds them.

    Parameters
    ----------
    devices
        The devices, from ``hung``.

    Returns
    -------
    list[tuple]
        Its lines, as ``parts.assembly.bom`` gives them: quantity, unit, part, name and level.
    """
    return _bom(_occurrences(devices))


def _built(made: Finished) -> Layout:
    """The layout with every tray tier under its floor, and every one with a size of its own
    overhead, as a tray of its own, and the bonds of the grid there."""
    layout = made.layout.unstacked()
    if made.under is None:
        return layout
    over = [w for w in layout.pathways if w.kind != "underfloor"]
    return replace(made.under.layout, pathways=[*over, *made.under.trays])


def _floor_parts(made: Finished) -> list[tuple[Any, ...]]:
    """The raised floor's panels, pedestals and stringers, and what its bonding grid takes."""
    if made.raised is None:
        return []
    rows: list[tuple[str, float]] = [(name, n) for name, n in made.raised.floor.parts()]
    if made.under and made.under.grid:
        rows += made.under.grid.parts(made.under.layout)
    out = []
    for name, n in rows:
        unit = "m" if name.endswith(", m") else "each"
        name = name.removesuffix(", m")
        out.append((n, unit, f"generic:{_slug(name)}", name, "accessory"))
    return out


def materials(made: Finished, *, share: bool = False) -> list[tuple[Any, ...]]:
    """The bill of materials of a hall but for its cabinets and cables: trays, supports, racking
    and devices, its cooling units, power racks, busways, pipes, hoses and whips, its raised
    floor and bonding grid, and the hardware, readers and cables of its doors, if it has them.

    Parameters
    ----------
    made
        The layout, from ``hall_results.finish``.
    share
        Hang pathways that line up from shared trapezes (``pathways.trapezes``). Each trapeze
        is on the lightest rods and beam clamps that hold it, either way.

    Returns
    -------
    list[tuple]
        Its lines, as ``parts.assembly.bom`` gives them. A part of a tray's support and of a
        device's is one line, and so are the pieces of all trays of one size.
    """
    return materials_by_phase(made, {}, 1, share=share)[0]


def materials_by_phase(made: Finished, laid: Mapping[str, int], phases: int, *,
                       share: bool = False, gear: Mapping[str, int] | None = None,
                       cabinets: Mapping[str, int] | None = None
                       ) -> list[list[tuple[Any, ...]]]:  # fmt: skip
    """The bill of ``materials`` of each phase of a hall that opens in phases. A fitting or a
    support that several trays share goes in with the first of them, so that nothing is opened
    up again for a later one. A tray over an expansion joint of the building takes its splice
    and jumpers in the phase it is laid. Everything but the trays and what holds them goes in
    with phase 1, with all the doors' hardware.

    Parameters
    ----------
    made
        The layout, from ``hall_results.finish``.
    laid
        The phase each tray, busway and pipe is laid in, by its name; phase 1 for one that is left
        out.
    phases
        How many phases there are.
    share
        As for ``materials``.
    gear
        The phase of each cooling unit, power rack and air handler, by its name.
    cabinets
        The phase of each cabinet, by its name: its hose, its whips and its tap boxes go in with
        it.

    Returns
    -------
    list[list[tuple]]
        The lines of each phase, as ``materials`` gives them. They add up to the whole hall's.
    """
    from ...pathways.assemblies import at_building_joints, occurrences
    from ...pathways.components import components
    from ...pathways.joints import BUILDING, joints
    from ...pathways.trapezes import fit_trapezes

    built = _built(made)
    held = [t for t, _ in fit_trapezes(built, share=share)]
    when: dict[str, int] = {}  # by what is counted

    def goes_in(key: str, trays: Iterable[str]) -> None:
        when[key] = min(laid.get(t.partition(", tray tier ")[0], 1) for t in trays)

    for c in components(built):
        goes_in(c.key, c.pathways or (c.pathway,))
    for t in held:
        goes_in(t.frame.name, [h.pathway for h in t.holds])
    if built.floor.joints:
        for j in joints(built):
            if j.kind == BUILDING:
                goes_in(j.key, [j.refs[1]])
                goes_in(f"{j.key}:splice", [j.refs[1]])
    counted: list[list[Occurrence]] = [[] for _ in range(phases)]
    for o in at_building_joints(built, occurrences(built, hung=held)):
        counted[when.get(o.key, 1) - 1].append(o)
    counted[0] += _occurrences(hung(made))
    out = [_by_size(built, each) for each in counted]
    out[0] += _floor_parts(made)
    out[0] += _door_parts(made)
    for n, lines in enumerate(out, 1):
        now = replace(made.layout, service_runs=[
                          r for r in made.layout.service_runs if laid.get(r.name, 1) == n],
                      connections=[c for c in made.layout.connections if n == max(
                          laid.get(c.run, 1), (cabinets or {}).get(c.rack, 1))],
                      tap_boxes=[b for b in made.layout.tap_boxes if n == max(
                          laid.get(b.run, 1), (cabinets or {}).get(b.rack, 1))],
                      service_fittings=[f for f in made.layout.service_fittings if n == max(
                          laid.get(f.run, 1), laid.get(f.main, 1))])  # fmt: skip
        lines += service_parts(now)
        lines += _gear_parts(g for g in _gear(made) if (gear or {}).get(g.name, 1) == n)
        if n == 1 and made.served and (m := made.served.sources) and m.units:
            s = m.feed.source
            lines.append((len(m.units), "each", f"generic:{s.slug}", s.name, "element"))
    return out


def _gear(made: Finished) -> tuple[Gear, ...]:
    return made.served.gear if made.served else ()


def _gear_parts(gear: Iterable[Gear]) -> list[tuple[Any, ...]]:
    """The cooling units, power racks, air handlers and rear doors, as lines of the bill."""
    count = Counter((g.item.slug, g.item.name) for g in gear)
    return [(n, "each", f"generic:{slug}", name, "element") for (slug, name), n in count.items()]


def _door_parts(made: Finished) -> list[tuple[Any, ...]]:
    """The hardware, readers, controller and cables of the doors, as lines of the bill."""
    if (found := made.secured) is None:
        return []
    n: Counter[tuple[str, str, str]] = Counter()
    for d in found.doors:
        for h in d.hardware.ordered:
            if h.category == "power-supply" and found.want.controller:
                continue  # the controller's supply feeds every lock
            how = f", {h.kind.name}" if h.product else ""
            what = f"{h.product or h.kind.name}{how}"
            if h.function:
                what += f", {lock_function(h.function).name.lower()}"
            n[f"door-{h.category}", what, "each"] += h.quantity
        for r in d.door.readers:
            n["door-reader", f"Card reader, {r.protocol.upper()}", "each"] += 1
    if c := found.want.controller:
        n["access-controller", c.name, "each"] += 1
        n["door-power-supply", f"Power supply for locks, {c.voltage_v:g} V, {c.supply_a:g} A, "
          f"{c.supply_outputs} outputs, {c.battery_ah:g} Ah battery", "each"] += 1  # fmt: skip
    lengths: Counter[str] = Counter()
    for x in found.cables():
        lengths[x.spec] += round(x.length_m * 1000)
    return [*((k, unit, f"generic:{_slug(what)}", what, "accessory")
              for (_, what, unit), k in n.items()),
            *((mm / 1000, "m", f"generic:{_slug(spec)}", f"Door cable, {spec}", "accessory")
              for spec, mm in lengths.items())]  # fmt: skip


def _their_doors(made: Finished) -> dict[str, str]:
    """The GlobalId of each door that the architect's model has, by its name."""
    return {k.name: k.source_id[4:] for k in made.layout.floor.keepouts
            if k.kind == "door" and k.source_id.startswith("ifc:")}  # fmt: skip


def _door_elements(made: Finished, schema: str) -> list[Element]:
    """Each door with its hardware, a reader beside its lock, and the controller in its cabinet. A
    door of the architect's model stays there: only its hardware is new, with the door's own
    GlobalId."""
    from ...security.ifc import device, door

    if (found := made.secured) is None:
        return []
    theirs = _their_doors(made)
    fed = found.want.controller is not None  # by the controller's supply, so with none of their own
    out: list[Element] = []
    for d in found.doors:
        (x, y), (ix, iy) = d.hinge_at, d.inward
        side = 1 if d.opening.hinge == "right" else -1
        along = iy * side + 0.0, ix * side + 0.0  # from the hinges to the latch, north up
        items = tuple(h for h in d.hardware.items if not (fed and h.category == "power-supply"))
        new = door(d.opening, replace(d.hardware, items=items), at=(x, -y, 0.0), x_axis=along,
                   schema=schema, space=d.opening.to_space)  # fmt: skip
        own = f"keepout:{d.name}"  # the door's id in the layout and on the plan
        was = new[0].key
        new = [replace(e, key=own + e.key.removeprefix(was), parent=own if e.parent else "")
               for e in new]  # fmt: skip
        if ident := theirs.get(d.name):
            at = "ICTD_AtDoor", (("Door", ("IfcLabel", d.name)), ("GlobalId", ("IfcLabel", ident)))
            new = [replace(e, parent="", tag=d.name, psets=(*e.psets, at)) for e in new[1:]]
        out += new
        wide = d.opening.width_mm + 150  # past the latch, on the wall outside
        rx, ry = x + along[0] * wide - ix * 100, -y + along[1] * wide + iy * 100
        out += [device("reader", f"{d.name} reader", at=(rx, ry, _READER_MM), x_axis=along,
                       schema=schema, tag=d.name)
                for _ in d.door.readers]  # fmt: skip
    c = found.want.controller
    rack = next((d.rack for d in found.doors if d.rack), "")
    for r in made.layout.racks:
        if c and rack and rack_name(made.layout, r) == rack:
            a, b, e, f = r.box_mm
            out.append(device("access-controller", c.name, at=((a + e) / 2, -(b + f) / 2, 0.0),
                              schema=schema, tag=rack))  # fmt: skip
    return out


def _by_size(built: Layout, counted: Iterable[Occurrence]) -> list[tuple[Any, ...]]:
    """The bill of some occurrences, with the pieces of all trays of one size together."""
    sizes = {f"pathway:{w.name}": f"{w.carrier or 'ladder'} tray {round(w.width_mm / in_to_mm(1))} "
             f"x {round(w.depth_mm / in_to_mm(1))} in"
             for w in built.pathways if not w.product}  # fmt: skip
    longest = sorted(sizes, key=len, reverse=True)  # so that Row 1 is not taken for Row 12
    lines: dict[str, list[Any]] = {}
    for quantity, unit, part, name, level in _bom(counted):
        if way := next((k for k in longest if part.startswith(f"{k}-")), ""):
            part = f"generic:{sizes[way].replace(' x ', 'x').replace(' ', '-')}{part[len(way) :]}"
            name = name.replace(way, sizes[way])
        line = lines.setdefault(part, [0, unit, part, name, level])
        line[0] += quantity
    return [tuple(line) for line in lines.values()]


def elements(devices: Iterable[Hung], *, schema: str = "IFC4X3_ADD2") -> list[Element]:
    """The devices as IFC elements, each followed by its support: an assembly of a pole and its
    plate, or of strut and rods.

    Parameters
    ----------
    devices
        The devices, from ``hung``.
    schema
        The IFC schema.

    Returns
    -------
    list[Element]
        The elements, to add to an ``ifc.model.IfcModel``.
    """
    from ...ifc.mapping import resolve
    from ...ifc.model import Element, Geometry
    from ...supports.strut import rod

    ap, ao = resolve(schema, "IfcElementAssembly", "SUPPORTINGASSEMBLY", object_type="")
    mp, mo = resolve(schema, "IfcMember", "MEMBER", object_type="")
    out = []
    for h in devices:
        b, (x, y) = h.body, h.spot.at
        label, cls, predefined, object_type = _KINDS[h.kind]
        predefined, object_type = resolve(schema, cls, predefined, object_type=object_type)
        psets = (("ICT_HungDevice", (("Kind", ("IfcLabel", label)),
                                     ("Weight", ("IfcMassMeasure", b.weight_kg)),
                                     ("HangsFrom", ("IfcLabel", h.spot.under or h.spot.on)),
                                     *((("CableTo", ("IfcLabel", h.rack)),) if h.rack else ()))),
                 )  # fmt: skip
        box = (-b.width_mm / 2, -b.depth_mm / 2, 0.0, b.width_mm, b.depth_mm, b.height_mm)
        out.append(Element(h.key, cls, predefined, object_type, h.name,
                           (x, -y, h.spot.z_mm), tag=h.name, style=h.kind, psets=psets,
                           geometry=(Geometry("box", box),)))  # fmt: skip
        if h.on_pole:
            out += _pole(h, (ap, ao), (mp, mo))
        if not (frame := h.frame):
            continue
        [bar] = frame.members
        sec, key, at = bar.section, f"{h.key}:support", (x, -y, bar.z_mm)
        along = (1.0, 0.0) if b.width_mm >= b.depth_mm else (0.0, 1.0)
        out.append(Element(key, "IfcElementAssembly", ap, ao, f"Support, {h.name}", at, along))
        shapes = [("strut", "Strut channel", (
            bar.start[0], -sec.width_mm / 2, -sec.height_mm, bar.length_mm, sec.width_mm,
            sec.height_mm))]  # fmt: skip
        for i, r in enumerate(frame.hangers, 1):
            d = rod(r.size).diameter_mm
            shapes.append((f"rod:{i}", "Threaded rod", (
                r.x_mm - d / 2, -d / 2, r.bottom_mm - bar.z_mm, d, d, r.length_mm)))  # fmt: skip
        for k, name, shape in shapes:
            x0, y0, z0, wide, deep, high = (round(v, 4) for v in shape)
            box = x0, y0, z0, wide, deep, high
            out.append(Element(f"{key}:{k}", "IfcMember", mp, mo, name, at, along, parent=key,
                               style="support", geometry=(Geometry("box", box),)))  # fmt: skip
    return out


def _pole(h: Hung, assembly: tuple[str, str], member: tuple[str, str]) -> list[Element]:
    """A device's pole, from its top up to a plate at the ceiling."""
    from ...ifc.model import Element, Geometry

    (x, y), key, long = h.spot.at, f"{h.key}:support", h.spot.rod_mm
    radius = (h.pole or poles()[0]).od_mm / 2
    at = x, -y, h.spot.z_mm + h.body.height_mm
    w, d, thick = _PLATE_MM
    shapes = [("pole", "Pole", Geometry("disk", radius=radius,
                                        path=((0.0, 0.0, 0.0), (0.0, 0.0, long - thick)))),
              ("plate", "Ceiling plate", Geometry("box", (-w / 2, -d / 2, long - thick, w, d,
                                                          thick)))]  # fmt: skip
    return [Element(key, "IfcElementAssembly", *assembly, f"Support, {h.name}", at),
            *(Element(f"{key}:{k}", "IfcMember", *member, name, at, parent=key, style="support",
                      geometry=(shape,)) for k, name, shape in shapes)]  # fmt: skip


def model(
    made: Finished, *, share: bool = False, schema: str = "IFC4X3_ADD2", **kw: Any
) -> IfcModel:
    """The building model of a finished layout with its devices, its raised floor and the bonding
    grid under it, for ``ifc.write.model_to_ifc``.

    Parameters
    ----------
    made
        The layout, from ``hall_results.finish``.
    share
        Hang pathways that line up from shared trapezes, on the rods that ``materials`` counts with
        ``share``.
    schema
        The IFC schema.
    **kw
        Other arguments of ``ifc.ifc_model``.

    Returns
    -------
    IfcModel
        The model.
    """
    from ...ifc import ifc_model
    from ...pathways.trapezes import fit_trapezes

    devices, floor = hung(made), made.layout.floor
    # a light, a cooling unit and a secured door of ours are keepouts of the layout too: draw each
    # once, as what it is
    names = {h.name for h in devices} | {g.name for g in _gear(made)}
    names |= (
        {d.name for d in made.secured.doors} - set(_their_doors(made)) if made.secured else set()
    )
    clear = replace(floor, keepouts=[k for k in floor.keepouts if k.name not in names])
    if made.raised:
        kw = {"raised_floor": made.raised.floor,
              "bonding_grid": made.under.grid if made.under else None, **kw}  # fmt: skip
    built = replace(_built(made), floor=clear)
    # the devices that hang are written below, so ifc_model has none of them to leave out
    built = replace(built, devices=[d for d in built.devices if d.tag not in names])
    if share:
        kw = {"hung": [t for t, _ in fit_trapezes(built, share=True)], **kw}
    m = ifc_model(built, schema=schema, **kw)
    return replace(m, elements=[*m.elements, *elements(devices, schema=schema),
                                *_gear_elements(_gear(made), schema),
                                *_door_elements(made, schema)])  # fmt: skip


def _gear_elements(gear: Iterable[Gear], schema: str) -> list[Element]:
    """The cooling units, power racks, air handlers and rear doors, each a box of its size."""
    from ...ifc.mapping import resolve
    from ...ifc.model import Element, Geometry

    out = []
    for g in gear:
        cls, pre, word, look = _GEAR[g.item.kind]
        pre, obj = resolve(schema, cls, pre, object_type=word)
        x0, y0, x1, y1 = g.box_mm
        said = (("Kind", g.item.kind), ("Item", g.item.name), ("Pod", g.pod), ("Row", g.row))
        psets = (("ICT_FloorEquipment", tuple((k, ("IfcLabel", v)) for k, v in said if v)),)
        box = Geometry("box", (0.0, 0.0, 0.0, x1 - x0, y1 - y0, g.item.size_mm()[1]))
        out.append(Element(f"keepout:{g.name}", cls, pre, obj, g.name, (x0, -y1, 0.0), tag=g.name,
                           style=look, psets=psets, geometry=(box,)))  # fmt: skip
    return out
