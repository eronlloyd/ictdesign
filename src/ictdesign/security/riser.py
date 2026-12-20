"""A building's security system floor by floor: the access controllers with their doors and lock
power supplies, the cameras, and the servers and recorders at the head end; drawn as a riser,
given its own VLANs from ``network.ipam``, and written as NetBox devices.

A ``Floor`` holds its ``Panel``\\s (a controller with its doors and, optionally, its lock
power supply) and its cameras by name. A ``System`` stacks the floors from the lowest up and
names the floor its head end, the access control servers and video recorders, is on:

>>> from ictdesign.security.access import Controller, Door, Reader
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> from ictdesign.security.lock_power import Supply
>>> hs = HardwareSet("10", (
...     Hardware("electrified-lock", function="electrified", fail="secure"),
...     Hardware("door-position-switch"), Hardware("request-to-exit"), Hardware("power-supply"),
... ))
>>> def doors(floor, n):
...     return tuple(Door(Opening(f"{floor}{i:02}", width_mm=915, height_mm=2134,
...                               hardware_set="10"), hs) for i in range(1, n + 1))
>>> def panel(floor, n):
...     return Panel(Controller(f"ACP-{floor}", readers=8, inputs=16, outputs=8), doors(floor, n),
...                  Supply(f"LPS-{floor}", rated_a=6, outputs=4, battery_ah=12))
>>> system = System("Building A", site="campus", floors=(
...     Floor("Level 1", (panel(1, 6),), cameras=("C1-1", "C1-2", "C1-3", "C1-4")),
...     Floor("Level 2", (panel(2, 4),), cameras=("C2-1", "C2-2")),
...     Floor("Level 3", (panel(3, 9),), cameras=("C3-1",)),
... ), head_end="Level 1", servers=("ACS-1",), recorders=("NVR-1",))
>>> system.door_count, system.camera_count
(19, 7)

``check`` runs every panel's ``security.access.check``; Level 3's nine doors are one too many
for its controller:

>>> [(p.kind, p.refs) for p in check(system)]
[('readers', ('ACP-3',)), ('inputs', ('ACP-3',)), ('outputs', ('ACP-3',))]

``needs`` gives the security VLANs as ``network.ipam`` needs, one for access control (the
controllers and servers) and one for video (the cameras and recorders), to be allocated with
the rest of the site's plan:

>>> from ictdesign.network.ipam import allocate
>>> plan = allocate("10.30.0.0/24", needs(system))
>>> [(s.name, s.vlan, s.network) for s in plan.subnets]
[('Video', 310, '10.30.0.0/28'), ('Access control', 300, '10.30.0.16/29')]

``to_netbox`` writes the devices with their roles, site and floor, and ``riser`` draws the
floors with each panel, supply and camera count on the backbone from the head end:

>>> data = to_netbox(system)
>>> sorted({d["role"] for d in data["devices"]})
['access-control-server', 'access-controller', 'camera', 'lock-power-supply', 'video-recorder']
>>> acp = data["devices"][0]
>>> acp["name"], acp["role"], acp["location"], acp["comments"]
('ACP-1', 'access-controller', 'Level 1', 'Doors 101, 102, 103, 104, 105, 106')
>>> d = riser(system)
>>> d.title
'Building A: security riser'
"""

from dataclasses import dataclass, field
from typing import Any

from ..draw import Drawing
from ..draw.drawing import standard_layers
from ..draw.shapes import Line, Rect, Text
from ..network.ipam import Need
from .access import Controller, Door, Problem
from .access import check as check_panel
from .doors import DoorError
from .lock_power import Supply

__all__ = ["Panel", "Floor", "System", "check", "needs", "to_netbox", "riser"]

INK, PAPER, RUN = "#1a1a1a", "#ffffff", "#2b6cb0"


