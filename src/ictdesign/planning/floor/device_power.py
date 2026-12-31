"""Power over the cables of a hall's cameras and access points: whether each gets it, and what the
switches in each rack have to give (#1155).

``planning.floor.cameras`` and ``planning.floor.hall_wifi`` say which rack each device's cable goes
to and how long it is. ``device_power`` works each one out as a PoE port (``power.poe``) and adds
them up by rack:

>>> from ictdesign.planning.floor.cameras import CameraNeeds, place_cameras
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> door = Keepout("Way in", rect(0, 2000, 100, 1000), "door")
>>> room = Layout(Floor("Hall", rect(0, 0, 12000, 8000), [door], ceiling_mm=4000))
>>> network = Rack(rack_type("generic-cabinet-42u-600x1070"), name="MDA-1")
>>> room.racks.append(PlacedRack(network, 9000, 1000, "south"))
>>> seen = place_cameras(room, CameraNeeds(to=("MDA*",)))
>>> [(r.rack, len(r.ports), r.reserved_w, r.sent_w) for r in device_power(seen)]
[('MDA-1', 3, 42.0, 30.2)]

A switch keeps the power of a device's class for it (``reserved_w``), though the device draws less
(``sent_w``, with what the cable loses). The first is what to choose a switch by.

The cables are taken as Category 6A, 23 AWG, with 10 m of cords. The heat of cables in a bundle is
not worked out here: ``power.poe.bundle`` does that. A device with no rack to go to is left out, as
its cable is a problem already.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...cabling.devices import CORD_M, DeviceType
from ...copper.poe import Port, pse_type
from ...power.poe import PortResult, port
from ...problems import Problem

if TYPE_CHECKING:
    from .cameras import CameraPlan
    from .hall_wifi import WirelessPlan

__all__ = ["PoweredRack", "device_power", "power_problems"]

CABLE_AWG = 23  # Category 6A


@dataclass(frozen=True, slots=True)
class PoweredRack:
    """The devices powered from a ``rack`` by one type of port, ``pse``, each worked out over its
    own cable (``ports``)."""

    rack: str
    pse: str
    ports: tuple[PortResult, ...]

    @property
    def reserved_w(self) -> float:
        """What the switches there keep for the devices, by their classes."""
        return round(sum(p.allocated_w for p in self.ports), 1)

    @property
    def sent_w(self) -> float:
        """What they send when every device draws its usual, with the cables' losses."""
        return round(sum(p.pse_w for p in self.ports), 1)


def device_power(cameras: CameraPlan | None = None,
                 wireless: WirelessPlan | None = None) -> tuple[PoweredRack, ...]:  # fmt: skip
    """The power the cameras and access points take over their cables, by rack.

    Parameters
    ----------
    cameras
        The cameras.
    wireless
        The access points.

    Returns
    -------
    tuple[PoweredRack, ...]
        One for each rack and type of port, by the rack's name. A device on a supply of its own is
        not among them.
    """
    racks: dict[tuple[str, str], list[PortResult]] = {}

    def add(name: str, rack: str, cable_m: float, kind: DeviceType, pse: str) -> None:
        if not rack or kind.pd_class is None:
            return
        of = Port(name, pd_class=kind.pd_class, draw_w=kind.draw_w, length_m=cable_m,
                  awg=CABLE_AWG, cord_m=CORD_M)  # fmt: skip
        racks.setdefault((rack, pse_type(pse).name), []).append(port(of, pse))

    if cameras:
        for c in cameras.cameras:
            add(c.name, c.rack, c.cable_m, cameras.needs.device_type, cameras.needs.pse)
    if wireless:
        for a in wireless.points:
            add(a.name, a.rack, a.cable_m, wireless.needs.ap_type, wireless.needs.pse)
    return tuple(PoweredRack(rack, pse, tuple(ports))
                 for (rack, pse), ports in sorted(racks.items()))  # fmt: skip


def power_problems(racks: tuple[PoweredRack, ...]) -> list[Problem]:
    """What keeps devices from their power.

    Parameters
    ----------
    racks
        What ``device_power`` found.

    Returns
    -------
    list[Problem]
        One ``device-power`` for each reason, with the names of the devices it holds for.
    """
    alike: dict[str, list[str]] = {}
    for r in racks:
        for p in r.ports:
            if p.problems:
                why = " ".join(x.replace(p.port.name, "It", 1) for x in p.problems)
                alike.setdefault(why, []).append(p.port.name)
    out = []
    for why, names in alike.items():
        more = f" and {len(names) - 1} more" if names[1:] else ""
        out.append(Problem("device-power", f"{names[0]}{more} can't be powered as planned: {why}",
                           tuple(names)))  # fmt: skip
    return out
