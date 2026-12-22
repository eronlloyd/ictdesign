"""Reference sheet: the anatomy of a twisted-pair channel, from ``copper.transmission``.

The parts of a channel from the switch to the device, which of them make the permanent link,
where its connections are, and the limits that hold on each: length, connections, cords and
skew, with the insertion loss each category's channel may have across its frequencies.
"""

from ..copper.transmission import (
    LINKS,
    MAX_CORDS_M,
    MAX_HORIZONTAL_M,
    LinkLimits,
    combined_cord_length_m,
    limits,
)
from ..draw import Circle, Drawing, Group, Line, Rect, Text, translate
from ..draw.chart import Axis, LineChart, Series
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

CATEGORIES = ("Cat 5e", "Cat 6", "Cat 6A")
COLORS = {"Cat 5e": "#7f7f7f", "Cat 6": "#1f5fa8", "Cat 6A": "#d2691e"}
FONT_MM = 3.6
GAP_MM = 12.0
BOX_H_MM = 16.0
CABLE = "#5b8c3a"
CORD = "#1f5fa8"

# The parts in order: (label, kind, width in mm). Kinds: "end" for equipment, "panel" for a
# connection hardware, "cord" and "cable" for what runs between them.
PARTS = (
    ("Switch", "end", 26.0),
    ("Equipment cord", "cord", 34.0),
    ("Patch panel", "panel", 24.0),
    ("Patch cord", "cord", 30.0),
    ("Patch panel", "panel", 24.0),
    ("Horizontal cable", "cable", 96.0),
    ("Consolidation point (optional)", "panel", 30.0),
    ("Cable", "cable", 30.0),
    ("Outlet", "panel", 24.0),
    ("Work area cord", "cord", 34.0),
    ("Device", "end", 26.0),
)


def channel_limits() -> tuple[LinkLimits, LinkLimits]:
    """The channel's and the permanent link's limits, which are the same for every category
    in length, connections and skew (Category 6A's here).

    >>> ch, pl = channel_limits()
    >>> (ch.max_length_m, ch.max_connections), (pl.max_length_m, pl.max_connections)
    ((100, 4), (90, 3))
    """
    ch, pl = (limits("Cat 6A", link) for link in LINKS)
    return ch, pl


