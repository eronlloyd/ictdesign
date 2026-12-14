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

Every type here is a generic planning row: take a maker's figures, and its antenna patterns,
from its data sheet, as a type of your own.
"""

from dataclasses import dataclass
from functools import cache

from ...cabling.devices import Device, DeviceError, DeviceType, services
from ...data import rows
from ...draw.sheets import Column, Table
from ...spaces.floor import Layout
from .bands import Band, band

__all__ = ["GENERATIONS", "ENVIRONMENTS", "Radio", "AccessPointType", "access_point_types",
           "access_point_type", "AccessPoint", "access_points", "SCHEDULE_HEADER", "schedule",
           "schedule_csv", "schedule_table"]  # fmt: skip

GENERATIONS = {"wifi5": "IEEE 802.11ac", "wifi6": "IEEE 802.11ax", "wifi6e": "IEEE 802.11ax",
               "wifi7": "IEEE 802.11be"}  # fmt: skip
ENVIRONMENTS = ("indoor", "outdoor")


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

    @property
    def ghz(self) -> str:
        """Its band in GHz, as a name reads it: ``2.4``, ``5``, ``6``."""
        lo = self.band_info.low_mhz / 1000
        return f"{lo:.1f}" if lo < 3 else f"{round(lo)}"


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
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(layout))
    return buffer.getvalue()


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
