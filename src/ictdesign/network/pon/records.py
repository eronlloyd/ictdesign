"""An FTTH design as flat records with stable ids: the layers a GIS writes and the objects an
inventory (NetBox) keeps, in one shared schema.

``records(design)`` turns a ``network.pon.ftth.FtthDesign`` into an ``FtthRecords``: one
record per cable, FAT, FDH, splice case, splitter and ONT, each with an ``id``, the
library's ``name`` and the fields both the QGIS plugin (plantbox-qgis) and the NetBox plugin
read. Points are on the site grid (mm, x east, y south), as everywhere in the library; a GIS
places them with ``Site.to_crs``. The record set is a serialized model (``ictdesign.serialize``,
format ``ictdesign.ftth-records``, schema 1), so its JSON Schema is
``serialize.schema_file("ftth-records")``.

**Ids.** An ``id`` is ``<kind>:<name>`` (``fat:FAT-1.04``): unique within a design, the same
for the same design every time. A designer's edits and re-runs will need ids that outlive a
redesign and are never reused; until the library keeps them, a tool that stores records
should keep its own key beside this one.

>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.spaces.streets import neighborhood
>>> r = records(design(neighborhood(parcels=120, seed=7)))
>>> len(r.cables), len(r.fats), len(r.fdhs), len(r.splitters), len(r.onts)
(132, 24, 1, 5, 120)
>>> o = r.onts[0]
>>> o.id, o.address, o.fat, o.olt_port, o.output
('ont:ONT-P-0001', '100 Ash St', 'FAT-1.24', 'OLT-1/5', 12)
>>> c = r.cables[0]
>>> c.id, c.level, c.fibers, c.working, c.length_m
('cable:F1-1', 'F1', 12, 5, 32.0)
>>> from ictdesign.serialize import from_dict, to_dict
>>> from_dict(to_dict(r)) == r
True
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

if TYPE_CHECKING:
    from .ftth import FtthDesign

__all__ = ["CableRecord", "FatRecord", "FdhRecord", "SpliceCaseRecord", "SplitterRecord",
           "OntRecord", "FtthRecords", "records"]  # fmt: skip

Level = Literal["F1", "F2", "distribution", "drop"]


@dataclass(frozen=True)
class CableRecord:
    """A cable: its ``id`` and ``name``; its ``level``; where it starts (``a``) and ends
    (``b``), by name; its fiber count (``fibers``) and ``working`` fibers; its ``length_m``
    with slack; the cable it is spliced onto (``parent``, "" for none); the FATs it serves on
    its way (``fats``); and its route (``points``, mm, from ``a``)."""

    id: str
    name: str
    level: Level
    a: str
    b: str
    fibers: int
    working: int
    length_m: float
    parent: str = ""
    fats: tuple[str, ...] = ()
    points: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class FatRecord:
    """A fiber access terminal: its ``id`` and ``name``, its ``point`` (mm), the ``street`` it
    stands on, its ``fdh`` and the ``parcels`` it serves, port 1 on."""

    id: str
    name: str
    point: tuple[float, float]
    street: str
    fdh: str
    parcels: tuple[str, ...] = ()


@dataclass(frozen=True)
class FdhRecord:
    """A fiber distribution hub: its ``id`` and ``name``, its ``point`` (mm), the
    ``splice_case`` its F2 comes from, its ``fats`` and its ``splitters``."""

    id: str
    name: str
    point: tuple[float, float]
    splice_case: str
    fats: tuple[str, ...] = ()
    splitters: tuple[str, ...] = ()


@dataclass(frozen=True)
class SpliceCaseRecord:
    """A splice case: its ``id`` and ``name``, its ``point`` (mm) and the ``fdhs`` it
    feeds."""

    id: str
    name: str
    point: tuple[float, float]
    fdhs: tuple[str, ...] = ()


@dataclass(frozen=True)
class SplitterRecord:
    """A splitter in a hub: its ``id`` and ``name``, its ``fdh``, its ratio (``split``, the
    outputs of a 1:n splitter), the OLT port it hangs on (``olt_port``), the ONTs on its
    outputs (``onts``, output 1 on) and its port's fixed attenuator (``attenuator_db``)."""

    id: str
    name: str
    fdh: str
    split: int
    olt_port: str
    onts: tuple[str, ...] = ()
    attenuator_db: float = 0.0


