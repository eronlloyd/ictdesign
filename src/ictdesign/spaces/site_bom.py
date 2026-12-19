"""What a site's outside plant is made of, and its schedules (#670, phase 6): one bill of
materials through the assembly framework (``parts.assembly``), and every schedule of the site
as sheet tables.

``occurrences(site)`` gives one ``parts.assembly.Occurrence`` for each piece of the plant,
keyed by what it is and its name, placed where it stands:

* each structure, by its type (``generic:handhole-30x48x36-t22``), and each pole by material,
  length and class (``generic:pole-wood-12.2m-class-4``);
* each guy's strand, by its length from its attachment to its anchor (m), and its anchor;
* each maintenance hole's racking (``pathways.vault_hardware.rackings``): the cable racks,
  arms, saddles, anchors and closure brackets on the wall its cables run along;
* each below-grade structure's duct end seals (``pathways.penetrations.duct_ends``): plugs,
  cable seals, multi-cable seals and innerduct seals;
* each pole's attachment hardware (``pathways.pole_hardware.attachments``): the strand
  clamps, dead-ends and guy attachments its spans and guys need, bolts, washers and nuts;
* each duct route's ducts (m of duct: ducts times length, by conduit type and size) and
  innerducts (m, by inside diameter);
* each span's strand (m) and each placed cable (m, with its slack, ``cabling.osp.length_m``);
* each splice closure, by its type;
* the tracer wire, test stations and warning tape ``pathways.locates.locating`` lays;
* each bond and ground of ``pathways.osp_bonding.bonds``, with a ground rod for each strand
  ground.

Lengths are along the plan, as the site's routes measure them, with no allowance for waste or
sag: add the project's own. ``bom`` totals the occurrences by part, ``bom_table`` is the bill as
a schedule. ``schedules(site)`` gives every schedule the site has (structures, duct routes,
duct positions, spans, sag chart, pole loading (poles whose spans give ``heights_m``), cables,
bonds, utility approaches) as ``draw.sheets.Table`` objects, the empty ones left out.

>>> from ictdesign.cabling.osp import Placement
>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.site import Site
>>> site = Site("Campus", structures=[Structure("HH-1", 0, 0, "handhole-30x48x36-t22"),
...                                   Structure("HH-2", 100000, 0, "handhole-30x48x36-t22")])
>>> site.pathways.append(DuctRoute("D-1", ((0, 0), (100000, 0)), a="HH-1", b="HH-2", ducts=2,
...                                elevation_mm=-610))
>>> site.cables.append(Placement("F-1", "loose-tube-144", ("D-1",)))
>>> for row in bom(site):
...     print(row[:3])
(2, 'each', 'generic:handhole-30x48x36-t22')
(200, 'm', 'generic:duct-pvc40-103')
(100, 'm', 'generic:osp-cable-loose-tube-144')
(100, 'm', 'generic:tracer-12-awg')
(100, 'm', 'generic:warning-tape-orange')
>>> [t.title for t in schedules(site)]
['Structures', 'Duct routes', 'Duct positions', 'Cables']
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import TYPE_CHECKING

from ..parts.assembly import Occurrence, PartType, Placement
from ..parts.assembly import bom as _bom

if TYPE_CHECKING:
    from ..draw import Drawing
    from ..draw.sheets import Table
    from .site import Site

__all__ = ["occurrences", "bom", "bom_table", "bom_drawing", "schedules"]


def _q(v: float) -> float:
    r = round(v, 3)
    return int(r) if r == int(r) else r


def _part(slug: str, name: str, kind: str, level: str = "element", unit: str = "each",
          source: str = "") -> PartType:  # fmt: skip
    return PartType(f"generic:{slug}", name, kind, level, unit, source=source)  # type: ignore[arg-type]


def _at(p: tuple[float, float]) -> Placement:
    return Placement(_q(p[0]), _q(p[1]))


def occurrences(site: Site) -> list[Occurrence]:
    """One occurrence for each piece of the site's outside plant, as the module describes.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[Occurrence]
        Structures, poles and guys, ducts, spans, cables, closures, locating, then bonds.
    """
    from ..cabling.enclosures import enclosure_type
    from ..cabling.osp import length_m
    from ..pathways import ductbank
    from ..pathways.aerial import Span, strand
    from ..pathways.locates import locating, locating_rule
    from ..pathways.osp_bonding import bonds
    from ..pathways.underground import DuctRoute

    out: list[Occurrence] = []
    for s in site.structures:
        t = s.structure_type
        out.append(
            Occurrence(
                f"structure:{s.tag}", _part(t.slug, t.label, s.kind, source=t.source), _at(s.point)
            )
        )
    from ..pathways.vault_hardware import rackings

    for r in rackings(site):
        s = next(s for s in site.structures if s.tag == r.structure)
        out.append(Occurrence(f"structure:{r.structure}/racking:{r.wall}", r.assembly_type(),
                              _at(s.point)))  # fmt: skip
    from ..pathways.penetrations import seal_assembly

    for s in site.structures:
        if s.below_grade:
            a = seal_assembly(site, s.tag)
            if a is not None:
                out.append(Occurrence(f"structure:{s.tag}/seals", a, _at(s.point)))
    from ..pathways.pole_hardware import attachments

    hardware: dict[str, list] = {}
    for hw in attachments(site):
        hardware.setdefault(hw.pole, []).append(hw)
    for p in site.poles:
        out.append(
            Occurrence(
                f"pole:{p.tag}",
                _part(
                    f"pole-{p.material}-{p.length_m:g}m-class-{p.pole_class}",
                    f"Pole, {p.material}, {p.length_m:g} m, class {p.pole_class}",
                    "pole",
                ),
                _at(p.point),
            )
        )
        for k, g in enumerate(p.guys, 1):
            st = strand(g.strand)
            out.append(
                Occurrence(
                    f"pole:{p.tag}/guy:{k}",
                    _part(
                        f"guy-strand-{g.strand}",
                        f"Guy strand, {st.label}",
                        "guy",
                        "accessory",
                        "m",
                        st.source,
                    ),
                    _at(p.point),
                    _q(math.hypot(g.height_m, g.lead_m)),
                )
            )
            out.append(
                Occurrence(
                    f"pole:{p.tag}/anchor:{k}",
                    _part("guy-anchor", "Guy anchor and rod", "anchor", "accessory"),
                    _at(p.point),
                )
            )
        for k, hw in enumerate(hardware.get(p.tag, ()), 1):
            out.append(Occurrence(f"pole:{p.tag}/hardware:{k}", hw.assembly.assembly_type(),
                                  _at(p.point)))  # fmt: skip
    for w in site.pathways:
        if isinstance(w, DuctRoute):
            label = ductbank.DUCT_TYPES[w.conduit].label
            out.append(Occurrence(f"duct-route:{w.name}", _part(
                f"duct-{w.conduit}-{w.size}", f"Duct, {label}, {w.size} mm", "duct", unit="m"),
                _at(w.points[0]), _q(w.ducts * w.length_m)))  # fmt: skip
            if w.innerducts:
                out.append(Occurrence(f"duct-route:{w.name}/innerduct", _part(
                    f"innerduct-{w.innerduct_mm:g}mm", f"Innerduct, {w.innerduct_mm:g} mm inside",
                    "innerduct", unit="m"), _at(w.points[0]),
                    _q(w.ducts * w.innerducts * w.length_m)))  # fmt: skip
        elif isinstance(w, Span):
            st = strand(w.strand)
            out.append(Occurrence(f"span:{w.name}", _part(
                f"strand-{w.strand}", f"Messenger strand, {st.label}", "strand", unit="m",
                source=st.source), _at(w.points[0]), _q(w.length_m)))  # fmt: skip
    for c in site.cables:
        out.append(Occurrence(f"cable:{c.name}", _part(
            f"osp-cable-{c.cable}", c.type.label, "cable", unit="m", source=c.type.source),
            Placement(), _q(length_m(site, c))))  # fmt: skip
    for c in site.closures:
        e = enclosure_type(c.type)
        out.append(
            Occurrence(
                f"closure:{c.tag}", _part(c.type, e.name, "closure", source=e.source), Placement()
            )
        )
    rule = locating_rule()
    for lo in locating(site):
        if lo.tracer:
            size = rule.tracer.lower().replace(" ", "-")
            out.append(Occurrence(f"duct-route:{lo.route}/tracer", _part(
                f"tracer-{size}", f"Tracer wire, {rule.tracer}", "tracer", "accessory", "m",
                rule.source), Placement(), _q(lo.tracer_m)))  # fmt: skip
            if lo.test_stations_m:
                out.append(Occurrence(f"duct-route:{lo.route}/test-stations", _part(
                    "tracer-test-station", "Tracer test station", "test-station", "accessory",
                    source=rule.source), Placement(), len(lo.test_stations_m)))  # fmt: skip
        if lo.tape:
            w = next(x for x in site.pathways if x.name == lo.route)
            out.append(Occurrence(f"duct-route:{lo.route}/tape", _part(
                "warning-tape-orange", "Warning tape, orange, communication", "tape",
                "accessory", "m", rule.source), Placement(), _q(w.length_m)))  # fmt: skip
    for k, b in enumerate(bonds(site), 1):
        out.append(Occurrence(f"bond:{k}", _part(
            f"bond-{b.kind}", f"Bond, {b.kind.replace('-', ' ')}, {b.conductor} to {b.to}",
            "bond", "hardware", source=b.source), Placement()))  # fmt: skip
        if b.kind == "strand":
            out.append(Occurrence(f"bond:{k}/rod", _part(
                "ground-rod", "Ground rod and clamp", "ground-rod", "hardware",
                source=b.source), Placement()))  # fmt: skip
    return out


def bom(site: Site, *, levels: Iterable[str] = ("element", "accessory", "hardware")) -> list:
    """The site's outside plant bill of materials, as ``parts.assembly.bom`` gives it:
    (quantity, unit, part, name, level) lines, elements first.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    levels
        The levels to keep.

    Returns
    -------
    list
        The lines.
    """
    return _bom(occurrences(site), tuple(levels))


_HEADINGS = {"element": "Plant", "accessory": "Accessories", "hardware": "Bonding hardware"}


def bom_table(site: Site, *, title: str = "Outside plant bill of materials",
              size_mm: float = 2.0) -> Table:  # fmt: skip
    """The bill of materials as a schedule (``draw.sheets.Table``): the plant, then the
    accessories, then the bonding hardware, each under a heading.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    title
        Its title.
    size_mm
        Its text size.

    Returns
    -------
    Table
        The schedule.
    """
    from ..draw.sheets import Column, Heading, Table

    rows: list = []
    level = ""
    for q, unit, slug, name, lv in bom(site):
        if lv != level:
            level = lv
            rows.append(Heading(_HEADINGS[lv]))
        rows.append((f"{q:g}", unit, slug, name))
    cols = [Column("Qty", 16, "end"), Column("Unit", 12), Column("Part", 62), Column("Name", 92)]
    notes = ["Lengths are along the plan with no allowance for waste, sag or slack left on "
             "reels: add the project's own. Parts are generic (needs validation)."]  # fmt: skip
    return Table(title, cols, rows, size_mm, notes)


def bom_drawing(site: Site, *, title: str = "Outside plant bill of materials") -> Drawing:
    """``bom_table`` drawn on its own, to place on a sheet or show in a page.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    title
        Its title.

    Returns
    -------
    Drawing
        The table, in mm.
    """
    from ..draw import Drawing

    t = bom_table(site, title=title)
    return Drawing(view=(0, 0, t.width, t.height()), units="mm", stroke=0.25, font=2.0,
                   title=title).add(*t.draw(0, 0))  # fmt: skip


def _table(title: str, header: tuple, rows: list, size_mm: float) -> Table:
    from ..draw.sheets import Column, Table

    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) for i, h in enumerate(header)]
    cols = [Column(str(h), max(12.0, min(70.0, w * size_mm * 0.62 + 4))) for h, w in
            zip(header, widths, strict=True)]  # fmt: skip
    return Table(title, cols, [tuple(str(v) for v in r) for r in rows], size_mm)


def schedules(site: Site, *, case: str = "heavy", size_mm: float = 2.0) -> list[Table]:
    """Every schedule of the site, as sheet tables, leaving out the empty ones: structures and
    poles, duct routes, duct positions, spans, the sag chart, pole loading, placed cables,
    bonds and utility approaches.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The aerial loading case.
    size_mm
        The text size.

    Returns
    -------
    list[Table]
        The schedules, in that order.
    """
    from ..cabling import osp
    from ..pathways import aerial, locates, osp_bonding, pole_loading, structures, underground
    from ..routing import site as routing_site

    parts = [
        ("Structures", structures.SCHEDULE_HEADER, structures.schedule(site)),
        ("Duct routes", underground.SCHEDULE_HEADER, underground.schedule(site)),
        ("Duct positions", routing_site.DUCT_SCHEDULE_HEADER, routing_site.duct_schedule(site)),
        ("Spans", aerial.SCHEDULE_HEADER, aerial.schedule(site, case=case)),
        ("Sag chart", aerial.SAG_CHART_HEADER, aerial.sag_chart(site)),
        ("Pole loading", pole_loading.SCHEDULE_HEADER,
         pole_loading.schedule(site, case=case)),
        ("Cables", osp.SCHEDULE_HEADER, osp.schedule(site)),
        ("Bonds", osp_bonding.SCHEDULE_HEADER, osp_bonding.schedule(site)),
        ("Utility approaches", locates.SCHEDULE_HEADER, locates.schedule(site)),
    ]  # fmt: skip
    return [_table(t, h, r, size_mm) for t, h, r in parts if r]
