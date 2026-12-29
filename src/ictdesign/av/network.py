"""An A/V system on the network: the PoE its devices draw from each network switch, the IP
subnets it needs, and the system as NetBox objects.

``poe_ports`` turns the devices an ``av.signal`` graph links to a network switch over Ethernet
into ``copper.poe.Port``\\s, each with the PoE class its kind typically asks for
(``data/av_equipment.toml``) and its link's length; ``poe_budget`` checks them against the
switch with ``power.poe.budget``:

>>> from ictdesign.av.signal import Device, Link, Port, SignalGraph
>>> from ictdesign.copper.poe import Switch
>>> g = SignalGraph((
...     Device("NET-1", "network-switch", tuple(Port(str(i), "ethernet") for i in range(1, 5)),
...            room="TR 2"),
...     Device("MIC-1", "microphone", (Port("LAN", "ethernet"),), room="2.104"),
...     Device("CAM-1", "camera", (Port("LAN", "ethernet"),), room="2.104"),
...     Device("TP-1", "touch-panel", (Port("LAN", "ethernet"),), room="2.104"),
...     Device("DSP-1", "dsp", (Port("LAN", "ethernet"),), room="TR 2"),
... ), (Link("MIC-1", "LAN", "NET-1", "1", "ethernet-copper", 45),
...     Link("CAM-1", "LAN", "NET-1", "2", "ethernet-copper", 48),
...     Link("TP-1", "LAN", "NET-1", "3", "ethernet-copper", 40),
...     Link("DSP-1", "LAN", "NET-1", "4", "ethernet-copper", 1)))
>>> [(p.name, p.pd_class, p.length_m) for p in poe_ports(g, "NET-1")]
[('MIC-1', 3, 45.0), ('CAM-1', 4, 48.0), ('TP-1', 3, 40.0)]
>>> b = poe_budget(g, Switch("NET-1", budget_w=60, pse="Type 2"))
>>> b.demand_w, b.passes
(58.0, True)

``ip_needs`` counts the hosts each A/V VLAN serves, for ``network.ipam.allocate``:

>>> from ictdesign.network.ipam import allocate
>>> needs = ip_needs(g, vlan=40, site="HQ")
>>> [(n.name, n.hosts, n.vlan) for n in needs]
[('A/V', 5, 40)]
>>> allocate("10.40.0.0/24", needs).subnets[0].network
'10.40.0.0/28'

``to_netbox`` gives the devices, their ports as interfaces and the links as planned cables,
ready for a NetBox bulk import:

>>> nb = to_netbox(g, site="HQ")
>>> [len(nb[k]) for k in ("device_types", "devices", "interfaces", "cables")]
[5, 5, 8, 4]
>>> nb["cables"][0]["label"], nb["cables"][0]["type"], nb["cables"][0]["length"]
('C-001', 'cat6a', 45.0)

Every value is pending validation (#411).
"""

from collections import Counter
from functools import cache
from typing import TYPE_CHECKING, Any

from .. import data
from ..errors import ICTDesignError
from .signal import SignalError, SignalGraph, transport

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..copper.poe import Port, Switch
    from ..network.ipam.plan import Need
    from ..power.poe import BudgetResult


__all__ = [
    "NetworkError",
    "ip_needs",
    "poe_budget",
    "poe_class",
    "poe_ports",
    "to_netbox",
]


class NetworkError(ICTDesignError):
    """An A/V network question the library cannot answer."""


@cache
def _poe() -> dict[str, int]:
    return {r["kind"]: int(r["pd_class"]) for r in data.rows("av_equipment", "poe")}


def poe_class(kind: str) -> int | None:
    """The PoE class a device of ``kind`` typically asks for, or None when its kind is not
    PoE-powered."""
    return _poe().get(kind)


def poe_ports(
    g: SignalGraph, switch: str, *, classes: dict[str, int] | None = None
) -> "list[Port]":
    """The PoE-powered devices linked to network switch ``switch`` over Ethernet, as
    ``copper.poe.Port``\\s: each named for its device, with the class its kind asks for (or
    ``classes[name]``) and its link's length."""
    from ..copper.poe import Port

    g.device(switch)
    classes = classes or {}
    out = []
    for link in g.links:
        if switch not in (link.source, link.destination):
            continue
        other = link.destination if link.source == switch else link.source
        dev = g.device(other)
        pd = classes.get(dev.name, poe_class(dev.kind))
        if pd is None or transport(link.transport).signal != "ethernet":
            continue
        out.append(Port(dev.name, pd_class=pd, length_m=float(link.length_m)))
    return out