@dataclass(frozen=True)
class OntRecord:
    """An ONT at a parcel: its ``id`` and ``name``; the ``parcel`` (by id), its ``address``
    and its centroid (``point``, mm); its ``fat`` and ``fat_port``; its ``fdh``, ``splitter``
    and ``output``; its ``olt_port``; its fiber ``length_m`` from the OLT; its downstream
    worst-case loss (``max_loss_db``) and margin over the receiver's sensitivity
    (``margin_db``); and its addresses (``ip``, ``ip6``, ``wan``, ``prefix``)."""

    id: str
    name: str
    parcel: str
    address: str
    point: tuple[float, float]
    fat: str
    fat_port: int
    fdh: str
    splitter: str
    output: int
    olt_port: str
    length_m: float
    max_loss_db: float | None = None
    margin_db: float | None = None
    ip: str = ""
    ip6: str = ""
    wan: str = ""
    prefix: str = ""


@dataclass(frozen=True)
class FtthRecords:
    """An FTTH design's records (see the module): the PON class, the site's ``crs`` and
    ``origin_m`` (``spaces.site.Site``), and its cables, FATs, FDHs, splice cases, splitters
    and ONTs."""

    pon_class: str
    crs: str = ""
    origin_m: tuple[float, float] = (0.0, 0.0)
    cables: tuple[CableRecord, ...] = ()
    fats: tuple[FatRecord, ...] = ()
    fdhs: tuple[FdhRecord, ...] = ()
    splice_cases: tuple[SpliceCaseRecord, ...] = ()
    splitters: tuple[SplitterRecord, ...] = ()
    onts: tuple[OntRecord, ...] = ()


def _xy(p) -> tuple[float, float]:
    return (round(float(p[0]), 3), round(float(p[1]), 3))


def records(design: FtthDesign) -> FtthRecords:
    """The records of an FTTH design (see the module).

    Parameters
    ----------
    design
        A ``network.pon.ftth.FtthDesign``.

    Returns
    -------
    FtthRecords
        Its records, in the design's order.
    """
    budgets = design.budgets()
    parcels = {p.id: p for p in design.site.parcels}
    onts = []
    for o in design.onts:
        b = budgets.get(o.name)
        onts.append(OntRecord(
            f"ont:{o.name}", o.name, o.parcel, o.address, _xy(parcels[o.parcel].centroid),
            o.fat, o.fat_port, o.fdh, o.splitter, o.output, o.olt_port, round(o.length_m, 2),
            round(b.downstream.max_loss_db, 2) if b else None,
            round(b.downstream.sensitivity_margin_db, 2) if b else None,
            o.ip, o.ip6, o.wan, o.prefix))  # fmt: skip
    return FtthRecords(
        design.pon_class,
        design.site.crs,
        _xy(design.site.origin_m),
        tuple(CableRecord(f"cable:{c.name}", c.name, cast("Level", c.level), c.a, c.b,
                          c.fibers, c.working,
                          round(c.length_m, 2), c.parent, tuple(c.fats),
                          tuple((int(x), int(y)) for x, y in c.points))
              for c in design.cables),
        tuple(FatRecord(f"fat:{f.name}", f.name, _xy(f.point), f.street, f.fdh,
                        tuple(f.parcels)) for f in design.fats),
        tuple(FdhRecord(f"fdh:{h.name}", h.name, _xy(h.point), h.splice_case, tuple(h.fats),
                        tuple(h.splitters)) for h in design.fdhs),
        tuple(SpliceCaseRecord(f"splice-case:{s.name}", s.name, _xy(s.point), tuple(s.fdhs))
              for s in design.splice_cases),
        tuple(SplitterRecord(f"splitter:{s.name}", s.name, s.fdh, design.split, s.olt_port,
                             tuple(s.onts), s.attenuator_db) for s in design.splitters),
        tuple(onts),
    )  # fmt: skip
