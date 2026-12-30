"""Reference sheet: IPv4 subnetting, from ``network.subnet`` and ``data/ipv4_special.toml``.

A worked address in binary, split into its network and host bits, above a table of every
prefix length from /8 to /32 and the special-purpose blocks a plan must not hand out. Every
mask, count and address on it is computed by ``network.subnet.calculate``.
"""

from ..draw import Drawing, Line, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..network.subnet import SubnetResult, calculate, special_ranges
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

EXAMPLE = "192.168.10.77/26"
PREFIXES = tuple(range(8, 33))
_NET_COLOR = "#1f5fa8"  # network bits
_HOST_COLOR = "#d2691e"  # host bits
FONT_MM = 3.6
GAP_MM = 10.0


def prefix(n: int) -> SubnetResult:
    """The subnet of prefix length ``n``, as ``calculate`` gives it for 10.0.0.0/n.

    Parameters
    ----------
    n
        The prefix length.

    Returns
    -------
    SubnetResult
        The subnet.
    """
    return calculate(f"10.0.0.0/{n}")


def _count(n: int) -> str:
    return f"{n:,}"


def prefix_rows() -> list[tuple[str, str, str, str, str]]:
    """Each prefix length's mask, wildcard, addresses and usable hosts.

    >>> prefix_rows()[-8]
    ('/25', '255.255.255.128', '0.0.0.127', '128', '126')
    >>> prefix_rows()[-2][3:], prefix_rows()[-1][3:]
    (('2', '2'), ('1', '1'))
    """
    out = []
    for n in PREFIXES:
        r = prefix(n)
        out.append((f"/{n}", r.netmask, r.hostmask, _count(r.total_addresses),
                    _count(r.usable_hosts)))  # fmt: skip
    return out


def _bits_at(bits: int) -> int:
    """Where host bits start in a dotted binary address after ``bits`` network bits: the
    digits before it and the dots between them.

    >>> _bits_at(26), _bits_at(24), _bits_at(0)
    (29, 26, 0)
    """
    return bits + (bits - 1) // 8 if bits else 0


def binary_rows(query: str = EXAMPLE) -> list[tuple[str, str, str]]:
    """The worked example's address, mask, network and broadcast: a label, the dotted decimal
    and the dotted binary.

    Parameters
    ----------
    query
        The address and prefix.

    Returns
    -------
    list[tuple[str, str, str]]
        (label, dotted decimal, dotted binary) for each row.

    Examples
    --------
    >>> for row in binary_rows():
    ...     print(*row, sep="  ")
    Address  192.168.10.77  11000000.10101000.00001010.01001101
    Mask /26  255.255.255.192  11111111.11111111.11111111.11000000
    Network  192.168.10.64  11000000.10101000.00001010.01000000
    Broadcast  192.168.10.127  11000000.10101000.00001010.01111111
    """
    r = calculate(query)
    net = calculate(r.network)
    bcast = calculate(r.broadcast or "")
    return [
        ("Address", r.address, r.address_binary or ""),
        (f"Mask /{r.prefixlen}", r.netmask, r.netmask_binary or ""),
        ("Network", net.address, net.address_binary or ""),
        ("Broadcast", bcast.address, bcast.address_binary or ""),
    ]


