"""IP address planning: subnets designed from the hosts they serve, and address plans checked.

* ``plan``: ``Need`` (the hosts a subnet serves, its VLAN and site, its routers' addresses),
  ``allocate`` (a parent block carved into subnets with growth headroom, largest first on
  aligned boundaries, around any subnets kept), and the ``Plan`` it gives, with the blocks
  left free; IPv4 and IPv6
* ``checks``: ``check`` any list of subnets for overlaps, subnets outside their block,
  misplaced gateways, subnets too small or nearly full, and IPv6 LANs that are not /64

``network.subnet`` stays the calculator for one prefix. Topology, drawings and NetBox
export follow in 0.5.3 (issue #391).

>>> from ictdesign.network.ipam import Need, allocate, check
>>> plan = allocate("10.20.0.0/24", [Need("Staff", hosts=100, vlan=10)])
>>> plan.subnets[0].network, check(plan)
('10.20.0.0/25', [])
"""

from .checks import Problem, check, errors, warnings
from .plan import IpamError, Need, Plan, Subnet, allocate, parse, prefix_for, usable_hosts

__all__ = [
    "IpamError",
    "Need",
    "Plan",
    "Problem",
    "Subnet",
    "allocate",
    "check",
    "errors",
    "parse",
    "prefix_for",
    "usable_hosts",
    "warnings",
]
