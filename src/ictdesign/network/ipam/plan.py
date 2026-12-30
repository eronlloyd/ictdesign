"""Subnet design: carve a parent block into subnets sized from the hosts each one serves.

Each ``Need`` says how many hosts a subnet serves (a VLAN's endpoints, a server segment, a
point-to-point link) and how many addresses its routers take. ``allocate`` adds the growth
headroom, picks the smallest prefix that holds the lot, and places the subnets in the parent
largest first, each on its own boundary, so the blocks left over stay as large as they can be:

>>> plan = allocate("10.20.0.0/22", [
...     Need("Staff", hosts=180, vlan=10),
...     Need("Voice", hosts=90, vlan=20),
...     Need("Cameras", hosts=40, vlan=30),
...     Need("Uplink", hosts=2, reserved=0, growth_pct=0),
... ])
>>> for s in plan.subnets:
...     print(f"{s.name:8} {s.network:16} {s.gateway or '-':11} {s.hosts:>4} of {s.capacity}")
Staff    10.20.0.0/24     10.20.0.1    180 of 253
Voice    10.20.1.0/25     10.20.1.1     90 of 125
Cameras  10.20.1.128/26   10.20.1.129   40 of 61
Uplink   10.20.1.192/31   -              2 of 2
>>> plan.free[-2:]
('10.20.1.224/27', '10.20.2.0/23')

IPv6 LANs get a /64 each, as RFC 7421 advises, and links a /127 (RFC 6164) when their
``prefixlen`` says so. A ``Need`` with a ``network`` keeps a subnet that already exists, and the
rest are placed around it.
"""

import ipaddress
import math
from dataclasses import dataclass
from typing import Literal

from ...errors import ICTDesignError, UnknownNameError
from ...precision import round_up

__all__ = ["IpamError", "parse", "Need", "Subnet", "Plan", "prefix_for", "usable_hosts", "allocate"]

type Network = ipaddress.IPv4Network | ipaddress.IPv6Network


class IpamError(ICTDesignError):
    """Raised for a block, prefix or need that can't make a plan, with what would fix it."""


def parse(text: str) -> Network:
    """``text`` as a network, strict: ``10.0.0.0/24``, not ``10.0.0.5/24``.

    Parameters
    ----------
    text
        A network such as ``10.0.0.0/24``.

    Returns
    -------
    Network
        The network.
    """
    try:
        return ipaddress.ip_network(text)
    except ValueError as exc:
        raise IpamError(
            f"{text!r} is not a network: give its first address and prefix, e.g. 10.0.0.0/24."
        ) from exc


def usable_hosts(prefix: str | Network) -> int:
    """The addresses hosts and routers can take in ``prefix``: all of them in IPv6 and in an
    IPv4 /31 or /32 (RFC 3021); the rest less the network and broadcast addresses.

    Parameters
    ----------
    prefix
        The network, as text or parsed.

    Returns
    -------
    int
        The usable addresses.

    Examples
    --------
    >>> usable_hosts("10.0.0.0/24"), usable_hosts("10.0.0.0/31"), usable_hosts("2001:db8::/127")
    (254, 2, 2)
    """
    net = parse(prefix) if isinstance(prefix, str) else prefix
    if net.version == 4 and net.prefixlen < 31:
        return net.num_addresses - 2
    return net.num_addresses


def prefix_for(addresses: int, version: int = 4) -> int:
    """The longest prefix (the smallest subnet) with ``addresses`` usable addresses.

    Parameters
    ----------
    addresses
        The usable addresses needed.
    version
        The IP version, 4 or 6.

    Returns
    -------
    int
        The prefix length.

    Examples
    --------
    >>> prefix_for(254), prefix_for(255), prefix_for(2), prefix_for(1)
    (24, 23, 31, 32)
    """
    if addresses < 1:
        raise IpamError(f"A subnet needs at least one address, not {addresses}.")
    bits = 32 if version == 4 else 128
    if version == 4 and addresses > 2:
        addresses += 2  # the network and broadcast addresses
    prefixlen = bits - math.ceil(math.log2(addresses))
    if prefixlen < 0:
        raise IpamError(f"No IPv{version} subnet holds {addresses} addresses.")
    return prefixlen


