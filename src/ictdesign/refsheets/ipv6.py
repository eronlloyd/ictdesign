"""Reference sheet: an IPv6 addressing plan at a glance, from ``network.ipam``,
``network.subnet`` and ``data/ipv6_special.toml``.

A worked address split into its site prefix, subnet ID and interface ID, a site's plan as
``network.ipam.allocate`` lays it out (a /64 for each VLAN, a /127 for each router link, a
/128 loopback), the prefix lengths a plan hands out with how many LANs each holds, and the
special-purpose blocks a plan must not hand out. Every prefix, count and address on it is
computed by the library.
"""

import ipaddress
import re

from ..draw import Drawing, Line, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..network.ipam import Need, allocate
from ..network.subnet import special_ranges
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

SITE = "2001:db8:20::/48"
EXAMPLE = "2001:db8:20:a::1"
NEEDS = (
    Need("Staff", hosts=400, vlan=10),
    Need("Voice", hosts=250, vlan=20),
    Need("Guest", hosts=600, vlan=30),
    Need("Core link", hosts=2, reserved=0, prefixlen=127),
    Need("Loopback", hosts=1, reserved=0, prefixlen=128),
)
SITE_COLOR = "#1f5fa8"  # the site prefix
SUBNET_COLOR = "#d2691e"  # the subnet ID
HOST_COLOR = "#2f7d32"  # the interface ID
FONT_MM = 3.6
GAP_MM = 10.0


def prefixes() -> list[dict]:
    """The prefix lengths a plan hands out, from ``data/ipv6_special.toml``."""
    from ..data import rows

    return rows("ipv6_special", "prefix")


def _count(n: int) -> str:
    """A count, written in full up to a million and as a power of two above.

    >>> _count(256), _count(2**20), _count(1)
    ('256', '2^20', '1')
    """
    return f"{n:,}" if n <= 1_000_000 else f"2^{n.bit_length() - 1}"


def prefix_rows() -> list[tuple[str, str, str, str]]:
    """Each prefix length: the prefix, its /64 LANs, its addresses and its typical use.

    >>> prefix_rows()[0][:3], prefix_rows()[4][:3], prefix_rows()[-2][:3]
    (('/48', '65,536', '2^80'), ('/64', '1', '2^64'), ('/127', '', '2'))
    """
    out = []
    for r in prefixes():
        n = int(r["prefixlen"])
        lans = _count(2 ** (64 - n)) if n <= 64 else ""
        out.append((f"/{n}", lans, _count(2 ** (128 - n)), r["use"]))
    return out


def site_plan():
    """The site's plan: ``NEEDS`` laid out in ``SITE`` by ``network.ipam.allocate``.

    >>> [(s.name, s.network) for s in site_plan().subnets][:2]
    [('Staff', '2001:db8:20::/64'), ('Voice', '2001:db8:20:1::/64')]
    """
    return allocate(SITE, list(NEEDS))


def example_parts(address: str = EXAMPLE, site_bits: int = 48) -> tuple[str, str, str]:
    """``address`` written in full, as its site prefix, subnet ID and interface ID.

    >>> example_parts()
    ('2001:0db8:0020', '000a', '0000:0000:0000:0001')
    """
    groups = ipaddress.IPv6Address(address).exploded.split(":")
    site = site_bits // 16
    return ":".join(groups[:site]), ":".join(groups[site:4]), ":".join(groups[4:])