def poe_budget(
    g: SignalGraph,
    switch: "Switch",
    *,
    method: str = "class",
    classes: dict[str, int] | None = None,
) -> "BudgetResult":
    """``power.poe.budget`` for a ``copper.poe.Switch`` named as a device of the graph, over
    the PoE devices linked to it."""
    from ..power.poe import budget

    return budget(switch, poe_ports(g, switch.name, classes=classes), method=method)


def _hosts(g: SignalGraph) -> list[str]:
    return [d.name for d in g.devices if any(p.signal == "ethernet" for p in d.ports)]


def ip_needs(
    g: SignalGraph,
    *,
    vlan: int | None = None,
    site: str = "",
    name: str = "A/V",
    by_room: bool = False,
    growth_pct: float | None = None,
) -> "list[Need]":
    """The ``network.ipam.Need``\\s of an A/V system: one subnet for every device with an
    Ethernet port, or one per room with ``by_room`` (VLANs numbered on from ``vlan``)."""
    from ..network.ipam import Need

    hosts = _hosts(g)
    if not hosts:
        raise NetworkError("No device in the graph has an Ethernet port.")
    if not by_room:
        return [Need(name, hosts=len(hosts), vlan=vlan, site=site, growth_pct=growth_pct)]
    rooms = Counter(g.device(h).room or "Unassigned" for h in hosts)
    return [Need(f"{name} {room}", hosts=n, vlan=None if vlan is None else vlan + i, site=site,
                 growth_pct=growth_pct)
            for i, (room, n) in enumerate(rooms.items())]  # fmt: skip


#: NetBox cable types by a transport's medium.
_NETBOX_CABLE = {"twisted pair": "cat6a", "fiber": "aoc", "coax": "coaxial"}


def to_netbox(g: SignalGraph, *, site: str = "A/V") -> dict[str, list[dict[str, Any]]]:
    """The system as NetBox objects, in the order a bulk import creates them: a generic
    device type and role per kind, the site, each device (its room as its description), every
    port as an interface (Ethernet as ``1000base-t``, the rest ``other``) and each link as a
    planned cable with its number, type and length."""
    from ..spaces.netbox import slugify

    site_slug = slugify(site)
    kinds = list(dict.fromkeys(d.kind for d in g.devices))
    out: dict[str, list[dict[str, Any]]] = {
        "manufacturers": [{"name": "Generic", "slug": "generic"}],
        "device_roles": [{"name": f"A/V {k.replace('-', ' ')}", "slug": f"av-{slugify(k)}",
                          "color": "9e9e9e"} for k in kinds],
        "device_types": [{"manufacturer": "generic", "model": f"A/V {k.replace('-', ' ')}",
                          "slug": f"av-{slugify(k)}", "u_height": 0} for k in kinds],
        "sites": [{"name": site, "slug": site_slug}],
        "devices": [], "interfaces": [], "cables": [],
    }  # fmt: skip
    for d in g.devices:
        row: dict[str, Any] = {"name": d.name, "device_type": f"av-{slugify(d.kind)}",
                               "role": f"av-{slugify(d.kind)}", "site": site_slug}  # fmt: skip
        if d.room:
            row["description"] = d.room
        out["devices"].append(row)
        for p in d.ports:
            out["interfaces"].append({
                "device": d.name, "name": p.name,
                "type": "1000base-t" if p.signal == "ethernet" else "other",
                "description": p.signal,
            })  # fmt: skip
    for i, link in enumerate(g.links):
        try:
            t = transport(link.transport)
        except SignalError:
            continue
        row = {
            "a_terminations": [{"object_type": "dcim.interface", "device": link.source,
                                "name": link.source_port}],
            "b_terminations": [{"object_type": "dcim.interface", "device": link.destination,
                                "name": link.destination_port}],
            "label": g.cable(i), "status": "planned",
            "length": float(link.length_m), "length_unit": "m",
            "description": t.name,
        }  # fmt: skip
        if t.medium in _NETBOX_CABLE:
            row["type"] = _NETBOX_CABLE[t.medium]
        out["cables"].append(row)
    return out
