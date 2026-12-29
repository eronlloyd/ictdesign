"""A/V equipment racks and schedules from a signal graph: the rack the head-end devices go in,
drawn as a rack elevation, and the cable and device schedules.

``rack`` stacks devices of an ``av.signal`` graph in a rack, from the top down, each as the
generic rack device for its kind in ``data/av_equipment.toml`` (a switcher 1U, an amplifier
2U ...), with a 1U blank between groups when ``spacing`` asks for one. The result is a
``spaces.racks.Rack``, so ``spaces.racks.elevation`` draws it and ``spaces.racks.rack_report``
checks its space, weight and power:

>>> from ictdesign.av.signal import Device, Link, Port, SignalGraph
>>> g = SignalGraph((
...     Device("LT-1", "source", (Port("HDMI", "hdmi", "out"),), room="2.104"),
...     Device("SW-1", "switcher", (Port("IN", "hdmi", "in"), Port("OUT", "hdmi", "out"),
...                                 Port("AUD", "line-audio", "out")), room="AV rack"),
...     Device("DSP-1", "dsp", (Port("IN 1", "line-audio", "in"),
...                             Port("OUT 1", "line-audio", "out")), room="AV rack"),
...     Device("AMP-1", "amplifier", (Port("IN 1", "line-audio", "in"),), room="AV rack"),
...     Device("DISP-1", "display", (Port("HDMI 1", "hdmi", "in"),), room="2.104"),
... ), (Link("LT-1", "HDMI", "SW-1", "IN", "hdmi-passive", 3),
...     Link("SW-1", "OUT", "DISP-1", "HDMI 1", "hdmi-aoc", 12),
...     Link("SW-1", "AUD", "DSP-1", "IN 1", "line-audio", 1),
...     Link("DSP-1", "OUT 1", "AMP-1", "IN 1", "line-audio", 1)))
>>> r = rack(g, ["SW-1", "DSP-1", "AMP-1"], name="AV-1")
>>> [(d.label, d.position, d.device_type.u_height) for d in r.devices]
[('SW-1', 12.0, 1.0), ('DSP-1', 11.0, 1.0), ('AMP-1', 9.0, 2.0)]

``rack_devices`` picks the devices to rack: every device in ``room`` whose kind has a rack
device.

>>> rack_devices(g, "AV rack")
['SW-1', 'DSP-1', 'AMP-1']

The cable schedule lists every link with both ends, its signal, transport and length against
the length the transport plans on; the device schedule lists every device with its room and
ports:

>>> t = cable_schedule(g)
>>> t.rows[0]
('C-001', 'LT-1', 'HDMI', 'SW-1', 'IN', 'hdmi', 'HDMI cable, passive', '3', '5')
>>> device_schedule(g).rows[1]
('SW-1', 'Switcher', 'AV rack', '1 hdmi in; 1 hdmi out; 1 line-audio out', '3')

Every value is pending validation (#411).
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from .signal import SignalError, SignalGraph, transport

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from ..spaces.racks import Rack


__all__ = [
    "EquipmentError",
    "RackDevice",
    "cable_schedule",
    "device_schedule",
    "rack",
    "rack_device",
    "rack_devices",
]


class EquipmentError(ICTDesignError):
    """A rack or schedule the library cannot make."""


@dataclass(frozen=True, slots=True)
class RackDevice:
    """The generic rack device for one A/V device kind: its height in units, whether it fills
    the rack's depth, its typical draw and its role's color."""

    kind: str
    name: str
    u_height: float
    full_depth: bool
    draw_w: float
    color: str
    source: str


@cache
def _equipment() -> dict[str, RackDevice]:
    return {
        r["kind"]: RackDevice(
            r["kind"],
            r["name"],
            float(r["u_height"]),
            bool(r["full_depth"]),
            float(r["draw_w"]),
            r["color"],
            r["source"],
        )  # fmt: skip
        for r in data.rows("av_equipment", "equipment")
    }


def rack_device(kind: str) -> RackDevice:
    """The generic rack device for an ``av.signal`` device ``kind``."""
    try:
        return _equipment()[kind]
    except KeyError:
        known = ", ".join(_equipment())
        raise EquipmentError(f"No rack device for “{kind}”; one of {known}.") from None


def rack_devices(g: SignalGraph, room: str) -> list[str]:
    """The devices in ``room`` whose kind has a rack device, in the graph's order."""
    return [d.name for d in g.devices if d.room == room and d.kind in _equipment()]


def rack(
    g: SignalGraph,
    names: Sequence[str],
    *,
    rack_type: str = "generic-wall-cabinet-12u",
    name: str = "",
    spacing: bool = False,
) -> "Rack":
    """A ``spaces.racks.Rack`` of ``rack_type`` with the devices ``names`` stacked from the
    top down, each the generic rack device for its kind, with a 1U blank between them when
    ``spacing`` (for an amplifier's heat, say)."""
    from ..spaces import racks as sr

    rt = sr.rack_type(rack_type)
    top = float(rt.starting_unit + rt.u_height)  # one past the top unit
    devices = []
    for n in names:
        dev = g.device(n)
        eq = rack_device(dev.kind)
        role = sr.Role(f"av-{eq.kind}", eq.name, eq.color)
        dt = sr.DeviceType(eq.name, eq.u_height, is_full_depth=eq.full_depth,
                           maximum_draw=eq.draw_w, role=role, slug=f"av-{eq.kind}",
                           source=eq.source)  # fmt: skip
        position = top - eq.u_height
        if position < rt.starting_unit:
            raise EquipmentError(f"{n} does not fit: {rt.model} is full.")
        devices.append(sr.Device(dt, position, name=dev.name))
        top = position - (1 if spacing else 0)
    return sr.Rack(rt, devices, name=name)


def _ports(ports) -> str:
    count = Counter((p.signal, p.direction) for p in ports)
    return "; ".join(f"{n} {sig} {way}" for (sig, way), n in count.items())


def cable_schedule(g: SignalGraph, *, title: str = "A/V cable schedule") -> "Table":
    """The cable schedule as a ``draw.sheets.Table``: each cable's number, both ends, signal
    (its source port's), transport, length and the length its transport plans on."""
    from ..draw.sheets import Column, Table

    rows = []
    for i, link in enumerate(g.links):
        t = transport(link.transport)
        try:
            sig = g.device(link.source).port(link.source_port).signal
        except SignalError:
            sig = t.signal
        rows.append((g.cable(i), link.source, link.source_port, link.destination,
                     link.destination_port, sig, t.name, f"{link.length_m:g}",
                     f"{t.max_length_m:g}"))  # fmt: skip
    cols = [
        Column("Cable", 16), Column("From", 18), Column("Port", 20), Column("To", 18),
        Column("Port", 20), Column("Signal", 18), Column("Transport", 44),
        Column("Length", 17, "end", unit="m"), Column("Limit", 15, "end", unit="m"),
    ]  # fmt: skip
    return Table(title, cols, rows, size=3.2)


def device_schedule(g: SignalGraph, *, title: str = "A/V device schedule") -> "Table":
    """The device schedule as a ``draw.sheets.Table``: each device's tag, kind, room, ports by
    signal and direction, and the number of ports."""
    from ..draw.sheets import Column, Table

    rows = [(d.name, d.kind.replace("-", " ").capitalize(), d.room, _ports(d.ports),
             str(len(d.ports))) for d in g.devices]  # fmt: skip
    cols = [Column("Tag", 18), Column("Kind", 26), Column("Room", 22), Column("Ports", 80),
            Column("Count", 14, "end")]  # fmt: skip
    return Table(title, cols, rows, size=3.2)
