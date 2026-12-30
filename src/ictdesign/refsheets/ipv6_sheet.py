"""Reference sheet: IPv6 addressing, from ``network.subnet`` and ``data/ipv6_special.toml``.

A worked address split into its routing prefix, subnet ID and interface ID, the rules that
shorten an address (RFC 5952), how many /64 subnets each common prefix holds, and the blocks
and scopes a building or campus network meets. Every count and form is computed with
``network.subnet.calculate``.
"""

from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..network.subnet import calculate, ipv6_ranges
from .blocks import GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
EXAMPLE = "2001:db8:acad:10::42/64"
#: The three parts of a /64 from a /48 site, by bit count, with their colors.
PARTS = (("Routing prefix", 48, "#1f5fa8"), ("Subnet ID", 16, "#6cbf3c"),
         ("Interface ID", 64, "#d2691e"))  # fmt: skip
_SHORTEN = ("2001:0db8:0000:0000:0000:ff00:0042:8329", "2001:0db8:0000:0001:0000:0000:0000:0001",
           "fe80:0000:0000:0000:0000:0000:0000:0001", "0000:0000:0000:0000:0000:0000:0000:0001",
           "fd12:3456:789a:0001:0000:0000:0000:0000")  # fmt: skip
PREFIXES = ((32, "An ISP's or a large enterprise's allocation"), (48, "A site or campus"),
            (56, "A building, or a small site"), (60, "A home or a small office"),
            (64, "One LAN or VLAN (SLAAC needs it)"), (127, "A point-to-point link"),
            (128, "One host or loopback"))  # fmt: skip
_HEXTET_W_MM = 22.0
_HEXTET_H_MM = 9.0


def hextets(query: str = EXAMPLE) -> list[str]:
    """The address's eight 16-bit groups, written in full.

    >>> hextets()
    ['2001', '0db8', 'acad', '0010', '0000', '0000', '0000', '0042']
    """
    r = calculate(query)
    assert r.exploded is not None
    return r.exploded.split(":")


def anatomy() -> Drawing:
    """The worked address: its eight groups as boxes, colored by the part each belongs to,
    with a bracket and bit count over each part."""
    sz = FONT_MM
    r = calculate(EXAMPLE)
    out: list = [Text(0, sz * 0.8, f"WORKED EXAMPLE: {EXAMPLE}", sz * 1.25, color=INK,
                      anchor="start", valign="baseline")]  # fmt: skip
    top = sz * 5.2
    groups = hextets()
    x = 0.0
    start = 0
    for name, bits, color in PARTS:
        n = bits // 16
        x0 = start * (_HEXTET_W_MM + 1)
        x1 = (start + n) * (_HEXTET_W_MM + 1) - 1
        y = top - sz * 1.2
        out.append(Text((x0 + x1) / 2, y - sz * 0.5, f"{name}, {bits} bits", sz * 0.9,
                        color=color, valign="baseline"))  # fmt: skip
        out.append(Line(x0, y, x1, y, stroke=color, width=0.35))
        for xe in (x0, x1):
            out.append(Line(xe, y, xe, y + sz * 0.6, stroke=color, width=0.35))
        for i in range(start, start + n):
            x = i * (_HEXTET_W_MM + 1)
            out.append(Rect(x, top, _HEXTET_W_MM, _HEXTET_H_MM, fill="#ffffff", stroke=color,
                            width=0.5))  # fmt: skip
            out.append(Text(x + _HEXTET_W_MM / 2, top + _HEXTET_H_MM / 2, groups[i], sz,
                            color=color))  # fmt: skip
            out.append(Text(x + _HEXTET_W_MM / 2, top + _HEXTET_H_MM + sz * 1.2,
                            f"{i * 16}–{i * 16 + 15}", sz * 0.75, color=MUTED))  # fmt: skip
        start += n
    width = 8 * (_HEXTET_W_MM + 1) - 1
    y = top + _HEXTET_H_MM + sz * 3.2
    lines = (
        f"Written short: {r.compressed}/{r.prefixlen}. Network {r.network}, "
        f"{r.total_addresses:,} addresses.",
        "Bit positions under each group. Four hex digits make a 16-bit group; one digit, a "
        "nibble, is 4 bits.",
        f"Reverse zone: {r.reverse_zone}",
    )
    for line in lines:
        out.append(Text(0, y, line, sz * 0.9, color=MUTED, anchor="start", valign="baseline"))
        y += sz * 1.4
    width = max(width, *(text_width(s, sz * 0.9) for s in lines))
    d = Drawing(view=(0, 0, width, y - sz * 0.8), units="mm", stroke=0.25, font=sz,
                title=f"Worked example: {EXAMPLE}")  # fmt: skip
    d.add(*out)
    return d


def shorten_rows() -> list[tuple[str, str]]:
    """Each full address and its shortest form (RFC 5952: no leading zeros, the longest run of
    zero groups as ::, lower case).

    >>> shorten_rows()[1]
    ('2001:0db8:0000:0001:0000:0000:0000:0001', '2001:db8:0:1::1')
    >>> shorten_rows()[3][1]
    '::1'
    """
    out = []
    for full in _SHORTEN:
        r = calculate(full)
        assert r.compressed is not None
        out.append((full, r.compressed))
    return out


