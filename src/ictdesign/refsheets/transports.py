"""Reference sheet: A/V signal transports and their reach, the cables and extenders that
carry each kind of A/V signal, the longest run of each a design plans on, and how a cable is
labeled at both ends, from ``av.signal`` and ``data/av_transport.toml``."""

from math import log10
from typing import TYPE_CHECKING

from ..av.signal import Device, Link, Port, SignalGraph, labels, transports
from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..av.signal import CableLabel


FONT_MM = 4.0
_TICKS_M = (1, 3, 10, 30, 100, 300)  # the reach chart's scale, logarithmic
_DECADE_MM = 44.0  # one factor of ten on the reach chart, on paper
SIGNALS = {
    "hdmi": "HDMI",
    "displayport": "DisplayPort",
    "hdbaset": "HDBaseT",
    "sdi": "SDI",
    "usb": "USB",
    "line-audio": "Line audio",
    "mic-audio": "Mic audio",
    "ethernet": "Ethernet",
    "rs232": "RS-232",
}
MEDIA = {"copper": "#b2182b", "fiber": "#2166ac", "twisted pair": "#4d9221", "coax": "#8073ac"}
SOURCE = (
    "ictdesign.dev planning values typical of each transport's specification and maker "
    "guidance (data/av_transport.toml); cable labels after ANSI/AVIXA F501.01, by reference"
)


def _signal(slug: str) -> str:
    return SIGNALS.get(slug, slug)


def transport_rows() -> list[tuple[str, str, str, str]]:
    """Each transport, the signal it carries, its medium and the longest run (m) it plans on,
    by signal and then by reach.

    >>> transport_rows()[0]
    ('HDMI', 'HDMI cable, passive', 'copper', '5')
    """
    order = list(SIGNALS)
    ts = sorted(transports(), key=lambda t: (order.index(t.signal) if t.signal in order
                                             else len(order), t.max_length_m))  # fmt: skip
    return [(_signal(t.signal), t.name, t.medium, f"{t.max_length_m:g}") for t in ts]


def transport_table() -> DataTable:
    """The transports as data, one item per transport.

    >>> transport_table().rows[0]["max_length_m"]
    5.0
    """
    rows: tuple[Row, ...] = tuple(
        {"id": t.slug, "transport": t.name, "signal": t.signal, "medium": t.medium,
         "max_length_m": t.max_length_m, "source": t.source}
        for t in transports()
    )  # fmt: skip
    return DataTable(
        "transports",
        "A/V signal transports and their longest run",
        "transport",
        (Field("transport", "Transport"), Field("signal", "Signal"), Field("medium", "Medium"),
         Field("max_length_m", "Longest run", "m")),
        rows,
    )  # fmt: skip


def _x(length_m: float) -> float:
    return log10(length_m / _TICKS_M[0]) * _DECADE_MM


def reach_chart(x: float, y: float) -> tuple[list, float, float]:
    """Each transport's longest run as a bar on a logarithmic scale, colored by medium.
    Returns the shapes, their width and height."""
    rows = transport_rows()
    label_w, bar_h, pitch = 60.0, 4.6, 6.6
    left, top = x + label_w, y + 12
    out: list = [Text(x, y + 4, "Longest run to plan on (m, logarithmic)", FONT_MM, color=INK,
                      anchor="start", layer="notes")]  # fmt: skip
    bottom = top + pitch * len(rows)
    # The scale first, so the bars sit over its lines.
    for t in _TICKS_M:
        tx = left + _x(t)
        out.append(Line(tx, top - 2, tx, bottom + 2, stroke="#bbbbbb", width=0.15,
                        layer="notes"))  # fmt: skip
        out.append(Text(tx, bottom + 6, f"{t} m", FONT_MM * 0.7, color=INK, layer="notes"))
    for k, (_, name, medium, length) in enumerate(rows):
        by = top + k * pitch
        w = _x(float(length))
        out.append(Text(left - 2, by + bar_h - 1, name, FONT_MM * 0.7, color=INK, anchor="end",
                        layer="notes"))  # fmt: skip
        out.append(Rect(left, by, w, bar_h, fill=MEDIA.get(medium, "#999999"), stroke=INK,
                        width=0.2, layer="notes"))  # fmt: skip
        out.append(Text(left + w + 1.5, by + bar_h - 1, f"{length} m", FONT_MM * 0.7,
                        color=INK, anchor="start", layer="notes"))  # fmt: skip
    end = left + _x(_TICKS_M[-1])
    out.append(Line(left, bottom, end, bottom, stroke=INK, width=0.3, layer="notes"))
    ly = bottom + 12
    for k, (medium, color) in enumerate(MEDIA.items()):
        lx = left + k * 34
        out.append(Rect(lx, ly - 3, 4, 3, fill=color, stroke=INK, width=0.2, layer="notes"))
        out.append(Text(lx + 6, ly, medium.capitalize(), FONT_MM * 0.7, color=INK,
                        anchor="start", layer="notes"))  # fmt: skip
    return out, end + 16 - x, ly + 2 - y


