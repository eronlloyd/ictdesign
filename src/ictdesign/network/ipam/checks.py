"""Address plan checks: any list of subnets, designed by ``allocate`` or brought from elsewhere.

``check`` reports each problem in the one shape issue #128 proposes for the library: a
``kind``, a ``message`` that says what is wrong and what would fix it, ``refs`` naming the
subnets it concerns, and a ``severity``:

>>> from ictdesign.network.ipam import Subnet, check
>>> for p in check([
...     Subnet("Staff", "10.20.0.0/24", vlan=10, gateway="10.20.0.1", hosts=180),
...     Subnet("Voice", "10.20.0.128/25", vlan=20, gateway="10.20.1.1", hosts=150),
... ], parent="10.20.0.0/22"):
...     print(p.severity, p.kind, p.refs)
error overlap ('Staff', 'Voice')
error gateway ('Voice',)
error size ('Voice',)

The kinds are:

* ``network``: not a network, or written with host bits set (``10.20.0.5/24``)
* ``outside``: not inside the ``parent`` block, or of the other IP version
* ``overlap``: two subnets share addresses
* ``gateway``: a gateway outside its subnet, or on its network or broadcast address
* ``size``: more hosts and routers than the subnet's usable addresses
* ``full``: hosts past ``full_pct`` of the subnet's capacity, a warning (not for links
  and loopbacks, which are full by design)
* ``vlan``: one VLAN given two subnets of one IP version at one site, a warning
* ``ipv6-prefix``: an IPv6 subnet for hosts that is not a /64 (RFC 7421: SLAAC and most
  hosts need one), a warning; /127 links (RFC 6164) and /128 loopbacks pass
"""

import ipaddress
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations
from typing import Literal

from .plan import Plan, Subnet, prefix_for, usable_hosts

__all__ = ["Problem", "check", "errors", "warnings"]


@dataclass(frozen=True, slots=True)
class Problem:
    """One thing a check found wrong (``severity="error"``) or worth a look (``"warning"``)."""

    kind: str
    message: str
    refs: tuple[str, ...] = ()
    severity: Literal["error", "warning"] = "error"

    @property
    def is_error(self) -> bool:
        return self.severity == "error"


def errors(problems: Iterable[Problem]) -> list[Problem]:
    """The problems that are errors."""
    return [p for p in problems if p.is_error]


def warnings(problems: Iterable[Problem]) -> list[Problem]:
    """The problems that are warnings."""
    return [p for p in problems if not p.is_error]


def check(
    subnets: Plan | Iterable[Subnet], *, parent: str = "", full_pct: float = 80
) -> list[Problem]:
    """Check an address plan.

    Parameters
    ----------
    subnets
        A ``Plan``, whose parent is checked against too, or any subnets.
    parent
        The block every subnet must be in; "" checks no block (a plan's own by default).
    full_pct
        The share of a subnet's capacity its hosts may take before ``check`` warns.

    Returns
    -------
    list[Problem]
        The problems, errors and warnings, in the order of the subnets.

    Examples
    --------
    >>> from ictdesign.network.ipam import Need, allocate
    >>> check(allocate("10.0.0.0/24", [Need("Staff", hosts=100)]))
    []
    """
    if isinstance(subnets, Plan):
        parent = parent or subnets.parent
        subnets = subnets.subnets
    subnets = list(subnets)
    problems: list[Problem] = []
    root = None
    if parent:
        try:
            root = ipaddress.ip_network(parent)
        except ValueError:
            problems.append(Problem("network", f"The parent {parent!r} is not a network."))

    found: list[tuple[int, Problem]] = [(-1, p) for p in problems]
    nets: dict[int, ipaddress.IPv4Network | ipaddress.IPv6Network] = {}
    for i, s in enumerate(subnets):
        who = _who(s)
        try:
            net = ipaddress.ip_network(s.network)
        except ValueError:
            try:
                fixed = ipaddress.ip_interface(s.network).network
            except ValueError:
                message = f"{who} {s.network!r} is not a network."
            else:
                message = f"{who} {s.network} has host bits set; write it as {fixed}."
            found.append((i, Problem("network", message, (s.name,))))
            continue
        nets[i] = net
        found += [(i, p) for p in _check_one(s, net, root, full_pct)]

    for (i, a), (j, b) in combinations(enumerate(subnets), 2):
        na, nb = nets.get(i), nets.get(j)
        if na and nb and na.version == nb.version and na.overlaps(nb):
            found.append((i, Problem(
                "overlap", f"{_who(a)} {na} and {_who(b)} {nb} overlap; move one of them.",
                (a.name, b.name),
            )))  # fmt: skip

    seen: dict[tuple, Subnet] = {}
    for i, s in enumerate(subnets):
        if s.vlan is None or i not in nets:
            continue
        key = (s.site, s.vlan, nets[i].version)
        if key in seen:
            first = seen[key]
            at = f" at {s.site}" if s.site else ""
            found.append((i, Problem(
                "vlan", f"VLAN {s.vlan}{at} has two IPv{key[2]} subnets, {first.name} and "
                f"{s.name}; give it one, or say why it needs a secondary.",
                (first.name, s.name), "warning",
            )))  # fmt: skip
        else:
            seen[key] = s
    return [p for _, p in sorted(found, key=lambda t: t[0])]