def prefix_rows() -> list[tuple[str, str, str, str]]:
    """Each common prefix, its use, how many /64 subnets it holds and its addresses.

    >>> prefix_rows()[1]
    ('/48', 'A site or campus', '65,536', '2^80')
    >>> prefix_rows()[-2][2:]
    ('—', '2')
    """
    out = []
    for n, use in PREFIXES:
        r = calculate(f"2001:db8::/{n}")
        lans = f"{2 ** (64 - n):,}" if n <= 64 else "—"
        total = r.total_addresses
        addrs = f"{total:,}" if total < 2**20 else f"2^{total.bit_length() - 1}"
        out.append((f"/{n}", use, lans, addrs))
    return out


def _ranges_rows() -> list[tuple[str, str, str]]:
    """The blocks and scopes, as the data file gives them."""
    return [(r.prefix, r.use, r.source) for r in ipv6_ranges()]


def _ipv6_drawing() -> Drawing:
    """The worked address on top, the short forms and prefixes side by side, the blocks under
    them and how to read it at the foot."""
    short = Table("Writing an address short", [Column("In full", 92), Column("Short", 46)],
                  shorten_rows(), size=FONT_MM)  # fmt: skip
    pre = Table("Prefix sizes", [Column("Prefix", 16, "middle"), Column("Typical use", 66),
                                 Column("LANs (/64)", 32, "end"), Column("Addresses", 24, "end")],
                prefix_rows(), size=FONT_MM)  # fmt: skip
    blocks = Table("Blocks and scopes", [Column("Block", 44), Column("Use", 84),
                                         Column("Set aside by", 68)],
                   _ranges_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Drop the leading zeros in each group and write the longest run of all-zero groups "
        "as :: (once only; the first run where two tie). Every LAN gets a /64, whatever its "
        "size: the interface ID is 64 bits, and SLAAC and most host stacks expect it. Plan by "
        "nibbles (/48, /52, /56, /60, /64) so prefixes line up with hex digits and reverse "
        "DNS. There is no broadcast: a host reaches its neighbors by multicast, and every "
        "interface has a link-local fe80:: address beside its global one.",
        max(blocks.width, short.width + GAP_MM + pre.width),
        FONT_MM,
        heading="How to read it",
    )
    return compose([[drawing(anatomy())], [table(short), table(pre)],
                    [column([table(blocks), how], GAP_MM)]], "IPv6 addressing")  # fmt: skip


def prefix_table() -> DataTable:
    """The prefix sizes as data."""
    rows: tuple[Row, ...] = tuple(
        {"id": f"slash-{n}", "prefix": f"/{n}", "use": use,
         "lans": 2 ** (64 - n) if n <= 64 else None,
         "source": "RFC 4291; RFC 6177 (/48 to /64 site assignments); RFC 6164 (/127 links)"}
        for n, use in PREFIXES)  # fmt: skip
    return DataTable("prefixes", "IPv6 prefix sizes", "prefix",
                     (Field("prefix", "Prefix"), Field("use", "Typical use"),
                      Field("lans", "/64 subnets inside")), rows)  # fmt: skip


def _id(prefix: str) -> str:
    """An item id for a block: hex digits and the prefix length, dashes between.

    >>> _id("::1/128"), _id("fe80::/10")
    ('zero-1-128', 'fe80-10')
    """
    addr, n = prefix.split("/")
    parts = [p for p in addr.split(":") if p] or ["zero"]
    if addr.startswith("::"):
        parts = ["zero", *[p for p in parts if p != "zero"]]
    return "-".join([*parts, n])


def _ranges_data() -> DataTable:
    """The blocks as data."""
    rows: tuple[Row, ...] = tuple(
        {"id": _id(r.prefix), "block": r.prefix, "use": r.use, "source": r.source}
        for r in ipv6_ranges())  # fmt: skip
    return DataTable("blocks", "IPv6 blocks and scopes", "block",
                     (Field("block", "Block"), Field("use", "Use")), rows)  # fmt: skip


def ipv6_addressing() -> ReferenceSheet:
    """IPv6 addressing on one page.

    >>> s = ipv6_addressing()
    >>> s.slug, s.category
    ('ipv6-addressing', 'Networking')
    """
    alt = (
        f"Worked example {EXAMPLE}: groups "
        + ", ".join(hextets())
        + "; "
        + "; ".join(f"{n} {b} bits" for n, b, _ in PARTS)
        + ". Short forms: "
        + "; ".join(f"{a} is {b}" for a, b in shorten_rows())
        + ". Prefix sizes: "
        + "; ".join(", ".join(r) for r in prefix_rows())
        + ". Blocks: "
        + "; ".join(f"{a} {b}" for a, b, _ in _ranges_rows())
        + "."
    )
    return ReferenceSheet(
        slug="ipv6-addressing",
        title="IPv6 addressing: the parts of an address, short forms, prefixes and blocks",
        lede=(
            "A 128-bit address in eight groups: a routing prefix, a subnet ID and a 64-bit "
            "interface ID, how to write it short, how many LANs each prefix holds, and the "
            "blocks a plan must know."
        ),
        body=_ipv6_drawing(),
        alt=alt,
        notes=(
            "Addresses in 2001:db8::/32 are for documentation only. Prefix uses are common "
            "practice, not rules: an ISP or registry sets the size of a site's assignment.",
        ),
        sources=(
            "RFC 4291 (IPv6 addressing architecture)",
            "RFC 5952 (text representation)",
            "RFC 7421 (/64 boundary)",
            "RFC 6177 (end site assignments)",
            "RFC 6164 (/127 links)",
            "IANA IPv6 Special-Purpose Address Registry",
        ),
        formats=("letter-portrait", "a4-portrait"),
        data=(prefix_table(), _ranges_data()),
        category="Networking",
        revision=3,  # r3: IBM Plex and the new logo
    )
