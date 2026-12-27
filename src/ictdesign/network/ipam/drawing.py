"""Address plans drawn: a block allocation bar and an address plan table, on one drawing.

The bar is the parent block to scale, left to right from its first address: each subnet a
box, shaded as far as its hosts fill it, and the free blocks left blank, so a reader sees at a
glance how much of the block is spoken for and where the room to grow is. The table lists
every subnet with its VLAN, site, gateway and how full it is.

>>> from ictdesign.network.ipam import Need, allocate
>>> from ictdesign.network.ipam.drawing import address_plan
>>> plan = allocate("10.20.0.0/22", [Need("Staff", hosts=180, vlan=10),
...                                  Need("Voice", hosts=90, vlan=20)])
>>> d = address_plan(plan)
>>> d.title
'Address plan 10.20.0.0/22'
>>> sorted({layer for _, _, layer in d.walk()})
['data', 'data/labels', 'labels', 'notes']

Every subnet box carries its name, network and fill as hover text in SVG and PDF. Sites
(``allocate_sites``) take the hues of ``draw.chart.PALETTE`` in order, one per site.
"""

import math

from ...draw.chart import PALETTE
from ...draw.drawing import INK, MUTED, STANDARD_LAYERS, Drawing, Layer
from ...draw.layout import open_corner
from ...draw.shapes import Group, Line, Rect, Text
from ...draw.sheets import Column, Table
from ...draw.text import text_width
from ...draw.transform import translate
from ...precision import fmt
from .plan import IpamError, Plan, Subnet, parse
from .sites import SitePlan

__all__ = ["FREE", "address_table", "block_bar", "address_plan"]

FREE = "#e9e8e3"  # a free block: the table header's gray, recessive under the subnets
_FONT_MM = 2.2


def _plan(plan: Plan | SitePlan) -> tuple[str, tuple[Subnet, ...], tuple[str, ...]]:
    if isinstance(plan, SitePlan):
        free = [*plan.blocks.free, *(f for p in plan.plans.values() for f in p.free)]
        nets = sorted((parse(f) for f in free), key=lambda n: int(n.network_address))
        return plan.parent, plan.subnets, tuple(str(n) for n in nets)
    return plan.parent, plan.subnets, plan.free


def _colors(subnets: tuple[Subnet, ...]) -> dict[str, str]:
    sites = list(dict.fromkeys(s.site for s in subnets))
    if len(sites) > len(PALETTE):
        raise IpamError(
            f"The plan has {len(sites)} sites and the bar has {len(PALETTE)} hues; draw "
            "each site's plan on its own."
        )
    return {site: PALETTE[i] for i, site in enumerate(sites)}


def _tint(color: str, share: float) -> str:
    """``color`` mixed with white: ``share`` of the color, the rest white."""
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    mix = [round(c * share + 255 * (1 - share)) for c in (r, g, b)]
    return "#" + "".join(f"{c:02x}" for c in mix)


def _count(n: int) -> str:
    """A count as it fits a column: in full up to a billion, else as about a power of two
    (an IPv6 /64 holds about 2^64).

    >>> _count(509), _count(2**64 - 1), _count(2**81)
    ('509', '≈2^64', '≈2^81')
    """
    return str(n) if n < 10**9 else f"≈2^{round(math.log2(n))}"


def address_table(plan: Plan | SitePlan, size: float = _FONT_MM) -> Table:
    """The address plan as a ``draw.sheets.Table``: one row per subnet, in address order,
    with its VLAN, site (when the plan has sites), network, gateway, hosts, capacity and the
    share of it the hosts take.

    Parameters
    ----------
    plan
        The address plan.
    size
        The text height, in mm.

    Returns
    -------
    Table
        One row per subnet.
    """
    parent, subnets, _ = _plan(plan)
    sited = any(s.site for s in subnets)
    cols = [Column("Subnet", 30), Column("VLAN", 12, "end")]
    cols += [Column("Site", 22)] if sited else []
    cols += [Column("Network", 36), Column("Gateway", 30), Column("Hosts", 14, "end"),
             Column("Capacity", 18, "end"), Column("Used", 14, "end")]  # fmt: skip
    rows = []
    for s in subnets:
        row = [s.name, "" if s.vlan is None else str(s.vlan)]
        row += [s.site] if sited else []
        row += [s.network, s.gateway or "-", str(s.hosts), _count(s.capacity),
                fmt(s.utilization_pct, 'utilization_pct', places=0)]  # fmt: skip
        rows.append(tuple(row))
    return Table(f"Subnets of {parent}", cols, rows, size)


