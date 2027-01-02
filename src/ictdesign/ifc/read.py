"""IFC files back into the library: any file as an ``IfcModel``, and the library's own files as
the layout and plant they were made from.

* ``from_ifc(file)`` and ``read_ifc(path)`` read one story of an IFC4, IFC4X3 or IFC2X3 file into
  the same plain ``IfcModel`` that ``ifc.model`` builds: its spaces, element types, elements with
  their placement in the story's frame (mm, y north), property sets, quantities, ports, the
  element each is part of, the space it stands in, its systems, and the port-to-port
  connections. Every object's key is ``ifc:`` and its GlobalId, so the model writes back
  (``ifc.write.model_to_ifc``) with the same GlobalIds. Tessellated solids come back as
  ``mesh`` geometry, swept disks (cables) as ``disk`` and extrusions (the spaces, walls and
  columns of architects' models; trays and ducts of MEP ones) as a ``mesh`` whose first face is
  the profile; boolean cuts keep the solid they cut. IFC2X3 tells a duct from a tray only by its
  type, so its elements get the class the later schemas have for them. ``kernel=True`` reads the
  rest through IfcOpenShell's geometry kernel: other shapes, such as boundary representations, and
  walls and slabs with their openings cut out. The openings are elements of the model too, and say
  what they cut (``Element.voids``); a door or window says which one it stands in (``fills``).
  ``whole=True`` reads every site, building and story, and what stands on them. Add your parts to
  such a model and write it back: the building's own objects keep their class, GlobalId, place,
  openings and properties. Lost are materials, layers, colors, classifications, grids, annotations,
  terrain, map coordinates, and what no site, building, story or room holds; a class that needs its
  material layers (``IfcWallStandardCase``) is written as the plain one.
* ``to_layout(model)`` rebuilds the ``Layout`` and, when the file has cables, the ``Plant``
  that ``ifc.write`` wrote: the floor, its spaces and keepouts, the pathways (from
  ``ICT_PathwayDesign``), the racks with their devices (catalog types by slug, others from the
  ``Definition`` record the writer keeps) and the cables between device ports. Writing them
  again gives the same bytes. ``layout_from_ifc(path)`` does both steps.

What a file does not carry comes back at its default: rack group and role colors, rack tags
and clearances, a space's ``served_by``, floor grids and structure, and the ``Plant``'s
devices that are not racked. A raised floor gives the structure its height and tile size, and
``ifc.raised.read_raised_floor`` gives the floor itself.

>>> import importlib.util
>>> if importlib.util.find_spec("ifcopenshell"):
...     from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
...     from ictdesign.ifc.write import to_ifc
...     lay = Layout(Floor("TR 1", rect(0, 0, 4000, 3000), ceiling_mm=3000))
...     lay.pathways.append(Pathway("Runway", ((500, 1500), (3500, 1500)),
...                                 elevation_mm=2400, product="generic:runway-12"))
...     back, _ = to_layout(from_ifc(to_ifc(lay, issued="2026-12-13")))
...     print(back.floor.name, back.pathways[0].points, back.pathways[0].product)
... else:
...     print("TR 1 ((500.0, 1500.0), (3500.0, 1500.0)) generic:runway-12")
TR 1 ((500.0, 1500.0), (3500.0, 1500.0)) generic:runway-12
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from .. import precision
from ..errors import ICTDesignError
from . import require_ifcopenshell
from .model import Element, ElementType, Geometry, Group, IfcModel, Level, Port, System

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.connections import Plant
    from ..spaces.floor import Layout

__all__ = ["IfcReadError", "from_ifc", "read_ifc", "to_layout", "layout_from_ifc"]

# A measure's unit in a file, and what one of the library's own is in SI base units.
_SCALED = {
    "IfcPlaneAngleMeasure": ("PLANEANGLEUNIT", math.pi / 180),
    "IfcPositivePlaneAngleMeasure": ("PLANEANGLEUNIT", math.pi / 180),
    "IfcMassMeasure": ("MASSUNIT", 1000.0),  # the base is a gram
    "IfcPowerMeasure": ("POWERUNIT", 1.0),
    "IfcAreaMeasure": ("AREAUNIT", 1.0), "IfcVolumeMeasure": ("VOLUMEUNIT", 1.0),
}  # fmt: skip
# What an element, type or level says in a field of its own, or the writer works out.
_TOLD = {"GlobalId", "OwnerHistory", "Name", "Description", "ObjectType", "ElementType", "Tag",
         "PredefinedType", "CompositionType", "ApplicableOccurrence", "Elevation"}  # fmt: skip
_LENGTHS = {"IfcLengthMeasure", "IfcPositiveLengthMeasure", "IfcNonNegativeLengthMeasure"}


class IfcReadError(ICTDesignError):
    """A file that cannot be read, or that does not hold what ``to_layout`` needs."""


def _key(obj) -> str:
    return f"ifc:{obj.GlobalId}"


def _r(v: float) -> float:
    return round(float(v), 3) + 0.0  # a plain float, also from a numpy matrix


# --- any file -----------------------------------------------------------------------------------


class _Reader:
    """One story of a file. Readers of the other stories of the same file can share ``above``,
    what holds each object, so that it is looked up once and not for every story."""

    def __init__(self, f, story: str | None, kernel: bool = False,
                 above: dict[int, Any] | None = None, whole: bool = False):  # fmt: skip
        import ifcopenshell.util.element as ue
        import ifcopenshell.util.placement as up
        import ifcopenshell.util.unit as uu
        import numpy as np

        self.f, self.ue, self.up, self.np = f, ue, up, np
        self.above = {} if above is None else above
        self.whole, self._simple = whole, cast("dict[str, list[tuple[str, bool]]]", {})
        self.use_kernel, self._settings = kernel, cast(Any, None)
        self._whole = cast(Any, None)
        self.scales: dict[str, float] = {}
        self._newer: dict[str, bool] = {}  # whether a class came after IFC2X3
        self.mm = uu.calculate_unit_scale(f) * 1000.0  # mm per file length unit
        stories = sorted(f.by_type("IfcBuildingStorey"), key=lambda s: s.id())
        if story is not None:
            stories = [s for s in stories if story in (s.Name, s.GlobalId)]
        sites = f.by_type("IfcSite") if story is None and not stories else []
        if not stories and not sites:
            raise IfcReadError(f"No story {story!r} in the file." if story else
                               "The file has no building story.")  # fmt: skip
        # an outside plant model (ifc.osp) has no story: its elements stand on the site
        self.story = stories[0] if stories else sites[0]
        self.on_site = not stories
        self.referenced = {e.id(): rel.RelatingStructure  # IFC4 has no inverse on a zone
                           for rel in f.by_type("IfcRelReferencedInSpatialStructure")
                           for e in rel.RelatedElements}  # fmt: skip
        self.inverse = np.linalg.inv(self.matrix(self.story))

    def length(self, v: float) -> float:
        return v if self.mm == 1.0 else v * self.mm

    def matrix(self, obj):
        if obj.ObjectPlacement is None:
            return self.np.identity(4)
        m = self.np.array(self.up.get_local_placement(obj.ObjectPlacement), dtype=float)
        if self.mm != 1.0:
            m[:3, 3] *= self.mm
        return m

    def frame(self, obj) -> tuple[tuple[float, float, float], tuple[float, float]]:
        m = self.inverse @ self.matrix(obj)
        x, y = float(m[0][0]), float(m[1][0])
        n = (x * x + y * y) ** 0.5
        if n <= precision.EPS:  # its x axis is upright, which ``tilt`` tells
            x, y, n = 1.0, 0.0, 1.0
        origin = (_r(m[0][3]), _r(m[1][3]), _r(m[2][3]))
        return origin, (round(x / n, 9) + 0.0, round(y / n, 9) + 0.0)

    def in_story(self, obj) -> bool:
        """Whether an element or space is in the story, directly or through what holds it; in
        any part of a model that is read whole."""
        if self.whole:
            return self.level(obj) is not None
        seen, story = 0, self.story.id()
        while obj is not None and seen < 64:
            n = obj.id()
            if n == story:
                return True
            if n not in self.above:
                self.above[n] = self._holder(obj)
            obj, seen = self.above[n], seen + 1
        return False

    def _holder(self, obj):
        """What holds an object directly, or None."""
        nxt = self.ue.get_container(obj) or self.ue.get_aggregate(obj)
        if nxt is None and obj.is_a("IfcSpatialZone"):  # referenced by its story
            nxt = self.referenced.get(obj.id())
        if nxt is None and obj.is_a("IfcFeatureElementSubtraction"):  # held by what it cuts
            nxt = self.host(obj)
        return nxt

    def host(self, opening):
        """What an opening is cut through, or None."""
        rel = next(iter(getattr(opening, "VoidsElements", ()) or ()), None)
        return rel.RelatingBuildingElement if rel else None

    def ifc_class(self, obj, t) -> str:
        """An element's class. IFC2X3 has one class, ``IfcFlowSegment``, for every duct, pipe and
        tray, and its type says which it is: there, the later class that the type names."""
        own = obj.is_a()
        if self.f.schema != "IFC2X3":
            return own
        if own == "IfcElectricDistributionPoint":  # renamed in IFC4
            return "IfcElectricDistributionBoard"
        if t is None or not t.is_a().endswith("Type"):
            return own
        said = t.is_a().removesuffix("Type")
        if said not in self._newer:
            import ifcopenshell.ifcopenshell_wrapper as wrapper

            try:
                wrapper.schema_by_name("IFC2X3").declaration_by_name(said)
                self._newer[said] = False
            except RuntimeError:
                self._newer[said] = True
        return said if self._newer[said] else own

    def level(self, obj):
        """The nearest site, building, story or other spatial part that holds an object, or the
        room an element is contained in; None for one that nothing holds."""
        room = not obj.is_a("IfcSpace")
        for _ in range(64):
            n = obj.id()
            if n not in self.above:
                self.above[n] = self._holder(obj)
            obj = self.above[n]
            if obj is None or obj.is_a("IfcProject"):
                return None
            if obj.is_a("IfcSpatialStructureElement") and (room or not obj.is_a("IfcSpace")):
                return obj
        return None

    def attributes(self, obj) -> tuple[tuple[str, Any], ...]:
        """What the class itself adds: a door's width, a site's latitude."""
        cls = obj.is_a()
        if cls not in self._simple:
            from ifcopenshell import ifcopenshell_wrapper as wrapper

            schema = cast(Any, wrapper.schema_by_name(self.f.schema_identifier))
            self._simple[cls] = [
                (a.name(), "LengthMeasure" in str(a.type_of_attribute()))
                for a in schema.declaration_by_name(cls).as_entity().all_attributes()
                if a.name() not in _TOLD and not (a.name() == "LongName" and cls == "IfcSpace")
            ]
        out = []
        for name, length in self._simple[cls]:
            v = getattr(obj, name)
            if isinstance(v, (str, bool, int, float)) or (
                    isinstance(v, tuple) and v and all(isinstance(n, int) for n in v)):  # fmt: skip
                if (name, v) == ("AssemblyPlace", "FACTORY"):
                    continue  # as the writer has it
                out.append((name, self.length(v) if length and isinstance(v, float) else v))
        return tuple(out)

    def levels(self) -> list[Level]:
        """Every site, building, story and other spatial part but rooms, what holds one first."""
        found = [s for s in self.f.by_type("IfcSpatialStructureElement")
                 if not s.is_a("IfcSpace")]  # fmt: skip
        keys = {s.id() for s in found}

        def parent(s):
            up = self.ue.get_aggregate(s)
            return up if up is not None and up.id() in keys else None

        def depth(s) -> int:
            n = 0
            while (s := parent(s)) is not None and n < 64:
                n += 1
            return n

        out = []
        for s in sorted(found, key=lambda s: (depth(s), s.id())):
            up, (origin, ax) = parent(s), self.frame(s)
            out.append(Level(_key(s), s.is_a(), s.Name or "", _key(up) if up is not None else "",
                             origin, ax, s.Description or "", self.definitions(s)[0],
                             self.attributes(s)))  # fmt: skip
        return out

    def tilt(self, obj):
        """How an element leans out of plan, as a rotation in its own upright frame; None for one
        that stands upright."""
        m = (self.inverse @ self.matrix(obj))[:3, :3]
        n = math.hypot(m[0][0], m[1][0])
        x, y = (m[0][0] / n, m[1][0] / n) if n > precision.EPS else (1.0, 0.0)
        r = self.np.array([[x, y, 0.0], [-y, x, 0.0], [0.0, 0.0, 1.0]]) @ m
        return (
            None
            if self.np.allclose(r, self.np.identity(3), atol=precision.UPRIGHT_TOLERANCE)
            else r
        )

    # --- values -------------------------------------------------------------------------------

    def value(self, v) -> tuple[str, Any]:
        kind, val = v.is_a(), v.wrappedValue
        if kind in _LENGTHS and isinstance(val, float):
            val = self.length(val)
        elif kind in _SCALED and isinstance(val, float):
            val *= self.scale(*_SCALED[kind])
        return kind, val

    def scale(self, unit: str, size: float) -> float:
        """How many of the library's units one of the file's is, such as degrees to a radian:
        ``size`` is one of the library's in SI base units. 1 where the file names no such unit."""
        if unit not in self.scales:
            import ifcopenshell.util.unit as uu

            named = self.f.by_type("IfcUnitAssignment")
            there = any(getattr(u, "UnitType", "") == unit for a in named for u in a.Units)
            k = uu.calculate_unit_scale(self.f, unit) / size if there else 1.0
            self.scales[unit] = 1.0 if abs(k - 1.0) < precision.EPS else k
        return self.scales[unit]

    def pset(self, d) -> tuple[str, tuple]:
        props = []
        for p in d.HasProperties or ():
            if p.is_a("IfcPropertySingleValue") and p.NominalValue is not None:
                props.append((p.Name, self.value(p.NominalValue)))
            elif p.is_a("IfcPropertyEnumeratedValue") and p.EnumerationValues:
                ref = p.EnumerationReference
                kind = ref.Name if ref is not None and ref.Name else "IfcLabel"
                props.append((p.Name, (kind, p.EnumerationValues[0].wrappedValue)))
        return d.Name, tuple(props)

    def qto(self, d) -> tuple[str, tuple]:
        out = []
        for q in d.Quantities or ():
            if not q.is_a("IfcPhysicalSimpleQuantity"):
                continue
            v = float(q[3])
            out.append((q.Name, q.is_a(), self.length(v) if q.is_a("IfcQuantityLength") else v))
        return d.Name, tuple(out)

    def definitions(self, obj):
        psets, qtos = [], []
        for rel in sorted(getattr(obj, "IsDefinedBy", ()) or (), key=lambda r: r.id()):
            if not rel.is_a("IfcRelDefinesByProperties"):
                continue
            d = rel.RelatingPropertyDefinition
            for one in d if isinstance(d, tuple) else (d,):  # a set of property sets, or one
                if one.is_a("IfcPropertySet"):
                    psets.append(self.pset(one))
                elif one.is_a("IfcElementQuantity"):
                    qtos.append(self.qto(one))
        return tuple(psets), tuple(qtos)

    # --- geometry -----------------------------------------------------------------------------

    def style(self, item) -> str:
        for styled in getattr(item, "StyledByItem", ()) or ():
            for s in styled.Styles or ():
                for one in s.Styles if s.is_a("IfcPresentationStyleAssignment") else (s,):
                    if one.is_a("IfcSurfaceStyle") and one.Name:
                        return one.Name
        return ""

    def solid(self, item) -> Geometry | None:
        if item.is_a("IfcPolygonalFaceSet"):
            pts = tuple(tuple(round(self.length(float(c)), 6) + 0.0 for c in p)
                        for p in item.Coordinates.CoordList)  # fmt: skip
            faces = []
            for face in item.Faces:
                outer = tuple(i - 1 for i in face.CoordIndex)
                holes = (
                    tuple(tuple(i - 1 for i in h) for h in face.InnerCoordIndices)
                    if (face.is_a("IfcIndexedPolygonalFaceWithVoids"))
                    else ()
                )
                faces.append((outer, holes))
            return Geometry("mesh", points=pts, faces=tuple(faces))  # type: ignore[arg-type]
        if item.is_a("IfcSweptDiskSolid") and item.Directrix.is_a("IfcPolyline"):
            path = tuple(tuple(_r(self.length(float(c))) for c in p.Coordinates)
                         for p in item.Directrix.Points)  # fmt: skip
            return Geometry("disk", radius=_r(self.length(item.Radius)), path=path)  # type: ignore[arg-type]
        if item.is_a("IfcExtrudedAreaSolid"):
            return self.extrusion(item)
        if item.is_a("IfcBooleanResult") and item.FirstOperand.is_a("IfcRepresentationItem"):
            return self.solid(item.FirstOperand)  # what is cut away is left out
        return None

    def profile(self, p) -> list[tuple[float, float]] | None:
        """A profile's outer ring (mm, counterclockwise) in the frame its ``Position`` gives."""
        if p.is_a("IfcRectangleProfileDef"):
            hx, hy = self.length(p.XDim) / 2, self.length(p.YDim) / 2
            ring = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
        elif p.is_a("IfcCircleProfileDef"):
            r = self.length(p.Radius)
            ring = [(r * math.cos(math.tau * k / 24), r * math.sin(math.tau * k / 24))
                    for k in range(24)]  # fmt: skip
        elif p.is_a("IfcArbitraryClosedProfileDef"):
            outer = self.curve(p.OuterCurve)
            if outer is None:
                return None
            ring = outer
        else:
            return None
        if getattr(p, "Position", None) is not None:
            m = self.np.array(self.up.get_axis2placement(p.Position), dtype=float)
            tx, ty = self.length(m[0][3]), self.length(m[1][3])
            ring = [(float(m[0][0] * x + m[0][1] * y + tx), float(m[1][0] * x + m[1][1] * y + ty))
                    for x, y in ring]  # fmt: skip
        area = sum(a[0] * b[1] - b[0] * a[1]
                   for a, b in zip(ring, ring[1:] + ring[:1], strict=True))  # fmt: skip
        return ring if area >= 0 else ring[::-1]

    def curve(self, c) -> list[tuple[float, float]] | None:
        """A closed curve's points, the closing point once: a polyline, an indexed polycurve
        (its arcs by their points) or a composite of those."""
        if c.is_a("IfcPolyline"):
            pts = [tuple(p.Coordinates[:2]) for p in c.Points]
        elif c.is_a("IfcIndexedPolyCurve"):
            pts = [tuple(p[:2]) for p in c.Points.CoordList]
        elif c.is_a("IfcCompositeCurve"):
            pts = []
            for seg in c.Segments:
                part = self.curve(seg.ParentCurve)
                if part is None:
                    return None
                pts += [q for q in part if not pts or q != pts[-1]]
        else:
            return None
        ring = [(self.length(float(x)), self.length(float(y))) for x, y in pts]
        while len(ring) > 1 and ring[0] == ring[-1]:
            ring.pop()
        return ring if len(ring) >= 3 else None

    def extrusion(self, item) -> Geometry | None:
        """An extruded area as a ``mesh``: the profile's ring first, then the same ring at the
        far end, then the sides, so the first face is the outline."""
        ring = self.profile(item.SweptArea)
        if ring is None:
            return None
        m = self.np.identity(4)
        if item.Position is not None:
            m = self.np.array(self.up.get_axis2placement(item.Position), dtype=float)
            m[:3, 3] = [self.length(v) for v in m[:3, 3]]
        d = self.np.array(item.ExtrudedDirection.DirectionRatios, dtype=float)
        d = m[:3, :3] @ (d / self.np.linalg.norm(d)) * self.length(item.Depth)
        near = [m @ (x, y, 0.0, 1.0) for x, y in ring]
        pts = [tuple(round(float(v), 6) + 0.0 for v in q[:3]) for q in near]
        pts += [tuple(round(float(q[i] + d[i]), 6) + 0.0 for i in range(3)) for q in near]
        n = len(ring)
        faces = [(tuple(range(n - 1, -1, -1)), ()), (tuple(range(n, 2 * n)), ())]
        faces += [((i, (i + 1) % n, n + (i + 1) % n, n + i), ()) for i in range(n)]
        return Geometry("mesh", points=tuple(pts), faces=tuple(faces))  # type: ignore[arg-type]

    def kernel(self, obj, *, whole: bool = False) -> tuple[Geometry, ...]:
        """The body as IfcOpenShell's geometry kernel triangulates it, in the element's frame
        (mm): for shapes ``solid`` does not read, when ``from_ifc(kernel=True)`` asks. With
        ``whole``, flat faces stay whole, with their holes: for a wall cut by its openings."""
        import ifcopenshell.geom

        if self._settings is None:
            self._settings = ifcopenshell.geom.settings()
            self._whole = ifcopenshell.geom.settings()
            self._whole.set(
                "triangulation-type",
                ifcopenshell.ifcopenshell_wrapper.POLYHEDRON_WITH_HOLES,
            )
        try:
            shape = ifcopenshell.geom.create_shape(self._whole if whole else self._settings, obj)
        except RuntimeError:
            return ()
        geometry = cast(Any, shape).geometry
        v, f = geometry.verts, geometry.faces
        pts = tuple((round(v[i] * 1000, 6) + 0.0, round(v[i + 1] * 1000, 6) + 0.0,
                     round(v[i + 2] * 1000, 6) + 0.0) for i in range(0, len(v), 3))  # fmt: skip
        if whole:
            faces = tuple((rings[0], rings[1:]) for rings in geometry.polyhedral_faces_with_holes)
        else:
            faces = tuple(((f[i], f[i + 1], f[i + 2]), ()) for i in range(0, len(f), 3))
        return (Geometry("mesh", points=pts, faces=faces),) if pts else ()

    def shape(self, rep) -> tuple[tuple[Geometry, ...], str, bool]:
        """Solids, style and whether the shape is a mapped (type) shape."""
        out, style, mapped = [], "", False
        for item in rep.Items:
            if item.is_a("IfcMappedItem"):
                mapped = True
                continue
            g = self.solid(item)
            if g is not None:
                out.append(g)
                style = style or self.style(item)
        return tuple(out), style, mapped

    def body(self, obj) -> tuple[tuple[Geometry, ...], str]:
        if not getattr(obj, "Representation", None):
            return (), ""
        for rep in obj.Representation.Representations:
            if rep.RepresentationIdentifier in ("Body", None):
                geometry, style, mapped = self.shape(rep)
                if self.use_kernel and getattr(obj, "HasOpenings", None):
                    geometry = self.kernel(obj, whole=True) or geometry
                elif not geometry and not mapped and self.use_kernel:
                    geometry = self.kernel(obj)
                return geometry, style
        return (), ""

    # --- objects ------------------------------------------------------------------------------

    def ports(self, obj, frame) -> tuple[Port, ...]:
        import ifcopenshell.util.system as us

        found = [p for rel in sorted(getattr(obj, "IsNestedBy", ()) or (), key=lambda r: r.id())
                 for p in rel.RelatedObjects if p.is_a("IfcDistributionPort")]  # fmt: skip
        if not found:
            found = sorted(us.get_ports(obj), key=lambda p: p.id())
        inv = self.np.linalg.inv(self.matrix(obj))
        out = []
        for p in found:
            m = inv @ self.matrix(p)
            at = (_r(m[0][3]), _r(m[1][3]), _r(m[2][3]))
            out.append(Port(_key(p), p.Name or "", getattr(p, "PredefinedType", None) or "",
                            p.FlowDirection or "", getattr(p, "SystemType", None) or "", at,
                            p.Description or ""))  # fmt: skip
        return tuple(out)

    def element(self, obj) -> Element:
        origin, ax = self.frame(obj)
        psets, qtos = self.definitions(obj)
        geometry, style = self.body(obj)
        t = self.ue.get_type(obj)
        parent = self.ue.get_aggregate(obj)
        if (lean := self.tilt(obj)) is not None:
            if not geometry and t is not None:  # its type stands upright
                shared = self.element_type(t)
                geometry, style = shared.geometry, shared.style
            geometry = tuple(_leaning(g, lean) for g in geometry)
        part_of = ""
        if parent is not None and (parent.is_a("IfcElement") or (
                obj.is_a("IfcSpace") and parent.is_a("IfcSpace"))):  # fmt: skip
            part_of = _key(parent)
        space = ""
        for rel in getattr(obj, "ReferencedInStructures", ()) or ():
            if rel.RelatingStructure.is_a("IfcSpace"):
                space = _key(rel.RelatingStructure)
                break
        container = self.ue.get_container(obj)
        if not space and container is not None and container.is_a("IfcSpace"):
            space = _key(container)
        systems = tuple(_key(rel.RelatingGroup) for rel in
                        sorted(getattr(obj, "HasAssignments", ()) or (), key=lambda r: r.id())
                        if rel.is_a("IfcRelAssignsToGroup")
                        and rel.RelatingGroup.is_a("IfcSystem"))  # fmt: skip
        props = {name: dict(values) for name, values in psets}
        carriers = props.get("ICT_Cable", {}).get("Carriers", ("", ""))[1]
        holds = props.get("ICT_Support", {}).get("Holds", ("", ""))[1]
        description = (obj.LongName if obj.is_a("IfcSpace") else obj.Description) or ""
        predefined = getattr(obj, "PredefinedType", None) or ""
        if not predefined and t is not None:  # a typed occurrence leaves it to its type
            predefined = getattr(t, "PredefinedType", None) or ""
            predefined = "" if predefined == "NOTDEFINED" else predefined
        host = self.host(obj) if obj.is_a("IfcFeatureElementSubtraction") else None
        filled = next(iter(getattr(obj, "FillsVoids", ()) or ()), None)
        level = self.level(obj) if self.whole else None
        return Element(_key(obj), self.ifc_class(obj, t), predefined,
                       getattr(obj, "ObjectType", None) or "", obj.Name or "", origin, ax,
                       description=description, tag=getattr(obj, "Tag", None) or "",
                       type_key=_key(t) if t is not None else "", geometry=geometry,
                       style=style, psets=psets, quantities=qtos,
                       ports=self.ports(obj, origin), parent=part_of, space=space,
                       systems=systems,
                       assigned_to=tuple(f"ifc:{g}" for g in str(carriers).split()),
                       supports=tuple(f"ifc:{g}" for g in str(holds).split()),
                       attributes=self.attributes(obj),
                       voids=_key(host) if host is not None else "",
                       fills=_key(filled.RelatingOpeningElement) if filled else "",
                       level=_key(level) if level is not None and level != self.story
                       else "")  # fmt: skip

    def element_type(self, t) -> ElementType:
        psets = tuple(self.pset(d) for d in t.HasPropertySets or () if d.is_a("IfcPropertySet"))
        geometry: tuple[Geometry, ...] = ()
        style = ""
        for m in getattr(t, "RepresentationMaps", None) or ():
            geometry, style, _ = self.shape(m.MappedRepresentation)
            break
        return ElementType(_key(t), t.is_a(), getattr(t, "PredefinedType", None) or "",
                           getattr(t, "ElementType", None) or "", t.Name or "", psets,
                           geometry, style, attributes=self.attributes(t))  # fmt: skip

    def rooms_together(self, spaces: set[str]) -> list[Group]:
        """The zones (``IfcZone``) that hold any of these spaces, such as an apartment's rooms."""
        out = []
        for z in sorted(self.f.by_type("IfcZone"), key=lambda z: z.id()):
            keys = [_key(o) for rel in z.IsGroupedBy or () for o in rel.RelatedObjects]
            members = tuple(k for k in keys if k in spaces)
            if members:
                out.append(Group(_key(z), z.Name or "", members, z.ObjectType or "",
                                 getattr(z, "LongName", None) or "", self.definitions(z)[0],
                                 "IfcZone"))  # fmt: skip
        return out

    def model(self) -> IfcModel:
        f = self.f
        schema = {"IFC4X3": "IFC4X3_ADD2"}.get(f.schema, f.schema_identifier)
        project = f.by_type("IfcProject")[0]
        site = next(iter(f.by_type("IfcSite")), None)
        building = next(iter(f.by_type("IfcBuilding")), None)
        at = self.matrix(self.story)
        n = math.hypot(at[0][0], at[1][0]) or 1.0
        story_psets, _ = self.definitions(self.story)
        m = IfcModel(schema, project.Name or "", site.Name if site else "",
                     building.Name if building and not self.on_site else "",
                     "" if self.on_site else self.story.Name or "", _key(self.story),
                     _r(at[2][3]), story_psets=story_psets,
                     site_key=_key(site) if site else "",
                     building_key=_key(building) if building and not self.on_site else "",
                     story_at_mm=(_r(at[0][3]), _r(at[1][3])),
                     story_x_axis=(round(float(at[0][0]) / n, 9) + 0.0,
                                   round(float(at[1][0]) / n, 9) + 0.0),
                     project_key=_key(project) if self.whole else "",
                     levels=self.levels() if self.whole else [])  # fmt: skip
        by_id = lambda e: e.id()  # noqa: E731 (a sort key)
        m.spaces = [self.element(s) for s in sorted(f.by_type("IfcSpace"), key=by_id)
                    if self.in_story(s)]  # fmt: skip
        elements = [e for e in sorted(f.by_type("IfcElement"), key=by_id) if self.in_story(e)]
        m.elements = [self.element(e) for e in elements]
        zones = f.by_type("IfcSpatialZone") if f.schema != "IFC2X3" else []
        m.zones = [self.element(z) for z in sorted(zones, key=by_id)
                   if self.in_story(z)]  # fmt: skip
        used = {e.type_key for e in m.elements}
        m.types = [self.element_type(t) for t in sorted(f.by_type("IfcTypeProduct"), key=by_id)
                   if _key(t) in used]  # fmt: skip
        m.groups = self.rooms_together({s.key for s in m.spaces})
        groups = {s for e in m.elements for s in e.systems}
        m.systems = [System(_key(s), s.Name or "", getattr(s, "PredefinedType", None) or "")
                     for s in sorted(f.by_type("IfcSystem"), key=by_id)
                     if _key(s) in groups]  # fmt: skip
        ports = {p.key for e in m.elements for p in e.ports}
        for rel in sorted(f.by_type("IfcRelConnectsPorts"), key=by_id):
            a, b = _key(rel.RelatingPort), _key(rel.RelatedPort)
            if a in ports and b in ports:
                m.connections.append((a, b))
        return m