def _who(s: Subnet) -> str:
    """A subnet's name as a message writes it, with its site where it has one."""
    return f"{s.site} {s.name}'s" if s.site else f"{s.name}'s"


def _check_one(s: Subnet, net, root, full_pct: float) -> list[Problem]:
    out: list[Problem] = []
    if root is not None and (net.version != root.version or not net.subnet_of(root)):
        out.append(Problem(
            "outside", f"{_who(s)} {net} is outside {root}; renumber it into the block.",
            (s.name,),
        ))  # fmt: skip

    if s.gateway:
        try:
            gw = ipaddress.ip_address(s.gateway)
        except ValueError:
            out.append(Problem(
                "gateway", f"{_who(s)} gateway {s.gateway!r} is not an address.", (s.name,)
            ))  # fmt: skip
        else:
            reserved_v4 = net.version == 4 and net.prefixlen < 31
            if gw.version != net.version or gw not in net:
                out.append(Problem(
                    "gateway", f"{_who(s)} gateway {gw} is outside {net}; hosts can't reach "
                    "it. Use an address in the subnet.", (s.name,),
                ))  # fmt: skip
            elif reserved_v4 and gw in (net.network_address, net.broadcast_address):
                which = "network" if gw == net.network_address else "broadcast"
                out.append(Problem(
                    "gateway", f"{_who(s)} gateway {gw} is the {which} address of {net}; use "
                    "a host address.", (s.name,),
                ))  # fmt: skip

    need = s.hosts + s.reserved
    usable = usable_hosts(net)
    if need > usable:
        out.append(Problem(
            "size", f"{_who(s)[:-2]} needs {need} addresses ({s.hosts} hosts, {s.reserved} for "
            f"routers) and {net} has {usable}; make it a /{prefix_for(need, net.version)} "
            "or larger.",
            (s.name,),
        ))  # fmt: skip
    elif (
        s.hosts
        and net.max_prefixlen - net.prefixlen > 1
        and 100 * s.hosts > full_pct * (capacity := max(usable - s.reserved, 1))
    ):
        out.append(Problem(
            "full", f"{_who(s)} {s.hosts} hosts take {100 * s.hosts / capacity:.0f} % "
            f"of {net}, past {full_pct:g} %; leave room to grow.", (s.name,), "warning",
        ))  # fmt: skip

    if net.version == 6 and net.prefixlen not in (64, 127, 128) and s.hosts > 2:
        out.append(Problem(
            "ipv6-prefix", f"{_who(s)} {net} is a /{net.prefixlen}; give a subnet of hosts a "
            "/64 (RFC 7421), as SLAAC needs.", (s.name,), "warning",
        ))  # fmt: skip
    return out
