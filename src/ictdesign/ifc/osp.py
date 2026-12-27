"""The outside plant of a ``spaces.site.Site`` as an IFC model (#670, phase 7).

``osp_model(site)`` gives the same plain ``ifc.model.IfcModel`` a floor layout gives, with its
elements standing on the ``IfcSite`` itself, not in a building story (the model's ``building``
is empty), at their place on the site grid and their height above the site datum:

* hand holes and pull boxes as ``IfcDistributionChamberElement`` ``INSPECTIONCHAMBER``,
  maintenance holes as ``MANHOLE``, each a box of its inside size down from its grade;
  pedestals as ``IfcJunctionBox`` ``DATA``;
* poles as ``IfcMember`` ``POST``, a round shaft from the butt, set below grade, to the top
  (``NominalDiameter`` in the pole's property set: a class gives a pole's strength, not its
  size, so the shaft is drawn at ``POLE_DIAMETER_MM``), and their guys as ``IfcMember``
  ``STRUCTURALCABLE`` (``USERDEFINED`` ``GUY`` in IFC4) from their attachment to the anchor;
* each duct of a duct route as an ``IfcCableCarrierSegment`` ``CONDUITSEGMENT``, swept along
  the route at its place in the formation and down its profile;
* each span's strand as an ``IfcCableCarrierSegment`` ``CATENARYWIRE`` (``USERDEFINED`` in
  IFC4), sagged as its tension section hangs once its cables are lashed on;
* each placed cable as an ``IfcCableSegment`` (``OPTICALCABLESEGMENT`` for fiber), swept
  through its pathways in order, with its type, fiber count and length in its property set;
* each splice closure as an ``IfcJunctionBox`` ``DATA`` in its structure or on its pole.

All of them go into one ``IfcDistributionSystem`` (``COMMUNICATION``). A placed cable names
the duct routes and spans it runs in (``assigned_to``), as a floor's cables name their tray
segments. Buildings and site spaces are left to the building models, which an IFC viewer lays
over this one by the same site coordinates (``Site.crs`` and ``Site.origin_m`` are written in
the site's property set). The classes follow IFC 4.3's distribution and infrastructure
domains; which of them a given authority or viewer expects is to be checked (#670).

>>> from ictdesign.cabling.osp import Placement
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.site import Site
>>> site = Site("Campus", structures=[Structure("MH-1", 0, 0, "mh-4x6x7-h20", "roadway"),
...                                   Structure("HH-2", 100000, 0, "handhole-30x48x36-t22")],
...             poles=[Pole("P-1", 105000, 0, 12.2), Pole("P-2", 150000, 0, 12.2)])
>>> site.pathways += [
...     DuctRoute("D-1", ((0, 0), (100000, 0)), a="MH-1", b="HH-2", ducts=2, elevation_mm=-610),
...     DuctRoute("D-2", ((100000, 0), (105000, 0)), a="HH-2", b="P-1", elevation_mm=-610),
...     Span("S-1", ((105000, 0), (150000, 0)), a="P-1", b="P-2", heights_m=(7.0, 7.0))]
>>> site.cables.append(Placement("F-1", "loose-tube-144", ("D-1", "D-2", "S-1")))
>>> m = osp_model(site)
>>> m.building
''
>>> for e in m.elements[:3]:
...     print(e.ifc_class, e.predefined, e.name)
IfcDistributionChamberElement MANHOLE MH-1
IfcDistributionChamberElement INSPECTIONCHAMBER HH-2
IfcMember POST P-1
>>> sorted({e.ifc_class for e in m.elements})
['IfcCableCarrierSegment', 'IfcCableSegment', 'IfcDistributionChamberElement', 'IfcMember']
>>> cable = m.element("cable:F-1")
>>> cable.assigned_to
('duct:D-1:A1', 'duct:D-2:A1', 'span:S-1')
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..geometry.plan import offset_curve, point_along
from .mapping import SCHEMAS, resolve
from .model import Element, Geometry, IfcModel, IfcModelError, System, _label, _pset, _r, _xyz

if TYPE_CHECKING:
    from ..spaces.site import Site

__all__ = ["POLE_DIAMETER_MM", "STRAND_SAMPLES", "osp_model", "osp_to_ifc", "write_osp_ifc"]

Point3 = tuple[float, float, float]

POLE_DIAMETER_MM = 280.0  # a typical wood distribution pole's diameter: the shaft as drawn
STRAND_SAMPLES = 9  # points along a span's sagged strand
_CHAMBERS = {"handhole": "INSPECTIONCHAMBER", "pull-box": "INSPECTIONCHAMBER",
             "maintenance-hole": "MANHOLE"}  # fmt: skip
_SYSTEM = "system:communication"


def _length(v: float) -> tuple[str, float]:
    return ("IfcPositiveLengthMeasure", _r(v))


def _structures(site: Site, schema: str) -> list[Element]:
    out = []
    for s in site.structures:
        t = s.structure_type
        a = math.radians(s.rotation_deg)
        ax = (round(math.cos(a), 9) + 0.0, round(math.sin(a), 9) + 0.0)
        psets = (_pset("ICT_OspStructure", ("Kind", _label(s.kind)), ("Type", _label(t.slug)),
                       ("Rating", _label(t.rating)), ("Setting", _label(s.setting)),
                       ("InsideLength", _length(t.inside_length_mm)),
                       ("InsideWidth", _length(t.inside_width_mm)),
                       ("InsideDepth", _length(t.inside_depth_mm))),)  # fmt: skip
        if s.below_grade:
            p, o = resolve(schema, "IfcDistributionChamberElement", _CHAMBERS[s.kind])
            box = (_r(-t.inside_length_mm / 2), _r(-t.inside_width_mm / 2),
                   _r(-t.inside_depth_mm), _r(t.inside_length_mm), _r(t.inside_width_mm),
                   _r(t.inside_depth_mm))  # fmt: skip
            out.append(Element(f"structure:{s.tag}", "IfcDistributionChamberElement", p, o,
                               s.tag, _xyz(s.x_mm, s.y_mm, s.grade_mm), ax,
                               description=t.label, tag=s.tag, style="containment",
                               geometry=(Geometry("box", box),), psets=psets,
                               systems=(_SYSTEM,)))  # fmt: skip
        else:
            p, o = resolve(schema, "IfcJunctionBox", "DATA", object_type="PEDESTAL")
            box = (
                _r(-t.inside_length_mm / 2),
                _r(-t.inside_width_mm / 2),
                0.0,
                _r(t.inside_length_mm),
                _r(t.inside_width_mm),
                _r(t.inside_depth_mm),
            )
            out.append(Element(f"structure:{s.tag}", "IfcJunctionBox", p, o or "PEDESTAL",
                               s.tag, _xyz(s.x_mm, s.y_mm, s.grade_mm), ax,
                               description=t.label, tag=s.tag, style="cabinet",
                               geometry=(Geometry("box", box),), psets=psets,
                               systems=(_SYSTEM,)))  # fmt: skip
    return out


def _poles(site: Site, schema: str) -> list[Element]:
    out = []
    for p in site.poles:
        pre, obj = resolve(schema, "IfcMember", "POST")
        butt, top = -p.setting_depth_m * 1000, p.height_m * 1000
        out.append(Element(f"pole:{p.tag}", "IfcMember", pre, obj, p.tag,
                           _xyz(p.x_mm, p.y_mm, p.grade_mm), tag=p.tag, style="support",
                           description=f"Pole, {p.material}, {p.length_m:g} m class "
                                       f"{p.pole_class}",
                           geometry=(Geometry("disk", radius=POLE_DIAMETER_MM / 2,
                                              path=((0.0, 0.0, _r(butt)),
                                                    (0.0, 0.0, _r(top)))),),
                           psets=(_pset("ICT_Pole", ("Material", _label(p.material)),
                                        ("Class", _label(p.pole_class)),
                                        ("Length", _length(p.length_m * 1000)),
                                        ("SettingDepth", _length(p.setting_depth_m * 1000)),
                                        ("NominalDiameter", _length(POLE_DIAMETER_MM))),),
                           systems=(_SYSTEM,)))  # fmt: skip
        for k, g in enumerate(p.guys, 1):
            pre, obj = resolve(schema, "IfcMember", "STRUCTURALCABLE", object_type="GUY")
            ux, uy = g.direction
            ax_, ay_ = p.x_mm + ux * g.lead_m * 1000, p.y_mm + uy * g.lead_m * 1000
            path = (_xyz(p.x_mm, p.y_mm, p.grade_mm + g.height_m * 1000),
                    _xyz(ax_, ay_, p.grade_mm))  # fmt: skip
            out.append(Element(f"pole:{p.tag}/guy:{k}", "IfcMember", pre, obj or "GUY",
                               f"Guy {k} on {p.tag}", (0.0, 0.0, 0.0), style="support",
                               geometry=(Geometry("disk", radius=6.0, path=path),),
                               psets=(_pset("ICT_Guy", ("Strand", _label(g.strand)),
                                            ("Lead", _length(g.lead_m * 1000)),
                                            ("Height", _length(g.height_m * 1000))),),
                               parent=f"pole:{p.tag}", systems=(_SYSTEM,)))  # fmt: skip
    return out


def _route_path(w, offset_mm: float, below_top_mm: float) -> tuple[Point3, ...]:
    """A line along duct route ``w``, ``offset_mm`` to the left of its way and ``below_top_mm``
    under the formation's top, through its points and profile stations."""
    plan = offset_curve(w.points, offset_mm) if offset_mm else list(w.points)
    stations = sorted({0.0, w.length_m, *w.stations_m, *(s for s, _ in w.profile)})
    out = []
    for s in stations:
        (x, y), _ = point_along(plan, s * 1000 * (_len(plan) / max(w.length_m * 1000, 1.0)))
        out.append(_xyz(x, y, w.top_mm(s) - below_top_mm))
    return tuple(out)