def block_bar(
    plan: Plan | SitePlan, x: float = 0.0, y: float = 0.0, *, width_mm: float = 180.0,
    height_mm: float = 10.0, font_mm: float = _FONT_MM,
) -> list:  # fmt: skip
    """The parent block as a bar ``width_mm`` long, its top-left at (x, y): a box per
    subnet, shaded as far as its hosts fill it, its name above where it fits, and the free
    blocks blank. The first and last addresses of the block are written under its ends, and
    a ``SitePlan``'s site blocks are bracketed between them, in each site's hue.

    Parameters
    ----------
    plan
        The address plan.
    x
        The bar's left edge, in mm.
    y
        The bar's top edge, in mm.
    width_mm
        The bar's length.
    height_mm
        The bar's height.
    font_mm
        The text height.

    Returns
    -------
    list
        The bar's shapes.
    """
    parent, subnets, free = _plan(plan)
    root = parse(parent)
    start, total = int(root.network_address), root.num_addresses
    colors = _colors(subnets)

    def span(net) -> tuple[float, float]:
        n = parse(net) if isinstance(net, str) else net
        return (x + width_mm * (int(n.network_address) - start) / total,
                width_mm * n.num_addresses / total)  # fmt: skip

    out: list = []
    for f in free:
        fx, fw = span(f)
        out.append(Rect(fx, y, fw, height_mm, fill=FREE, layer="data", title=f"Free: {f}"))
    for s in subnets:
        net = parse(s.network)
        sx, sw = span(net)
        color = colors[s.site]
        hover = f"{s.name}: {s.network}, {s.hosts} of {s.capacity} hosts"
        out.append(Rect(sx, y, sw, height_mm, fill=_tint(color, 0.35), layer="data",
                        title=hover))  # fmt: skip
        used = min(s.hosts + s.reserved, net.num_addresses) / net.num_addresses
        if used:
            out.append(Rect(sx, y, sw * used, height_mm, fill=color, layer="data",
                            title=hover))  # fmt: skip
        # A white edge, so neighbors stay apart however full they are.
        out.append(Rect(sx, y, sw, height_mm, stroke="#ffffff", width=0.3, layer="data"))
        if text_width(s.name, font_mm * 0.9) + 1.0 <= sw:
            out.append(Text(sx + sw / 2, y - font_mm * 0.8, s.name, font_mm * 0.9, color=INK,
                            layer="data/labels"))  # fmt: skip
    out.append(Rect(x, y, width_mm, height_mm, stroke=INK, width=0.25, layer="data"))
    below = y + height_mm + font_mm * 1.1
    if isinstance(plan, SitePlan):  # each site's block, bracketed under the bar
        top = y + height_mm + font_mm * 0.5
        for b in plan.blocks.subnets:
            bx, bw = span(b.network)
            color = colors.get(b.name, INK)
            out.append(Line(bx + 0.2, top, bx + bw - 0.2, top, stroke=color, width=0.5,
                            layer="data", title=f"{b.name}: {b.network}"))  # fmt: skip
            label = f"{b.name} {b.network}"
            if text_width(label, font_mm * 0.85) + 1.0 > bw:
                label = b.name
            if text_width(label, font_mm * 0.85) + 1.0 <= bw:
                out.append(Text(bx + bw / 2, top + font_mm * 1.0, label, font_mm * 0.85,
                                color=INK, layer="data/labels"))  # fmt: skip
        below = top + font_mm * 2.6
    last = root.network_address + (total - 1)
    out += [Text(x, below, str(root.network_address), font_mm * 0.85, color=MUTED,
                 anchor="start", layer="data/labels"),
            Text(x + width_mm, below, str(last), font_mm * 0.85, color=MUTED, anchor="end",
                 layer="data/labels")]  # fmt: skip
    return out