def example_label() -> "CableLabel":
    """The two end labels of one cable, from ``av.signal.labels``.

    >>> c = example_label()
    >>> c.source_end, c.destination_end
    ('C-001 TX-1 HDBT OUT > SW-1 HDBT IN 1', 'C-001 SW-1 HDBT IN 1 < TX-1 HDBT OUT')
    """
    tx = Device("TX-1", "transmitter", (Port("HDBT OUT", "hdbaset", "out"),))
    sw = Device("SW-1", "switcher", (Port("HDBT IN 1", "hdbaset", "in"),))
    g = SignalGraph((tx, sw), (Link("TX-1", "HDBT OUT", "SW-1", "HDBT IN 1", "hdbaset", 35),))
    return labels(g)[0]


def _label_sketch(x: float, y: float) -> tuple[list, float, float]:
    """One cable between two devices with its label at each end. Returns the shapes, their
    width and height."""
    c = example_label()
    out: list = [Text(x, y + 4, "Label both ends: the cable's number, then this end and the "
                      "other", FONT_MM, color=INK, anchor="start", layer="notes")]  # fmt: skip
    top = y + 12
    length = 150.0
    for bx, name in ((x, "TX-1"), (x + length - 24, "SW-1")):
        out.append(Rect(bx, top, 24, 14, fill="#d1e5f0", stroke=INK, width=0.3, layer="notes"))
        out.append(Text(bx + 12, top + 8.5, name, FONT_MM * 0.8, color=INK, layer="notes"))
    wy = top + 7
    out.append(Line(x + 24, wy, x + length - 24, wy, stroke=MEDIA["twisted pair"], width=0.8,
                    layer="notes"))  # fmt: skip
    for lx, text, anchor in ((x + 26, c.source_end, "start"),
                             (x + length - 26, c.destination_end, "end")):  # fmt: skip
        flag_y = wy + (6 if anchor == "start" else 16)
        out.append(Line(lx, wy, lx, flag_y - 3, stroke=INK, width=0.2, layer="notes"))
        out.append(Text(lx, flag_y, text, FONT_MM * 0.7, color=INK, anchor=anchor,
                        layer="notes"))  # fmt: skip
    return out, length, top + 28 - y


def _transport_drawing() -> Drawing:
    """The transport table, the reach chart and the label sketch."""
    table = Table(
        "A/V signal transports",
        [Column("Signal", 26), Column("Transport", 66), Column("Medium", 26),
         Column("Longest run", 24, "end", unit="m")],
        transport_rows(),
        size=3.6,
    )  # fmt: skip
    gap = 12.0
    chart, chart_w, chart_h = reach_chart(table.width + gap, 0)
    sketch, sketch_w, sketch_h = _label_sketch(0, table.height() + gap)
    width = max(table.width + gap + chart_w, sketch_w)
    height = max(table.height() + gap + sketch_h, chart_h)
    d = Drawing(view=(0, 0, width, height), units="mm", stroke=0.25, font=FONT_MM,
                title="A/V signal transports and their reach")  # fmt: skip
    d.add(*table.draw(0, 0))
    d.add(*chart)
    d.add(*sketch)
    return d


def av_transports() -> ReferenceSheet:
    """The cables and extenders that carry each kind of A/V signal, the longest run of each,
    and how a cable is labeled at both ends.

    >>> s = av_transports()
    >>> s.slug, s.category
    ('av-transports', 'Physical security and A/V')
    """
    c = example_label()
    alt = (
        "Table of A/V signal transports with the signal each carries, its medium and the "
        "longest run in meters to plan on: "
        + "; ".join(f"{s}, {n}, {m}, {r} m" for s, n, m, r in transport_rows())
        + ". The same runs as bars on a logarithmic scale from 1 to 300 m, colored by medium. "
        f"A cable between TX-1 and SW-1 labeled “{c.source_end}” at one end and "
        f"“{c.destination_end}” at the other."
    )
    return ReferenceSheet(
        slug="av-transports",
        title="A/V signal transports and their reach",
        lede=(
            "Each A/V signal rides a transport with its own reach. Passive HDMI, DisplayPort "
            "and USB stop within a few meters; past that, an active optical cable, HDBaseT "
            "over category cable or a signal over the network carries the picture across a "
            "room or a building."
        ),
        body=_transport_drawing(),
        alt=alt,
        notes=(
            "Runs are planning values for the transport at its usual resolution or rate; a "
            "design takes the maker's figure for the parts it uses, which is often shorter. "
            "av.signal.check flags a link longer than its transport and suggests one that "
            "reaches.",
            "Number every cable once and mark both ends with the device and port at each end: "
            "av.signal.labels writes both.",
        ),
        sources=(SOURCE,),
        verify=("the transport reaches in av_transport (#411)",),
        formats=("wide", "letter", "a4"),
        data=(transport_table(),),
        category="Physical security and A/V",
        revision=3,  # r3: IBM Plex and the new logo
    )
