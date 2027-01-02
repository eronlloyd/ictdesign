"""Schedules, a bill of materials and a NetBox export for PON ports: what to build, where it
goes and what it should measure, from the ``Odn`` of each OLT port.

* ``splitter_table``: each splitter with its ratio, site, what feeds it on which output, its
  leg, and its outputs used and spare;
* ``ont_table``: each ONT with its site, splitter output, drop, fiber distance, its most loss
  and the lowest power each receiver sees against the class;
* ``port_table``: each OLT port of a set with its splitters, ONTs, spare outputs and worst ONT;
* ``bom`` and ``bom_table``: OLT ports, splitters by ratio or tap, ONTs and fiber by run;
* ``to_netbox``: the OLT, splitters and ONTs as NetBox devices, each splitter with a rear port
  and a front port per output, cabled as the plan runs.

Every table is a ``draw.sheets.Table``: draw it on a sheet, or write it with ``csv()``.

>>> from ictdesign.network.pon import cascaded
>>> from ictdesign.network.pon.schedules import bom, ont_table, port_table, splitter_table
>>> odn = cascaded([4, 8], 2000, distribution_m=[800], drop_m=50, onts=28)
>>> print(splitter_table(odn).csv().splitlines()[1])
s1-1,1:4,cabinet,S1-1,olt,,2000,4,4,0
>>> print(ont_table(odn, pon_class="gpon-b-plus").csv().splitlines()[1])
ont-1,premises,,s2-1,1,50,2.85,22.74,-20.95,-22.24,yes
>>> print(port_table({"OLT-1/1": odn}, pon_class="gpon-b-plus").csv().splitlines()[1])
OLT-1/1,5,28,4,ont-1,22.74
>>> for item in bom({"OLT-1/1": odn}):
...     print(*item)
OLT PON port 1 each
Splitter 1:4 1 each
Splitter 1:8 4 each
ONT 28 each
Fiber, feeder 2000.0 m
Fiber, distribution 3200.0 m
Fiber, drop 1400.0 m

The same port for NetBox: the OLT, five splitters and 28 ONTs, and a cable for each leg:

>>> from ictdesign.network.pon.schedules import to_netbox
>>> data = to_netbox({"pon 1/1/1": odn})
>>> len(data["devices"]), len(data["cables"]), len(data["front_port_templates"])
(34, 33, 12)
>>> [t["name"] for t in data["cables"][1]["a_terminations"] + data["cables"][1]["b_terminations"]]
['OUT 1', 'IN']
"""

from collections.abc import Hashable, Mapping
from typing import Any

from ...draw.graph import Graph
from ...draw.sheets import Column, Table
from .budget import ont_budgets
from .odn import Odn

__all__ = ["bom", "bom_table", "ont_table", "port_table", "splitter_table", "to_netbox"]

TIERS = ("feeder", "distribution", "drop")


def _tree(odn: Odn) -> tuple[Graph, dict[Hashable, Hashable], dict[Hashable, Mapping]]:
    """The graph, each node's parent and the attributes of the edge from it."""
    g = odn.graph
    nbrs = g.neighbors()
    edges = {}
    for e in g.edges:
        edges[e.u, e.v] = edges[e.v, e.u] = e.attrs
    parent: dict[Hashable, Hashable] = {}
    order: list[Hashable] = [odn.olt]
    seen: set[Hashable] = {odn.olt}
    for n in order:
        for m in sorted(nbrs[n], key=str):
            if m not in seen:
                seen.add(m)
                parent[m] = n
                order.append(m)
    return g, parent, {n: edges[p, n] for n, p in parent.items()}


def _split(attrs: Mapping) -> str:
    return str(attrs.get("split") or attrs.get("label") or "")


def _outputs(attrs: Mapping) -> int:
    if attrs.get("ratios"):
        return len(attrs["ratios"])
    return int(str(attrs.get("split", "1:1")).split(":")[1])


def _tier(g: Graph, parent: Mapping, n: Hashable) -> str:
    if g.nodes[n].get("role") == "ont":
        return "drop"
    return "feeder" if g.nodes[parent[n]].get("role") == "olt" else "distribution"