@dataclass(frozen=True, slots=True)
class Panel:
    """An access ``controller`` with the ``doors`` it serves and the lock power ``supply``
    beside it, if any."""

    controller: Controller
    doors: tuple[Door, ...] = field(default_factory=tuple)
    supply: Supply | None = None

    def __post_init__(self):
        object.__setattr__(self, "doors", tuple(self.doors))


@dataclass(frozen=True, slots=True)
class Floor:
    """A floor's ``name``, its ``panels`` and its ``cameras`` by name."""

    name: str
    panels: tuple[Panel, ...] = field(default_factory=tuple)
    cameras: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "panels", tuple(self.panels))
        object.__setattr__(self, "cameras", tuple(self.cameras))


@dataclass(frozen=True, slots=True)
class System:
    """A building's security system: its ``floors`` from the lowest up, the ``site`` it is in,
    the floor its ``head_end`` is on, and the access control ``servers`` and video
    ``recorders`` there."""

    name: str
    site: str = ""
    floors: tuple[Floor, ...] = field(default_factory=tuple)
    head_end: str = ""
    servers: tuple[str, ...] = field(default_factory=tuple)
    recorders: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self):
        for f in ("floors", "servers", "recorders"):
            object.__setattr__(self, f, tuple(getattr(self, f)))
        names = [f.name for f in self.floors]
        if len(set(names)) != len(names):
            raise DoorError(f"{self.name}: floor names repeat.")
        if not self.head_end and self.floors:
            object.__setattr__(self, "head_end", self.floors[0].name)
        if self.floors and self.head_end not in names:
            raise DoorError(f"{self.name}: the head end's floor {self.head_end!r} isn't one of "
                            f"{', '.join(names)}.")  # fmt: skip

    @property
    def panels(self) -> tuple[Panel, ...]:
        return tuple(p for f in self.floors for p in f.panels)

    @property
    def door_count(self) -> int:
        return sum(len(p.doors) for p in self.panels)

    @property
    def camera_count(self) -> int:
        return sum(len(f.cameras) for f in self.floors)


def check(system: System) -> list[Problem]:
    """Every panel's ``security.access.check``, floor by floor."""
    return [p for panel in system.panels for p in check_panel(panel.controller, panel.doors)]


def needs(
    system: System, *, access_vlan: int = 300, video_vlan: int = 310, site: str = ""
) -> list[Need]:
    """The security VLANs as ``network.ipam`` needs: access control (controllers and servers)
    and video (cameras and recorders), each left out when it has no hosts."""
    where = site or system.site
    found = []
    access = len(system.panels) + len(system.servers)
    video = system.camera_count + len(system.recorders)
    if access:
        found.append(Need("Access control", hosts=access, vlan=access_vlan, site=where))
    if video:
        found.append(Need("Video", hosts=video, vlan=video_vlan, site=where))
    return found


def to_netbox(system: System, *, status: str = "planned") -> dict[str, list[dict[str, Any]]]:
    """The system as NetBox device roles and devices, each with its site and floor (as a
    NetBox location); a controller's comments list its doors. Shapes data only."""
    roles = {
        "access-controller": "Access controller",
        "lock-power-supply": "Lock power supply",
        "camera": "Camera",
        "access-control-server": "Access control server",
        "video-recorder": "Video recorder",
    }
    devices: list[dict[str, Any]] = []

    def add(name: str, role: str, floor: str, comments: str = "") -> None:
        row = {"name": name, "role": role, "site": system.site, "location": floor,
               "status": status}  # fmt: skip
        if comments:
            row["comments"] = comments
        devices.append(row)

    for f in system.floors:
        for p in f.panels:
            add(p.controller.name, "access-controller", f.name,
                "Doors " + ", ".join(d.tag for d in p.doors) if p.doors else "")  # fmt: skip
            if p.supply is not None:
                add(p.supply.name, "lock-power-supply", f.name)
        for c in f.cameras:
            add(c, "camera", f.name)
    for s in system.servers:
        add(s, "access-control-server", system.head_end)
    for r in system.recorders:
        add(r, "video-recorder", system.head_end)
    names = [d["name"] for d in devices]
    if len(set(names)) != len(names):
        raise DoorError(f"{system.name}: device names repeat; NetBox needs them unique.")
    return {
        "device_roles": [{"name": v, "slug": k} for k, v in roles.items()],
        "devices": devices,
    }