def _len(points) -> float:
    return sum(math.dist(a, b) for a, b in itertools.pairwise(points))


def _ducts(site: Site, schema: str) -> tuple[list[Element], dict[str, str]]:
    from ..pathways.ductbank import DEFAULT_SPACING_MM, OUTSIDE_DIAMETERS_MM, position_name
    from ..pathways.underground import DuctRoute

    out: list[Element] = []
    first: dict[str, str] = {}
    for w in site.pathways:
        if not isinstance(w, DuctRoute):
            continue
        od, gap = OUTSIDE_DIAMETERS_MM[w.size], DEFAULT_SPACING_MM
        cols = math.ceil(w.ducts / w.rows)
        pre, obj = resolve(schema, "IfcCableCarrierSegment", "CONDUITSEGMENT")
        for i in range(w.ducts):
            r, c = divmod(i, cols)
            pos = position_name(r, c)
            left = ((cols - 1) / 2 - c) * (od + gap)
            path = _route_path(w, left, od / 2 + r * (od + gap))
            key = f"duct:{w.name}:{pos}"
            first.setdefault(w.name, key)
            out.append(Element(key, "IfcCableCarrierSegment", pre, obj, f"{w.name} {pos}",
                               (0.0, 0.0, 0.0), style="conduit",
                               geometry=(Geometry("disk", radius=_r(od / 2), path=path),),
                               psets=(_pset("ICT_DuctRoute", ("Route", _label(w.name)),
                                            ("Position", _label(pos)),
                                            ("Formation", _label(w.formation)),
                                            ("Conduit", _label(w.conduit)),
                                            ("TradeSize", ("IfcInteger", w.size)),
                                            ("From", _label(w.a)), ("To", _label(w.b))),),
                               quantities=(("Qto_CableCarrierSegmentBaseQuantities",
                                            (("Length", "IfcQuantityLength",
                                              _r(w.length_m * 1000)),)),),
                               systems=(_SYSTEM,)))  # fmt: skip
    return out, first


