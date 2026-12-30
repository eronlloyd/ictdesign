"""Reference sheets on wavelength division multiplexing, from ``optical.grid`` and
``optical.filters``.

* ``wavelength_bands``: the O to U bands and the 18 CWDM channels on one spectrum, to scale.
* ``dwdm_grids``: the fixed DWDM grids, how many channels each fits in the C and L bands, a
  flexible-grid plan, and how a chain of ROADMs narrows the passband a channel sees.
"""

from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..optical import grid
from ..optical.filters import Filter, cascade_passband_ghz, passband_drawing
from .blocks import GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
_NM_MM = 0.62  # the spectrum's scale, mm per nm
BAND_COLORS = {"O": "#d1e5f0", "E": "#e5f5e0", "S": "#fff7bc", "C": "#fdd0a2", "L": "#fcbba1",
               "U": "#e7d4e8"}  # fmt: skip
NAMES = {"O": "Original", "E": "Extended", "S": "Short", "C": "Conventional", "L": "Long",
         "U": "Ultra-long"}  # fmt: skip
_GRID_SOURCE = "ITU-T G.694.1 (10/2020) DWDM grids, by reference (optical.grid)"
_CWDM_SOURCE = "ITU-T G.694.2 (12/2003) CWDM grid, by reference (optical.grid)"
_BAND_SOURCE = "ITU-T G-series Supplement 39 spectral bands, by reference (optical.grid.BANDS)"
# An illustrative wavelength selective switch for the ROADM chain: a typical data sheet shape,
# not a standard's value.
WSS = Filter("wss", 6.0, passband_ghz=75.0, order=3, name="WSS, 75 GHz passband")
_SIGNAL_GHZ = 60.0
_PASSES = (1, 2, 4, 6, 8, 12, 16)


def band_rows() -> list[tuple[str, ...]]:
    """Each band: its letter and name, its wavelengths and its frequencies.

    >>> band_rows()[3]
    ('C', 'Conventional', '1530–1565 nm', '191.6–195.9 THz')
    """
    out: list[tuple[str, ...]] = []
    for b, (lo, hi) in grid.BANDS.items():
        thz = f"{grid.frequency_thz_at(hi):.1f}–{grid.frequency_thz_at(lo):.1f} THz"
        out.append((b, NAMES[b], f"{lo:g}–{hi:g} nm", thz))
    return out


def cwdm_rows() -> list[tuple[str, str, str]]:
    """Each CWDM channel: its number, wavelength and band.

    >>> cwdm_rows()[0], cwdm_rows()[-1]
    (('1', '1271 nm', 'O'), ('18', '1611 nm', 'L'))
    """
    return [(f"{i}", f"{nm} nm", grid.band(nm)) for i, nm in enumerate(grid.cwdm_channels(), 1)]


def band_table() -> DataTable:
    """The bands as data.

    >>> band_table().rows[3]["lower_nm"]
    1530.0
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"band-{b.lower()}", "band": b, "name": NAMES[b], "lower_nm": lo, "upper_nm": hi,
         "cwdm_channels": sum(1 for nm in grid.cwdm_channels() if grid.band(nm) == b),
         "source": _BAND_SOURCE} for b, (lo, hi) in grid.BANDS.items())  # fmt: skip
    return DataTable("bands", "Spectral bands", "band",
                     (Field("band", "Band"), Field("name", "Name"),
                      Field("lower_nm", "From", "nm"), Field("upper_nm", "To", "nm"),
                      Field("cwdm_channels", "CWDM channels in it")), rows)  # fmt: skip


def cwdm_table() -> DataTable:
    """The CWDM channels as data.

    >>> cwdm_table().rows[0]["wavelength_nm"]
    1271
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"cwdm-{nm}", "channel": i, "wavelength_nm": nm, "band": grid.band(nm),
         "source": _CWDM_SOURCE} for i, nm in enumerate(grid.cwdm_channels(), 1))  # fmt: skip
    return DataTable("cwdm", "CWDM channels", "wavelength_nm",
                     (Field("channel", "Channel"), Field("wavelength_nm", "Wavelength", "nm"),
                      Field("band", "Band")), rows)  # fmt: skip