def _leaning(g: Geometry, r) -> Geometry:
    """A mesh or disk as it stands, in an upright frame."""

    def at(ps):
        return tuple(tuple(round(float(v), 6) + 0.0 for v in r @ p) for p in ps)

    return replace(g, points=at(g.points), path=at(g.path))


def from_ifc(file: Any, *, story: str | None = None, kernel: bool = False,
             whole: bool = False) -> IfcModel:  # fmt: skip
    """An ``ifcopenshell.file`` as an ``IfcModel``: its first story, or the one named
    ``story``; the site, for a file with no story (an outside plant model, ``ifc.osp``). With
    ``kernel``, a body ``ifc.read`` does not read itself (a boundary representation, a swept
    curve) is triangulated by IfcOpenShell's geometry kernel.

    Parameters
    ----------
    file
        The ``ifcopenshell.file``.
    story
        The story's name or GlobalId; the first by default.
    kernel
        Whether to triangulate other bodies with IfcOpenShell's geometry kernel, and cut the
        openings out of the walls and slabs that have them.
    whole
        Whether to read every site, building and story with what is on them, to write the model
        back with your own parts in it. Places are still from ``story``'s, and a part that you add
        is on that story.

    Returns
    -------
    IfcModel
        The model.

    Raises
    ------
    IfcReadError
        The file has no such story.
    """
    require_ifcopenshell()
    return _Reader(file, story, kernel, whole=whole).model()