def example_drawing(address: str = EXAMPLE) -> Drawing:
    """The worked address in full, colored by part under a bracket for each, with its short
    form and what each part numbers.

    Parameters
    ----------
    address
        An address in the site's block.

    Returns
    -------
    Drawing
        The worked example.
    """
    sz = FONT_MM
    site, subnet, host = example_parts(address)
    title = f"WORKED EXAMPLE: {address} IN THE SITE {SITE}"
    out: list = [Text(0, sz * 0.8, title, sz * 1.25, color=INK, anchor="start", valign="baseline")]
    parts = ((site + ":", site, "48-bit site prefix", SITE_COLOR),
             (subnet + ":", subnet, "16-bit subnet ID", SUBNET_COLOR),
             (host, host, "64-bit interface ID", HOST_COLOR))  # fmt: skip
    y_label, y_text = sz * 3.4, sz * 6.0
    y_below = y_text + sz * 1.0  # the short subnet ID's bracket goes under the address
    x = 0.0
    for shown, core, label, color in parts:
        w_core = text_width(core, sz * 1.1)
        below = core == subnet
        yb = y_below if below else y_label + sz * 0.6
        tick = sz * -0.5 if below else sz * 0.5
        out.append(Text(x + w_core / 2, yb + sz * 1.7 if below else y_label, label, sz * 0.85,
                        color=color, valign="baseline"))  # fmt: skip
        out.append(Line(x, yb, x + w_core, yb, stroke=color, width=0.35))
        for xe in (x, x + w_core):
            out.append(Line(xe, yb, xe, yb + tick, stroke=color, width=0.35))
        out.append(Text(x, y_text, shown, sz * 1.1, color=color, anchor="start",
                        valign="baseline"))  # fmt: skip
        x += text_width(shown, sz * 1.1)
    width = x
    lines = (
        f"Short form {ipaddress.IPv6Address(address).compressed}: leading zeros dropped, the "
        "longest run of zero groups written :: (RFC 5952).",
        "The subnet ID numbers the site's 65,536 LANs; the interface ID numbers hosts on one "
        "LAN, which is why a LAN stays a /64.",
    )
    y = y_below + sz * 3.6
    for line in lines:
        out.append(Text(0, y, line, sz * 0.9, color=MUTED, anchor="start", valign="baseline"))
        width = max(width, text_width(line, sz * 0.9))
        y += sz * 1.4
    width = max(width, text_width(title, sz * 1.25))
    d = Drawing(view=(0, 0, width, y - sz * 0.8), units="mm", stroke=0.25, font=sz,
                title=f"Worked example: {address}")  # fmt: skip
    d.add(*out)
    return d


def plan_table() -> Table:
    """The site's plan as a table: each subnet's name, VLAN, network and gateway."""
    rows = [(s.name, "" if s.vlan is None else str(s.vlan), s.network, s.gateway or "none")
            for s in site_plan().subnets]  # fmt: skip
    return Table("A site's /48, planned by the library",
                 [Column("Subnet", 34), Column("VLAN", 15, "middle"), Column("Network", 70),
                  Column("Gateway", 56)], rows, size=FONT_MM)  # fmt: skip


def _prefix_table() -> Table:
    return Table("Prefix lengths a plan hands out",
                 [Column("Prefix", 16, "middle"), Column("/64 LANs", 24, "end"),
                  Column("Addresses", 25, "end"), Column("Given to", 110)],
                 prefix_rows(), size=FONT_MM)  # fmt: skip


def special_table() -> Table:
    """The IPv6 special-purpose blocks as a table: block, use and the RFC that sets it aside."""
    return Table("Special-purpose blocks",
                 [Column("Block", 40), Column("Use", 80), Column("Set aside by", 55)],
                 [(s.prefix, s.use, s.source) for s in special_ranges(6)],
                 size=FONT_MM)  # fmt: skip


def ipv6_drawing() -> Drawing:
    """The worked example on top, then the site's plan, the prefix lengths and the special
    blocks, each placed from its measured height."""
    ex = example_drawing()
    parts = [plan_table(), _prefix_table(), special_table()]
    width = max(ex.view[2], *(t.width for t in parts))
    y = ex.view[3] + GAP_MM
    placed = []
    for t in parts:
        placed.append((t, y))
        y += t.height() + GAP_MM
    d = Drawing(view=(0, 0, width, y - GAP_MM), units="mm", stroke=0.25, font=FONT_MM,
                title="IPv6 addressing plan at a glance")  # fmt: skip
    d.add(*ex.items)
    for t, ty in placed:
        d.add(*t.draw(0, ty))
    return d