def riser(system: System, *, title: str = "") -> Drawing:
    """The system as a riser: each floor a band from the lowest up, its panels (controller and
    door count), lock power supplies and camera count on a branch from the backbone, and the
    servers and recorders at the head end. A lock power supply is wired to the controller
    beside it (dashed), not to the network. Drawing units are nominal mm, not to scale."""
    d = Drawing(units="mm", title=title or f"{system.name}: security riser",
                layers=standard_layers("equipment", "cabling", "labels"))  # fmt: skip
    band, font, box_w, box_h, gap = 1000.0, 90.0, 900.0, 380.0, 200.0
    spine = 1400.0
    rows = []
    for f in system.floors:
        boxes: list[tuple[str, str, bool]] = []  # name, note, on the network
        for p in f.panels:
            n = len(p.doors)
            boxes.append((p.controller.name, f"{n} door{'s' if n != 1 else ''}", True))
            if p.supply is not None:
                v, a = p.supply.voltage_v, p.supply.rated_a
                boxes.append((p.supply.name, f"{v:g} V, {a:g} A", False))
        if f.cameras:
            n = len(f.cameras)
            boxes.append((f"{n} camera{'s' if n != 1 else ''}", "PoE", True))
        if f.name == system.head_end:
            boxes += [(s, "server", True) for s in system.servers]
            boxes += [(r, "recorder", True) for r in system.recorders]
        rows.append(boxes)
    most = max([len(b) for b in rows] + [1])
    width = spine + 300 + (box_w + gap) * most

    def box_x(k: int) -> float:
        return spine + 300 + (box_w + gap) * k

    taps = {}
    for i, (f, boxes) in enumerate(zip(system.floors, rows, strict=True)):
        y = -i * band  # the floor line; the band is above it
        d.add(Line(0, y, width, y, stroke=INK, width=8, layer="equipment"))
        d.add(Text(40, y - band / 2, f.name, font * 1.3, anchor="start", layer="labels"))
        mid = y - band * 0.6
        tap = mid + box_h / 2 + 120  # the branch runs under the boxes
        taps[f.name] = tap
        on = [k for k, b in enumerate(boxes) if b[2]]
        if on:
            end = box_x(on[-1]) + box_w / 2
            d.add(Line(spine, tap, end, tap, stroke=RUN, width=10, layer="cabling"))
        for k, (name, note, networked) in enumerate(boxes):
            x = box_x(k)
            if networked:
                d.add(Line(x + box_w / 2, mid + box_h / 2, x + box_w / 2, tap, stroke=RUN,
                           width=10, layer="cabling"))  # fmt: skip
            else:  # a lock power supply wires to the controller beside it, not to the network
                d.add(Line(x - gap, mid, x, mid, stroke=INK, width=6, dash=True,
                           layer="cabling"))  # fmt: skip
            d.add(Rect(x, mid - box_h / 2, box_w, box_h, fill=PAPER, stroke=INK, width=8,
                       layer="equipment"))  # fmt: skip
            d.add(Text(x + box_w / 2, mid - 50, name, font, layer="labels"))
            d.add(Text(x + box_w / 2, mid + 80, note, font * 0.8, layer="labels"))
    if system.floors:
        ys = list(taps.values())
        d.add(Line(spine, max(ys), spine, min(ys), stroke=RUN, width=14, layer="cabling"))
        d.add(Text(spine - 40, taps[system.head_end], "Backbone from head end", font * 0.8,
                   anchor="end", layer="labels"))  # fmt: skip
    return d.fit(200)
