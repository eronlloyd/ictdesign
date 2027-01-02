"""Devices served by telecommunications outlets, the switches that serve them and the Power over
Ethernet (PoE) budget the model gives (#571, step 4).

A ``Device`` is a phone, camera, card reader, display, computer, building controller or
wireless access point (``network.wireless.wifi.AccessPoint``) at a point of the plan, plugged
into one or more jacks of an ``cabling.horizontal.Outlet``. Its ``DeviceType``
(``data/devices.toml``, or a row of the user's own) says how many ports it takes, the IEEE
802.3 power class it asks for and where it mounts. An ``AccessSwitch`` is a PoE switch in a
rack of the floor, with its ports and PoE budget.

From the outlet's jack, the device's horizontal link (``cabling.horizontal.links``) reaches a
patch panel port in a rack; ``services`` patches each device to the next free port of a switch
in that rack, unless the device names its own switch and port. ``poe_budget`` then works out
each switch's budget with ``power.poe.budget``, each port's cable as long as its estimated
link, so the budget follows the model. These are devices at outlets: the devices mounted in a
rack are ``spaces.racks.Device``.

>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> tr = Space("telecommunications-room", "TR-2", rect(8000, 0, 2000, 3000))
>>> lay = Layout(Floor("Level 2", rect(0, 0, 10000, 6000)), spaces=[tr])
>>> _ = lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 8500, 500,
...               space=tr)
>>> lay.outlets.append(Outlet("2-001", 1000, 100, served_from="TR-2", use="voice",
...                           jacks=(Jack(link="2TR.A01-35:01"), Jack(link="2TR.A01-35:02"))))
>>> lay.switches.append(AccessSwitch("SW1", rack="A01", budget_w=370, pse="Type 2"))
>>> lay.devices.append(Device("PH-1", 1000, 600, type="ip-phone", outlet="2-001"))
>>> [s] = services(lay)
>>> s.device, s.panel_port, s.switch, s.switch_port
('PH-1', '2TR.A01-35:01', 'SW1', 1)
>>> b = poe_budget(lay)["SW1"]
>>> b.demand_w, b.headroom_w
(6.7, 363.3)
>>> check(lay)
[]

A device can say which network it belongs to, and a switch which one its ports are on. ``check``
then finds a device on the wrong one, and ``check_networks`` compares them with an address plan
(``network.ipam``):

>>> lay.switches[0].network = "Staff"
>>> lay.devices[0].network = "Phones"
>>> lay.devices[0].switch, lay.devices[0].switch_port = "SW1", 1
>>> [p.message for p in check(lay)]
['Device PH-1 is on the network Phones, but port 1 of SW1 is on Staff.']
"""

from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING

from ..copper.poe import Port, Switch, pse_type
from ..data import rows
from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..identifiers import IdentifierError
from ..identifiers import Port as PortId
from ..problems import Problem as BaseProblem
from ..schedules import csv_text
from ..spaces.floor import Layout

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..network.ipam import Plan
    from ..power.poe import BudgetResult


__all__ = ["KINDS", "MOUNTINGS", "USE_OF", "DeviceError", "DeviceType", "device_types",
           "device_type", "Device", "AccessSwitch", "Service", "services", "device_space",
           "switch_ports", "poe_budget",
           "Problem", "check", "networks", "check_networks", "SCHEDULE_HEADER", "schedule",
           "schedule_csv", "schedule_table",
           "POE_HEADER", "poe_schedule", "poe_table"]  # fmt: skip

KINDS = ("phone", "camera", "access-control", "display", "computer", "printer", "building",
         "ap", "other")  # fmt: skip
MOUNTINGS = ("desk", "wall", "ceiling", "pole", "floor")
# the outlet use (cabling.horizontal.USES) that serves each kind of device
USE_OF = {"phone": "voice", "camera": "security", "access-control": "security", "display": "av",
          "computer": "data", "printer": "data", "building": "building", "ap": "wireless",
          "other": "data"}  # fmt: skip
CORD_M = 10.0  # equipment and patch cords on a PoE port, the most TIA-568.1 allows a channel


class DeviceError(ICTDesignError):
    """An unknown device type, or a device or switch the inputs cannot describe."""


