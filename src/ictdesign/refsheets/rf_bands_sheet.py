"""Reference sheet: radio bands in buildings, every band ``network.wireless.bands`` knows
(``data/rf_bands.toml``) on one log frequency axis, grouped by service, with how wavelength and
free-space loss change across them (``network.wireless.rf``, ``network.wireless.propagation``).

The band edges are the rules' and specifications' (47 CFR, 3GPP TS 36.101 and 38.101-1),
cited by part and section; rows still to be checked against the text carry needs_validation.
"""

import math
from typing import TYPE_CHECKING

from ..draw import Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..network.wireless.bands import Band, bands
from ..network.wireless.propagation import free_space_db
from ..network.wireless.rf import wavelength_m
from .blocks import GAP_MM, Block, column, compose, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
AXIS_LO, AXIS_HI = 100.0, 8000.0
AXIS_W_MM = 170.0
ROW_H_MM = 8.0
DOWN, UP, BOTH = "#257de0", "#d2691e", "#7f7f7f"
SERVICES = (("public-safety", "Public safety"), ("cellular", "Cellular (LTE and NR)"),
            ("cbrs", "CBRS"), ("wifi", "Wi-Fi"))  # fmt: skip
_TICKS = (100, 200, 500, 1000, 2000, 5000)
#: Where wavelength and free-space loss are read: one frequency in each family of bands.
_SPOTS = (("VHF", 160.0), ("UHF", 460.0), ("700", 750.0), ("850", 860.0), ("PCS", 1950.0),
         ("Wi-Fi 2.4", 2450.0), ("CBRS", 3600.0), ("Wi-Fi 5", 5500.0),
         ("Wi-Fi 6", 6500.0))  # fmt: skip
DISTANCES_M = (1.0, 10.0, 30.0)
KEY = ((DOWN, "Downlink (to the phone or radio)"), (UP, "Uplink (from it)"),
       (BOTH, "One range: TDD, or channels assigned by license"))  # fmt: skip


def _mhz(v: float) -> str:
    return f"{v:g}"


def _ranges(b: Band) -> str:
    """A band's edges as text: downlink and uplink, or its one range.

    >>> from ictdesign.network.wireless.bands import band
    >>> _ranges(band("band-14"))
    'down 758–768 · up 788–798 MHz'
    >>> _ranges(band("cbrs"))
    '3550–3700 MHz (TDD)'
    """
    if b.downlink_mhz and b.uplink_mhz:
        (dl, dh), (ul, uh) = b.downlink_mhz, b.uplink_mhz
        return f"down {_mhz(dl)}–{_mhz(dh)} · up {_mhz(ul)}–{_mhz(uh)} MHz"
    lo, hi = b.low_mhz, b.high_mhz
    tag = " (TDD)" if b.duplex == "tdd" else ""
    return f"{_mhz(lo)}–{_mhz(hi)} MHz{tag}"


def ordered() -> list[tuple[str, list[Band]]]:
    """Each service's heading and its bands, lowest first.

    >>> [(h, len(bs)) for h, bs in ordered()]
    [('Public safety', 6), ('Cellular (LTE and NR)', 12), ('CBRS', 1), ('Wi-Fi', 3)]
    """
    return [(name, sorted(bands(svc), key=lambda b: (b.low_mhz, b.high_mhz)))
            for svc, name in SERVICES]  # fmt: skip


def x_mm(mhz: float) -> float:
    """Where ``mhz`` falls on the log axis, from its left end.

    >>> round(x_mm(1000), 2)
    89.33
    """
    span = math.log10(AXIS_HI / AXIS_LO)
    return AXIS_W_MM * math.log10(mhz / AXIS_LO) / span


def strip() -> Block:
    """Every band as a bar on the log axis, in service groups, each labeled with its edges."""
    sz = FONT_MM
    label_w = max(text_width(b.name, sz) for _, bs in ordered() for b in bs) + 4
    right_mm = max(x_mm(b.high_mhz) + 2 + text_width(_ranges(b), sz * 0.9)
                   for _, bs in ordered() for b in bs)  # fmt: skip

    def x(mhz: float) -> float:
        return label_w + x_mm(mhz)

    def parts(ox: float, oy: float) -> list:
        out: list = []
        y = oy
        for heading, bs in ordered():
            out.append(Text(ox, y + ROW_H_MM * 0.6, heading.upper(), sz, color=INK,
                            anchor="start"))  # fmt: skip
            y += ROW_H_MM
            for b in bs:
                mid = y + ROW_H_MM / 2
                out.append(Text(ox + label_w - 3, mid, b.name, sz, color=INK, anchor="end"))
                pieces = ([(b.downlink_mhz, DOWN), (b.uplink_mhz, UP)]
                          if b.downlink_mhz and b.uplink_mhz
                          else [((b.low_mhz, b.high_mhz), BOTH)])  # fmt: skip
                for (lo, hi), color in pieces:
                    w = max(x(hi) - x(lo), 0.8)
                    out.append(
                        Rect(
                            ox + x(lo),
                            y + 1.6,
                            w,
                            ROW_H_MM - 3.2,
                            fill=color,
                            stroke=color,
                            title=f"{b.name}: {_mhz(lo)}–{_mhz(hi)} MHz",
                        )
                    )
                right = ox + max(x(hi) for (_, hi), _ in pieces) + 2
                text = _ranges(b)
                out.append(Text(right, mid, text, sz * 0.9, color=MUTED, anchor="start"))
                y += ROW_H_MM
            y += ROW_H_MM * 0.3
        base = y + 1
        out.append(Line(ox + x(AXIS_LO), base, ox + x(AXIS_HI), base, stroke=INK, width=0.25))
        for f in _TICKS:
            out.append(Line(ox + x(f), oy + ROW_H_MM, ox + x(f), base, stroke="#e0e0e0",
                            width=0.15))  # fmt: skip
            out.append(Line(ox + x(f), base, ox + x(f), base + 1.5, stroke=INK, width=0.25))
            out.append(Text(ox + x(f), base + sz * 1.6, f"{f:,}", sz * 0.9, color=MUTED))
        out.append(Text(ox + x(1000), base + sz * 3.3, "Frequency (MHz, log scale)", sz,
                        color=INK))  # fmt: skip
        ky = base + sz * 5.2
        kx = ox + label_w
        for color, name in KEY:
            out.append(Rect(kx, ky - 1.6, 6, 3.2, fill=color, stroke=color))
            out.append(Text(kx + 8, ky, name, sz, color=INK, anchor="start"))
            kx += 8 + text_width(name, sz) + 6
        return out

    n = sum(len(bs) + 1.3 for _, bs in ordered())
    height = n * ROW_H_MM + 1 + FONT_MM * 0.9 * 6.4
    key_w = sum(8 + text_width(name, sz) + 6 for _, name in KEY) - 6
    return Block(label_w + max(right_mm, AXIS_W_MM, key_w), height, parts)