def spectrum() -> Drawing:
    """The bands as blocks along a wavelength axis, to scale, with each CWDM channel's 20 nm
    window above them and the usual single-mode windows marked below."""
    first, last = grid.BANDS["O"][0], grid.BANDS["U"][1]
    x = lambda nm: (nm - first) * _NM_MM  # noqa: E731 (a scale, read once per mark)
    w = x(last)
    top, band_h = 26.0, 16.0
    out: list = [Text(0, 0, "Spectral bands and the CWDM grid, to scale", FONT_MM * 1.1,
                      color=INK, anchor="start", valign="top", layer="notes")]  # fmt: skip
    for nm in grid.cwdm_channels():
        x0 = x(nm - grid.CWDM_SPACING_NM / 2 + 3)
        out.append(Rect(x0, 9, (grid.CWDM_SPACING_NM - 6) * _NM_MM, 7, fill="#2b8cbe",
                        stroke=None, layer="data"))  # fmt: skip
        out.append(Text(x(nm), 20, f"{nm}", FONT_MM * 0.75, color=INK,
                        layer="labels"))  # fmt: skip
    for b, (lo, hi) in grid.BANDS.items():
        out.append(Rect(x(lo), top, x(hi) - x(lo), band_h, fill=BAND_COLORS[b], stroke=INK,
                        width=0.2, layer="data"))  # fmt: skip
        out.append(Text((x(lo) + x(hi)) / 2, top + band_h / 2, b, FONT_MM * 1.2, color=INK,
                        layer="labels"))  # fmt: skip
    base = top + band_h
    for nm in range(1260, int(last) + 1, 20):
        out.append(Line(x(nm), base, x(nm), base + 2, stroke=INK, width=0.2, layer="grid"))
    for nm in range(1300, int(last) + 1, 100):
        out.append(Text(x(nm), base + 5, f"{nm} nm", FONT_MM * 0.75, color=MUTED,
                        layer="labels"))  # fmt: skip
    for nm in (1310, 1383, 1550):
        out.append(Line(x(nm), base + 8, x(nm), base + 12, stroke=MUTED, width=0.3,
                        layer="notes"))  # fmt: skip
    out.append(Text(x(1310), base + 15, "1310 nm window", FONT_MM * 0.75, color=INK,
                    layer="notes"))  # fmt: skip
    out.append(Text(x(1383), base + 19.5, "1383 nm water peak", FONT_MM * 0.75, color=INK,
                    layer="notes"))  # fmt: skip
    out.append(Text(x(1550), base + 15, "1550 nm window (EDFA)", FONT_MM * 0.75, color=INK,
                    layer="notes"))  # fmt: skip
    d = Drawing(view=(0, 0, w, base + 22), units="mm", stroke=0.25, font=FONT_MM,
                title="Spectral bands and CWDM")  # fmt: skip
    return d.add(*out)


def bands_drawing() -> Drawing:
    """The spectrum over the bands table and the CWDM channels."""
    bands = Table("Spectral bands",
                  [Column("Band", 14, "middle"), Column("Name", 30), Column("Wavelength", 34),
                   Column("Frequency", 38)], band_rows(), size=FONT_MM)  # fmt: skip
    rows = cwdm_rows()
    half = (len(rows) + 1) // 2
    cols = [Column("Ch", 12, "end"), Column("Center", 24, "end"), Column("Band", 14, "middle")]
    left = Table("CWDM channels 1–9", cols, rows[:half], size=FONT_MM)
    right = Table(f"CWDM channels {half + 1}–{len(rows)}", cols, rows[half:], size=FONT_MM)
    spread = paragraph(
        f"CWDM channels sit {grid.CWDM_SPACING_NM} nm apart, wide enough for uncooled lasers "
        "that drift with temperature. Channels in the E band need low-water-peak fiber "
        "(ITU-T G.652.D); on older fiber the 1383 nm peak loses too much.",
        bands.width, FONT_MM, heading="Why 20 nm")  # fmt: skip
    return compose([[drawing(spectrum())],
                    [column([table(bands), spread], GAP_MM), table(left), table(right)]],
                   "Wavelength bands and CWDM")  # fmt: skip