def example_drawing(query: str = EXAMPLE) -> Drawing:
    """The worked example: each row's binary in network and host colors, under a bracket for
    each kind of bit, then the hosts it leaves. Placed from measured text widths.

    Parameters
    ----------
    query
        The address and prefix.

    Returns
    -------
    Drawing
        The worked example.
    """
    r = calculate(query)
    sz = FONT_MM
    rows = binary_rows(query)
    label_w = max(text_width(a, sz) for a, _, _ in rows) + 4.0
    dec_w = max(text_width(b, sz) for _, b, _ in rows) + 6.0
    bin_w = max(text_width(c, sz) for _, _, c in rows)
    x_dec, x_bin = label_w, label_w + dec_w
    title = f"WORKED EXAMPLE: {query}"
    out: list = [Text(0, sz * 0.8, title, sz * 1.25, color=INK, anchor="start", valign="baseline")]
    y = sz * 3.4  # the bracket's labels
    cut = _bits_at(r.prefixlen)
    net_w = text_width(rows[0][2][:cut], sz)
    host_x = x_bin + text_width(rows[0][2][:cut] + "." * rows[0][2][cut:].startswith("."), sz)
    for x0, x1, label, color in ((x_bin, x_bin + net_w, f"{r.prefixlen} network bits", _NET_COLOR),
                                 (host_x, x_bin + bin_w, f"{32 - r.prefixlen} host bits",
                                  _HOST_COLOR)):  # fmt: skip
        out.append(Text((x0 + x1) / 2, y, label, sz * 0.85, color=color, valign="baseline"))
        out.append(Line(x0, y + sz * 0.6, x1, y + sz * 0.6, stroke=color, width=0.35))
        for x in (x0, x1):
            out.append(Line(x, y + sz * 0.6, x, y + sz * 1.1, stroke=color, width=0.35))
    y += sz * 2.6
    for label, dec, binary in rows:
        out += [
            Text(0, y, label, sz, color=INK, anchor="start", valign="baseline"),
            Text(x_dec, y, dec, sz, color=INK, anchor="start", valign="baseline"),
            Text(x_bin, y, binary[:cut], sz, color=_NET_COLOR, anchor="start", valign="baseline"),
            Text(x_bin + text_width(binary[:cut], sz), y, binary[cut:], sz, color=_HOST_COLOR,
                 anchor="start", valign="baseline"),
        ]  # fmt: skip
        y += sz * 1.6
    y += sz * 0.6
    lines = (
        f"Hosts {r.first_host} to {r.last_host}: {r.usable_hosts} usable of "
        f"{r.total_addresses} addresses (network and broadcast are not hosts).",
        f"Wildcard (host mask) {r.hostmask}. Network = address AND mask; "
        "broadcast = network with every host bit set.",
    )
    for line in lines:
        out.append(Text(0, y, line, sz * 0.9, color=MUTED, anchor="start", valign="baseline"))
        y += sz * 1.4
    width = max(x_bin + bin_w, max(text_width(s, sz * 0.9) for s in lines),
                text_width(title, sz * 1.25))  # fmt: skip
    d = Drawing(view=(0, 0, width, y - sz * 0.8), units="mm", stroke=0.25, font=sz,
                title=f"Worked example: {query}")  # fmt: skip
    d.add(*out)
    return d


def _prefix_table(rows: list, title: str) -> Table:
    return Table(title, [Column("Prefix", 15, "middle"), Column("Mask", 37),
                         Column("Wildcard", 31), Column("Addresses", 33, "end"),
                         Column("Usable", 29, "end")], rows, size=FONT_MM)  # fmt: skip


def _special_table() -> Table:
    """The special-purpose blocks as a table: block, use and the RFC that sets it aside."""
    return Table("Special-purpose blocks",
                 [Column("Block", 44), Column("Use", 92), Column("Set aside by", 64)],
                 [(s.prefix, s.use, s.source) for s in special_ranges()],
                 size=FONT_MM)  # fmt: skip


def _subnetting_drawing() -> Drawing:
    """The worked example on top, the prefix lengths in two tables side by side under it, and
    the special-purpose blocks at the bottom, each placed from its measured height."""
    ex = example_drawing()
    rows = prefix_rows()
    half = (len(rows) + 1) // 2
    left = _prefix_table(list(rows[:half]), "Prefix lengths")
    right = _prefix_table(list(rows[half:]), "Prefix lengths (continued)")
    special = _special_table()
    width = max(ex.view[2], left.width + GAP_MM + right.width, special.width)
    y_tables = ex.view[3] + GAP_MM
    y_special = y_tables + max(left.height(), right.height()) + GAP_MM
    d = Drawing(view=(0, 0, width, y_special + special.height()), units="mm", stroke=0.25,
                font=FONT_MM, title="IPv4 subnetting")  # fmt: skip
    d.add(*ex.items)
    d.add(*left.draw(0, y_tables))
    d.add(*right.draw(left.width + GAP_MM, y_tables))
    d.add(*special.draw(0, y_special))
    return d


