"""Wi-Fi access points as placed, cabled and powered devices (#571, step 4).

An ``AccessPointType`` (``data/access_points.toml``, or a row of the user's own) is a
``cabling.devices.DeviceType`` of kind ``ap`` with its Wi-Fi ``generation`` and its
``Radio``\\s: each radio's band (a Wi-Fi band of ``bands``), spatial streams, planned
conducted power per chain and integrated antenna gain. An ``AccessPoint`` is a
``cabling.devices.Device`` placed on the floor plan, at the ceiling unless given a height, on
the jacks of a wireless outlet; so it is patched, powered and checked as any device is
(``cabling.devices.services``, ``poe_budget``, ``check``), and listed in an access point
schedule here.

>>> t = access_point_type("wifi6e-tri-band")
>>> t.generation, t.standard, t.pd_class, [r.band for r in t.radios]
('wifi6e', 'IEEE 802.11ax', 5, ['wifi-2g4', 'wifi-5g', 'wifi-6g'])
>>> r = t.radios[2]
>>> r.band_info.name, r.streams, r.eirp_dbm
('Wi-Fi 6 GHz (U-NII-5 to U-NII-8)', 2, 23.0)
>>> ap = AccessPoint("AP-1", 6000, 7000, outlet="2-AP1")
>>> ap.kind, ap.device_type.slug, ap.bands_ghz()
('ap', 'wifi6-2x2', '2.4/5')

``channels`` lists a band's channels at a width, with the ones that need radar detection (DFS)
marked, and ``assign_channels`` gives each access point one, keeping those that share a channel
as far apart as it can.

Every type here is a generic planning row: take a maker's figures, and its antenna patterns,
from its data sheet, as a type of your own.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from ...cabling.devices import Device, DeviceError, DeviceType, services
from ...data import rows
from ...draw.sheets import Column, Table
from ...schedules import csv_text
from ...spaces.floor import Layout
from .antennas import AntennaType
from .bands import Band, band

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .coverage import Coverage
    from .materials import Wall
    from .propagation import PathModel


__all__ = ["GENERATIONS", "ENVIRONMENTS", "Radio", "AccessPointType", "access_point_types",
           "access_point_type", "AccessPoint", "access_points", "coverage", "SCHEDULE_HEADER",
           "schedule", "schedule_csv", "schedule_table", "WIDTHS_MHZ", "Channel", "channels",
           "ChannelPlan", "assign_channels"]  # fmt: skip

GENERATIONS = {"wifi5": "IEEE 802.11ac", "wifi6": "IEEE 802.11ax", "wifi6e": "IEEE 802.11ax",
               "wifi7": "IEEE 802.11be"}  # fmt: skip
ENVIRONMENTS = ("indoor", "outdoor")
WIDTHS_MHZ = (20, 40, 80, 160, 320)


@dataclass(frozen=True, slots=True)
class Radio:
    """One radio of an access point: its ``band`` (a slug of ``bands``), spatial ``streams``,
    the most conducted power per chain it is planned at (``tx_dbm``, before regulatory
    limits) and its integrated antenna's ``gain_dbi``."""

    band: str
    streams: int = 2
    tx_dbm: float = 20.0
    gain_dbi: float = 4.0
    source: str = ""

    def __post_init__(self):
        if self.band_info.service != "wifi":
            raise DeviceError(f"A Wi-Fi radio's band is a Wi-Fi band, not {self.band!r}.")
        if self.streams < 1:
            raise DeviceError("A radio has at least one spatial stream.")

    @property
    def band_info(self) -> Band:
        """Its band."""
        return band(self.band)

    @property
    def eirp_dbm(self) -> float:
        """Its EIRP per chain: conducted power plus antenna gain, in dBm."""
        return round(self.tx_dbm + self.gain_dbi, 2)

    def antenna(self, mounting: str = "ceiling") -> AntennaType:
        """Its integrated antenna as an ``antennas.AntennaType`` over its band, for coverage:
        a ceiling omni (pointing down, 70° vertical beamwidth, 40° tilt) on a ceiling, or an
        upright omni (40°) on a wall or pole, each at the radio's ``gain_dbi``. Generic
        patterns, typical of integrated access point antennas; a maker's pattern file
        (``antennas.read_msi``) replaces it."""
        return _antenna(self.band, self.gain_dbi, mounting == "ceiling")

    @property
    def ghz(self) -> str:
        """Its band in GHz, as a name reads it: ``2.4``, ``5``, ``6``."""
        lo = self.band_info.low_mhz / 1000
        return f"{lo:.1f}" if lo < 3 else f"{round(lo)}"


