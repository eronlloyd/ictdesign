"""A picture of an IFC model: its solids seen from above at an angle, as a ``Drawing``.

``model_view(model)`` draws an ``IfcModel`` (from ``ifc.model`` or read back by ``ifc.read``)
the way a viewer shows it, with no dependency: each solid's faces turned to the viewer, in
the model's colors (``ifc.model.STYLES``, or a style file's materials), shaded by the way they
face, far ones first. Spaces
and keepouts are drawn as outlines so they do not hide what is in them; cables are drawn along
their path. It is a quick look for docs and reports, not a renderer: faces are sorted by their
middles, which is right for the boxes and runs of a telecom room.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.ifc.model import ifc_model
>>> lay = Layout(Floor("TR 1", rect(0, 0, 4000, 3000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("Runway", ((500, 1500), (3500, 1500)), elevation_mm=2400,
...                             product="generic:runway-12"))
>>> d = model_view(ifc_model(lay))
>>> d.title, len(d.items) > 20
('TR 1', True)
"""

from __future__ import annotations

import math
from collections.abc import Callable
from itertools import pairwise

from ..draw import Drawing, Polygon, Polyline, Style, Text
from ..draw.styles import StyleSheet, material_of
from .model import Element, Geometry, IfcModel, element_record, surface

__all__ = ["model_view", "projection"]

_OUTLINED = {"IfcSpace", "IfcBuildingElementProxy", "IfcSpatialZone"}
_LIGHT = (-0.35, -0.5, 0.8)  # from the south-west, high


def _hex(rgb: tuple[float, float, float], k: float) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * k * 255))):02x}" for c in rgb)


def _world(e: Element, p) -> tuple[float, float, float]:
    (ox, oy, oz), (ax, ay) = e.origin, e.x_axis
    return ox + p[0] * ax - p[1] * ay, oy + p[0] * ay + p[1] * ax, oz + p[2]


def _faces(g: Geometry) -> list[list[tuple[float, float, float]]]:
    from .write import _mesh

    if g.kind == "mesh":
        pts, faces = list(g.points), [(list(o), [list(h) for h in hs]) for o, hs in g.faces]
    else:
        pts, faces = _mesh(g)
    return [[(pts[i][0], pts[i][1], pts[i][2]) for i in outer] for outer, _ in faces]


def _normal(face) -> tuple[float, float, float]:
    """A face's normal by Newell's method, which holds for a concave face too (a vertical
    bend's side wall), where the first three corners may turn the other way."""
    nx = ny = nz = 0.0
    for (x0, y0, z0), (x1, y1, z1) in zip(face, face[1:] + face[:1], strict=True):
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return nx, ny, nz


PIECE_MM = 250.0  # long faces are cut into pieces this long, so they sort by depth
LONG = 3.0  # a face this many times longer than it is wide is a long one


def _pieces(face):
    """A long, thin four-sided face (a hanger rod, a tray's side or floor) cut across into
    pieces ``PIECE_MM`` long, so it sorts by depth piece by piece rather than by its middle,
    each with the sides (0 to 3, from its first corner) on the face's edge. Any other face
    comes back whole, with ``None``."""
    if len(face) != 4:
        return [(face, None)]
    a, b, c, d = face
    ab, ad = max(math.dist(a, b), math.dist(d, c)), max(math.dist(a, d), math.dist(b, c))
    if max(ab, ad) <= PIECE_MM or max(ab, ad) < LONG * min(ab, ad):
        return [(face, None)]  # short, or squat like a cabinet's side: sorts well whole
    n = max(1, math.ceil(ab / PIECE_MM)) if ab > ad else 1
    m = max(1, math.ceil(ad / PIECE_MM)) if ad >= ab else 1

    def at(i, j):  # i of n along a to b, j of m along a to d
        u, v = i / n, j / m
        return tuple((1 - u) * (1 - v) * a[k] + u * (1 - v) * b[k] + u * v * c[k]
                     + (1 - u) * v * d[k] for k in range(3))  # fmt: skip

    out = []
    for i in range(n):
        for j in range(m):
            sides = [s for s, edge in enumerate((j == 0, i == n - 1, j == m - 1, i == 0)) if edge]
            out.append(([at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)], sides))
    return out