@dataclass(frozen=True)
class DeviceType:
    """A kind of device an outlet serves: its ``kind`` (one of ``KINDS``), how many outlet
    ``ports`` (cables) it takes, the IEEE 802.3 power class it asks for (``pd_class``, None
    for a device on its own supply) and its typical ``draw_w`` (None: the class's most), and
    where it mounts (one of ``MOUNTINGS``)."""

    slug: str
    name: str
    kind: str = "other"
    ports: int = 1
    pd_class: int | None = None
    draw_w: float | None = None
    mounting: str = "desk"
    source: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise DeviceError(
                f"{self.slug}: unknown kind {self.kind!r}; one of {', '.join(KINDS)}."
            )
        if self.mounting not in MOUNTINGS:
            raise DeviceError(
                f"{self.slug}: unknown mounting {self.mounting!r}; one of {', '.join(MOUNTINGS)}."
            )
        if self.ports < 1:
            raise DeviceError(f"{self.slug} takes at least one port.")
        if self.pd_class is not None and not 0 <= self.pd_class <= 8:
            raise DeviceError(f"{self.slug}: a power class is 0 to 8.")

    @property
    def poe(self) -> bool:
        """True when it is powered over its cable."""
        return self.pd_class is not None


@cache
def _types() -> dict[str, DeviceType]:
    return {
        r["slug"]: DeviceType(r["slug"], r["name"], r["kind"], int(r["ports"]),
                              r.get("pd_class"), r.get("draw_w"), r["mounting"], r["source"])
        for r in rows("devices", "device_type")
    }  # fmt: skip


def device_types(kind: str | None = None) -> tuple[DeviceType, ...]:
    """The device types of ``data/devices.toml`` and the access points of
    ``data/access_points.toml``, or those of one ``kind``.

    Parameters
    ----------
    kind
        One of ``KINDS``, or None for all.

    Returns
    -------
    tuple[DeviceType, ...]
        The types.

    >>> [t.slug for t in device_types("camera")]
    ['camera-fixed', 'camera-ptz']
    """
    from ..network.wireless.wifi import access_point_types

    found = (*_types().values(), *access_point_types())
    return tuple(t for t in found if kind is None or t.kind == kind)


def device_type(slug: str) -> DeviceType:
    """A device type, or an access point type, by its slug.

    Parameters
    ----------
    slug
        The type's slug.

    Returns
    -------
    DeviceType
        The type.

    Raises
    ------
    DeviceError
        There is no such type.

    >>> t = device_type("camera-ptz")
    >>> t.kind, t.pd_class, t.mounting
    ('camera', 6, 'pole')
    """
    for t in device_types():
        if t.slug == slug:
            return t
    raise DeviceError(
        f"Unknown device type {slug!r}; one of {', '.join(t.slug for t in device_types())}."
    )


def _jacks() -> tuple[int, ...]:
    return (1,)


@dataclass
class Device:
    """A device at (``x_mm``, ``y_mm``) on the plan, ``height_mm`` above the finished floor
    (None: on a desk or the floor, or at the ceiling for a ceiling device), of ``type`` (a
    slug or a ``DeviceType`` of the user's own), plugged into ``jacks`` (counted from 1) of
    the outlet tagged ``outlet``. ``switch`` and ``switch_port`` patch it to a switch port;
    left empty, ``services`` picks the next free port of a switch in the rack its cable
    reaches. ``draw_w`` is what this one draws, where it is known (None: its type's). ``network``
    names the network it belongs to, such as ``"Public PCs"``: the one its own port is on, for an
    access point that carries others over the air."""

    tag: str
    x_mm: float
    y_mm: float
    type: str | DeviceType = "workstation"
    outlet: str = ""
    jacks: tuple[int, ...] = field(default_factory=_jacks)
    height_mm: float | None = None
    space: str = ""
    switch: str = ""
    switch_port: int | None = None
    draw_w: float | None = None
    network: str = field(default="", kw_only=True)

    def __post_init__(self):
        if not self.tag:
            raise DeviceError("A device needs a tag.")
        self.device_type  # noqa: B018 (refuses an unknown type at once)
        if any(j < 1 for j in self.jacks):
            raise DeviceError(f"Device {self.tag}: jacks count from 1.")
        if len(set(self.jacks)) != len(self.jacks):
            raise DeviceError(f"Device {self.tag} names a jack twice.")
        if self.draw_w is not None and self.draw_w <= 0:
            raise DeviceError(f"Device {self.tag}: a draw must be more than 0 W.")
        if self.switch_port is not None and self.switch_port < 1:
            raise DeviceError(f"Device {self.tag}: switch ports count from 1.")

    @property
    def device_type(self) -> DeviceType:
        """Its type."""
        return self.type if isinstance(self.type, DeviceType) else device_type(self.type)

    @property
    def kind(self) -> str:
        """Its kind (one of ``KINDS``)."""
        return self.device_type.kind

    @property
    def pd_class(self) -> int | None:
        """The power class it asks for, None on its own supply."""
        return self.device_type.pd_class

    @property
    def power_w(self) -> float | None:
        """What it draws: ``draw_w``, its type's, or its class's most; None without PoE."""
        t = self.device_type
        if t.pd_class is None:
            return None
        if self.draw_w is not None:
            return self.draw_w
        if t.draw_w is not None:
            return t.draw_w
        from ..copper.poe import power_class

        return power_class(t.pd_class).pd_w