@dataclass(frozen=True, slots=True)
class Need:
    """A subnet to plan: its ``name``, the ``hosts`` it serves, the ``vlan`` and ``site`` it
    belongs to, and the addresses its routers take (``reserved``: 1 for a gateway, 3 for a
    VRRP or HSRP pair and its virtual address, 0 for a routed link).

    ``growth_pct`` overrides the plan's headroom for this subnet; ``prefixlen`` fixes its size
    (an IPv6 link as a /127); ``network`` keeps a subnet that exists already."""

    name: str
    hosts: int = 0
    vlan: int | None = None
    site: str = ""
    reserved: int = 1
    growth_pct: float | None = None
    prefixlen: int | None = None
    network: str = ""

    def addresses(self, growth_pct: float) -> int:
        """The addresses the subnet must hold: its hosts with headroom, and its routers'."""
        growth = self.growth_pct if self.growth_pct is not None else growth_pct
        return round_up(self.hosts * (1 + growth / 100)) + self.reserved

    def size(self, version: int = 4, growth_pct: float = 25) -> int:
        """The prefix length the subnet gets: its own ``prefixlen``, a /64 in IPv6, or the
        smallest IPv4 subnet that holds its ``addresses``.

        >>> Need("Staff", hosts=180).size(), Need("Staff", hosts=180).size(6)
        (24, 64)
        """
        if self.prefixlen is not None:
            return self.prefixlen
        if version == 6:
            return 64
        return prefix_for(self.addresses(growth_pct))


@dataclass(frozen=True, slots=True)
class Subnet:
    """A subnet of a plan, or one you bring to ``check``: its ``name`` and ``network``, the
    ``vlan`` and ``site`` it belongs to, its ``gateway`` ("" for none), the ``hosts`` it serves
    and the addresses its routers take (``reserved``)."""

    name: str
    network: str
    vlan: int | None = None
    site: str = ""
    gateway: str = ""
    hosts: int = 0
    reserved: int = 1

    @property
    def version(self) -> int:
        return parse(self.network).version

    @property
    def prefixlen(self) -> int:
        return parse(self.network).prefixlen

    @property
    def usable_hosts(self) -> int:
        """The addresses hosts and routers can take (see ``usable_hosts``)."""
        return usable_hosts(self.network)

    @property
    def capacity(self) -> int:
        """The hosts the subnet holds once its routers have their addresses."""
        return max(self.usable_hosts - self.reserved, 0)

    @property
    def utilization_pct(self) -> float:
        """The share of its capacity the subnet's hosts take, in percent."""
        return round(100 * self.hosts / self.capacity, 1) if self.capacity else 0.0


@dataclass(frozen=True, slots=True)
class Plan:
    """An address plan: the ``parent`` block, its ``subnets`` in address order, and the
    ``free`` blocks left, each as large as its boundaries allow."""

    parent: str
    subnets: tuple[Subnet, ...]
    free: tuple[str, ...]

    def subnet(self, name: str) -> Subnet:
        """The subnet called ``name``."""
        for s in self.subnets:
            if s.name == name:
                return s
        raise UnknownNameError(f"No subnet {name!r} in {self.parent}.")

    @property
    def used_addresses(self) -> int:
        """The addresses the subnets take, whether their hosts use them or not."""
        return sum(parse(s.network).num_addresses for s in self.subnets)

    @property
    def utilization_pct(self) -> float:
        """The share of the parent block the subnets take, in percent."""
        return round(100 * self.used_addresses / parse(self.parent).num_addresses, 1)


def _gateway(net: Network, reserved: int, at: str) -> str:
    if reserved < 1:
        return ""
    first: ipaddress.IPv4Address | ipaddress.IPv6Address
    last: ipaddress.IPv4Address | ipaddress.IPv6Address
    if net.version == 4 and net.prefixlen < 31:
        first, last = net.network_address + 1, net.broadcast_address - 1
    elif net.version == 6 and net.prefixlen < 127:
        # The subnet-router anycast address (RFC 4291) is the first; the gateway goes next.
        first, last = net.network_address + 1, net.broadcast_address
    else:
        first, last = net.network_address, net.broadcast_address
    return str(first if at == "first" else last)