def projection(
    azimuth_deg: float = 30.0, elevation_deg: float = 35.0, *, plan: bool = False
) -> Callable[[tuple[float, float, float]], tuple[float, float, float]]:
    """The function ``model_view`` places points with, for the same view: it takes a point
    (x, y, z) in millimeters and gives where it lands in the view, (x, y, depth), with y down
    the page and depth growing away from the viewer. Use it to draw over a view: analysis,
    callouts or cables at the right place on the model.

    With ``plan``, it takes points in a layout's plan coordinates instead (y running south,
    as ``spaces.floor`` has them, z above the floor), the coordinates of
    ``pathways.components`` and of routed cables.

    Parameters
    ----------
    azimuth_deg
        The view's direction, east of south, as for ``model_view``.
    elevation_deg
        The view's angle above the floor, as for ``model_view``.
    plan
        Whether points are in plan coordinates rather than the model's.

    Returns
    -------
    Callable
        The projection: ``(x, y, z)`` to ``(x, y, depth)`` in the view.

    Examples
    --------
    >>> to_view = projection(0.0, 90.0, plan=True)  # straight down
    >>> [round(v) for v in to_view((1000.0, 2000.0, 2700.0))]
    [1000, 2000, -2700]
    """
    a, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(el), math.sin(el)
    flip = -1.0 if plan else 1.0  # plan y runs south; the model's runs north

    def project(p) -> tuple[float, float, float]:
        x, y, z = p[0], flip * p[1], p[2]
        u = x * ca + y * sa
        w = -x * sa + y * ca  # into the picture
        return u, -(z * ce + w * se), w * ce - z * se  # screen x, screen y (down), depth

    return project