def wavelength_bands() -> ReferenceSheet:
    """The O to U bands and the CWDM grid.

    >>> s = wavelength_bands()
    >>> s.slug, len(s.table("cwdm").rows)
    ('wavelength-bands', 18)
    """
    alt = (
        "A to-scale spectrum from 1260 to 1675 nm, with the bands "
        + "; ".join(f"{r[0]} ({r[1]}) {r[2]}" for r in band_rows())
        + ", and the 18 CWDM channels above them: "
        + ", ".join(r[1] for r in cwdm_rows())
        + ". Tables list the bands with their frequencies and each CWDM channel's band."
    )
    return ReferenceSheet(
        slug="wavelength-bands",
        title="Wavelength bands and CWDM: O to U, 1271 to 1611 nm",
        lede=(
            "Single-mode fiber carries light from 1260 to 1675 nm, named in six bands. The CWDM "
            f"grid puts {grid.CWDM_COUNT} channels {grid.CWDM_SPACING_NM} nm apart across "
            "them; DWDM packs the C and L bands much tighter."
        ),
        body=bands_drawing(),
        alt=alt,
        notes=(
            "Wavelengths are in vacuum. A band edge belongs to the band above it. Frequencies "
            "are c / wavelength, c = 299 792 458 m/s.",
        ),
        sources=(_BAND_SOURCE, _CWDM_SOURCE),
        verify=("ITU-T G.694.2 and G-series Supplement 39",),
        formats=("wide", "letter", "a4"),
        data=(band_table(), cwdm_table()),
        category="Fiber and optical",
        revision=3,  # r3: IBM Plex and the new logo
    )


# --- DWDM ------------------------------------------------------------------------------------


def grid_rows() -> list[tuple[str, ...]]:
    """Each fixed grid: its spacing in GHz and in nm at 1550 nm, and how many channels it
    fits in the C and L bands.

    >>> grid_rows()[-1]
    ('100 GHz', '0.80 nm', '42', '70')
    """
    return [(f"{s:g} GHz", f"{grid.spacing_nm(s):.2f} nm", f"{len(grid.fixed_grid(s, 'C'))}",
             f"{len(grid.fixed_grid(s, 'L'))}") for s in grid.FIXED_SPACINGS_GHZ]  # fmt: skip


def grid_table() -> DataTable:
    """The fixed grids as data.

    >>> grid_table().rows[2]["c_band_channels"]
    87
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"grid-{s:g}-ghz".replace(".", "-"), "spacing_ghz": s,
         "spacing_nm": round(grid.spacing_nm(s), 3),
         "c_band_channels": len(grid.fixed_grid(s, "C")),
         "l_band_channels": len(grid.fixed_grid(s, "L")), "source": _GRID_SOURCE}
        for s in grid.FIXED_SPACINGS_GHZ)  # fmt: skip
    return DataTable("grids", "Fixed DWDM grids", "spacing_ghz",
                     (Field("spacing_ghz", "Spacing", "GHz"), Field("spacing_nm", "At 1550 nm",
                                                                     "nm"),
                      Field("c_band_channels", "Channels in C"),
                      Field("l_band_channels", "Channels in L")), rows)  # fmt: skip


def plan_slots() -> list[grid.Slot]:
    """An example flexible-grid plan: 100G in 50 GHz, 400G in 75 GHz and 800G in 112.5 GHz
    slots, packed edge to edge above 193.1 THz."""
    out: list[grid.Slot] = []
    edge = grid.ANCHOR_THZ
    for width in (50.0, 50.0, 75.0, 75.0, 112.5):
        center = edge + width / 2000
        out.append(grid.slot_at(round(center, 6), width))
        edge += width / 1000
    return out


_PLAN_NAMES = ("100G", "100G", "400G", "400G", "800G")


def passband_rows() -> list[tuple[str, str, str]]:
    """How wide a channel's passband is after passing a number of WSSs, and whether a
    60 GHz signal still fits.

    >>> passband_rows()[0]
    ('1', '75.0 GHz', 'yes')
    """
    out = []
    for n in _PASSES:
        bw = cascade_passband_ghz([WSS] * n)
        out.append((f"{n}", f"{bw:.1f} GHz", "yes" if bw >= _SIGNAL_GHZ else "no"))
    return out


def passband_table() -> DataTable:
    """The cascade as data.

    >>> passband_table().rows[-1]["fits"]
    False
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"passes-{n}", "passes": n,
         "passband_ghz": round(cascade_passband_ghz([WSS] * n), 1),
         "fits": cascade_passband_ghz([WSS] * n) >= _SIGNAL_GHZ,
         "source": "optical.filters super-Gaussian cascade of an illustrative 75 GHz WSS "
                   "(order 3), not a measured shape"} for n in _PASSES)  # fmt: skip
    return DataTable("passband", "ROADM passband narrowing", "passes",
                     (Field("passes", "WSS passes"), Field("passband_ghz", "3 dB passband", "GHz"),
                      Field("fits", f"A {_SIGNAL_GHZ:g} GHz signal fits")), rows)  # fmt: skip