def spot_rows() -> list[tuple[str, ...]]:
    """Wavelength and free-space loss at each spot frequency.

    >>> spot_rows()[3]
    ('850', '860 MHz', '349 mm', '31.1 dB', '51.1 dB', '60.7 dB')
    """
    return [(name, f"{mhz:g} MHz", f"{wavelength_m(mhz) * 1000:.0f} mm",
             *(f"{free_space_db(d, mhz):.1f} dB" for d in DISTANCES_M))
            for name, mhz in _SPOTS]  # fmt: skip


def band_table() -> DataTable:
    """Every band as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": b.slug, "band": b.name, "service": b.service, "duplex": b.duplex,
         "low_mhz": b.low_mhz, "high_mhz": b.high_mhz,
         "downlink": "–".join(map(_mhz, b.downlink_mhz)) if b.downlink_mhz else "",
         "uplink": "–".join(map(_mhz, b.uplink_mhz)) if b.uplink_mhz else "",
         "source": b.source} for _, bs in ordered() for b in bs)  # fmt: skip
    return DataTable("bands", "Radio bands", "band",
                     (Field("band", "Band"), Field("service", "Service"),
                      Field("duplex", "Duplex"), Field("low_mhz", "From", "MHz"),
                      Field("high_mhz", "To", "MHz"), Field("downlink", "Downlink", "MHz"),
                      Field("uplink", "Uplink", "MHz")), rows)  # fmt: skip


def bands_drawing() -> "Drawing":
    """The strip, and beside it the wavelength and loss table and how to read them."""
    spots = Table("Wavelength and free-space loss",
                  [Column("Band", 22), Column("At", 26, "end"), Column("Wave", 20, "end"),
                   *(Column(f"At {d:g} m", 22, "end") for d in DISTANCES_M)],
                  spot_rows(), size=FONT_MM)  # fmt: skip
    lo, hi = _SPOTS[0][1], _SPOTS[-1][1]
    more = free_space_db(10, hi) - free_space_db(10, lo)
    how = paragraph(
        "Loss in free space grows 6 dB for each doubling of distance and 6 dB for each "
        f"doubling of frequency: at 10 m, {_SPOTS[-1][0]} loses {more:.0f} dB more than "
        f"{_SPOTS[0][0]}. Walls and floors take more again at higher frequencies, so a DAS "
        "antenna's 700 MHz coverage reaches farther than its PCS, and Wi-Fi 6 needs closer "
        "access points than 2.4 GHz. A paired band's downlink and uplink are separate ranges; "
        "a DAS carries the downlink out to its antennas and the uplink back.",
        spots.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[strip(), column([table(spots), how], GAP_MM)]], "Radio bands in buildings")


def radio_bands() -> ReferenceSheet:
    """The bands a building's wireless systems carry.

    >>> s = radio_bands()
    >>> s.slug, s.category
    ('radio-bands', 'Wireless and DAS')
    >>> s.item("cbrs")[1]["low_mhz"]
    3550.0
    """
    alt = ("Radio bands on one log frequency axis, by service: "
           + "; ".join(f"{h}: " + ", ".join(f"{b.name} {_ranges(b)}" for b in bs)
                       for h, bs in ordered())
           + ". Wavelength and free-space loss at 1, 10 and 30 m: "
           + "; ".join(", ".join(r) for r in spot_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="radio-bands",
        title="Radio bands in buildings: public safety, cellular, CBRS and Wi-Fi",
        lede=(
            "The bands an in-building system carries, from VHF land mobile radio at 150 MHz to "
            "Wi-Fi at 7 GHz, on one axis: what each band spans, which way each half runs, and "
            "how much harder the higher bands are to carry through a building."
        ),
        body=bands_drawing(),
        alt=alt,
        notes=(
            "US allocations. Free-space loss is the Friis figure between isotropic antennas; "
            "real paths in a building lose more. A building carries only the bands its "
            "operators and AHJ ask for.",
        ),
        sources=tuple(
            dict.fromkeys(b.source.split(" (")[0].split(",")[0] for _, bs in ordered() for b in bs)
        ),  # fmt: skip
        verify=("band edges marked needs validation in data/rf_bands.toml (#373)",),
        formats=("wide", "letter", "a4"),
        data=(band_table(),),
        category="Wireless and DAS",
        revision=3,  # r3: IBM Plex and the new logo
    )
