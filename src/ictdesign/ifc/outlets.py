"""Telecommunications outlets, consolidation points and the devices at the outlets, as the parts of
an IFC model.

Each outlet is an ``IfcOutlet`` with a port for every jack, each consolidation point an
``IfcJunctionBox``, and each device the class that fits its kind: a camera or a phone is an
``IfcAudioVisualAppliance``, a computer or an access point an ``IfcCommunicationsAppliance``.
``ifc.model.ifc_model`` adds them to a layout's model. They are drawn as plain boxes of about
their size, an outlet flat on the nearest wall of its room.

>>> from ictdesign.cabling.devices import Device
>>> from ictdesign.cabling.horizontal import Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> level = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)))
>>> level.outlets.append(Outlet("1-001", 3000, 50, use="security"))
>>> level.devices.append(Device("CAM-1", 3000, 400, type="camera-fixed", outlet="1-001"))
>>> for e in outlet_elements(level, "IFC4X3_ADD2"):
...     print(e.ifc_class, e.predefined, e.name, e.origin, [p.name for p in e.ports])
IfcOutlet COMMUNICATIONSOUTLET 1-001 (3000.0, -50.0, 457.0) ['Jack 1', 'Jack 2']
IfcAudioVisualAppliance CAMERA CAM-1 (3000.0, -400.0, 3000.0) ['Port 1']
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..geometry.plan import Point, inside
from ..precision import EPS
from ..spaces.keys import item_key, outlet_key, served_device_key, space_key
from .mapping import resolve
from .model import Element, Geometry, Port, Value

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.devices import Device
    from ..cabling.horizontal import Outlet
    from ..spaces.floor import Layout, Space

__all__ = ["outlet_elements"]

# what an outlet is, by its use; the others are plain communications outlets
_OUTLET = {"data": "DATAOUTLET", "voice": "TELEPHONEOUTLET", "av": "AUDIOVISUALOUTLET"}
# what a device is, by its kind: its class, predefined type and object type
_DEVICE = {
    "phone": ("IfcAudioVisualAppliance", "TELEPHONE", ""),
    "camera": ("IfcAudioVisualAppliance", "CAMERA", ""),
    "display": ("IfcAudioVisualAppliance", "DISPLAY", ""),
    "access-control": ("IfcSensor", "IDENTIFIERSENSOR", ""),
    "computer": ("IfcCommunicationsAppliance", "COMPUTER", ""),
    "printer": ("IfcCommunicationsAppliance", "PRINTER", ""),
    "building": ("IfcController", "USERDEFINED", "BUILDINGCONTROLLER"),
    "ap": ("IfcCommunicationsAppliance", "NETWORKAPPLIANCE", "WIRELESSACCESSPOINT"),
    "other": ("IfcCommunicationsAppliance", "USERDEFINED", "DEVICE"),
}
# sizes to draw at, width by depth by height in mm: about the usual ones, since the model has none
_GANG_MM, _PLATE_MM, _HIGH_MM = 70.0, 10.0, 115.0
_BOX_MM = (300.0, 300.0, 100.0)  # a consolidation point
_SIZE_MM = {
    "phone": (200.0, 200.0, 100.0),
    "camera": (150.0, 150.0, 120.0),
    "display": (1200.0, 80.0, 700.0),
    "access-control": (80.0, 30.0, 120.0),
    "computer": (400.0, 200.0, 400.0),
    "printer": (500.0, 500.0, 400.0),
    "building": (200.0, 80.0, 250.0),
    "ap": (220.0, 220.0, 50.0),
    "other": (150.0, 150.0, 100.0),
}
_DESK_MM = 740.0  # a desk's top
_WALL_MM = 1200.0  # the middle of what hangs on a wall, when nobody says how high
_LOOK, _BOX_LOOK, _DEVICE_LOOK = "#1971c2", "#4c86c6", "#495057"

Text = tuple[str, Value | None]


def _pset(name: str, *props: Text) -> tuple[str, tuple[tuple[str, Value], ...]]:
    return name, tuple((k, v) for k, v in props if v is not None and v[1] not in ("", None))


def _label(v: str) -> Value:
    return "IfcLabel", v


def _room(layout: Layout, name: str, x: float, y: float) -> Space | None:
    """The space of that name, or else the smallest one that holds the point."""
    for s in layout.spaces:
        if name and s.name == name:
            return s
    held = [s for s in layout.spaces if inside((x, y), s.outline)]
    return min(held, key=lambda s: s.area_m2, default=None)


def _along(outline: Sequence[Point], x: float, y: float) -> tuple[float, float]:
    """The way the nearest wall runs (y to the north), with the room on the side its y axis points
    away from: a plate's front."""
    found = None
    for (ax, ay), (bx, by) in zip(outline, (*outline[1:], outline[0]), strict=True):
        long = math.hypot(bx - ax, by - ay)
        if not long:
            continue
        ux, uy = (bx - ax) / long, (by - ay) / long
        t = min(max((x - ax) * ux + (y - ay) * uy, 0.0), long)
        px, py = ax + t * ux, ay + t * uy
        away = math.hypot(x - px, y - py)
        if found is None or away < found[0] - EPS:
            found = away, ux, uy, ax + ux * long / 2, ay + uy * long / 2
    if found is None:
        return 1.0, 0.0
    _, ux, uy, mx, my = found
    # north up, an element's front is toward its -y: to the right of its x axis
    if not inside((mx - uy * 1.0, my + ux * 1.0), outline):
        ux, uy = -ux, -uy
    return round(ux, 9) + 0.0, round(-uy, 9) + 0.0