@dataclass
class AccessSwitch:
    """A PoE access switch in the floor's rack named ``rack`` (its name or grid location), with
    ``ports`` access ports, a PoE ``budget_w``, its ``pse`` type and its own draw without PoE
    (``base_w``). ``network`` names the network its ports are on, and ``port_networks`` the ports
    on another, by number."""

    tag: str
    rack: str
    ports: int = 48
    budget_w: float = 740.0
    pse: str | int = "Type 4"
    base_w: float = 0.0
    network: str = field(default="", kw_only=True)
    port_networks: dict[int, str] = field(default_factory=dict, kw_only=True)

    def __post_init__(self):
        if not self.tag:
            raise DeviceError("A switch needs a tag.")
        if self.ports < 1:
            raise DeviceError(f"Switch {self.tag} needs at least one port.")
        for n in self.port_networks:
            if not 1 <= n <= self.ports:
                raise DeviceError(f"Switch {self.tag} has {self.ports} ports, so port {n} can't be "
                                  "on a network.")  # fmt: skip
        self.poe  # noqa: B018 (refuses a bad PSE type or budget at once)

    @property
    def poe(self) -> Switch:
        """Its PoE budget as a ``copper.poe.Switch``."""
        return Switch(self.tag, self.budget_w, self.pse, self.base_w)

    def network_of(self, port: int) -> str:
        """The network a port is on.

        Parameters
        ----------
        port
            The port's number, from 1.

        Returns
        -------
        str
            The network's name, empty when the switch doesn't say.
        """
        return self.port_networks.get(port, self.network)


@dataclass(frozen=True, slots=True)
class Service:
    """One cable of a device: jack ``jack`` of outlet ``outlet``, its ``panel_port`` (empty when
    the jack isn't cabled) and estimated ``length_m``, and the ``switch`` and ``switch_port`` it
    is patched to (empty and None when no switch serves it). ``powered`` is True for the
    cable that carries the device's PoE (its first)."""

    device: str
    jack: int
    outlet: str
    panel_port: str
    length_m: float | None
    switch: str
    switch_port: int | None
    powered: bool


def _rack_of(panel_port: str) -> str:
    try:
        return PortId.parse(panel_port).panel.rack.tile
    except IdentifierError:
        return ""


def _racks(layout: Layout) -> dict[str, set[str]]:
    """Each rack's names: its name and its grid location."""
    out: dict[str, set[str]] = {}
    for p in layout.racks:
        names = {p.rack.name, layout.location(p)} - {""}
        for n in names:
            out.setdefault(n, set()).update(names)
    return out