def _strand_path(site: Site, w, sag_m: float) -> tuple[Point3, ...]:
    poles = {p.tag: p for p in site.poles}
    ends = []
    for tag, k in ((w.a, 0), (w.b, 1)):
        p = poles.get(tag)
        grade = p.grade_mm if p else 0.0
        h = w.heights_m[k] if w.heights_m else ((p.height_m - 1.0) if p else 6.0)
        ends.append(grade + h * 1000)
    (x0, y0), (x1, y1) = w.points
    out = []
    for i in range(STRAND_SAMPLES):
        t = i / (STRAND_SAMPLES - 1)
        z = ends[0] + (ends[1] - ends[0]) * t - 4 * sag_m * 1000 * t * (1 - t)
        out.append(_xyz(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, z))
    return tuple(out)


def _spans(site: Site, schema: str) -> tuple[list[Element], dict[str, tuple[Point3, ...]]]:
    from ..pathways.aerial import ruling_span_m, sag_tension, sections, strand

    out: list[Element] = []
    paths: dict[str, tuple[Point3, ...]] = {}
    pre, obj = resolve(schema, "IfcCableCarrierSegment", "CATENARYWIRE",
                       object_type="CATENARYWIRE")  # fmt: skip
    for name, group in sections(site).items():
        first = group[0]
        st = sag_tension(first.strand, ruling_span_m([w.length_m for w in group]),
                         cables=tuple(first.cables), bundle_mm=first.bundle_mm)  # fmt: skip
        s = strand(first.strand)
        for w in group:
            path = _strand_path(site, w, st.lashed.sag_m(w.length_m))
            paths[w.name] = path
            out.append(Element(f"span:{w.name}", "IfcCableCarrierSegment", pre, obj,
                               f"{w.name} strand", (0.0, 0.0, 0.0), style="support",
                               geometry=(Geometry("disk", radius=_r(s.diameter_mm / 2),
                                                  path=path),),
                               psets=(_pset("ICT_Span", ("Strand", _label(w.strand)),
                                            ("Section", _label(name)),
                                            ("From", _label(w.a)), ("To", _label(w.b))),),
                               quantities=(("Qto_CableCarrierSegmentBaseQuantities",
                                            (("Length", "IfcQuantityLength",
                                              _r(w.length_m * 1000)),)),),
                               systems=(_SYSTEM,)))  # fmt: skip
    return out, paths