@cache
def _antenna(band_slug: str, gain_dbi: float, ceiling: bool) -> AntennaType:
    b = band(band_slug)
    if ceiling:
        return AntennaType(f"ap-{band_slug}-ceiling", f"Access point antenna, {b.name}",
                           "ceiling-omni", gain_dbi, (b.low_mhz, b.high_mhz), _PATTERN,
                           v_beamwidth_deg=70, downtilt_deg=40, front_to_back_db=15)  # fmt: skip
    return AntennaType(f"ap-{band_slug}-omni", f"Access point antenna, {b.name}", "omni",
                       gain_dbi, (b.low_mhz, b.high_mhz), _PATTERN, v_beamwidth_deg=40,
                       front_to_back_db=25)  # fmt: skip


_PATTERN = ("Parabolic main lobe, 3GPP TR 38.901 table 7.3-1 and ITU-R F.1336; beamwidths "
            "typical of integrated access point antennas; needs validation")  # fmt: skip


@dataclass(frozen=True)
class AccessPointType(DeviceType):
    """A Wi-Fi access point type: a ``DeviceType`` of kind ``ap`` with its ``generation`` (one
    of ``GENERATIONS``), ``environment`` (indoor or outdoor) and ``radios``."""

    generation: str = "wifi6"
    environment: str = "indoor"
    radios: tuple[Radio, ...] = ()

    def __post_init__(self):
        DeviceType.__post_init__(self)
        if self.kind != "ap":
            raise DeviceError(f"{self.slug}: an access point type is of kind ap.")
        if self.generation not in GENERATIONS:
            raise DeviceError(
                f"{self.slug}: unknown generation {self.generation!r}; one of "
                f"{', '.join(GENERATIONS)}."
            )
        if self.environment not in ENVIRONMENTS:
            raise DeviceError(f"{self.slug}: environment is indoor or outdoor.")
        if not self.radios:
            raise DeviceError(f"{self.slug} has no radios.")

    @property
    def standard(self) -> str:
        """The IEEE 802.11 amendment of its generation."""
        return GENERATIONS[self.generation]


@cache
def _types() -> dict[str, AccessPointType]:
    radios: dict[str, list[Radio]] = {}
    for r in rows("access_points", "radio"):
        radios.setdefault(r["access_point"], []).append(
            Radio(r["band"], int(r["streams"]), float(r["tx_dbm"]), float(r["gain_dbi"]),
                  r["source"])
        )  # fmt: skip
    return {
        r["slug"]: AccessPointType(
            r["slug"], r["name"], "ap", int(r["ports"]), r.get("pd_class"), r.get("draw_w"),
            r["mounting"], r["source"], r["generation"], r["environment"],
            tuple(radios.get(r["slug"], ())))
        for r in rows("access_points", "access_point")
    }  # fmt: skip


def access_point_types(generation: str | None = None) -> tuple[AccessPointType, ...]:
    """The access point types of ``data/access_points.toml``, or those of one generation.

    Parameters
    ----------
    generation
        One of ``GENERATIONS``, or None for all.

    Returns
    -------
    tuple[AccessPointType, ...]
        The types.

    >>> [t.slug for t in access_point_types("wifi6")]
    ['wifi6-2x2', 'wifi6-outdoor']
    """
    return tuple(t for t in _types().values() if generation in (None, t.generation))


