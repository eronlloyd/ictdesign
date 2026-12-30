"""Reference sheet: Wi-Fi's three bands and what common walls take out of each, from
``network.wireless.bands`` (``data/rf_bands.toml``) and ``network.wireless.materials``
(``data/rf_materials.toml``, ITU-R P.2040).

Each band is drawn as a strip on its own scale with its U-NII sub-bands, those that need radar
detection (DFS) and those where AFC-controlled standard power is allowed; under them, a chart of
the loss through common building elements at a channel in each band.
"""

import re

from ..draw import Drawing, Group, Line, Rect, Text, translate
from ..draw.chart import Axis, BarChart, Series
from ..draw.drawing import INK, MUTED
from ..draw.text import text_width
from ..network.wireless.bands import Band, Segment, band
from ..network.wireless.materials import Element, elements, material
from .data import DataTable, Field, Value
from .data import Row as DataRow
from .layout import ReferenceSheet

BANDS = ("wifi-2g4", "wifi-5g", "wifi-6g")
# The frequency each band's wall loss is taken at: a channel near its middle.
_CHANNEL_MHZ = {"wifi-2g4": 2442.0, "wifi-5g": 5500.0, "wifi-6g": 6525.0}
_LOSS_COLORS = {"wifi-2g4": "#257de0", "wifi-5g": "#6cbf3c", "wifi-6g": "#9b4fc4"}
PLAIN, DFS, GAP = "#d6e6f8", "#f4c9a8", "#e9e9e9"
AFC = "#7a4fb0"
FONT_MM = 3.6
STRIP_W_MM, _STRIP_H_MM = 250.0, 11.0
_HEAD_W_MM = 70.0
GAP_MM = 12.0
CHART_W_MM = 175.0


def _mhz(v: float) -> str:
    return f"{v:g}"


def _segments(b: Band) -> list[tuple[str, float, float, Segment | None]]:
    """A band's pieces in order, with the gaps between its segments named as gaps."""
    if not b.segments:
        lo, hi = b.mhz or (b.low_mhz, b.high_mhz)
        return [(b.name, lo, hi, None)]
    out: list[tuple[str, float, float, Segment | None]] = []
    last = None
    for seg in b.segments:
        lo, hi = seg.mhz or (0.0, 0.0)
        if last is not None and lo > last:
            out.append(("no channels", last, lo, None))
        out.append((seg.name, lo, hi, seg))
        last = hi
    return out


def band_rows() -> list[tuple[str, ...]]:
    """Each band's pieces: band, piece, edges and the rules that hold there.

    >>> band_rows()[2]
    ('wifi-5g', 'U-NII-2A', '5250', '5350', 'DFS')
    >>> band_rows()[3]
    ('wifi-5g', 'no channels', '5350', '5470', '')
    """
    out: list[tuple[str, ...]] = []
    for slug in BANDS:
        for name, lo, hi, seg in _segments(band(slug)):
            rules = []
            if seg is not None and seg.dfs:
                rules.append("DFS")
            if seg is not None and seg.standard_power:
                rules.append("standard power with AFC")
            out.append((slug, name, _mhz(lo), _mhz(hi), ", ".join(rules)))
    return out


def strip(slug: str) -> list:
    """One band as a strip on its own scale, its pieces labeled above and edges below."""
    b = band(slug)
    pieces = _segments(b)
    lo, hi = pieces[0][1], pieces[-1][2]
    k = STRIP_W_MM / (hi - lo)
    sz = FONT_MM * 0.85
    out: list = []
    for name, a, z, seg in pieces:
        x, w = (a - lo) * k, (z - a) * k
        fill = GAP if seg is None and name == "no channels" else DFS if seg and seg.dfs else PLAIN
        out.append(
            Rect(
                x,
                0,
                w,
                _STRIP_H_MM,
                fill=fill,
                stroke=INK,
                width=0.2,
                dash=name == "no channels",
                title=f"{name}, {_mhz(a)}–{_mhz(z)} MHz",
            )
        )
        label = name if text_width(name, sz) < w - 1 else name.replace("U-NII-", "")
        out.append(Text(x + w / 2, _STRIP_H_MM / 2, label, sz, color=INK))
        if seg is not None and seg.standard_power:
            out.append(Rect(x, -2.2, w, 1.4, fill=AFC, stroke=AFC))
    # each edge under the strip, dropped a line where it would touch the one before it
    edges = [a for _, a, _, _ in pieces] + [hi]
    last = -1e9
    low = False
    for e in edges:
        x = (e - lo) * k
        w = text_width(_mhz(e), sz * 0.9)
        low = not low and x - w / 2 < last + 2
        out.append(
            Text(
                x,
                _STRIP_H_MM + sz * (2.6 if low else 1.4),
                _mhz(e),
                sz * 0.9,
                color=MUTED,
                anchor="middle",
            )
        )
        if not low:
            last = x + w / 2
    return out  # fmt: skip


