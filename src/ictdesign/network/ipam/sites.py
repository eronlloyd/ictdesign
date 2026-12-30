"""Sites as nested blocks: a block per site carved from the parent, then each site's subnets
carved from its block, so every site's routes summarize to one prefix.

>>> sites = allocate_sites("10.20.0.0/16", {
...     "HQ": [Need("Staff", hosts=400, vlan=10), Need("Voice", hosts=200, vlan=20)],
...     "Annex": [Need("Staff", hosts=60, vlan=10)],
... })
>>> [(b.name, b.network) for b in sites.blocks.subnets]
[('HQ', '10.20.0.0/22'), ('Annex', '10.20.4.0/25')]
>>> for s in sites.subnets:
...     print(s.site, s.name, s.network)
HQ Staff 10.20.0.0/23
HQ Voice 10.20.2.0/24
Annex Staff 10.20.4.0/25

``site_prefixlen`` gives every site a block of one size instead (a /20 each, say), with room
for the VLANs it will add.
"""

import math
from dataclasses import dataclass, replace
from typing import Literal

from ...errors import UnknownNameError
from .plan import IpamError, Need, Plan, Subnet, allocate, parse

__all__ = ["SitePlan", "allocate_sites", "site_size"]


@dataclass(frozen=True, slots=True)
class SitePlan:
    """Sites' address plans: the ``blocks`` plan, whose subnets are the site blocks (named
    by site), and each site's own ``plans``, carved from its block."""

    parent: str
    blocks: Plan
    plans: dict[str, Plan]

    @property
    def subnets(self) -> tuple[Subnet, ...]:
        """Every site's subnets, in address order."""
        out = [s for p in self.plans.values() for s in p.subnets]
        return tuple(sorted(out, key=lambda s: int(parse(s.network).network_address)))

    def site(self, name: str) -> Plan:
        """The plan of the site called ``name``."""
        if name not in self.plans:
            raise UnknownNameError(f"No site {name!r} in {self.parent}.")
        return self.plans[name]


def site_size(needs: list[Need], *, version: int = 4, growth_pct: float = 25) -> int:
    """The prefix length of the smallest block that holds ``needs``' subnets.

    Subnets are powers of two placed largest first on their own boundaries, so they pack
    without gaps, and the block is their total rounded up to a power of two.

    Parameters
    ----------
    needs
        The site's subnets.
    version
        The IP version, 4 or 6.
    growth_pct
        The headroom added to each subnet's hosts, in percent.

    Returns
    -------
    int
        The block's prefix length.

    Examples
    --------
    >>> site_size([Need("Staff", hosts=400), Need("Voice", hosts=200)])
    22
    """
    bits = 32 if version == 4 else 128
    total = sum(2 ** (bits - n.size(version, growth_pct)) for n in needs)
    if total == 0:
        raise IpamError("A site needs at least one subnet.")
    return bits - math.ceil(math.log2(total))


def allocate_sites(
    parent: str,
    sites: dict[str, list[Need]],
    *,
    growth_pct: float = 25,
    site_prefixlen: int | None = None,
    gateway: Literal["first", "last"] = "first",
) -> SitePlan:
    """Plan each site's ``Need``s in a block of its own, carved from ``parent``.

    Parameters
    ----------
    parent
        The block to carve into site blocks.
    sites
        Each site's needs, by site name. Their ``site`` is set to it.
    growth_pct
        The headroom added to every need's hosts, unless it sets its own.
    site_prefixlen
        One block size for every site, such as 20 for a /20; by default each site's block is
        the smallest that holds its subnets (``site_size``).
    gateway
        Where each subnet's gateway goes, as for ``allocate``.

    Raises
    ------
    IpamError
        When the parent can't hold the site blocks, or a site's subnets don't fit
        ``site_prefixlen``.
    """
    version = parse(parent).version
    blocks = []
    for name, needs in sites.items():
        fit = site_size(needs, version=version, growth_pct=growth_pct)
        if site_prefixlen is not None and fit < site_prefixlen:
            raise IpamError(
                f"{name}'s subnets need a /{fit}, more than a /{site_prefixlen}; use a "
                f"larger site_prefixlen."
            )
        size = site_prefixlen if site_prefixlen is not None else fit
        blocks.append(Need(name, reserved=0, prefixlen=size, site=name))
    block_plan = allocate(parent, blocks)
    plans = {}
    for b in block_plan.subnets:
        needs = [replace(n, site=b.name) for n in sites[b.name]]
        plans[b.name] = allocate(b.network, needs, growth_pct=growth_pct, gateway=gateway)
    return SitePlan(block_plan.parent, block_plan, {n: plans[n] for n in sites})