def access_point_type(slug: str) -> AccessPointType:
    """An access point type by its slug.

    Parameters
    ----------
    slug
        The type's slug.

    Returns
    -------
    AccessPointType
        The type.

    Raises
    ------
    DeviceError
        There is no such type.
    """
    try:
        return _types()[slug]
    except KeyError:
        raise DeviceError(
            f"Unknown access point type {slug!r}; one of {', '.join(_types())}."
        ) from None


@dataclass
class AccessPoint(Device):
    """A Wi-Fi access point on the plan: a ``cabling.devices.Device`` whose ``type`` is an
    ``AccessPointType`` (a slug or one of your own), at the ceiling unless ``height_mm`` says
    otherwise."""

    type: str | DeviceType = "wifi6-2x2"

    def __post_init__(self):
        Device.__post_init__(self)
        if not isinstance(self.device_type, AccessPointType):
            raise DeviceError(f"Access point {self.tag}: {self.device_type.slug} isn't an access "
                              "point type.")  # fmt: skip

    @property
    def ap_type(self) -> AccessPointType:
        """Its access point type."""
        t = self.device_type
        assert isinstance(t, AccessPointType)
        return t

    @property
    def radios(self) -> tuple[Radio, ...]:
        """Its radios."""
        return self.ap_type.radios

    def bands_ghz(self) -> str:
        """Its radios' bands in GHz, as ``2.4/5/6``."""
        return "/".join(r.ghz for r in self.radios)

    def streams(self) -> str:
        """Its radios' spatial streams, as ``2x2, 4x4``."""
        return ", ".join(f"{r.streams}x{r.streams}" for r in self.radios)


def access_points(layout: Layout) -> list[AccessPoint]:
    """The layout's access points, from ``layout.devices``.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[AccessPoint]
        The access points, in layout order.
    """
    return [d for d in layout.devices if isinstance(d, AccessPoint)]


SCHEDULE_HEADER = ("Tag", "Type", "Standard", "Bands (GHz)", "Streams", "Space", "Height (mm)",
                   "Outlet", "Cables", "Switch ports", "PoE class", "Draw (W)")  # fmt: skip


def _height_mm(layout: Layout, ap: AccessPoint) -> float:
    if ap.height_mm is not None:
        return float(ap.height_mm)
    space = next(
        (s for s in layout.spaces if s.holds((ap.x_mm, ap.y_mm, ap.x_mm, ap.y_mm))
         and s.kind == "work-area"), None)  # fmt: skip
    if space is not None and space.ceiling_mm is not None:
        return float(space.ceiling_mm)
    return float(layout.floor.ceiling_mm)


def schedule(layout: Layout) -> list[tuple]:
    """The access point schedule: a row for each access point, in tag order, with the columns
    of ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[tuple]
        The rows.
    """
    from ...cabling.devices import device_space, switch_ports

    by_device: dict[str, list] = {}
    for s in services(layout):
        by_device.setdefault(s.device, []).append(s)
    out = []
    for ap in sorted(access_points(layout), key=lambda a: a.tag):
        t = ap.ap_type
        svs = by_device.get(ap.tag, [])
        w = ap.power_w
        out.append((
            ap.tag, t.name, t.standard, ap.bands_ghz(), ap.streams(), device_space(layout, ap),
            round(_height_mm(layout, ap)), ap.outlet,
            ", ".join(s.panel_port for s in svs if s.panel_port), switch_ports(svs),
            "" if ap.pd_class is None else ap.pd_class, "" if w is None else f"{w:g}",
        ))  # fmt: skip
    return out


