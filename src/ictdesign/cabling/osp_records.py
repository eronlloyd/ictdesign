"""Outside plant as flat records with ids: the layers a GIS writes and the objects an inventory
(NetBox) keeps, in one schema shared by the QGIS and NetBox plugins.

An ``OspRecords`` holds one record per cable and per enclosure (FAT, FDH, splice case or
closure), for any fiber plant: backbone, campus, DCI, dark fiber or FTTH. A PON adds two
record kinds of its own, its splitters and its ONTs. Points are on the site grid (mm, x east,
y south), as everywhere in the library; a GIS places them with ``Site.to_crs``, from the
record set's ``crs`` and ``origin_m``. The record set is a serialized model
(``ictdesign.serialize``, format ``ictdesign.osp-records``, schema 1), so its JSON Schema is
``serialize.schema_file("osp-records")``.

* ``from_site(site)`` reads a site's placed cables and splice closures (``cabling.osp``).
* ``from_ftth(design)`` reads an FTTH design (``network.pon.ftth``).

**Ids.** An ``id`` is ``<kind>:<name>`` (``fat:FAT-1.04``, ``closure:SC-1``): unique within
a record set, the same for the same plant every time. A designer's edits and re-runs will
need ids that outlive a redesign and are never reused; until the library keeps them, a tool
that stores records keeps its own key beside this one.

>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.spaces.streets import neighborhood
>>> r = from_ftth(design(neighborhood(parcels=120, seed=7)))
>>> len(r.cables), len(r.enclosures), len(r.splitters), len(r.onts)
(132, 26, 5, 120)
>>> [e.kind for e in r.enclosures][-3:], r.enclosures[0].id
(['fat', 'fdh', 'splice-case'], 'fat:FAT-1.01')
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
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..network.pon.ftth import FtthDesign
    from ..spaces.site import Site

__all__ = ["LEVELS", "ENCLOSURE_KINDS", "CableRecord", "EnclosureRecord", "SplitterRecord",
           "OntRecord", "OspRecords", "from_site", "from_ftth"]  # fmt: skip

LEVELS = ("backbone", "F1", "F2", "distribution", "drop")
"""A cable's level: ``backbone`` for a placed site cable, the others in an FTTH design."""
ENCLOSURE_KINDS = ("closure", "splice-case", "fdh", "fat")
"""What an enclosure is: a splice closure on the site, or the splice case, fiber distribution
hub or fiber access terminal of an FTTH design."""


@dataclass(frozen=True)
class CableRecord:
    """A cable: its ``id`` and ``name``; its ``level`` (one of ``LEVELS``); where it starts
    (``a``) and ends (``b``), by name; its fiber count (``fibers``) and ``working`` fibers
    (0: not counted); its ``length_m`` (with slack); its cable type (``cable_type``, a row of
    ``cabling.osp.osp_cables``, "" for none named); the cable it is spliced onto (``parent``,
    "" for none); the enclosures it serves on its way (``serves``); and its route (``points``,
    mm, from ``a``)."""

    id: str
    name: str
    level: str
    a: str
    b: str
    fibers: int
    length_m: float
    working: int = 0
    cable_type: str = ""
    parent: str = ""
    serves: tuple[str, ...] = ()
    points: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class EnclosureRecord:
    """An enclosure: its ``id`` and ``name``; its ``kind`` (one of ``ENCLOSURE_KINDS``); its
    ``point`` (mm); where it stands (``at``: a structure or pole, or a street); its type
    (``enclosure_type``, a row of ``data/enclosures.toml``, "" for none named); the
    enclosure that feeds it (``parent``: a FAT's FDH, an FDH's splice case); what it serves
    (``serves``: a FAT's parcels, port 1 on, an FDH's FATs, a splice case's FDHs); its
    ``splitters``; and the splices made in it (``splices``, 0: not counted)."""

    id: str
    name: str
    kind: str
    point: tuple[float, float]
    at: str = ""
    enclosure_type: str = ""
    parent: str = ""
    serves: tuple[str, ...] = ()
    splitters: tuple[str, ...] = ()
    splices: int = 0


