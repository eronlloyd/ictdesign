"""Address plans as NetBox IPAM objects: sites, VLAN groups, VLANs, prefixes and the
gateways' IP addresses.

``to_netbox`` returns plain data in the order a bulk import creates it, each object naming
the others by slug (a site, a VLAN group) or by a group and VLAN ID, as
``network.netbox.to_netbox`` does for a cluster's devices and cables:

* the parent block as a ``container`` prefix, and a ``SitePlan``'s site blocks as
  ``container`` prefixes scoped to their sites;
* a VLAN group per site (scoped to it), so a VLAN ID can repeat from site to site, and the
  VLANs in it;
* a prefix per subnet, with its VLAN, its site as scope and its name as description;
* each gateway as an IP address with the subnet's prefix length.

>>> from ictdesign.network.ipam import Need, allocate_sites
>>> sp = allocate_sites("10.20.0.0/16", {"HQ": [Need("Staff", hosts=100, vlan=10),
...                                             Need("Voice", hosts=40, vlan=20)]})
>>> data = to_netbox(sp)
>>> for p in data["prefixes"]:
...     print(p["prefix"], p["status"], p.get("scope", "-"))
10.20.0.0/16 container -
10.20.0.0/24 container hq
10.20.0.0/25 active hq
10.20.0.128/26 active hq
>>> data["vlans"][0]
{'vid': 10, 'name': 'Staff', 'group': 'hq-vlans', 'status': 'active'}
>>> data["prefixes"][2]["vlan"], data["ip_addresses"][0]["address"]
({'group': 'hq-vlans', 'vid': 10}, '10.20.0.1/25')

``counts`` gives what a round trip should find again; ``scripts/netbox_roundtrip.py`` loads a
plan into a live NetBox (NetBox 4.2 or later: prefixes and VLAN groups take a scope) and
compares.
"""

from dataclasses import replace
from typing import Any, Literal

from ...spaces.netbox import slugify
from .plan import IpamError, Plan, Subnet, parse
from .sites import SitePlan

__all__ = ["to_netbox", "counts"]

type Status = Literal["active", "reserved", "deprecated"]
_SITE_TYPE = "dcim.site"


def _group(site: str, parent: str) -> tuple[str, str]:
    name = f"{site} VLANs" if site else f"{parent} VLANs"
    return name, slugify(name)


def to_netbox(
    plan: Plan | SitePlan, *, site: str = "", status: Status = "active"
) -> dict[str, list[dict[str, Any]]]:
    """The plan as NetBox objects, in the order a bulk import creates them.

    Parameters
    ----------
    plan
        A ``Plan`` or a ``SitePlan``.
    site
        The site for subnets that name none; "" leaves them unscoped.
    status
        The status of every VLAN, prefix and address: ``"active"``, ``"reserved"`` or
        ``"deprecated"`` (NetBox has no planned status for these).

    Raises
    ------
    IpamError
        For a status NetBox doesn't take, or two subnets with one VLAN ID at one site.
    """
    if status not in ("active", "reserved", "deprecated"):
        raise IpamError(f"status is 'active', 'reserved' or 'deprecated', not {status!r}.")
    if isinstance(plan, SitePlan):
        parent, subnets = plan.parent, plan.subnets
        blocks: tuple[Subnet, ...] = plan.blocks.subnets
    else:
        parent, subnets, blocks = plan.parent, plan.subnets, ()
    subnets = tuple(s if s.site else replace(s, site=site) for s in subnets)
    sites = list(dict.fromkeys([*(b.name for b in blocks), *(s.site for s in subnets if s.site)]))

    out: dict[str, list[dict[str, Any]]] = {
        "sites": [{"name": n, "slug": slugify(n)} for n in sites],
        "vlan_groups": [], "vlans": [], "prefixes": [], "ip_addresses": [],
    }  # fmt: skip
    groups: dict[str, str] = {}
    seen: dict[tuple[str, int], str] = {}
    for s in subnets:
        if s.vlan is None:
            continue
        if s.site not in groups:
            name, slug = _group(s.site, parent)
            groups[s.site] = slug
            row: dict[str, Any] = {"name": name, "slug": slug}
            if s.site:
                row |= {"scope_type": _SITE_TYPE, "scope": slugify(s.site)}
            out["vlan_groups"].append(row)
        key = (s.site, s.vlan)
        if key in seen:
            if seen[key] != s.name:
                raise IpamError(
                    f"VLAN {s.vlan}{f' at {s.site}' if s.site else ''} is both {seen[key]} and "
                    f"{s.name}; NetBox gives a VLAN one name."
                )
            continue
        seen[key] = s.name
        out["vlans"].append(
            {"vid": s.vlan, "name": s.name, "group": groups[s.site], "status": status}
        )

    out["prefixes"].append(
        {"prefix": parse(parent).compressed, "status": "container", "description": "Address plan"}
    )
    for b in blocks:
        out["prefixes"].append({
            "prefix": b.network, "status": "container", "description": f"{b.name} block",
            "scope_type": _SITE_TYPE, "scope": slugify(b.name),
        })  # fmt: skip
    for s in subnets:
        row = {"prefix": s.network, "status": status, "description": s.name}
        if s.site:
            row |= {"scope_type": _SITE_TYPE, "scope": slugify(s.site)}
        if s.vlan is not None:
            row["vlan"] = {"group": groups[s.site], "vid": s.vlan}
        out["prefixes"].append(row)
        if s.gateway:
            out["ip_addresses"].append({
                "address": f"{s.gateway}/{s.prefixlen}", "status": status,
                "description": f"{s.name} gateway",
            })  # fmt: skip
    return out


def counts(data: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """What a round trip should find again: each prefix's status, VLAN and scope, each VLAN
    by group and ID, and each address's description.

    Parameters
    ----------
    data
        NetBox objects, by endpoint.

    Returns
    -------
    dict[str, Any]
        The counts to compare.
    """
    return {
        "prefixes": sorted(
            (
                p["prefix"],
                p["status"],
                p.get("scope", ""),
                (p["vlan"]["group"], p["vlan"]["vid"]) if "vlan" in p else None,
            )
            for p in data["prefixes"]
        ),  # fmt: skip
        "vlans": sorted((v["group"], v["vid"], v["name"]) for v in data["vlans"]),
        "ip_addresses": sorted((a["address"], a["description"]) for a in data["ip_addresses"]),
    }