def schedule_csv(layout: Layout) -> str:
    """The access point schedule as CSV text: a header row, then ``schedule``'s rows.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    from ...spaces.keys import served_device_key

    return csv_text(
        SCHEDULE_HEADER,
        schedule(layout),
        map(served_device_key, sorted(access_points(layout), key=lambda a: a.tag)),
    )


def schedule_table(
    layout: Layout, *, text_mm: float = 2.0, title: str = "Access point schedule"
) -> Table:
    """The access point schedule as a ``draw.sheets.Table``, to place on a sheet.

    Parameters
    ----------
    layout
        The floor layout.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Tag", 14), Column("Type", 56), Column("Bands", 18), Column("Streams", 26),
            Column("Space", 26), Column("Height", 16, "end"), Column("Outlet", 16),
            Column("Cables", 34), Column("Switch ports", 26), Column("Class", 12, "end"),
            Column("Draw", 12, "end")]  # fmt: skip
    rows_: list[tuple[str, ...]] = [
        tuple(str(c) for c in (r[0], r[1], f"{r[3]} GHz", r[4], r[5], f"{r[6]} mm", r[7], r[8],
                               r[9], r[10], f"{r[11]} W" if r[11] else ""))
        for r in schedule(layout)
    ]  # fmt: skip
    note = ("Generic planning types: radios, power and patterns from the maker's data sheet "
            "replace them. Heights are above the finished floor; classes are IEEE 802.3 PoE "
            "classes.")  # fmt: skip
    return Table(title, cols, rows_, text_mm, notes=[note])


def coverage(
    layout: Layout,
    band_name: str = "5 GHz",
    *,
    mhz: float | None = None,
    walls: "Sequence[Wall]" = (),
    model: "PathModel | None" = None,
    cell_mm: float = 1000.0,
    rx_height_m: float = 1.0,
    rx_gain_dbi: float = 0.0,
    critical: Sequence[Sequence[tuple[float, float]]] = (),
) -> "Coverage":
    """The predicted coverage of the layout's access points in one band: every access point
    with a radio in ``band_name`` radiates its planned ``tx_dbm`` (per chain) through its
    integrated antenna (``Radio.antenna``) from where it stands on the plan, at its height (the
    ceiling's unless it gives one), and each cell of the floor gets its best server, as
    ``coverage.coverage`` works it out for a DAS. ``walls`` and ``model`` are as there; ``mhz``
    defaults to the middle of the band. The result is a ``coverage.Coverage``, so its shares,
    margins, calibration and heat map (``heatmap.heat_layer``) work as they do for a DAS.

    Parameters
    ----------
    layout
        The floor layout, with its access points in ``layout.devices``.
    band_name
        A Wi-Fi band, by slug, name or alias (``"2.4 GHz"``, ``"5 GHz"``, ``"6 GHz"``).
    mhz
        The frequency to predict at; the middle of the band by default.
    walls
        The ``materials.Wall`` objects on the plan.
    model
        The path loss model; ``propagation.default_model`` by default.
    cell_mm
        The side of each cell.
    rx_height_m
        The height of the client's antenna above the floor.
    rx_gain_dbi
        The gain of the client's antenna.
    critical
        Areas that must be covered, as polygons in plan mm.

    Returns
    -------
    coverage.Coverage
        The level in every cell, with the access point's tag as its server.

    Raises
    ------
    DeviceError
        No access point has a radio in the band.

    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> lay = Layout(Floor("Level 2", rect(0, 0, 30000, 15000)))
    >>> lay.devices += [AccessPoint("AP-1", 7500, 7500), AccessPoint("AP-2", 22500, 7500)]
    >>> c = coverage(lay, "5 GHz", cell_mm=2500)
    >>> len(c.cells), c.servers(), c.at(7500, 7500).dbm
    (72, {'AP-1': 36, 'AP-2': 36}, -29.8)
    >>> c.share(-67.0)
    1.0
    """
    from .coverage import Coverage, Source, predict
    from .placement import PlacedAntenna
    from .propagation import default_model

    b = band(band_name)
    lo, hi = b.low_mhz, b.high_mhz
    f = (lo + hi) / 2 if mhz is None else mhz
    if not lo <= f <= hi:
        raise DeviceError(f"{f:g} MHz is outside {b.name}.")
    sources = []
    for ap in access_points(layout):
        for r in ap.radios:
            if r.band != b.slug:
                continue
            h_m = _height_mm(layout, ap) / 1000
            mount = ap.ap_type.mounting
            sources.append(Source(ap.tag, r.antenna(mount), PlacedAntenna(ap.tag, ap.x_mm,
                                  ap.y_mm, height_m=h_m), r.tx_dbm))  # fmt: skip
    if not sources:
        raise DeviceError(f"No access point on {layout.floor.name} has a {b.name} radio.")
    walls = tuple(walls)
    model = model or default_model(f, walls=bool(walls))
    cells = predict(sources, mhz=f, outline=layout.floor.outline, walls=walls, model=model,
                    cell_mm=cell_mm, rx_height_m=rx_height_m, rx_gain_dbi=rx_gain_dbi,
                    critical=critical)  # fmt: skip
    return Coverage(f, cell_mm, model.loss(distance_m=1, mhz=f).model, tuple(cells))