def services(layout: Layout, *, rules: str = "commercial") -> list[Service]:
    """Every cable of every device in ``layout.devices``, patched to a switch port. A device
    that names its ``switch`` and ``switch_port`` keeps them (its later cables on the ports
    after it); the others take the next free port, in device order, of the first switch in the
    rack their panel port is in. A device that names its ``network`` takes no port that is on
    another.

    Parameters
    ----------
    layout
        The floor layout.
    rules
        The ``cabling.horizontal.link_rules`` row the link lengths use.

    Returns
    -------
    list[Service]
        The cables, in device order.
    """
    from .horizontal import links

    outlets = {o.tag: o for o in layout.outlets}
    lengths = {(lk.outlet, lk.jack): lk.length_m for lk in links(layout, rules=rules)}
    racks = _racks(layout)
    taken: dict[str, set[int]] = {s.tag: set() for s in layout.switches}
    for d in layout.devices:
        if d.switch and d.switch_port is not None:
            taken.setdefault(d.switch, set()).update(
                range(d.switch_port, d.switch_port + len(d.jacks))
            )

    def port_on(s: AccessSwitch, network: str) -> int | None:
        """The switch's next free port that may serve a network, taken."""
        for n in range(1, s.ports + 1):
            if n not in taken[s.tag] and (not network or s.network_of(n) in ("", network)):
                taken[s.tag].add(n)
                return n
        return None

    def free(rack: str, network: str) -> tuple[str, int | None]:
        names = racks.get(rack, {rack})
        for s in layout.switches:
            if s.rack in names and (n := port_on(s, network)) is not None:
                return s.tag, n
        return "", None

    out = []
    for d in layout.devices:
        o = outlets.get(d.outlet)
        n: int | None
        for i, jack in enumerate(d.jacks):
            port = o.jacks[jack - 1].link if o is not None and jack <= len(o.jacks) else ""
            if d.switch and d.switch_port is not None:
                sw, n = d.switch, d.switch_port + i
            elif d.switch:
                sw = d.switch
                s = next((s for s in layout.switches if s.tag == d.switch), None)
                n = port_on(s, d.network) if s is not None else None
            elif port:
                sw, n = free(_rack_of(port), d.network)
            else:
                sw, n = "", None
            out.append(
                Service(d.tag, jack, d.outlet, port, lengths.get((d.outlet, jack)), sw, n,
                        i == 0 and d.device_type.poe)
            )  # fmt: skip
    return out