def _open(path: str | Path):
    """An IFC file on disk as an ``ifcopenshell.file``."""
    ifcopenshell = require_ifcopenshell()
    try:
        f = ifcopenshell.open(str(path))
    except (OSError, LookupError, NotImplementedError, RuntimeError,
            getattr(ifcopenshell, "Error", RuntimeError)) as e:  # fmt: skip
        raise IfcReadError(f"Cannot read {path}: {e}") from e
    return f


def read_ifc(path: str | Path, *, story: str | None = None, kernel: bool = False,
             whole: bool = False) -> IfcModel:  # fmt: skip
    """An IFC file on disk as an ``IfcModel`` (``from_ifc``).

    Parameters
    ----------
    path
        The IFC file.
    story
        The story's name or GlobalId; the first by default.
    kernel
        Whether to triangulate other bodies with IfcOpenShell's geometry kernel, and cut the
        openings out of the walls and slabs that have them.
    whole
        Whether to read every site, building and story (``from_ifc``).

    Returns
    -------
    IfcModel
        The model.

    Raises
    ------
    IfcReadError
        The file cannot be read, or has no such story.
    """
    return from_ifc(_open(path), story=story, kernel=kernel, whole=whole)


# --- the library's own files --------------------------------------------------------------------


def _props(e) -> dict[str, dict[str, Any]]:
    return {name: {k: v[1] for k, v in values} for name, values in e.psets}