def prefix_table() -> DataTable:
    """Each prefix length from /8 to /32 as data."""
    rows: list[Row] = []
    for n in PREFIXES:
        r = prefix(n)
        rows.append({"id": f"prefix-{n}", "prefix": f"/{n}", "netmask": r.netmask,
                     "wildcard": r.hostmask, "addresses": r.total_addresses,
                     "usable_hosts": r.usable_hosts,
                     "source": "RFC 4632, Section 3.1; RFC 3021 for /31"})  # fmt: skip
    return DataTable("prefixes", "Prefix lengths", "prefix",
                     (Field("prefix", "Prefix"), Field("netmask", "Mask"),
                      Field("wildcard", "Wildcard"), Field("addresses", "Addresses"),
                      Field("usable_hosts", "Usable hosts")), tuple(rows))  # fmt: skip


def _special_data() -> DataTable:
    """The special-purpose blocks as data."""
    rows: list[Row] = [
        {"id": "block-" + s.prefix.replace(".", "-").replace("/", "-"), "prefix": s.prefix,
         "use": s.use, "source": s.source}
        for s in special_ranges()
    ]  # fmt: skip
    return DataTable("blocks", "Special-purpose blocks", "prefix",
                     (Field("prefix", "Block"), Field("use", "Use")), tuple(rows))  # fmt: skip


def ipv4_subnetting() -> ReferenceSheet:
    """Prefix lengths, masks and host counts, a worked example in binary and the special
    blocks, all from ``network.subnet``.

    >>> s = ipv4_subnetting()
    >>> s.title
    'IPv4 subnetting: prefixes, masks and hosts'
    >>> s.item("prefix-26")[1]["usable_hosts"]
    62
    """
    ex = calculate(EXAMPLE)
    p31, p30 = prefix(31), prefix(30)
    alt = (
        f"Worked example {EXAMPLE} in binary: "
        + "; ".join(f"{a} {b}, {c}" for a, b, c in binary_rows())
        + f"; hosts {ex.first_host} to {ex.last_host}, {ex.usable_hosts} usable. "
        + "Table of prefix lengths: "
        + "; ".join(f"{p} mask {m}, {a} addresses, {u} usable" for p, m, _, a, u in prefix_rows())
        + ". Special-purpose blocks: "
        + "; ".join(f"{s.prefix} {s.use} ({s.source})" for s in special_ranges())
        + "."
    )
    return ReferenceSheet(
        slug="ipv4-subnetting",
        title="IPv4 subnetting: prefixes, masks and hosts",
        lede=(
            "The prefix length counts the network bits; the rest number the hosts. Each "
            f"bit fewer doubles the addresses, and a subnet gives up two of them, its network "
            f"and broadcast: a /30 has {p30.usable_hosts} hosts, but a /31 point-to-point link "
            f"uses all {p31.usable_hosts} of its addresses."
        ),
        body=_subnetting_drawing(),
        alt=alt,
        notes=(
            "Usable counts leave out the network and broadcast addresses, except on a /31 "
            "(RFC 3021) and a /32 host route. A gateway takes one more.",
        ),
        sources=(
            "RFC 4632 (CIDR), Section 3.1",
            "RFC 3021 (31-bit prefixes on point-to-point links)",
            *dict.fromkeys(s.source for s in special_ranges()),
        ),
        formats=("letter-portrait", "a4-portrait"),
        data=(prefix_table(), _special_data()),
        category="Networking",
        revision=3,  # r3: IBM Plex and the new logo
    )