def poe_budget(
    layout: Layout, *, method: str = "class", cord_m: float = CORD_M, rules: str = "commercial"
) -> "dict[str, BudgetResult]":
    """Each switch's PoE budget from the model: ``power.poe.budget`` over the devices patched
    to it (``services``), each port's cable its estimated link length (90 m where the link
    can't be placed) plus ``cord_m`` of cords.

    Parameters
    ----------
    layout
        The floor layout.
    method
        ``class`` (each port reserves its class's PSE power) or ``draw`` (each takes what its
        device draws over its own cable).
    cord_m
        The cords on each port, in meters.
    rules
        The ``cabling.horizontal.link_rules`` row the link lengths use.

    Returns
    -------
    dict[str, power.poe.BudgetResult]
        Each switch's budget, by its tag.
    """
    from ..power.poe import budget

    devices = {d.tag: d for d in layout.devices}
    ports: dict[str, list[Port]] = {s.tag: [] for s in layout.switches}
    for s in services(layout, rules=rules):
        d = devices[s.device]
        if not s.powered or s.switch not in ports or d.pd_class is None:
            continue
        ports[s.switch].append(
            Port(f"{d.tag} ({s.switch}:{s.switch_port})", pd_class=d.pd_class, draw_w=d.power_w,
                 length_m=s.length_m if s.length_m is not None else 90.0, cord_m=cord_m)
        )  # fmt: skip
    return {s.tag: budget(s.poe, ports[s.tag], method=method) for s in layout.switches}


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with the devices or switches of a layout: its ``kind`` (``duplicate``,
    ``outlet``, ``jack``, ``ports``, ``use``, ``switch``, ``switch-port``, ``network``, ``pse``,
    ``budget``), a ``message`` and what it concerns (``refs``: device and switch tags)."""


def check(layout: Layout, *, method: str = "class", rules: str = "commercial") -> list[Problem]:
    """What is wrong with the layout's devices and switches: tags used twice, devices on an
    outlet or jack that isn't there or that another device already uses, devices with fewer
    jacks than their type takes, jacks not cabled, a device on an outlet meant for another use
    (a warning), switches that aren't in a rack of the floor, devices no switch serves, switch
    ports used twice or past the last, devices on a port of another network,
    devices whose class the switch's PSE type can't give, and switches over their PoE budget.

    Parameters
    ----------
    layout
        The floor layout.
    method
        The ``poe_budget`` method.
    rules
        The ``cabling.horizontal.link_rules`` row the link lengths use.

    Returns
    -------
    list[Problem]
        The problems found, in that order.
    """
    out: list[Problem] = []
    tags = [d.tag for d in layout.devices] + [s.tag for s in layout.switches]
    for t in sorted({t for t in tags if tags.count(t) > 1}):
        out.append(Problem("duplicate", f"Tag {t} is used more than once.", (t,)))
    outlets = {o.tag: o for o in layout.outlets}
    used: dict[tuple[str, int], str] = {}
    for d in layout.devices:
        o = outlets.get(d.outlet)
        if not d.outlet:
            out.append(Problem("outlet", f"Device {d.tag} isn't on an outlet.", (d.tag,)))
            continue
        if o is None:
            out.append(Problem("outlet", f"Device {d.tag}: there is no outlet {d.outlet}.",
                               (d.tag,)))  # fmt: skip
            continue
        want = d.device_type.ports
        if len(d.jacks) < want:
            out.append(Problem(
                "ports", f"Device {d.tag} takes {want} cables but is on {len(d.jacks)} jack"
                f"{'s' if len(d.jacks) != 1 else ''} of {o.tag}.", (d.tag,)))  # fmt: skip
        for j in d.jacks:
            if j > len(o.jacks):
                out.append(Problem("jack", f"Device {d.tag}: outlet {o.tag} has no jack {j}.",
                                   (d.tag,)))  # fmt: skip
                continue
            if (o.tag, j) in used:
                out.append(Problem(
                    "jack", f"Jack {j} of {o.tag} serves both {used[o.tag, j]} and {d.tag}.",
                    (used[o.tag, j], d.tag)))  # fmt: skip
            used[o.tag, j] = d.tag
            if not o.jacks[j - 1].link:
                out.append(Problem("jack", f"Device {d.tag}: jack {j} of {o.tag} isn't cabled.",
                                   (d.tag,), "warning"))  # fmt: skip
        if (d.kind == "ap") != (o.use == "wireless"):
            what = "an access point" if d.kind == "ap" else d.device_type.name.lower()
            rule = ("an access point takes a wireless outlet" if d.kind == "ap"
                    else "a wireless outlet is for an access point")  # fmt: skip
            out.append(Problem(
                "use", f"Device {d.tag} ({what}) is on {o.tag}, a {o.use} outlet; {rule}.",
                (d.tag,), "warning"))  # fmt: skip
    racks = _racks(layout)
    switches = {s.tag: s for s in layout.switches}
    for s in layout.switches:
        if s.rack not in racks:
            out.append(Problem("switch", f"Switch {s.tag}: there is no rack {s.rack} on the floor.",
                               (s.tag,)))  # fmt: skip
    devices = {d.tag: d for d in layout.devices}
    ports: dict[tuple[str, int], str] = {}
    for sv in services(layout, rules=rules):
        d = devices[sv.device]
        if sv.switch and sv.switch not in switches:
            out.append(Problem("switch", f"Device {d.tag}: there is no switch {sv.switch}.",
                               (d.tag,)))  # fmt: skip
            continue
        if not sv.panel_port:
            continue
        if not sv.switch:
            out.append(Problem(
                "switch", f"Device {d.tag}: no switch with a free port"
                f"{f' for the network {d.network}' if d.network else ''} is in the rack of "
                f"{sv.panel_port}.", (d.tag,)))  # fmt: skip
            continue
        s = switches[sv.switch]
        if sv.switch_port is None or sv.switch_port > s.ports:
            short = (f"Switch {s.tag} has no free port for the network {d.network}, which {d.tag} "
                     "is on." if sv.switch_port is None and d.network else
                     f"Switch {s.tag} has {s.ports} ports; {d.tag} needs another.")  # fmt: skip
            out.append(Problem("switch-port", short, (s.tag, d.tag)))
            continue
        key = (s.tag, sv.switch_port)
        if key in ports and ports[key] != d.tag:
            out.append(Problem(
                "switch-port", f"Port {sv.switch_port} of {s.tag} serves both {ports[key]} and "
                f"{d.tag}.", (s.tag, ports[key], d.tag)))  # fmt: skip
        ports[key] = d.tag
        on = s.network_of(sv.switch_port)
        if d.network and on and d.network != on:
            out.append(Problem(
                "network", f"Device {d.tag} is on the network {d.network}, but port "
                f"{sv.switch_port} of {s.tag} is on {on}.", (s.tag, d.tag)))  # fmt: skip
        if sv.powered and d.pd_class is not None:
            pse = pse_type(s.pse)
            if d.pd_class > pse.max_class:
                out.append(Problem(
                    "pse", f"Device {d.tag} asks for class {d.pd_class}; {s.tag}'s {pse.name} "
                    f"ports give up to class {pse.max_class}.", (s.tag, d.tag),
                    source=pse.source))  # fmt: skip
    for tag, b in poe_budget(layout, method=method, rules=rules).items():
        if b.headroom_w < 0:
            out.append(Problem(
                "budget", f"Switch {tag}: PoE demand is {b.demand_w:g} W against a "
                f"{b.switch.budget_w:g} W budget; it would deny {', '.join(b.denied)}.",
                (tag, *(n.split(" (")[0] for n in b.denied))))  # fmt: skip
    return out


def networks(layout: Layout) -> dict[str, list[str]]:
    """The devices on each network: the one a device names, or else the one its switch port is on.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    dict[str, list[str]]
        The devices' tags by network, in order of their names. Those on none are under ``""``.
    """
    switches = {s.tag: s for s in layout.switches}
    on = {d.tag: d.network for d in layout.devices}
    for sv in services(layout):
        if not on[sv.device] and sv.switch in switches and sv.switch_port is not None:
            on[sv.device] = switches[sv.switch].network_of(sv.switch_port)
    return {name: [tag for tag, n in on.items() if n == name] for name in sorted(set(on.values()))}


def check_networks(layout: Layout, plan: "Plan") -> list[Problem]:
    """What doesn't agree between the networks of a layout's devices and switches and an address
    plan: a network the plan has no subnet for, a subnet with fewer addresses than it has devices,
    and devices on no network (a warning). A subnet with no device here is no problem: another
    floor may have them.

    Parameters
    ----------
    layout
        The floor layout.
    plan
        The address plan, such as ``network.ipam.allocate`` makes. Its subnets go by the same names
        as the networks.

    Returns
    -------
    list[Problem]
        The problems found.

    Examples
    --------
    >>> from ictdesign.network.ipam import Need, allocate
    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> floor = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)))
    >>> floor.devices.append(Device("PC-1", 1000, 1000, network="Public PCs"))
    >>> floor.devices.append(Device("PC-2", 2000, 1000, network="Pubic PCs"))
    >>> plan = allocate("10.1.0.0/24", [Need("Public PCs", hosts=24, vlan=30)])
    >>> [p.message for p in check_networks(floor, plan)]
    ['The address plan has no subnet for the network Pubic PCs, which PC-2 is on.']
    """
    subnets = {s.name: s for s in plan.subnets}
    out: list[Problem] = []
    on = networks(layout)
    for name, tags in on.items():
        many = len(tags)
        who = tags[0] if many == 1 else f"{many} devices"
        verb = "is" if many == 1 else "are"
        if not name:
            out.append(Problem("network", f"On no network: {', '.join(tags)}.", tuple(tags),
                               "warning"))  # fmt: skip
        elif name not in subnets:
            out.append(Problem("network", f"The address plan has no subnet for the network {name}, "
                               f"which {who} {verb} on.", tuple(tags)))  # fmt: skip
        elif many > subnets[name].capacity:
            out.append(Problem("network", f"{many} devices are on the network {name}, and its "
                               f"subnet {subnets[name].network} has addresses for "
                               f"{subnets[name].capacity}.", tuple(tags)))  # fmt: skip
    for s in layout.switches:
        for name in sorted({s.network, *s.port_networks.values()} - {"", *subnets, *on}):
            out.append(Problem("network", f"The address plan has no subnet for the network {name}, "
                               f"which ports of {s.tag} are on.", (s.tag,)))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Tag", "Type", "Kind", "Space", "Outlet", "Jacks", "Cables", "Switch ports",
                   "PoE class", "Draw (W)")  # fmt: skip


def device_space(layout: Layout, d: Device) -> str:
    """The space a device is in: its ``space``, or the work area that holds its point (empty
    when none does).

    Parameters
    ----------
    layout
        The floor layout.
    d
        The device.

    Returns
    -------
    str
        The space's name.
    """
    if d.space:
        return d.space
    for s in layout.spaces:
        if s.kind == "work-area" and s.holds((d.x_mm, d.y_mm, d.x_mm, d.y_mm)):
            return s.name
    return ""


def switch_ports(svs: list[Service]) -> str:
    """Services' switch ports as ``SW1:3, SW1:4``.

    Parameters
    ----------
    svs
        The services.

    Returns
    -------
    str
        The ports.
    """
    return ", ".join(f"{s.switch}:{s.switch_port}" for s in svs if s.switch and s.switch_port)


def schedule(layout: Layout, *, kinds: tuple[str, ...] | None = None) -> list[tuple]:
    """The device schedule: a row for each device (of ``kinds``, or all), in tag order, with the
    columns of ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layout
        The floor layout.
    kinds
        The kinds to list, or None for all.

    Returns
    -------
    list[tuple]
        The rows.
    """
    by_device: dict[str, list[Service]] = {}
    for s in services(layout):
        by_device.setdefault(s.device, []).append(s)
    out = []
    for d in sorted(layout.devices, key=lambda d: d.tag):
        if kinds is not None and d.kind not in kinds:
            continue
        svs = by_device.get(d.tag, [])
        w = d.power_w
        out.append((
            d.tag, d.device_type.name, d.kind, device_space(layout, d), d.outlet,
            ", ".join(map(str, d.jacks)), ", ".join(s.panel_port for s in svs if s.panel_port),
            switch_ports(svs), "" if d.pd_class is None else d.pd_class,
            "" if w is None else f"{w:g}",
        ))  # fmt: skip
    return out


def schedule_csv(layout: Layout) -> str:
    """The device schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    from ..spaces.keys import served_device_key

    return csv_text(
        SCHEDULE_HEADER,
        schedule(layout),
        map(served_device_key, sorted(layout.devices, key=lambda d: d.tag)),
    )