def _ceiling(layout: Layout, room: Space | None) -> float:
    own = room.ceiling_mm if room is not None else None
    return float(layout.floor.ceiling_mm if own is None else own)


def _outlet(layout: Layout, o: Outlet, schema: str) -> Element:
    room = _room(layout, o.space, o.x_mm, o.y_mm)
    pre, obj = resolve(schema, "IfcOutlet", _OUTLET.get(o.use, "COMMUNICATIONSOUTLET"))
    wide, t = _GANG_MM * max(o.type.gangs, 1), _PLATE_MM
    up = o.center_height_mm
    way = (1.0, 0.0)
    if o.mounting == "ceiling" and up is None:
        up = _ceiling(layout, room)
        shape = (-wide / 2, -wide / 2, -t, wide, wide, t)
    elif o.mounting in ("ceiling", "floor"):
        up = up or 0.0
        shape = (-wide / 2, -wide / 2, 0.0, wide, wide, t)
    else:
        up = up or 0.0
        way = _along(room.outline if room is not None else layout.floor.outline, o.x_mm, o.y_mm)
        shape = (-wide / 2, -t, -_HIGH_MM / 2, wide, t, _HIGH_MM)
    key = outlet_key(o)
    step = wide / len(o.jacks)
    ports = tuple(
        Port(f"{key}:{n}", f"Jack {n}", at=(round(-wide / 2 + step * (n - 0.5), 1),
                                            round(shape[1], 1), 0.0), description=j.link)
        for n, j in enumerate(o.jacks, 1)
    )  # fmt: skip
    return Element(
        key, "IfcOutlet", pre, obj, o.tag,
        (round(float(o.x_mm), 1), round(-o.y_mm, 1) + 0.0, up), way,
        tag=o.tag, geometry=(Geometry("box", shape),), style=_LOOK, ports=ports,
        space=space_key(room) if room is not None else "",
        psets=(_pset("ICT_Outlet", ("Use", _label(o.use)), ("Faceplate", _label(o.faceplate)),
                     ("Mounting", _label(o.mounting)), ("Jacks", ("IfcInteger", len(o.jacks))),
                     ("PanelPorts", _label(", ".join(x for x in o.labels() if x))),
                     ("ServedFrom", _label(o.served_from))),),
        systems=("system:communication",),
    )  # fmt: skip