def _cables(site: Site, schema: str, ducts: dict[str, str], spans: dict) -> list[Element]:
    from ..cabling.osp import length_m, segments
    from ..routing.site import assign_ducts

    out = []
    where = assign_ducts(site).positions
    routes = {w.name: w for w in site.pathways}
    for p in site.cables:
        c = p.type
        pre, obj = resolve(schema, "IfcCableSegment",
                           "OPTICALCABLESEGMENT" if c.fibers else "CABLESEGMENT")  # fmt: skip
        placed = dict(where.get(p.name, ()))
        path: list[Point3] = []
        used: list[str] = []
        for s in segments(site, p):
            w = routes[s.pathway]
            if s.pathway in spans:
                part = list(spans[s.pathway])
                used.append(f"span:{s.pathway}")
            else:
                pos = placed.get(s.pathway)
                key = f"duct:{s.pathway}:{pos.duct}" if pos else ducts[s.pathway]
                used.append(key)
                part = list(_route_path(w, 0.0, w.depth_mm / 2))
            if s.start != (w.a or s.start):
                part.reverse()
            path += part if not path else part[1:] if part[0] == path[-1] else part
        if len(path) < 2:
            continue
        out.append(Element(f"cable:{p.name}", "IfcCableSegment", pre, obj, p.name,
                           (0.0, 0.0, 0.0), description=c.label,
                           style="fiber" if c.fibers else "copper",
                           geometry=(Geometry("disk", radius=_r(c.od_mm / 2),
                                              path=tuple(path)),),
                           psets=(_pset("ICT_Cable", ("Type", _label(c.slug)),
                                        ("Construction", _label(c.construction)),
                                        ("Fibers", ("IfcInteger", c.fibers)) if c.fibers
                                        else ("Pairs", ("IfcInteger", c.pairs)),
                                        ("Length", _length(length_m(site, p) * 1000))),),
                           assigned_to=tuple(used), systems=(_SYSTEM,)))  # fmt: skip
    return out


