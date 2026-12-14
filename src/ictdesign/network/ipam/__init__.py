"""IP address planning: subnets designed from the hosts they serve, and address plans checked.

* ``plan``: ``Need`` (the hosts a subnet serves, its VLAN and site, its routers' addresses),
  ``allocate`` (a parent block carved into subnets with growth headroom, largest first on
  aligned boundaries, around any subnets kept), and the ``Plan`` it gives, with the blocks
  left free; IPv4 and IPv6
* ``sites``: sites as nested blocks (``allocate_sites``): a block per site, sized to its
  subnets or all one size, then each site's subnets carved from it
* ``checks``: ``check`` any list of subnets for overlaps, subnets outside their block,
  misplaced gateways, subnets too small or nearly full, and IPv6 LANs that are not /64
* ``topology``: a ``network.topology.Topology``'s needs, counted from the access ports that
  carry each VLAN (``needs``, ``site_needs``), a plan written onto its VLANs (``assign``) and
  its own subnets checked against its ports (``check_topology``)
* ``drawing``: a plan drawn (``address_plan``): the block allocation bar to scale, each
  subnet shaded as far as its hosts fill it, and the address plan table
* ``netbox``: a plan as NetBox IPAM objects (``to_netbox``): sites, a VLAN group per site,
  VLANs, prefixes scoped to their sites and the gateways' addresses

``network.subnet`` stays the calculator for one prefix (issue #391).

>>> from ictdesign.network.ipam import Need, allocate, check
>>> plan = allocate("10.20.0.0/24", [Need("Staff", hosts=100, vlan=10)])
>>> plan.subnets[0].network, check(plan)
('10.20.0.0/25', [])
"""

from .checks import Problem, check, errors, warnings
from .plan import IpamError, Need, Plan, Subnet, allocate, parse, prefix_for, usable_hosts
from .sites import SitePlan, allocate_sites, site_size
from .topology import assign, check_topology, needs, site_needs

__all__ = [
    "IpamError",
    "Need",
    "Plan",
    "Problem",
    "SitePlan",
    "Subnet",
    "allocate",
    "allocate_sites",
    "assign",
    "check",
    "check_topology",
    "errors",
    "needs",
    "parse",
    "prefix_for",
    "site_needs",
    "site_size",
    "usable_hosts",
    "warnings",
]