@dataclass(frozen=True, slots=True)
class Channel:
    """A Wi-Fi channel: its ``number``, the ``band`` (a slug of ``bands``) it is in, its
    ``width_mhz`` and ``center_mhz``, whether any of it needs radar detection (``dfs``), and the
    ``segments`` of the band it touches."""

    number: int
    band: str
    width_mhz: int
    center_mhz: float
    dfs: bool = False
    segments: tuple[str, ...] = ()

    @property
    def edges_mhz(self) -> tuple[float, float]:
        """Its lowest and highest frequency."""
        half = self.width_mhz / 2
        return self.center_mhz - half, self.center_mhz + half


def channels(band_name: str = "5 GHz", width_mhz: int = 20, *, dfs: bool = True,
             exclude: tuple[str, ...] = ("U-NII-4",)) -> tuple[Channel, ...]:  # fmt: skip
    """The channels of a Wi-Fi band that don't overlap one another, at one width, from the
    ``wifi_channels`` of ``data/rf_bands.toml`` (United States).

    Parameters
    ----------
    band_name
        A Wi-Fi band, by slug, name or alias (``"2.4 GHz"``, ``"5 GHz"``, ``"6 GHz"``).
    width_mhz
        The channel width: one of ``WIDTHS_MHZ``. 320 MHz is the first of the band's two
        overlapping sets.
    dfs
        False to leave out the channels that need radar detection.
    exclude
        Segments of the band to keep out of; U-NII-4 by default, which is indoor only and which
        many clients can't use.

    Returns
    -------
    tuple[Channel, ...]
        The channels, lowest first; empty where the band has none that wide.

    Raises
    ------
    DeviceError
        Not a Wi-Fi band, or not a channel width.

    >>> [c.number for c in channels("5 GHz", 40, dfs=False)]
    [38, 46, 151, 159]
    >>> len(channels("5 GHz", 40)), len(channels("6 GHz", 80)), len(channels("2.4 GHz"))
    (12, 14, 3)
    """
    if width_mhz not in WIDTHS_MHZ:
        raise DeviceError(f"A Wi-Fi channel is {', '.join(map(str, WIDTHS_MHZ))} MHz wide.")
    b = band(band_name)
    if b.service != "wifi":
        raise DeviceError(f"{b.name} is not a Wi-Fi band.")
    bonded = width_mhz // 20
    out = []
    for r in rows("rf_bands", "wifi_channels"):
        if r["band"] != b.slug or width_mhz > r["max_width_mhz"]:
            continue
        for i in range(r["count"] // bonded):
            low = r["first"] + r["step"] * bonded * i
            number = low + r["step"] * (bonded - 1) // 2
            center = float(r["base_mhz"] + 5 * number)
            lo, hi = center - width_mhz / 2, center + width_mhz / 2
            touched = [s for s in b.segments if s.mhz and s.mhz[0] < hi and s.mhz[1] > lo]
            names = tuple(s.name for s in touched)
            radar = any(s.dfs for s in touched)
            if (radar and not dfs) or set(names) & set(exclude):
                continue
            out.append(Channel(number, b.slug, width_mhz, center, radar, names))
    return tuple(out)


@dataclass(frozen=True, slots=True)
class ChannelPlan:
    """The ``channels`` given to the access points, by tag, and for each access point that has
    to share its channel, the distance to the nearest other one on it (``reuse_m``)."""

    channels: dict[str, Channel]
    reuse_m: dict[str, float]

    @property
    def used(self) -> tuple[int, ...]:
        """The channel numbers in use, lowest first."""
        return tuple(sorted({c.number for c in self.channels.values()}))

    @property
    def closest_m(self) -> float | None:
        """The shortest distance between two access points on one channel, or None where no
        channel is shared."""
        return min(self.reuse_m.values(), default=None)


def assign_channels(
    layout: Layout,
    band_name: str = "5 GHz",
    width_mhz: int = 20,
    *,
    dfs: bool = True,
    exclude: tuple[str, ...] = ("U-NII-4",),
) -> ChannelPlan:
    """A channel for every access point with a radio in ``band_name``. They are taken in the
    order that puts each next one nearest those already done, and each gets the channel whose
    nearest user is farthest away (an unused one first, the lowest number on a tie). It is a
    first plan by distance on one floor: walls, the floors above and below and the neighbors'
    networks still need a survey.

    Parameters
    ----------
    layout
        The floor layout, with its access points in ``layout.devices``.
    band_name
        A Wi-Fi band, by slug, name or alias.
    width_mhz
        The channel width, one of ``WIDTHS_MHZ``.
    dfs
        False to leave out the channels that need radar detection.
    exclude
        Segments of the band to keep out of.

    Returns
    -------
    ChannelPlan
        The channels and the distances at which they are used again.

    Raises
    ------
    DeviceError
        No access point has a radio in the band, or the band has no channel that wide.

    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> lay = Layout(Floor("Level 2", rect(0, 0, 60000, 15000)))
    >>> lay.devices += [AccessPoint(f"AP-{i}", 7500 + 15000 * i, 7500) for i in range(4)]
    >>> plan = assign_channels(lay, "2.4 GHz")
    >>> {tag: c.number for tag, c in plan.channels.items()}, plan.closest_m
    ({'AP-0': 1, 'AP-1': 6, 'AP-2': 11, 'AP-3': 1}, 45.0)
    """
    b = band(band_name)
    pool = channels(band_name, width_mhz, dfs=dfs, exclude=exclude)
    if not pool:
        raise DeviceError(f"{b.name} has no {width_mhz} MHz channels to use.")
    left = sorted((ap for ap in access_points(layout) if any(r.band == b.slug for r in ap.radios)),
                  key=lambda ap: ap.tag)  # fmt: skip
    if not left:
        raise DeviceError(f"No access point on {layout.floor.name} has a {b.name} radio.")

    def apart_m(a: AccessPoint, c: AccessPoint) -> float:
        return math.hypot(a.x_mm - c.x_mm, a.y_mm - c.y_mm) / 1000

    done: list[tuple[AccessPoint, Channel]] = []
    while left:
        ap = left[0] if not done else min(
            left, key=lambda a: (min(apart_m(a, d) for d, _ in done), a.tag))  # fmt: skip
        left.remove(ap)
        nearest = {c.number: min((apart_m(ap, d) for d, u in done if u.number == c.number),
                                 default=math.inf) for c in pool}  # fmt: skip
        done.append((ap, max(pool, key=lambda c: (nearest[c.number], -c.number))))
    done.sort(key=lambda item: item[0].tag)
    reuse = {}
    for ap, ch in done:
        others = [apart_m(ap, d) for d, u in done if d is not ap and u.number == ch.number]
        if others:
            reuse[ap.tag] = round(min(others), 1)
    return ChannelPlan({ap.tag: ch for ap, ch in done}, reuse)