def _dwdm_drawing() -> Drawing:
    """The grids table, the flexible-grid plan and the ROADM passband."""
    grids = Table("Fixed grids (anchor 193.1 THz)",
                  [Column("Spacing", 26), Column("At 1550 nm", 26, "end"),
                   Column("C band", 22, "end"), Column("L band", 22, "end")],
                  grid_rows(), size=FONT_MM)  # fmt: skip
    plan = grid.plan_drawing(plan_slots(), names=_PLAN_NAMES, width_mm=170.0,
                             title="A flexible-grid plan: 100G, 400G and 800G")  # fmt: skip
    cascade = passband_drawing([WSS] * 8, signal_ghz=_SIGNAL_GHZ, width_mm=150.0, height_mm=70.0,
                               title="Eight WSS passes through ROADMs")  # fmt: skip
    narrowing = Table("Passband after N WSS passes",
                      [Column("Passes", 18, "end"), Column("3 dB width", 28, "end"),
                       Column(f"{_SIGNAL_GHZ:g} GHz fits", 26, "middle")],
                      passband_rows(), size=FONT_MM)  # fmt: skip
    flex = paragraph(
        "The flexible grid centers a slot on 193.1 THz + n × 6.25 GHz and makes it m × 12.5 GHz "
        "wide, so each channel takes only the spectrum its rate needs.",
        170.0,
        FONT_MM,
    )
    return compose([[table(grids), column([drawing(plan), flex], GAP_MM / 2)],
                    [drawing(cascade), table(narrowing)]],
                   "DWDM grids and ROADM passbands")  # fmt: skip


def dwdm_grids() -> ReferenceSheet:
    """The DWDM grids and how ROADMs narrow a channel's passband.

    >>> s = dwdm_grids()
    >>> s.slug, s.category
    ('dwdm-grids', 'Fiber and optical')
    """
    eight = cascade_passband_ghz([WSS] * 8)
    alt = (
        "Table of fixed DWDM grids: "
        + "; ".join(f"{r[0]} ({r[1]}), {r[2]} channels in C, {r[3]} in L" for r in grid_rows())
        + ". A spectrum chart of a flexible-grid plan of two 100G 50 GHz, two 400G 75 GHz and "
        "one 800G 112.5 GHz slots edge to edge. A passband chart of eight passes through a "
        f"75 GHz WSS, {eight:.1f} GHz wide at 3 dB against a {_SIGNAL_GHZ:g} GHz signal. Table "
        "of the passband after N passes: "
        + "; ".join(f"{r[0]} passes {r[1]}" for r in passband_rows())
        + "."
    )
    return ReferenceSheet(
        slug="dwdm-grids",
        title="DWDM grids and ROADM passbands",
        lede=(
            "Every DWDM grid is anchored at 193.1 THz. A fixed grid spaces channels 12.5 to "
            "100 GHz apart; the flexible grid sizes each slot to its signal. Each ROADM a "
            "channel passes narrows its passband, so a long chain needs wider slots."
        ),
        body=_dwdm_drawing(),
        revision=5,  # r5: lines end inside their arrowheads
        alt=alt,
        notes=(
            "Channel counts are the channels whose whole spacing fits inside the band. "
            "The WSS shape is illustrative (a super-Gaussian of order 3, 75 GHz at 3 dB): take "
            "the passband and order from the data sheet of the ROADMs on the route.",
        ),
        sources=(_GRID_SOURCE, _BAND_SOURCE, str(passband_table().rows[0]["source"])),
        verify=("ITU-T G.694.1 (10/2020)",),
        formats=("wide", "letter", "a4"),
        data=(grid_table(), passband_table()),
        category="Fiber and optical",
    )