def schedule_table(
    layout: Layout, *, text_mm: float = 2.0, title: str = "Device schedule"
) -> Table:
    """The device schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        The floor layout.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Tag", 18), Column("Type", 52), Column("Space", 28), Column("Outlet", 18),
            Column("Cables", 34), Column("Switch ports", 26), Column("Class", 12, "end"),
            Column("Draw", 14, "end")]  # fmt: skip
    rows_: list[tuple[str, ...]] = [
        tuple(str(c) for c in (r[0], r[1], r[3], r[4], r[6], r[7], r[8],
                               f"{r[9]} W" if r[9] else ""))
        for r in schedule(layout)
    ]  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[
        "Cables are the panel ports the device's jacks are cabled to; switch ports are as "
        "patched in the model. Classes are IEEE 802.3 PoE classes."])  # fmt: skip


POE_HEADER = ("Switch", "Rack", "PSE", "Ports used", "Ports", "Demand (W)", "Budget (W)",
              "Headroom (W)", "Denied")  # fmt: skip


def poe_schedule(layout: Layout, *, method: str = "class") -> list[tuple]:
    """The PoE budget schedule: a row for each switch, with the columns of ``POE_HEADER``.

    Parameters
    ----------
    layout
        The floor layout.
    method
        The ``poe_budget`` method.

    Returns
    -------
    list[tuple]
        The rows.
    """
    budgets = poe_budget(layout, method=method)
    used: dict[str, set[int]] = {}
    for s in services(layout):
        if s.switch and s.switch_port is not None:
            used.setdefault(s.switch, set()).add(s.switch_port)
    return [
        (s.tag, s.rack, pse_type(s.pse).name, len(used.get(s.tag, ())), s.ports,
         budgets[s.tag].demand_w, s.budget_w, budgets[s.tag].headroom_w,
         ", ".join(budgets[s.tag].denied))
        for s in layout.switches
    ]  # fmt: skip


def poe_table(
    layout: Layout, *, text_mm: float = 2.0, title: str = "PoE budget", method: str = "class"
) -> Table:
    """The PoE budget schedule as a ``draw.sheets.Table``.

    Parameters
    ----------
    layout
        The floor layout.
    text_mm
        The text height on paper.
    title
        The table's title.
    method
        The ``poe_budget`` method.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Switch", 18), Column("Rack", 14), Column("PSE", 16), Column("Ports", 18, "end"),
            Column("Demand", 20, "end"), Column("Budget", 20, "end"),
            Column("Headroom", 20, "end"), Column("Denied", 50)]  # fmt: skip
    rows_: list[tuple[str, ...]] = [
        (str(r[0]), str(r[1]), str(r[2]), f"{r[3]} of {r[4]}", f"{r[5]:g} W", f"{r[6]:g} W",
         f"{r[7]:g} W", str(r[8]))
        for r in poe_schedule(layout, method=method)
    ]  # fmt: skip
    basis = ("each port reserves its class's PSE power" if method == "class"
             else "each port takes its device's draw over its own cable")  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[
        f"Demand: {basis}, each cable as long as its estimated link plus {CORD_M:g} m of "
        "cords."])  # fmt: skip