def prefix_data() -> DataTable:
    """The prefix lengths as data."""
    rows: list[Row] = []
    for r in prefixes():
        n = int(r["prefixlen"])
        rows.append({"id": f"prefix-{n}", "prefix": f"/{n}",
                     "lans": 2 ** (64 - n) if n <= 64 else None, "addresses": 2 ** (128 - n),
                     "use": r["use"], "source": r["source"]})  # fmt: skip
    return DataTable("prefixes", "Prefix lengths", "prefix",
                     (Field("prefix", "Prefix"), Field("lans", "/64 LANs"),
                      Field("addresses", "Addresses"), Field("use", "Given to")),
                     tuple(rows))  # fmt: skip


def plan_data() -> DataTable:
    """The worked site plan as data."""
    rows: list[Row] = [
        {"id": "subnet-" + s.name.lower().replace(" ", "-"), "name": s.name, "vlan": s.vlan,
         "network": s.network, "gateway": s.gateway,
         "source": "network.ipam.allocate; RFC 7421 (/64 LANs), RFC 6164 (/127 links)"}
        for s in site_plan().subnets
    ]  # fmt: skip
    return DataTable("plan", "A site's plan", "name",
                     (Field("name", "Subnet"), Field("vlan", "VLAN"),
                      Field("network", "Network"), Field("gateway", "Gateway")),
                     tuple(rows))  # fmt: skip


def special_data() -> DataTable:
    """The IPv6 special-purpose blocks as data."""
    rows: list[Row] = [
        {"id": "block-" + "-".join(re.findall(r"[0-9a-f]+", s.prefix)) or "block-0",
         "prefix": s.prefix, "use": s.use, "source": s.source}
        for s in special_ranges(6)
    ]  # fmt: skip
    return DataTable("blocks", "Special-purpose blocks", "prefix",
                     (Field("prefix", "Block"), Field("use", "Use")), tuple(rows))  # fmt: skip


def ipv6_addressing_plan() -> ReferenceSheet:
    """A site's IPv6 plan: a /48 split into /64 LANs, /127 links and /128 loopbacks, the prefix
    lengths and the special blocks, all from ``network.ipam`` and ``network.subnet``.

    >>> s = ipv6_addressing_plan()
    >>> s.title
    'IPv6 addressing plan at a glance'
    >>> s.item("prefix-48")[1]["lans"]
    65536
    """
    plan = site_plan()
    alt = (
        f"Worked example {EXAMPLE} written in full as {':'.join(example_parts())}: the 48-bit "
        f"site prefix {example_parts()[0]}, the 16-bit subnet ID {example_parts()[1]} and the "
        f"64-bit interface ID {example_parts()[2]}. A site's plan in {SITE}: "
        + "; ".join(f"{s.name}{f' VLAN {s.vlan}' if s.vlan is not None else ''} {s.network}"
                    f"{f' gateway {s.gateway}' if s.gateway else ''}" for s in plan.subnets)
        + ". Prefix lengths: "
        + "; ".join(f"{p} {u}{f', {lans} /64 LANs' if lans else ''}"
                    for p, lans, _, u in prefix_rows())
        + ". Special-purpose blocks: "
        + "; ".join(f"{s.prefix} {s.use} ({s.source})" for s in special_ranges(6))
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="ipv6-addressing-plan",
        title="IPv6 addressing plan at a glance",
        lede=(
            "A site's /48 holds 65,536 LANs of a /64 each. Give every VLAN a /64 however few "
            "hosts it has, a router link a /127 and a loopback a /128, and plan on nibble "
            "boundaries so the reverse DNS delegates cleanly."
        ),
        body=ipv6_drawing(),
        alt=alt,
        notes=(
            "There is no broadcast in IPv6 and no network address to give up, so every "
            "address of a /64 can be a host. A host's interface ID comes from SLAAC, DHCPv6 or "
            "is set by hand.",
            "2001:db8::/32 and 3fff::/20 are for documentation: use your own prefix in a plan.",
        ),
        sources=(
            "RFC 4291 (IPv6 addressing architecture)",
            "RFC 5952 (writing IPv6 addresses)",
            *dict.fromkeys(r["source"] for r in prefixes()),
            *dict.fromkeys(s.source for s in special_ranges(6)),
        ),
        formats=("letter-portrait", "a4-portrait"),
        data=(plan_data(), prefix_data(), special_data()),
        category="Networking",
    )