def model_view(model: IfcModel, *, azimuth_deg: float = 30.0, elevation_deg: float = 35.0,
               title: str = "", labels: bool = True,
               style: StyleSheet | None = None) -> Drawing:  # fmt: skip
    """An axonometric view of ``model``: seen from ``azimuth_deg`` east of south and
    ``elevation_deg`` above the floor, in millimeters at the model's scale.

    Parameters
    ----------
    model
        The model.
    azimuth_deg
        The view's direction, east of south.
    elevation_deg
        The view's angle above the floor.
    title
        The title.
    labels
        Whether to label the elements.
    style
        A style sheet whose styles' ``material`` color the elements (``draw.styles
        .material_of``, by ``ifc.model.element_record``): its color, its transparency (the
        faces drawn see-through) and its edges' color. Elements it gives no material keep the
        library's colors.

    Returns
    -------
    Drawing
        The view.
    """
    a, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(el), math.sin(el)
    # the viewer's direction, from the model towards the eye
    eye = (sa * ce, -ca * ce, se)
    project = projection(azimuth_deg, elevation_deg)

    types = {t.key: t for t in model.types}
    faces: list[tuple[float, Polygon | Polyline]] = []
    lines: list[Polygon | Polyline] = []
    see_through: dict[str, Style] = {}
    for e in model.spaces + model.zones + model.elements:
        geometry = e.geometry or (types[e.type_key].geometry if e.type_key in types else ())
        record = element_record(e, types)
        red, green, blue, _ = surface(record, style)
        rgb = (red, green, blue)
        mat = material_of(style, record) if style is not None else None
        look = ""
        if mat is not None and mat.transparency > 0:
            look = f"see-through-{round(mat.transparency * 100)}"
            see_through[look] = Style(opacity=round(1 - mat.transparency, 6))
        for g in geometry:
            if g.kind == "disk":
                pts = [project(_world(e, p)) for p in g.path]
                for p0, p1 in pairwise(pts):
                    faces.append(((p0[2] + p1[2]) / 2 - 1.0, Polyline(
                        ((p0[0], p0[1]), (p1[0], p1[1])), stroke=_hex(rgb, 1.0),
                        width=max(2 * g.radius, 4.0))))  # fmt: skip
                continue
            all_faces = _faces(g)
            bottom = min(p[2] for f in all_faces for p in f)
            for face in all_faces:
                world = [_world(e, p) for p in face]
                if e.ifc_class in _OUTLINED:
                    if e.ifc_class == "IfcSpace" and any(p[2] != bottom for p in face):
                        continue  # a space: only its floor outline
                    lines.append(Polygon(tuple(project(p)[:2] for p in world), fill=None,
                                         stroke=mat.edges if mat is not None and mat.edges
                                         else _hex(rgb, 0.7), width=6.0))  # fmt: skip
                    continue
                n = _normal(world)
                length = math.sqrt(sum(c * c for c in n)) or 1.0
                n = (n[0] / length, n[1] / length, n[2] / length)
                if sum(n[i] * eye[i] for i in range(3)) <= 0:
                    continue  # facing away
                light = sum(n[i] * _LIGHT[i] for i in range(3))
                k = 0.62 + 0.38 * max(0.0, light)
                fill, edge = _hex(rgb, k), _hex(rgb, k * 0.8)
                if mat is not None and mat.edges:
                    edge = mat.edges
                for piece, sides in _pieces(world):
                    pts2 = [project(p) for p in piece]
                    depth = sum(p[2] for p in pts2) / len(pts2)
                    flat = tuple((p[0], p[1]) for p in pts2)
                    if sides is None:
                        faces.append((depth, Polygon(flat, fill=fill, stroke=edge, width=1.0,
                                                     style=look)))  # fmt: skip
                        continue
                    faces.append((depth, Polygon(flat, fill=fill, stroke=fill, width=1.0,
                                                 style=look)))  # fmt: skip
                    faces.extend((depth - 0.01, Polyline((flat[i], flat[(i + 1) % 4]),
                                                         stroke=edge, width=1.0))
                                 for i in sides)  # fmt: skip
    d = Drawing(title=title or model.story)
    d.styles.update(see_through)
    d.add(*lines)
    d.add(*(shape for _, shape in sorted(faces, key=lambda f: -f[0])))
    if labels:
        for e in model.elements:
            if e.ifc_class == "IfcFurniture":
                shell = types[e.type_key].geometry if e.type_key in types else ()
                top = max((p[2] for g in shell for f in _faces(g) for p in f), default=2000.0)
                u, v, _ = project(_world(e, (300.0, 500.0, top + 150)))
                d.add(Text(u, v, e.name, 140.0, color="#111111", halo="#ffffff",
                           halo_width=18.0))  # fmt: skip
        _label_site(d, model, project)
    return d.fit(200.0)


def _label_site(d: Drawing, model: IfcModel, project) -> None:
    """Label a site model's structures and poles above their tops, in text sized to the model's
    extent (a site is hundreds of meters across, where a rack's label is 140 mm)."""
    marked = [e for e in model.elements  # ifc.osp's keys: "structure:MH-1", "pole:P-1"
              if e.key.split(":")[0] in ("structure", "pole") and "/" not in e.key]  # fmt: skip
    if not marked:
        return
    xs = [e.origin[0] for e in model.elements]
    ys = [e.origin[1] for e in model.elements]
    size = max(140.0, max(max(xs) - min(xs), max(ys) - min(ys)) / 60)
    for e in marked:
        top = max((p[2] for g in e.geometry
                   for p in (g.path if g.kind == "disk" else (q for f in _faces(g) for q in f))),
                  default=0.0)  # fmt: skip
        u, v, _ = project(_world(e, (0.0, 0.0, top)))
        d.add(Text(u, v - size, e.name, size, color="#111111", halo="#ffffff",
                   halo_width=size / 8))  # fmt: skip