def anatomy_drawing() -> Drawing:
    """The channel as a row of parts, its connections numbered, with brackets under it for the
    permanent link and the channel. Placed from the parts' widths and measured labels."""
    ch, pl = channel_limits()
    sz = FONT_MM
    out: list = []
    x = 0.0
    mid = sz * 4.0 + BOX_H_MM / 2  # the line the parts sit on; labels above
    spans: dict[str, float] = {}
    number = 0
    for i, (label, kind, w) in enumerate(PARTS):
        top = mid - BOX_H_MM / 2
        if kind == "end":
            out.append(Rect(x, top, w, BOX_H_MM, fill="#e9e8e3", stroke=INK, width=0.3))
            out.append(Text(x + w / 2, mid + sz * 0.35, label, sz, color=INK, valign="baseline"))
        elif kind == "panel":
            optional = "optional" in label
            out.append(Rect(x + w / 2 - 4, top + 2, 8, BOX_H_MM - 4, fill="#ffffff",
                            stroke=MUTED if optional else INK, width=0.3,
                            dash=optional))  # fmt: skip
            number += 1
            out.append(Circle(x + w / 2, top - sz * 0.9, sz * 0.75, fill=INK, stroke=INK))
            out.append(Text(x + w / 2, top - sz * 0.9, str(number), sz * 0.8,
                            color="#ffffff", valign="middle"))  # fmt: skip
            name = label.replace(" (optional)", "")
            words = name.split(" ")
            # the panel's name under the part, on two lines when it is long
            lines = (
                [name]
                if text_width(name, sz * 0.8) <= w + 4
                else [
                    " ".join(words[: len(words) // 2 + 1]),
                    " ".join(words[len(words) // 2 + 1 :]),
                ]
            )
            for j, line in enumerate(lines + (["(optional)"] if optional else [])):
                out.append(Text(x + w / 2, mid + BOX_H_MM / 2 + sz * (1.3 + 1.05 * j), line,
                                sz * 0.8, color=MUTED if optional else INK,
                                valign="baseline"))  # fmt: skip
            spans.setdefault(f"panel{number}", x + w / 2)
        else:
            color = CORD if kind == "cord" else CABLE
            weight = 1.6 if kind == "cable" else 1.0
            out.append(Line(x, mid, x + w, mid, stroke=color, width=weight))
            out.append(Text(x + w / 2, mid - sz * 0.9, label, sz * 0.8, color=color,
                            valign="baseline"))  # fmt: skip
        if i == 0:
            spans["start"] = x + w
        if i == len(PARTS) - 1:
            spans["end"] = x
        x += w
    width = x
    y = mid + BOX_H_MM / 2 + sz * 5.4
    brackets = (
        (spans["panel2"], spans["panel4"],
         f"Permanent link: at most {pl.max_length_m:g} m, {pl.max_connections} connections",
         CABLE),
        (spans["start"], spans["end"],
         f"Channel: at most {ch.max_length_m:g} m, {ch.max_connections} connections "
         "(the equipment's own jacks don't count)", INK),
    )  # fmt: skip
    for x0, x1, label, color in brackets:
        out.append(Line(x0, y, x1, y, stroke=color, width=0.4))
        for xe in (x0, x1):
            out.append(Line(xe, y - sz * 0.8, xe, y, stroke=color, width=0.4))
        out.append(Text((x0 + x1) / 2, y + sz * 1.3, label, sz * 0.9, color=color,
                        valign="baseline"))  # fmt: skip
        y += sz * 3.4
    d = Drawing(view=(0, 0, width, y - sz * 1.6), units="mm", stroke=0.25, font=sz,
                title="Anatomy of a channel")  # fmt: skip
    d.add(*out)
    return d


def loss_chart() -> LineChart:
    """The insertion loss each category's channel may have, up to its highest frequency."""
    mhz = limits("Cat 6A").mhz
    series = []
    for c in CATEGORIES:
        lim = limits(c)
        series.append(Series(lim.category.name,
                             tuple(round(lim.insertion_loss_db(f), 1) if f <= lim.max_mhz
                                   else None for f in mhz),
                             color=COLORS[c]))  # fmt: skip
    return LineChart(mhz, tuple(series), x_axis=Axis("Frequency (MHz)", lo=0),
                     y_axis=Axis("Channel insertion loss, at most (dB)", lo=0),
                     title="Insertion loss across frequency", end_labels=True,
                     width_mm=190.0, height_mm=100.0, font_mm=FONT_MM)  # fmt: skip


def rule_rows() -> list[tuple[str, ...]]:
    """The rules a channel and a permanent link are held to.

    >>> for row in rule_rows():
    ...     print(" | ".join(row))
    Longest | 100 m | 90 m
    Connections | 4 | 3
    Horizontal cable | 90 m | 90 m
    Cords, all together | 10 m | none
    Cords at 26 AWG, with 90 m horizontal | 8 m | none
    Delay skew | 50 ns | 44 ns
    """
    ch, pl = channel_limits()
    return [
        ("Longest", f"{ch.max_length_m:g} m", f"{pl.max_length_m:g} m"),
        ("Connections", str(ch.max_connections), str(pl.max_connections)),
        ("Horizontal cable", f"{MAX_HORIZONTAL_M:g} m", f"{MAX_HORIZONTAL_M:g} m"),
        ("Cords, all together", f"{MAX_CORDS_M:g} m", "none"),
        (f"Cords at 26 AWG, with {MAX_HORIZONTAL_M:g} m horizontal",
         f"{combined_cord_length_m(MAX_HORIZONTAL_M, 26):g} m", "none"),
        ("Delay skew", f"{ch.max_skew_ns:g} ns", f"{pl.max_skew_ns:g} ns"),
    ]  # fmt: skip


def copper_drawing() -> Drawing:
    """The anatomy across the top; the loss chart and the rules table under it."""
    top = anatomy_drawing()
    chart = loss_chart()
    rules = Table("Rules", [Column("Rule", 84), Column("Channel", 30, "end"),
                            Column("Permanent link", 36, "end")], rule_rows(),
                  size=FONT_MM)  # fmt: skip
    cg = chart.drawing()
    cx, cy, cw, ch_ = cg.view
    y = top.view[3] + GAP_MM
    width = max(top.view[2], cw + GAP_MM * 1.5 + rules.width)
    d = Drawing(view=(0, 0, width, y + max(ch_, rules.height())), units="mm", stroke=0.25,
                font=FONT_MM, layers=chart.layers(),
                title="Anatomy of a copper channel")  # fmt: skip
    d.add(Group(tuple(top.items), transform=translate(0, 0)))
    d.add(chart.group(-cx, y - cy))
    d.add(*rules.draw(cw + GAP_MM * 1.5, y))
    return d


def link_table() -> DataTable:
    """Each category's channel and permanent link: length, connections, skew, highest
    frequency and insertion loss at 100 MHz."""
    rows: list[Row] = []
    for c in CATEGORIES:
        for link in LINKS:
            lim = limits(c, link)
            rows.append({"id": lim.slug, "name": f"{lim.category.name} {link.replace('-', ' ')}",
                         "category": lim.category.name, "link": link,
                         "max_length_m": lim.max_length_m,
                         "max_connections": lim.max_connections,
                         "max_skew_ns": lim.max_skew_ns, "max_mhz": lim.max_mhz,
                         "il_100mhz_db": lim.insertion_loss_db(100),
                         "source": lim.source})  # fmt: skip
    return DataTable("links", "Channels and permanent links", "name",
                     (Field("name", "Link"), Field("category", "Category"), Field("link", "Link"),
                      Field("max_length_m", "Longest", "m"),
                      Field("max_connections", "Connections"),
                      Field("max_skew_ns", "Delay skew", "ns"),
                      Field("max_mhz", "Highest frequency", "MHz"),
                      Field("il_100mhz_db", "Insertion loss at 100 MHz", "dB")),
                     tuple(rows))  # fmt: skip


def copper_channel() -> ReferenceSheet:
    """The anatomy of a twisted-pair channel and the rules on it, from ``copper.transmission``.

    >>> s = copper_channel()
    >>> s.title
    'Anatomy of a copper channel: from the switch to the device'
    >>> s.item("cat6a-channel")[1]["max_mhz"]
    500.0
    """
    ch, pl = channel_limits()
    alt = (
        "A channel drawn left to right: "
        + ", ".join(label for label, _, _ in PARTS)
        + f", with its {ch.max_connections} connections numbered. The permanent link runs from "
        "the second patch panel to the outlet, at most "
        f"{pl.max_length_m:g} m with {pl.max_connections} connections; the channel runs from "
        f"cord end to cord end, at most {ch.max_length_m:g} m with {ch.max_connections}. "
        "A chart of the channel insertion loss allowed across frequency: "
        + "; ".join(f"{c} to {limits(c).max_mhz:g} MHz, "
                    f"{limits(c).insertion_loss_db(limits(c).max_mhz):g} dB at the top"
                    for c in CATEGORIES)
        + ". Rules: "
        + "; ".join(f"{r[0]}: channel {r[1]}, permanent link {r[2]}" for r in rule_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="copper-channel",
        revision=2,  # labels stack over the shapes in the SVG and PDF
        title="Anatomy of a copper channel: from the switch to the device",
        lede=(
            "The permanent link is the cabling built into the building, tested once it is "
            "installed; the channel adds the cords at each end and is what the equipment "
            f"sees. Keep the horizontal cable to {MAX_HORIZONTAL_M:g} m and the cords to "
            f"{MAX_CORDS_M:g} m together, and the channel stays within {ch.max_length_m:g} m."
        ),
        body=copper_drawing(),
        alt=alt,
        notes=(
            "Thinner (26 AWG) cords lose more per meter, so a channel with them takes less "
            "cord: the multi-user outlet formula of ANSI/TIA-568.0-D gives the length.",
        ),
        sources=(
            "ANSI/TIA-568-C.2 (2009), channel and permanent link limits for Categories 5e, 6 "
            "and 6A, via the Anixter Standards Reference Guide",
            "ANSI/TIA-568.0-D (horizontal and cord lengths, outlet formula)",
        ),
        verify=("ANSI/TIA-568.2-D, for the limits carried from 568-C.2 (#136)",),
        formats=("wide", "letter", "a4"),
        data=(link_table(),),
        category="Copper",
    )