def _closures(site: Site, schema: str) -> list[Element]:
    from ..cabling.enclosures import enclosure_type

    at = {s.tag: s for s in site.structures}
    poles = {p.tag: p for p in site.poles}
    out = []
    pre, obj = resolve(schema, "IfcJunctionBox", "DATA")
    for c in site.closures:
        e = enclosure_type(c.type)
        length, width = e.length_mm or 500.0, e.width_mm or 200.0
        if c.at in at:
            s = at[c.at]
            origin = _xyz(s.x_mm, s.y_mm, s.grade_mm - s.structure_type.inside_depth_mm / 2)
        elif c.at in poles:
            p = poles[c.at]
            origin = _xyz(p.x_mm, p.y_mm, p.grade_mm + (p.height_m - 1.5) * 1000)
        else:
            continue
        box = (_r(-length / 2), _r(-width / 2), _r(-width / 2), _r(length), _r(width), _r(width))
        out.append(Element(f"closure:{c.tag}", "IfcJunctionBox", pre, obj, c.tag, origin,
                           description=e.name, tag=c.tag, style="patching",
                           geometry=(Geometry("box", box),),
                           psets=(_pset("ICT_SpliceClosure", ("Type", _label(c.type)),
                                        ("At", _label(c.at))),),
                           systems=(_SYSTEM,)))  # fmt: skip
    return out


def osp_model(site: Site, *, schema: str = "IFC4X3_ADD2", project: str = "") -> IfcModel:
    """The IFC model of a site's outside plant, as the module describes.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    schema
        The IFC schema.
    project
        The project's name; the site's by default.

    Returns
    -------
    IfcModel
        The model, its elements on the site.

    Raises
    ------
    IfcModelError
        The schema is not one the library writes, or two items of the site share a name.
    """
    if schema not in SCHEMAS:
        raise IfcModelError(f"Schema is one of {', '.join(SCHEMAS)}, not “{schema}”.")
    seen: dict[str, str] = {}
    for what, name in site.named():
        if name in seen:
            raise IfcModelError(f"{name} names a {seen[name]} and a {what}; give each its own "
                                "name.")  # fmt: skip
        seen[name] = what
    m = IfcModel(schema, project or site.name, site.name, "", "", f"site:{site.name}", 0.0)
    m.story_psets = (
        _pset(
            "ICT_Site",
            ("Crs", _label(site.crs) if site.crs else None),
            ("OriginEasting", ("IfcLengthMeasure", site.origin_m[0])),
            ("OriginNorthing", ("IfcLengthMeasure", site.origin_m[1])),
        ),
    )
    ducts, first = _ducts(site, schema)
    spans, paths = _spans(site, schema)
    m.elements = (_structures(site, schema) + _poles(site, schema) + ducts + spans
                  + _cables(site, schema, first, paths) + _closures(site, schema))  # fmt: skip
    if m.elements:
        m.systems = [System(_SYSTEM, "Telecommunications", "COMMUNICATION")]
    return m


def osp_to_ifc(site: Site, *, schema: str = "IFC4X3_ADD2", project: str = "", issued: Any = None,
               author: str = "", organization: str = "", notice: str = "") -> Any:  # fmt: skip
    """The IFC model of a site's outside plant, as an ``ifcopenshell.file``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    schema
        The IFC schema.
    project
        The project's name.
    issued
        The header's time stamp; ``SOURCE_DATE_EPOCH`` or now by default.
    author
        The header's author.
    organization
        The header's organization.
    notice
        A copyright notice for the header.

    Returns
    -------
    object
        The ``ifcopenshell.file``.
    """
    from .write import model_to_ifc

    return model_to_ifc(osp_model(site, schema=schema, project=project), issued=issued,
                        author=author, organization=organization, notice=notice)  # fmt: skip


def write_osp_ifc(site: Site, path: str | Path, **kw: Any) -> None:
    """Write the IFC model of a site's outside plant to ``path`` (an ``.ifc`` file); the
    keywords are ``osp_to_ifc``'s.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    path
        The ``.ifc`` file to write.
    **kw
        ``osp_to_ifc``'s keywords.
    """
    osp_to_ifc(site, **kw).write(str(path))