def legend() -> list:
    """What the strips' fills and bar mean."""
    sz = FONT_MM * 0.85
    out: list = []
    x = 0.0
    for fill, text, kind in ((PLAIN, "Open to use", "box"), (DFS, "Needs radar detection (DFS)",
                             "box"), (GAP, "No Wi-Fi channels", "gap"),
                             (AFC, "Standard power allowed under AFC", "bar")):  # fmt: skip
        if kind == "bar":
            out.append(Rect(x, 1.2, 8, 1.4, fill=fill, stroke=fill))
        else:
            out.append(Rect(x, 0, 8, 4, fill=fill, stroke=INK, width=0.2, dash=kind == "gap"))
        out.append(Text(x + 10, 2, text, sz, color=INK, anchor="start"))
        x += 10 + text_width(text, sz) + 8
    return out


def _wall_rows() -> list[Element]:
    """The elements charted: those whose material P.2040 covers in all three bands."""
    return [e for e in elements() if all(material(e.material).covers(m)
                                         for m in _CHANNEL_MHZ.values())]  # fmt: skip


def _wall_chart() -> BarChart:
    """The loss through each element at a channel in each band."""
    walls = _wall_rows()
    return BarChart(
        tuple(e.name for e in walls),
        tuple(Series(f"{band(s).name.split(' (')[0]}, {_mhz(m)} MHz",
                     tuple(e.loss_db(m) for e in walls), color=_LOSS_COLORS[s],
                     labels=tuple(f"{e.loss_db(m):.1f}" for e in walls))
              for s, m in _CHANNEL_MHZ.items()),
        value_axis=Axis("Loss through the element at normal incidence (dB)"),
        title="Loss through common building elements (ITU-R P.2040)",
        across=True, value_labels=True, bar_mm=2.6, legend=True,
        width_mm=CHART_W_MM, height_mm=len(walls) * 11.0 + 34, font_mm=FONT_MM,
    )  # fmt: skip


def _wifi_drawing() -> Drawing:
    """The three band strips with their headings, the legend under them, and the wall chart to
    the right, each placed from its measured extents."""
    sz = FONT_MM
    left: list = [Text(0, sz, "THE BANDS, EACH ON ITS OWN SCALE (MHz)", sz * 1.1, color=INK,
                       anchor="start", valign="baseline")]  # fmt: skip
    y = sz * 4.5
    for slug in BANDS:
        b = band(slug)
        left.append(Text(0, y, b.name, sz * 1.05, color=INK, anchor="start", valign="baseline"))
        left.append(Text(0, y + sz * 1.4, b.source.split(" (")[0].split(";")[0], sz * 0.8,
                         color=MUTED, anchor="start", valign="baseline"))  # fmt: skip
        left.append(Group(tuple(strip(slug)), transform=translate(0, y + sz * 3.6)))
        y += sz * 3.6 + _STRIP_H_MM + sz * 4.2 + GAP_MM * 0.6
    left.append(Group(tuple(legend()), transform=translate(0, y)))
    left_h = y + 5
    left_w = STRIP_W_MM + 4
    chart = _wall_chart()
    cx, cy, cw, ch = chart.drawing().view
    x_r = left_w + GAP_MM
    d = Drawing(view=(0, 0, x_r + cw, max(left_h, ch)), units="mm", stroke=0.25, font=sz,
                layers=chart.layers(), title="Wi-Fi bands and wall loss")  # fmt: skip
    d.add(*left)
    d.add(Line(left_w + GAP_MM / 2, 0, left_w + GAP_MM / 2, max(left_h, ch), stroke="#dddddd",
               width=0.2))  # fmt: skip
    d.add(chart.group(x_r - cx, -cy))
    return d