@dataclass(frozen=True)
class SplitterRecord:
    """A PON splitter in a hub: its ``id`` and ``name``, its ``fdh``, its ratio (``split``,
    the outputs of a 1:n splitter), the OLT port it hangs on (``olt_port``), the ONTs on its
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
    """A PON ONT at a parcel: its ``id`` and ``name``; the ``parcel`` (by id), its
    ``address`` and its centroid (``point``, mm); its ``fat`` and ``fat_port``; its ``fdh``,
    ``splitter`` and ``output``; its ``olt_port``; its fiber ``length_m`` from the OLT; its
    downstream worst-case loss (``max_loss_db``) and margin over the receiver's sensitivity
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
class OspRecords:
    """A site's outside plant as records (see the module): the site's ``crs`` and
    ``origin_m`` (``spaces.site.Site``), its ``cables`` and ``enclosures``, and for a PON its
    class (``pon_class``, "" for none), ``splitters`` and ``onts``."""

    crs: str = ""
    origin_m: tuple[float, float] = (0.0, 0.0)
    cables: tuple[CableRecord, ...] = ()
    enclosures: tuple[EnclosureRecord, ...] = ()
    pon_class: str = ""
    splitters: tuple[SplitterRecord, ...] = ()
    onts: tuple[OntRecord, ...] = ()


def _xy(p) -> tuple[float, float]:
    return (round(float(p[0]), 3), round(float(p[1]), 3))


def from_site(site: Site) -> OspRecords:
    """The records of a site's placed cables (``Site.cables``) and splice closures
    (``Site.closures``): each cable as a ``backbone`` cable along its pathways, from the
    structure or pole it starts at to the one it ends at, its length with slack; each
    closure at its structure or pole.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    OspRecords
        Its records, in the site's order.
    """
    from .osp import _pathways, length_m, marks, segments, splices

    ways = _pathways(site)
    places = {s.tag: (s.x_mm, s.y_mm) for s in site.structures}
    places |= {p.tag: (p.x_mm, p.y_mm) for p in site.poles}
    cables = []
    for c in site.cables:
        segs = segments(site, c)
        pts: list[tuple[int, int]] = []
        for s in segs:
            w = ways[s.pathway]
            run = w.points if getattr(w, "a", "") != s.end else w.points[::-1]
            for q in run:
                q2 = (round(q[0]), round(q[1]))
                if not pts or pts[-1] != q2:
                    pts.append(q2)
        ends = marks(site, c)
        cables.append(CableRecord(
            f"cable:{c.name}", c.name, "backbone", ends[0].at, ends[-1].at, c.type.fibers,
            round(length_m(site, c), 2), cable_type=c.cable, points=tuple(pts)))  # fmt: skip
    enclosures = tuple(
        EnclosureRecord(f"closure:{k.tag}", k.tag, "closure", _xy(places.get(k.at, (0, 0))),
                        at=k.at, enclosure_type=k.type, splices=splices(site, k))
        for k in site.closures)  # fmt: skip
    return OspRecords(site.crs, _xy(site.origin_m), tuple(cables), enclosures)


def from_ftth(design: FtthDesign) -> OspRecords:
    """The records of an FTTH design: its F1, F2, distribution and drop cables; its FATs,
    FDHs and splice cases as enclosures; its splitters and ONTs.

    Parameters
    ----------
    design
        A ``network.pon.ftth.FtthDesign``.

    Returns
    -------
    OspRecords
        Its records, in the design's order (FATs, then FDHs, then splice cases).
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
    cables = tuple(
        CableRecord(f"cable:{c.name}", c.name, c.level, c.a, c.b, c.fibers,
                    round(c.length_m, 2), working=c.working, parent=c.parent,
                    serves=tuple(c.fats), points=tuple((int(x), int(y)) for x, y in c.points))
        for c in design.cables)  # fmt: skip
    enclosures = (
        [EnclosureRecord(f"fat:{f.name}", f.name, "fat", _xy(f.point), at=f.street,
                         parent=f.fdh, serves=tuple(f.parcels)) for f in design.fats]
        + [EnclosureRecord(f"fdh:{h.name}", h.name, "fdh", _xy(h.point), parent=h.splice_case,
                           serves=tuple(h.fats), splitters=tuple(h.splitters))
           for h in design.fdhs]
        + [EnclosureRecord(f"splice-case:{s.name}", s.name, "splice-case", _xy(s.point),
                           serves=tuple(s.fdhs)) for s in design.splice_cases])  # fmt: skip
    splitters = tuple(
        SplitterRecord(f"splitter:{s.name}", s.name, s.fdh, design.split, s.olt_port,
                       tuple(s.onts), s.attenuator_db) for s in design.splitters)  # fmt: skip
    return OspRecords(design.site.crs, _xy(design.site.origin_m), cables, tuple(enclosures),
                      design.pon_class, splitters, tuple(onts))  # fmt: skip