def splitter_table(odn: Odn, *, text_mm: float = 2.0,
                   title: str = "Splitter schedule") -> Table:  # fmt: skip
    """Each splitter of the port, in the order the plan reaches them: ratio, kind of site,
    site, what feeds it and on which output, its leg's length, and its outputs, used and
    spare.

    Parameters
    ----------
    odn
        The port's ODN.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    g, parent, edge = _tree(odn)
    spare = odn.spare_legs()
    rows = []
    for n in parent:
        a = g.nodes[n]
        if a.get("role") != "splitter":
            continue
        outputs = _outputs(a)
        port = None if g.nodes[parent[n]].get("role") == "olt" else edge[n].get("port")
        rows.append((str(n), _split(a), str(a.get("kind", "")), str(a.get("site", "")),
                     str(parent[n]), "" if port is None else str(port + 1),
                     f"{float(edge[n].get('length_m', 0)):g}", str(outputs),
                     str(outputs - spare.get(n, 0)), str(spare.get(n, 0))))  # fmt: skip
    cols = [Column("Splitter", 18), Column("Split", 14), Column("Kind", 18), Column("Site", 24),
            Column("Fed from", 18), Column("Output", 12, "end"),
            Column("Leg", 14, "end", unit="m"), Column("Outputs", 14, "end"),
            Column("Used", 12, "end"), Column("Spare", 12, "end")]  # fmt: skip
    return Table(title, cols, rows, text_mm, notes=[
        "Outputs are counted from 1 on the splitter that feeds each part."])  # fmt: skip


def ont_table(
    odn: Odn,
    *,
    pon_class: str = "gpon-b-plus",
    text_mm: float = 2.0,
    title: str = "ONT schedule",
    **options: Any,
) -> Table:
    """Each ONT of the port: its kind of site and site, the splitter and output that feed it,
    its drop, its fiber distance from the OLT, its most loss and the lowest power the ONU
    (downstream) and the OLT (upstream) see, and whether its budget passes. ``options`` go to
    ``ont_budgets``.

    Parameters
    ----------
    odn
        The port's ODN.
    pon_class
        The path loss class of ``data/pon.toml``.
    text_mm
        The text height on paper.
    title
        The table's title.
    **options
        Arguments of ``ont_budgets``.

    Returns
    -------
    Table
        The schedule.
    """
    g, parent, edge = _tree(odn)
    budgets = ont_budgets(g, odn.olt, pon_class=pon_class, write=False, **options)
    rows = []
    for n in parent:
        a = g.nodes[n]
        if a.get("role") != "ont":
            continue
        b = budgets[n]
        port = edge[n].get("port")
        rows.append((str(n), str(a.get("kind", "")), str(a.get("site", "")), str(parent[n]),
                     "" if port is None else str(port + 1),
                     f"{float(edge[n].get('length_m', 0)):g}", f"{b.length_m / 1000:.2f}",
                     f"{b.max_loss_db:.2f}", f"{b.downstream.rx_min_dbm:.2f}",
                     f"{b.upstream.rx_min_dbm:.2f}", "yes" if b.passes else "no"))  # fmt: skip
    cols = [Column("ONT", 16), Column("Kind", 16), Column("Site", 22), Column("Splitter", 16),
            Column("Output", 12, "end"), Column("Drop", 12, "end", unit="m"),
            Column("Fiber", 14, "end", unit="km"), Column("Most loss", 16, "end", unit="dB"),
            Column("ONU receives", 18, "end", unit="dBm"),
            Column("OLT receives", 18, "end", unit="dBm"),
            Column("Passes", 12, "middle")]  # fmt: skip
    return Table(title, cols, rows, text_mm, notes=[
        f"Against {pon_class}: the most the path loses, without the cable margin, and the "
        "lowest mean power each receiver sees."])  # fmt: skip


def port_table(
    odns: Mapping[str, Odn],
    *,
    pon_class: str = "gpon-b-plus",
    text_mm: float = 2.0,
    title: str = "OLT port schedule",
    **options: Any,
) -> Table:
    """Each OLT port of ``odns`` (port name to its ODN): its splitters, ONTs, spare splitter
    outputs and the ONT that loses most, with that loss.

    Parameters
    ----------
    odns
        Each OLT port's ODN, by port name.
    pon_class
        The path loss class of ``data/pon.toml``.
    text_mm
        The text height on paper.
    title
        The table's title.
    **options
        Arguments of ``ont_budgets``.

    Returns
    -------
    Table
        The schedule.
    """
    rows = []
    for name, odn in odns.items():
        g = odn.graph
        budgets = ont_budgets(g, odn.olt, pon_class=pon_class, write=False, **options)
        splitters = sum(1 for a in g.nodes.values() if a.get("role") == "splitter")
        worst = max(budgets.values(), key=lambda b: b.max_loss_db, default=None)
        rows.append((name, str(splitters), str(len(budgets)), str(sum(odn.spare_legs().values())),
                     "" if worst is None else str(worst.ont),
                     "" if worst is None else f"{worst.max_loss_db:.2f}"))  # fmt: skip
    cols = [Column("OLT port", 22), Column("Splitters", 16, "end"), Column("ONTs", 12, "end"),
            Column("Spare outputs", 20, "end"), Column("Worst ONT", 18),
            Column("Its loss", 16, "end", unit="dB")]  # fmt: skip
    return Table(title, cols, rows, text_mm)


def bom(odns: Mapping[str, Odn]) -> list[tuple[str, int | float, str]]:
    """The bill of materials of ``odns``: OLT ports, splitters by ratio (taps by their
    ratios), ONTs, and fiber by run (feeder, distribution, drop) in meters.

    Parameters
    ----------
    odns
        Each OLT port's ODN, by port name.

    Returns
    -------
    list[tuple[str, int | float, str]]
        Each item, its quantity and its unit.
    """
    splitters: dict[str, int] = {}
    onts = 0
    fiber = dict.fromkeys(TIERS, 0.0)
    for odn in odns.values():
        g, parent, edge = _tree(odn)
        for n in parent:
            a = g.nodes[n]
            fiber[_tier(g, parent, n)] += float(edge[n].get("length_m", 0.0))
            if a.get("role") == "splitter":
                kind = "Tap" if a.get("ratios") else "Splitter"
                key = f"{kind} {_split(a)}"
                splitters[key] = splitters.get(key, 0) + 1
            elif a.get("role") == "ont":
                onts += 1
    out: list[tuple[str, int | float, str]] = [("OLT PON port", len(odns), "each")]
    out += [(k, splitters[k], "each") for k in sorted(splitters, key=_by_ratio)]
    out.append(("ONT", onts, "each"))
    out += [(f"Fiber, {t}", round(fiber[t], 1), "m") for t in TIERS if fiber[t]]
    return out


def _by_ratio(key: str) -> tuple:
    kind, _, ratio = key.partition(" ")
    try:
        return (kind, int(ratio.split(":")[-1]), ratio)
    except ValueError:
        return (kind, 0, ratio)


def bom_table(odns: Mapping[str, Odn], *, text_mm: float = 2.0,
              title: str = "Bill of materials") -> Table:  # fmt: skip
    """``bom`` as a ``draw.sheets.Table``.

    Parameters
    ----------
    odns
        Each OLT port's ODN, by port name.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The bill of materials.
    """
    rows = [(item, f"{qty:g}", unit) for item, qty, unit in bom(odns)]
    cols = [Column("Item", 48), Column("Quantity", 20, "end"), Column("Unit", 14)]
    return Table(title, cols, rows, text_mm,
                 notes=["Fiber is the plan's leg lengths, without slack."])  # fmt: skip


def to_netbox(odns: Mapping[str, Odn], *, olt: str = "OLT-1",
              site: str = "PON") -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The ports of ``odns`` as NetBox objects, in the order a bulk import creates them: the
    OLT as one device with a PON interface per port (named as the keys of ``odns``), each
    splitter as a device with one rear port and a front port per output mapped to it, each ONT
    as a device with a ``pon0`` interface, and a cable for every leg (planned, single-mode,
    with its length).

    Parameters
    ----------
    odns
        Each OLT port's ODN, by the OLT interface's name.
    olt
        The OLT device's name.
    site
        The NetBox site's name.

    Returns
    -------
    dict[str, list[dict[str, Any]]]
        The objects, by endpoint.
    """
    from ..netbox import slugify

    site_slug = slugify(site)
    types: dict[str, dict] = {"pon-olt": {"model": "PON OLT", "role": "pon-olt"},
                              "pon-ont": {"model": "PON ONT", "role": "pon-ont"}}  # fmt: skip
    out: dict[str, list[dict[str, Any]]] = {
        "manufacturers": [{"name": "Generic", "slug": "generic"}],
        "device_roles": [{"name": "PON OLT", "slug": "pon-olt", "color": "343a40"},
                         {"name": "PON splitter", "slug": "pon-splitter", "color": "1971c2"},
                         {"name": "PON ONT", "slug": "pon-ont", "color": "9e9e9e"}],
        "device_types": [], "interface_templates": [], "rear_port_templates": [],
        "front_port_templates": [], "sites": [{"name": site, "slug": site_slug}],
        "devices": [{"name": olt, "device_type": "pon-olt", "role": "pon-olt",
                     "site": site_slug}],
        "interfaces": [], "cables": [],
    }  # fmt: skip
    out["interface_templates"].append({"device_type": "pon-ont", "name": "pon0",
                                       "type": "gpon"})  # fmt: skip

    def term(kind: str, device: str, name: str) -> list[dict[str, str]]:
        return [{"object_type": f"dcim.{kind}", "device": device, "name": name}]

    for port_name, odn in odns.items():
        out["interfaces"].append({"device": olt, "name": port_name, "type": "gpon"})
        g, parent, edge = _tree(odn)
        for n in parent:
            a = g.nodes[n]
            name = f"{port_name} {n}" if len(odns) > 1 else str(n)
            if a.get("role") == "splitter":
                outputs = _outputs(a)
                slug = f"pon-splitter-{slugify(_split(a).replace(':', '-').replace('/', '-'))}"
                if slug not in types:
                    types[slug] = {"model": f"PON splitter {_split(a)}", "role": "pon-splitter"}
                    out["rear_port_templates"].append(
                        {"device_type": slug, "name": "IN", "type": "sc-apc",
                         "positions": outputs})  # fmt: skip
                    out["front_port_templates"] += [
                        {"device_type": slug, "name": f"OUT {k}", "type": "sc-apc",
                         "rear_ports": [{"position": 1, "rear_port": "IN",
                                         "rear_port_position": k}]}
                        for k in range(1, outputs + 1)]  # fmt: skip
                row: dict[str, Any] = {"name": name, "device_type": slug,
                                       "role": "pon-splitter", "site": site_slug}  # fmt: skip
                b_side = term("rearport", name, "IN")
            else:
                row = {"name": name, "device_type": "pon-ont", "role": "pon-ont",
                       "site": site_slug}  # fmt: skip
                b_side = term("interface", name, "pon0")
            if a.get("site"):
                row["comments"] = f"Site: {a['site']}"
            out["devices"].append(row)
            up = parent[n]
            if g.nodes[up].get("role") == "olt":
                a_side = term("interface", olt, port_name)
            else:
                up_name = f"{port_name} {up}" if len(odns) > 1 else str(up)
                a_side = term("frontport", up_name, f"OUT {int(edge[n].get('port', 0)) + 1}")
            out["cables"].append({"a_terminations": a_side, "b_terminations": b_side,
                                  "type": "smf", "status": "planned",
                                  "length": float(edge[n].get("length_m", 0.0)),
                                  "length_unit": "m"})  # fmt: skip
    out["device_types"] = [{"manufacturer": "generic", "model": t["model"], "slug": slug,
                            "u_height": 0} for slug, t in types.items()]  # fmt: skip
    return out
