"""Address plans from a ``network.topology.Topology``: the hosts each VLAN serves, counted from
the access ports of the switches that carry it, site by site; a plan written back onto the
topology's VLANs; and a topology's own subnets checked against its ports.

>>> from ictdesign.network.ipam import allocate, assign, needs
>>> from ictdesign.network.topology import Device, Topology, Vlan
>>> t = Topology("Campus", vlans=[Vlan(10, "Staff"), Vlan(20, "Voice")])
>>> t.devices += [Device("ACC-1", "access", access_ports=48, vlans=(10, 20)),
...               Device("ACC-2", "access", access_ports=48, vlans=(10,))]
>>> [(n.name, n.vlan, n.hosts) for n in needs(t)]
[('Staff', 10, 96), ('Voice', 20, 48)]
>>> plan = allocate("10.20.0.0/22", needs(t))
>>> [(v.id, v.subnet) for v in assign(t, plan).vlans]
[(10, '10.20.0.0/25'), (20, '10.20.0.128/26')]

A port on a switch can be on any VLAN the switch carries, so each VLAN is counted every port
of every switch that carries it: an upper bound. Where you know better, give ``hosts``.
"""

from collections.abc import Callable
from dataclasses import replace

from ..topology import Device, Topology, Vlan
from .checks import Problem, check
from .plan import IpamError, Need, Plan, Subnet

__all__ = ["needs", "site_needs", "assign", "check_topology"]

type Site = Callable[[Device], str]


def _hosts(topology: Topology, by: Site | None) -> dict[tuple[str, int], int]:
    out: dict[tuple[str, int], int] = {}
    for d in topology.devices:
        site = by(d) if by else ""
        for v in d.vlans:
            out[(site, v)] = out.get((site, v), 0) + d.access_ports * d.quantity
    return out


def _name(topology: Topology, vlan: int) -> str:
    for v in topology.vlans:
        if v.id == vlan and v.name:
            return v.name
    return f"VLAN {vlan}"


def site_needs(
    topology: Topology,
    by: Site,
    *,
    hosts: dict[int, int] | None = None,
    reserved: int = 1,
) -> dict[str, list[Need]]:
    """The ``Need``s of each site, ``by(device)`` naming a device's site (its ``location``,
    say), for ``allocate_sites``: one per VLAN the site's switches carry, with the access
    ports that carry it as its hosts (or ``hosts[vlan]``, the same at every site).

    Parameters
    ----------
    topology
        The network.
    by
        A function naming each device's site.
    hosts
        The hosts of a VLAN, by VLAN id, instead of its access ports.
    reserved
        The addresses reserved in each subnet.

    Returns
    -------
    dict[str, list[Need]]
        Each site's needs, by site name.
    """
    out: dict[str, list[Need]] = {}
    for (site, vlan), count in sorted(_hosts(topology, by).items()):
        n = (hosts or {}).get(vlan, count)
        out.setdefault(site, []).append(
            Need(_name(topology, vlan), hosts=n, vlan=vlan, site=site, reserved=reserved)
        )
    return out


def needs(
    topology: Topology, *, hosts: dict[int, int] | None = None, reserved: int = 1
) -> list[Need]:
    """One ``Need`` per VLAN the topology's switches carry, named as its ``Vlan`` is, with
    the access ports that carry it as its hosts, or ``hosts[vlan]`` where given. VLANs that
    no switch carries get a ``Need`` only from ``hosts``.

    Parameters
    ----------
    topology
        The network.
    hosts
        The hosts of a VLAN, by VLAN id, instead of its access ports.
    reserved
        The addresses reserved in each subnet.

    Returns
    -------
    list[Need]
        One need per VLAN.
    """
    counts = {v: n for (_, v), n in _hosts(topology, None).items()}
    counts |= hosts or {}
    return [
        Need(_name(topology, v), hosts=n, vlan=v, reserved=reserved)
        for v, n in sorted(counts.items())
    ]


def assign(topology: Topology, plan: Plan) -> Topology:
    """A copy of ``topology`` with each VLAN's ``subnet`` set from ``plan``, by VLAN id.

    Raises ``IpamError`` when the plan gives one VLAN two subnets (one per site, say): a
    ``Vlan`` holds one, so give each site its own topology.

    Parameters
    ----------
    topology
        The network.
    plan
        The address plan.

    Returns
    -------
    Topology
        The copy, with the VLANs' subnets set.
    """
    found: dict[int, str] = {}
    for s in plan.subnets:
        if s.vlan is None:
            continue
        if s.vlan in found:
            raise IpamError(
                f"The plan gives VLAN {s.vlan} two subnets, {found[s.vlan]} and {s.network}; "
                "a Vlan holds one, so assign each site's plan to its own topology."
            )
        found[s.vlan] = s.network
    vlans = [replace(v, subnet=found.get(v.id, v.subnet)) for v in topology.vlans]
    named = {v.id for v in topology.vlans}
    vlans += [Vlan(v, "", net) for v, net in sorted(found.items()) if v not in named]
    return replace(topology, vlans=vlans, devices=list(topology.devices),
                   links=list(topology.links))  # fmt: skip


def check_topology(
    topology: Topology,
    *,
    parent: str = "",
    hosts: dict[int, int] | None = None,
    reserved: int = 1,
    full_pct: float = 80,
) -> list[Problem]:
    """Check the subnets on a topology's VLANs against the ports that serve them.

    Every problem ``check`` finds (with the hosts each VLAN serves, as ``needs`` counts
    them), and a ``"missing"`` error for a VLAN whose switches serve ports but that has no
    subnet.

    Parameters
    ----------
    topology
        The network, with subnets on its VLANs.
    parent
        The block every subnet should fall in; any block by default.
    hosts
        The hosts of a VLAN, by VLAN id, instead of its access ports.
    reserved
        The addresses reserved in each subnet.
    full_pct
        The share of a subnet past which it is reported as full, in percent.

    Returns
    -------
    list[Problem]
        The problems found.

    Examples
    --------
    >>> from ictdesign.network.topology import Device, Topology, Vlan
    >>> t = Topology("Campus", vlans=[Vlan(10, "Staff", "10.20.0.0/26"), Vlan(20, "Voice")],
    ...              devices=[Device("ACC-1", "access", access_ports=96, vlans=(10, 20))])
    >>> [(p.kind, p.refs) for p in check_topology(t)]
    [('size', ('Staff',)), ('missing', ('Voice',))]
    """
    served: dict[int, int] = {
        n.vlan: n.hosts for n in needs(topology, hosts=hosts) if n.vlan is not None
    }
    subnets = [
        Subnet(v.name or f"VLAN {v.id}", v.subnet, vlan=v.id,
               hosts=served.get(v.id, 0), reserved=reserved)
        for v in topology.vlans if v.subnet
    ]  # fmt: skip
    problems = check(subnets, parent=parent, full_pct=full_pct)
    addressed = {v.id for v in topology.vlans if v.subnet}
    for vid, count in served.items():
        if vid not in addressed and count:
            name = _name(topology, vid)
            problems.append(Problem(
                "missing", f"{name} serves {count} ports but has no subnet; plan one with "
                "allocate(parent, needs(topology)).", (name,),
            ))  # fmt: skip
    return problems