def _legend(colors: dict[str, str], font_mm: float) -> tuple[list, float, float]:
    """The key: each site's hue (or one for the subnets), then hosts and free; its shapes
    at the origin, and its width and height."""
    sw, row = font_mm * 1.6, font_mm * 1.6
    entries: list[tuple[str, str | None, str]] = [
        (_tint(c, 0.35), c, f"Subnet at {site}" if site else "Subnet") for site, c in colors.items()
    ]
    first = next(iter(colors.values()), PALETTE[0])
    used = "Hosts and router addresses" + (" (the darker hue)" if len(colors) > 1 else "")
    entries += [(first, None, used), (FREE, None, "Free")]
    out: list = []
    for i, (fill, stroke, label) in enumerate(entries):
        ty = i * row
        out.append(Rect(0, ty, sw, font_mm, fill=fill, stroke=stroke, width=0.18,
                        layer="labels"))  # fmt: skip
        out.append(Text(sw + font_mm * 0.6, ty + font_mm / 2, label, font_mm, color=INK,
                        anchor="start", layer="labels"))  # fmt: skip
    width = sw + font_mm * 0.6 + max(text_width(e[2], font_mm) for e in entries)
    return out, width, len(entries) * row


def address_plan(plan: Plan | SitePlan, *, width_mm: float = 180.0, title: str = "") -> Drawing:
    """The plan on one drawing: a title, the block allocation bar, the address plan table
    under it, and a key in the open corner beside the table.

    Parameters
    ----------
    plan
        The address plan.
    width_mm
        The drawing's width.
    title
        The title; the plan's name by default.

    Returns
    -------
    Drawing
        The plan's drawing.
    """
    parent, subnets, _ = _plan(plan)
    title = title or f"Address plan {parent}"
    f = _FONT_MM
    table = address_table(plan)
    width_mm = max(width_mm, table.width)
    d = Drawing(title=title, desc=f"An address plan of {len(subnets)} subnets in {parent}.",
                layers={"data": Layer(3, label="Address blocks"),
                        "data/labels": Layer(3, label="Block labels"),
                        "labels": STANDARD_LAYERS["labels"],
                        "notes": STANDARD_LAYERS["notes"]})  # fmt: skip
    root = parse(parent)
    used = sum(parse(s.network).num_addresses for s in subnets)
    d.add(Text(0, f * 0.7, title, f * 1.4, color=INK, anchor="start", layer="labels"),
          Text(0, f * 2.6, f"{len(subnets)} subnets use "
                           f"{fmt(100 * used / root.num_addresses, 'share_pct')}"
               f" of the block's {root.num_addresses:,} addresses.", f, color=MUTED,
               anchor="start", layer="labels"))  # fmt: skip
    bar_y = f * 6.0
    d.add(*block_bar(plan, 0, bar_y, width_mm=width_mm, font_mm=f))
    table_y = bar_y + 10.0 + f * (6.5 if isinstance(plan, SitePlan) else 4.0)
    d.add(*table.draw(0, table_y))
    gap = 6.0
    key, kw, kh = _legend(_colors(subnets), f)
    bottom = table_y + table.height()
    d.view = (-gap, -gap, max(width_mm, table.width + gap + kw) + 2 * gap,
              max(bottom, table_y + kh) + 2 * gap)  # fmt: skip
    spot = open_corner(d, kw, kh, gap=gap) or (table.width + gap, table_y)
    d.add(Group(tuple(key), transform=translate(*spot), layer="labels"))
    return d