def allocate(
    parent: str,
    needs: list[Need],
    *,
    growth_pct: float = 25,
    gateway: Literal["first", "last"] = "first",
) -> Plan:
    """Plan ``needs`` in the ``parent`` block.

    Parameters
    ----------
    parent
        The block to carve, such as ``10.20.0.0/16`` or ``2001:db8:20::/48``.
    needs
        The subnets to plan. One with a ``network`` keeps it; the others are sized from their
        hosts and placed largest first, on the lowest free boundary.
    growth_pct
        The headroom added to every need's hosts, unless it sets its own.
    gateway
        Where each subnet's gateway goes: its ``"first"`` usable address or its ``"last"``.

    Returns
    -------
    Plan
        The subnets in address order, and the blocks left free.

    Raises
    ------
    IpamError
        When the parent can't hold the needs, a kept network falls outside it or overlaps
        another, or two needs share a name.

    Examples
    --------
    >>> plan = allocate("2001:db8:20::/48", [Need("Staff", hosts=400, vlan=10),
    ...                                      Need("Core", hosts=2, reserved=0, prefixlen=127)])
    >>> [(s.name, s.network, s.gateway) for s in plan.subnets]
    [('Staff', '2001:db8:20::/64', '2001:db8:20::1'), ('Core', '2001:db8:20:1::/127', '')]
    """
    root = parse(parent)
    names = [n.name for n in needs]
    if dup := sorted({n for n in names if names.count(n) > 1}):
        raise IpamError(f"Two needs are called {dup[0]!r}; give each subnet its own name.")
    if gateway not in ("first", "last"):
        raise IpamError(f"gateway is 'first' or 'last', not {gateway!r}.")

    placed: dict[str, Network] = {}
    for need in needs:
        if not need.network:
            continue
        net = parse(need.network)
        if net.version != root.version or not net.subnet_of(root):  # type: ignore[arg-type]
            raise IpamError(f"{need.name}'s {net} is outside {root}; keep it in the block.")
        for other, onet in placed.items():
            if net.overlaps(onet):
                raise IpamError(f"{need.name}'s {net} overlaps {other}'s {onet}.")
        placed[need.name] = net

    free: list[Network] = list(_exclude(root, placed.values()))
    sized = []
    for i, need in enumerate(needs):
        if need.network:
            continue
        prefixlen = need.size(root.version, growth_pct)
        if not root.prefixlen <= prefixlen <= root.max_prefixlen:
            raise IpamError(
                f"{need.name}'s /{prefixlen} can't fit in {root}; give a prefix from "
                f"/{root.prefixlen} to /{root.max_prefixlen}."
            )
        sized.append((prefixlen, i, need))

    for prefixlen, _, need in sorted(sized, key=lambda t: (t[0], t[1])):
        block = next((b for b in free if b.prefixlen <= prefixlen), None)
        if block is None:
            raise IpamError(
                f"{root} has no room left for {need.name} (a /{prefixlen}): use a larger "
                f"block, less growth, or fewer hosts."
            )
        free.remove(block)
        net, *rest = [block] if block.prefixlen == prefixlen else _split(block, prefixlen)
        free = sorted([*free, *rest], key=lambda b: int(b.network_address))
        placed[need.name] = net

    by_name = {n.name: n for n in needs}
    subnets = []
    for name, net in sorted(placed.items(), key=lambda kv: int(kv[1].network_address)):
        need = by_name[name]
        subnets.append(Subnet(
            name, str(net), vlan=need.vlan, site=need.site,
            gateway=_gateway(net, need.reserved, gateway), hosts=need.hosts,
            reserved=need.reserved,
        ))  # fmt: skip
    # Every free block is of root's one IP version, which mypy can't see in the union.
    left = ipaddress.collapse_addresses(free)  # type: ignore[type-var]
    return Plan(str(root), tuple(subnets), tuple(str(b) for b in left))


def _split(block: Network, prefixlen: int) -> list[Network]:
    """``block`` cut down to its first /``prefixlen``, then the halves left over, in order."""
    out: list[Network] = []
    while block.prefixlen < prefixlen:
        low, high = block.subnets(prefixlen_diff=1)
        out.append(high)
        block = low
    return [block, *reversed(out)]


def _exclude(root: Network, taken) -> list[Network]:
    free = [root]
    for net in taken:
        nxt: list[Network] = []
        for b in free:
            if net.subnet_of(b):
                nxt.extend(b.address_exclude(net))
            else:
                nxt.append(b)
        free = nxt
    return sorted(free, key=lambda b: int(b.network_address))