def _prism(e: Element) -> tuple[tuple[tuple[float, float], ...], float, float]:
    """A prism's plan outline (y south, as a layout has it), bottom and top, from its mesh."""
    g = next((g for g in e.geometry if g.kind == "mesh"), None)
    if g is None:
        raise IfcReadError(f"{e.name}: no tessellated shape to take its outline from.")
    n = len(g.faces[0][0])  # the bottom face is first: the outline's points come first
    ring = g.points[:n]
    outline = tuple((_r(x), _r(-y)) for x, y, _ in ring)
    return outline, ring[0][2], g.points[n][2]


def _route(text: str) -> tuple[tuple[float, float], ...]:
    pts = []
    for pair in text.split():
        x, y = pair.split(",")
        pts.append((float(x), -float(y) + 0.0))
    return tuple(pts)


def _type_record(props: dict, catalog, slug: str, what: str):
    from ..serialize import loads

    if props.get("Definition"):
        return loads(props["Definition"])
    try:
        return catalog(slug)
    except (KeyError, ValueError) as e:
        raise IfcReadError(f"{what} “{slug}” is not in the catalog and the file has no "
                           "Definition for it.") from e  # fmt: skip


def to_layout(model: IfcModel) -> tuple[Layout, Plant | None]:
    """The layout (and the plant, when there are cables) of a model read from a file that
    ``ifc.write`` wrote.

    Parameters
    ----------
    model
        The model.

    Returns
    -------
    tuple[Layout, Plant | None]
        (layout, plant or None).
    """
    from ..cabling.connections import Plant
    from ..spaces.floor import (
        Floor,
        Keepout,
        Layout,
        Pathway,
        PlacedRack,
        RackGroup,
        RackRole,
        Space,
        Structure,
    )
    from ..spaces.netbox import slugify
    from ..spaces.racks import Device, Rack, device_type, rack_type
    from .raised import read_raised_floor

    fp = {name: {k: v[1] for k, v in values} for name, values in model.story_psets}
    floor_props = fp.get("ICT_Floor", {})
    ceiling = floor_props.get("Ceiling")
    outline = None
    spaces: dict[str, Space] = {}
    shapes = {}
    for e in model.spaces:
        kind = _props(e).get("ICT_Space", {}).get("Kind")
        if kind is None:
            continue
        shape = _prism(e)
        if kind == "room" and e.name == model.story:  # the floor itself, when it has no spaces
            outline, ceiling = shape[0], ceiling or shape[2]
            continue
        shapes[e.key] = (e, kind, shape)
    tops = [s[2][2] for s in shapes.values()]
    ceiling = ceiling or (max(tops) if tops else 3000.0)
    for key, (e, kind, (out, bottom, top)) in shapes.items():
        parent = spaces.get(e.parent) if e.parent else None
        said = _props(e)["ICT_Space"]
        spaces[key] = Space(kind, e.name, out, floor_mm=bottom,
                            ceiling_mm=None if top == ceiling else top, parent=parent,
                            use=said.get("Use", ""), tenant=said.get("Tenant", ""),
                            block=said.get("Block", ""))  # fmt: skip
    keepouts = []
    for e in model.elements:
        k = _props(e).get("ICT_Keepout")
        if k is None:
            continue
        out, bottom, top = _prism(e)
        keepouts.append(Keepout(e.name, out, k.get("Kind", "other"), bottom,
                                None if top == ceiling else top))  # fmt: skip
    if outline is None:
        pts = [p for s in spaces.values() for p in s.outline] + [p for k in keepouts
                                                                 for p in k.outline]  # fmt: skip
        if not pts:
            pts = [(e.origin[0], -e.origin[1]) for e in model.elements] or [(0.0, 0.0)]
        x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
        x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
        outline = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    floor = Floor(model.story, outline, keepouts=keepouts, ceiling_mm=float(ceiling),
                  code=floor_props.get("Code", ""), elevation_mm=model.elevation_mm,
                  level=floor_props.get("Level"))  # fmt: skip
    raised = read_raised_floor(model)
    if raised is not None:  # its ratings are the panels', for ``RaisedFloor.structure``
        floor.structure = Structure(raised_floor_mm=raised.height_mm, tile_mm=raised.grid.pitch_mm)
    layout = Layout(floor, list(spaces.values()),
                    name=model.project if model.project != model.story else "")  # fmt: skip

    seen: set[str] = set()
    for e in model.elements:
        props = _props(e)
        d = props.get("ICT_PathwayDesign")
        name = props.get("ICT_Pathway", {}).get("Pathway")
        if d is None or name is None or name in seen:
            continue
        seen.add(name)
        layout.pathways.append(Pathway(name, _route(d["Route"]), width_mm=d["Width"],
                                       elevation_mm=d["Elevation"],
                                       kind=d.get("Kind", "overhead"),
                                       service=d.get("Service", "telecom"),
                                       depth_mm=d["Depth"], carrier=d.get("Carrier", ""),
                                       product=d.get("Product", "")))  # fmt: skip

    types = {t.key: t for t in model.types}
    racked: dict[str, list[Element]] = {}
    for e in model.elements:
        if e.parent and "ICT_Device" in _props(e):
            racked.setdefault(e.parent, []).append(e)
    for e in model.elements:
        rp = _props(e).get("ICT_Rack")
        if rp is None:
            continue
        tprops = _props(types[e.type_key]) if e.type_key in types else {}
        rt = _type_record(tprops.get("ICT_RackType", {}), rack_type,
                          tprops.get("Pset_ManufacturerTypeInformation", {})
                          .get("ModelReference", ""), "Rack type")  # fmt: skip
        devices = []
        for de in racked.get(e.key, []):
            dprops = _props(de)["ICT_Device"]
            tp = _props(types[de.type_key]) if de.type_key in types else {}
            ict = tp.get("ICT_DeviceType", {})
            dt = _type_record(ict, device_type, ict.get("Slug", ""), "Device type")
            name = "" if not de.ports and de.name == dt.model else de.name
            pos = dprops.get("Position")
            devices.append(Device(dt, pos, dprops.get("Face", "front"), name))
        rack = Rack(rt, devices, name=e.name, power_budget_w=rp.get("PowerBudget"))
        facing = rp.get("Facing", "south")
        fx, fy = PlacedRack(rack, 0.0, 0.0, facing=facing)._axes()[0]
        group = RackGroup(rp.get("GroupSlug") or slugify(rp["Group"]),
                          rp["Group"]) if rp.get("Group") else None  # fmt: skip
        role = RackRole(rp.get("RoleSlug") or slugify(rp["Role"]),
                        rp["Role"]) if rp.get("Role") else None  # fmt: skip
        layout.racks.append(PlacedRack(rack, _r(e.origin[0] - fx), _r(-e.origin[1] - fy),
                                       facing=facing, group=group, role=role,
                                       status=rp.get("Status", "planned"),
                                       tenant=rp.get("Tenant", ""), facility_id=e.tag,
                                       space=spaces.get(e.space)))  # fmt: skip

    from ..pathways.racking import put_up
    from ..spaces.hall import Containment, CoordinationZone
    from ..supports.racking import Joist, Racking

    for e in model.elements:
        r = _props(e).get("ICT_Racking")
        if r is not None:
            xs, ys, levels, *more = (tuple(float(v) for v in r.get(k, "").split()) for k in (
                "Xs", "Ys", "Levels", "Without", "Joists", "Broken"))  # fmt: skip
            without, joists, broken = (list(zip(v[::2], v[1::2], strict=True)) for v in more)
            plate = [float(v) for v in r.get("Plate", "").split()]
            layout = put_up(layout, Racking(
                e.name, xs, ys, levels, r["Post"], r["Beam"], tuple(without),
                tuple(Joist(*p) for p in zip(joists[::2], joists[1::2], strict=True)),
                tuple(zip(broken[::2], broken[1::2], strict=True)),
                r.get("Footing", "slab"), (plate[0], plate[1]) if plate else None))  # fmt: skip
        c = _props(e).get("ICT_Containment")
        if c is not None:
            layout.containment.append(Containment(c["RowA"], c["RowB"], c.get("Kind", "cold"),
                                                  c.get("Height"), c.get("Roof", True),
                                                  c.get("Doors", True),
                                                  c.get("Name", "")))  # fmt: skip
    space_named = {s.name: s for s in layout.spaces}
    for e in model.zones:
        z = _props(e).get("ICT_CoordinationZone")
        if z is None:
            continue
        parent = space_named.get(z.get("Parent", ""))
        out = () if parent is not None else _prism(e)[0]
        layout.zones.append(CoordinationZone(e.name, z["Kind"], z["Bottom"], z["Top"], out,
                                             parent, z.get("Offset", 0.0)))  # fmt: skip

    cables = [e for e in model.elements if "ICT_Cable" in _props(e)]
    if not cables:
        return layout, None
    plant = Plant.from_racks([p.rack for p in layout.racks])
    owner = model.ports()
    other: dict[str, str] = {}
    for a, b in model.connections:
        other[a], other[b] = b, a
    from ..cabling.assemblies import assemblies

    by_name = {a.name: a for a in assemblies().values()}
    for e in cables:
        cp = _props(e)["ICT_Cable"]
        ends: dict[str, list] = {"A": [], "B": []}
        for p in e.ports:
            if p.key not in other:
                raise IfcReadError(f"Cable {e.name}: {p.name} is not connected to a port.")
            dev, port = owner[other[p.key]]
            side, _, label = port.name.partition(" ")
            ends[p.name.split()[1]].append((dev.name, side.lower(), label))
        asm = by_name.get(cp.get("Assembly", ""))
        color = cp.get("Color", "")
        if asm is not None and color == asm.color:
            color = ""
        length = cp.get("OrderedLength")
        plant.connect(ends["A"], ends["B"], assembly=asm, type=cp.get("Type", ""),
                      status=cp.get("Status", "connected"), label=cp.get("Label", ""),
                      color=color,
                      length=round(length / 1000, 6) if length else None)  # fmt: skip
    return layout, plant


def layout_from_ifc(path: str | Path, *, story: str | None = None
                    ) -> tuple[Layout, Plant | None]:  # fmt: skip
    """The layout and plant of an IFC file that ``ifc.write`` wrote (``read_ifc`` and
    ``to_layout``).

    Parameters
    ----------
    path
        The IFC file.
    story
        The story's name or GlobalId; the first by default.

    Returns
    -------
    tuple[Layout, Plant | None]
        (layout, plant or None).
    """
    return to_layout(read_ifc(path, story=story))