def _device(layout: Layout, d: Device, schema: str) -> Element:
    room = _room(layout, d.space, d.x_mm, d.y_mm)
    kind, mounting = d.kind, d.device_type.mounting
    cls, pre, obj = _DEVICE[kind]
    pre, obj = resolve(schema, cls, pre, object_type=obj)
    wide, deep, high = _SIZE_MM[kind]
    way, low = (1.0, 0.0), 0.0
    if d.height_mm is not None:
        up = float(d.height_mm)
        low = -high / 2 if mounting == "wall" else -high if mounting in ("ceiling", "pole") else 0.0
    elif mounting in ("ceiling", "pole"):
        up, low = _ceiling(layout, room), -high
    elif mounting == "wall":
        up, low = _WALL_MM, -high / 2
    else:
        up = _DESK_MM if mounting == "desk" else 0.0
    if mounting == "wall":
        way = _along(room.outline if room is not None else layout.floor.outline, d.x_mm, d.y_mm)
    key = served_device_key(d)
    ports = tuple(Port(f"{key}:{n}", f"Port {n}") for n in range(1, d.device_type.ports + 1))
    return Element(
        key, cls, pre, obj, d.tag, (round(float(d.x_mm), 1), round(-d.y_mm, 1) + 0.0, up), way,
        tag=d.tag, geometry=(Geometry("box", (-wide / 2, -deep / 2, low, wide, deep, high)),),
        style=_DEVICE_LOOK, ports=ports, space=space_key(room) if room is not None else "",
        description=d.device_type.name,
        psets=(_pset("ICT_ServedDevice", ("Kind", _label(kind)),
                     ("Type", _label(d.device_type.slug)), ("Outlet", _label(d.outlet)),
                     ("Jacks", _label(", ".join(map(str, d.jacks)) if d.outlet else "")),
                     ("Switch", _label(d.switch)),
                     ("SwitchPort", ("IfcInteger", d.switch_port)
                      if d.switch_port is not None else None),
                     ("Network", _label(d.network)),
                     ("Draw", ("IfcPowerMeasure", float(d.power_w))
                      if d.power_w is not None else None)),),
        systems=("system:communication",),
    )  # fmt: skip


def outlet_elements(layout: Layout, schema: str) -> list[Element]:
    """A layout's outlets, consolidation points and the devices at its outlets, to add to a model's
    ``elements``.

    Parameters
    ----------
    layout
        The floor layout.
    schema
        The IFC schema.

    Returns
    -------
    list[Element]
        An element for each, with the keys the floor plan uses.
    """
    out = [_outlet(layout, o, schema) for o in layout.outlets]
    for c in layout.consolidation_points:
        room = _room(layout, "", c.x_mm, c.y_mm)
        pre, obj = resolve(schema, "IfcJunctionBox", "DATA")
        wide, deep, high = _BOX_MM
        at_ceiling = c.height_mm is None
        up = _ceiling(layout, room) if c.height_mm is None else float(c.height_mm)
        out.append(Element(
            item_key(c), "IfcJunctionBox", pre, obj, c.tag,
            (round(float(c.x_mm), 1), round(-c.y_mm, 1) + 0.0, up), tag=c.tag, style=_BOX_LOOK,
            description="Consolidation point",
            geometry=(Geometry("box", (-wide / 2, -deep / 2, -high if at_ceiling else 0.0, wide,
                                       deep, high)),),
            space=space_key(room) if room is not None else "",
            psets=(_pset("ICT_ConsolidationPoint", ("Ports", ("IfcInteger", c.ports)),
                         ("ServedFrom", _label(c.served_from))),),
            systems=("system:communication",),
        ))  # fmt: skip
    return out + [_device(layout, d, schema) for d in layout.devices]