def band_table() -> DataTable:
    """The bands' pieces as data."""
    rows: list[DataRow] = []
    for slug in BANDS:
        b = band(slug)
        for name, lo, hi, seg in _segments(b):
            key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            rows.append({"id": f"{slug}-{key}", "band": b.name,
                         "segment": name, "low_mhz": lo, "high_mhz": hi,
                         "dfs": bool(seg and seg.dfs),
                         "standard_power": bool(seg and seg.standard_power),
                         "source": b.source})  # fmt: skip
    return DataTable("bands", "Wi-Fi bands and sub-bands", "segment",
                     (Field("band", "Band"), Field("segment", "Sub-band"),
                      Field("low_mhz", "From", "MHz"), Field("high_mhz", "To", "MHz"),
                      Field("dfs", "Needs DFS"), Field("standard_power", "Standard power (AFC)")),
                     tuple(rows))  # fmt: skip


def wall_table() -> DataTable:
    """Each charted element's loss in each band, as data.

    >>> wall_table().rows[0]["loss_2442_db"]
    1.3
    """
    rows: list[DataRow] = []
    for e in _wall_rows():
        row: dict[str, Value] = {
            "id": e.slug, "element": e.name, "material": e.material,
            "thickness_mm": e.thickness_mm,
            "source": f"{material(e.material).source}; {e.source}"}  # fmt: skip
        for m in _CHANNEL_MHZ.values():
            row[f"loss_{m:g}_db"] = e.loss_db(m)
        rows.append(row)
    return DataTable("walls", "Loss through building elements", "element",
                     (Field("element", "Element"), Field("material", "P.2040 material"),
                      Field("thickness_mm", "Thickness", "mm"),
                      *(Field(f"loss_{m:g}_db", f"Loss at {m:g} MHz", "dB")
                        for m in _CHANNEL_MHZ.values())), tuple(rows))  # fmt: skip


def wifi_bands_and_walls() -> ReferenceSheet:
    """Wi-Fi's 2.4, 5 and 6 GHz bands with their sub-bands, and the loss through common walls
    in each.

    >>> s = wifi_bands_and_walls()
    >>> s.title
    'Wi-Fi bands and wall loss: 2.4, 5 and 6 GHz'
    >>> s.item("concrete-8")[1]["loss_5500_db"]
    26.85
    """
    walls = _wall_rows()
    worst = max(walls, key=lambda e: e.loss_db(5500))
    widths = {s: band(s).high_mhz - band(s).low_mhz for s in BANDS}
    alt = (
        "Three strips, one for each Wi-Fi band. "
        + " ".join(f"{band(s).name}: " + "; ".join(
            f"{n} {lo}–{hi} MHz" + (f" ({r})" if r else "")
            for b, n, lo, hi, r in band_rows() if b == s) + "." for s in BANDS)
        + " A bar chart of the loss through common building elements at "
        + ", ".join(f"{m:g} MHz" for m in _CHANNEL_MHZ.values()) + ": "
        + "; ".join(f"{e.name} " + ", ".join(f"{e.loss_db(m):g} dB" for m in _CHANNEL_MHZ.values())
                    for e in walls) + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="wifi-bands-and-walls",
        revision=4,  # r4: IBM Plex and the new logo
        title="Wi-Fi bands and wall loss: 2.4, 5 and 6 GHz",
        lede=(
            f"6 GHz is {widths['wifi-6g'] / widths['wifi-2g4']:.0f} times as wide as 2.4 GHz "
            "and needs no radar detection, but walls take more out of it: "
            f"the {worst.name} loses {worst.loss_db(2442):.1f} dB at 2.4 GHz and "
            f"{worst.loss_db(6525):.1f} dB at 6 GHz."
        ),
        body=_wifi_drawing(),
        alt=alt,
        notes=(
            "Edges are the US (FCC) rules; other countries differ. Losses are one layer at "
            "normal incidence from ITU-R P.2040's slab model: a stud wall is two boards, a "
            "slanting path loses more, and reflections inside a slab make its loss rise and "
            "fall with frequency. Low-E glass, metal and elevator cores need measured losses. "
            "Below 1 GHz P.2040 has no values for most materials.",
        ),
        sources=(
            "47 CFR 15.247 and Part 15 subpart E (15.403, 15.407)",
            "IEEE 802.11-2020",
            "ITU-R P.2040-4 (09/2025), table 3",
            "Typical US nominal thicknesses (ASTM C1396, ASTM C216)",
        ),  # fmt: skip
        verify=(
            "47 CFR Part 15 band edges and the 6 GHz AFC rules (#373)",
            "Wall thicknesses against the project's construction",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(band_table(), wall_table()),
        category="Wireless and DAS",
    )
