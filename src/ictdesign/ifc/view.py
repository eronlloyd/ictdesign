"""A picture of an IFC model: its solids seen from above at an angle, as a ``Drawing``.

``model_view(model)`` draws an ``IfcModel`` (from ``ifc.model`` or read back by ``ifc.read``)
the way a viewer shows it, with no dependency: each solid's faces turned to the viewer, in
the model's colors (``ifc.model.STYLES``, or a style file's materials), shaded by the way they
face, far ones first. Spaces
and keepouts are drawn as outlines so they do not hide what is in them; cables are drawn along
their path. What hides what is worked out exactly (``geometry.visible.paint_order``), and a face
is cut only where it has to be, so the picture stays a small vector drawing.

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
from collections.abc import Callable, Mapping
from itertools import pairwise

from ..draw import Drawing, Polygon, Polyline, Style, Text
from ..draw.expressions import joined
from ..draw.label_rules import Thing, in_sight, place, wanted
from ..draw.styles import StyleSheet, material_of
from ..geometry.plan import convex_hull, inside
from ..geometry.visible import Piece, Surface, paint_order
from .model import Element, Geometry, IfcModel, element_record, kind_of, surface

__all__ = ["model_view", "projection"]

_OUTLINED = {"IfcSpace", "IfcBuildingElementProxy", "IfcSpatialZone"}
TEXT_MM = 130.0  # the height of a label's text where its rule gives none
_LIGHT = (-0.35, -0.5, 0.8)  # from the south-west, high


def _hex(rgb: tuple[float, float, float], k: float) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * k * 255))):02x}" for c in rgb)


def _world(e: Element, p) -> tuple[float, float, float]:
    (ox, oy, oz), (ax, ay) = e.origin, e.x_axis
    return ox + p[0] * ax - p[1] * ay, oy + p[0] * ay + p[1] * ax, oz + p[2]


def _faces(g: Geometry) -> list[tuple[list, list]]:
    """A geometry's faces, each as the points of its outline and of its holes."""
    from .write import _mesh

    pts, faces = _mesh(g)
    at = [(p[0], p[1], p[2]) for p in pts]
    return [([at[i] for i in outer], [[at[i] for i in h] for h in holes])
            for outer, holes in faces]  # fmt: skip


def _normal(face) -> tuple[float, float, float]:
    """A face's normal by Newell's method, which holds for a concave face too (a vertical
    bend's side wall), where the first three corners may turn the other way."""
    nx = ny = nz = 0.0
    for (x0, y0, z0), (x1, y1, z1) in zip(face, face[1:] + face[:1], strict=True):
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return nx, ny, nz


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
               style: StyleSheet | None = None,
               data: Mapping[str, Mapping[str, object]] | None = None) -> Drawing:  # fmt: skip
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
        library's colors. The labels its ``labels`` rules ask for are drawn too.
    data
        More attributes of the elements for those rules to test, by key: those of a layout are
        ``spaces.attributes.attributes(layout)``.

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
    faces: list[Surface] = []
    looks: list[tuple[str, str, str]] = []  # each face's fill, edge and style
    owner: list[int] = []  # and the part it is of
    lines: list[Polygon | Polyline] = []
    see_through: dict[str, Style] = {}
    parts: list[tuple[dict[str, object], list[tuple[float, float]]]] = []  # for the label rules
    for e in model.spaces + model.zones + model.elements:
        geometry = e.geometry or (types[e.type_key].geometry if e.type_key in types else ())
        record: dict[str, object] = (
            joined(element_record(e, types), data) if style is not None
                  else {"kind": kind_of(e, types)})  # fmt: skip
        red, green, blue, _ = surface(record, style)
        rgb = (red, green, blue)
        mat = material_of(style, record) if style is not None else None
        look = ""
        if mat is not None and mat.transparency > 0:
            look = f"see-through-{round(mat.transparency * 100)}"
            see_through[look] = Style(opacity=round(1 - mat.transparency, 6))
        seen: list[tuple[float, float]] = []
        owner.extend([len(parts) - 1] * (len(faces) - len(owner)))
        parts.append((record, seen))
        for g in geometry:
            if g.kind == "disk":
                pts = [project(_world(e, p)) for p in g.path]
                seen += [p[:2] for p in pts]
                width = max(2 * g.radius, 4.0)
                faces.extend(Surface(ends, width=width) for ends in _joined(pts, width))
                looks.extend([("", _hex(rgb, 1.0), "")] * (len(pts) - 1))
                continue
            all_faces = _faces(g)
            bottom = min(p[2] for f, _ in all_faces for p in f)
            for face, holes in all_faces:
                world = [_world(e, p) for p in face]
                seen += [project(p)[:2] for p in world]
                if e.ifc_class in _OUTLINED and e.style not in ("opening", "structure"):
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
                faces.append(Surface(
                    tuple(project(p) for p in world),
                    tuple(tuple(project(_world(e, p)) for p in h) for h in holes)))  # fmt: skip
                looks.append((fill, edge, look))
    owner.extend([len(parts) - 1] * (len(faces) - len(owner)))
    d = Drawing(title=title or model.story)
    d.styles.update(see_through)
    d.add(*lines)
    ends = [p for f in faces for p in f.outline]
    seam = max(1.0, *(max(p[i] for p in ends) - min(p[i] for p in ends) for i in (0, 1))
               ) / _SEAMS if ends else 1.0  # fmt: skip
    painted = paint_order(faces)
    for piece in painted:
        _paint(d, piece, faces[piece.index], *looks[piece.index], seam=max(1.0, seam))
    if labels:
        for e in model.elements:
            if e.ifc_class == "IfcFurniture":
                shell = types[e.type_key].geometry if e.type_key in types else ()
                top = max((p[2] for g in shell for f, _ in _faces(g) for p in f), default=2000.0)
                u, v, _ = project(_world(e, (300.0, 500.0, top + 150)))
                d.add(Text(u, v, e.name, 140.0, color="#111111", halo="#ffffff",
                           halo_width=18.0))  # fmt: skip
        _label_site(d, model, project)
    if style is not None and style.labels:
        d.fit(200.0)
        d.font = TEXT_MM
        named = {
            n for n, (record, seen) in enumerate(parts) if seen and wanted(style.labels, record)
        }
        clear = _uncovered(faces, painted, owner, named)
        marked = [in_sight(Thing(record, (convex_hull(seen),)), clear[n])
                  for n, (record, seen) in enumerate(parts) if n in named]  # fmt: skip
        d = place(d, style.labels, parts=marked)[0]
    return d.fit(200.0)


def _uncovered(faces: list[Surface], painted: list[Piece], owner: list[int], named: set[int]
               ) -> dict[int, list[tuple[float, float]]]:  # fmt: skip
    """Points of the named parts that no other part is painted over: places along each of their
    faces."""
    out: dict[int, list[tuple[float, float]]] = {n: [] for n in named}
    boxes = []
    for at, piece in enumerate(painted):
        if faces[piece.index].width:
            continue  # a round line hides little
        for p in piece.parts:
            xs, ys = [q[0] for q in p], [q[1] for q in p]
            boxes.append((min(xs), min(ys), max(xs), max(ys), at, owner[piece.index], p))
    for at, piece in enumerate(painted):
        mine = owner[piece.index]
        if mine not in named:
            continue
        for p in piece.parts:
            for x, y in _spread(p):
                if not any(x0 <= x <= x1 and y0 <= y <= y1 and n > at and who != mine
                           and inside((x, y), over)
                           for x0, y0, x1, y1, n, who, over in boxes):  # fmt: skip
                    out[mine].append((x, y))
    return out


def _spread(p: tuple[tuple[float, float], ...], step: float = 200.0) -> list[tuple[float, float]]:
    """Points down the middle of a convex shape, at most ``step`` apart along its longest side."""
    cx, cy = sum(x for x, _ in p) / len(p), sum(y for _, y in p) / len(p)
    a, b = max(pairwise((*p, p[0])), key=lambda side: math.dist(*side))
    size = math.dist(a, b)
    n = max(1, math.ceil(size / step))
    dx, dy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
    return [(cx + dx * (k - (n - 1) / 2), cy + dy * (k - (n - 1) / 2)) for k in range(n)]


def _joined(pts: list[tuple[float, float, float]], width: float):
    """The stretches of a round line, each run on past its bends until the outside of the bend is
    closed, so that a sweep looks round and not frayed."""
    n = len(pts) - 1
    way = []
    for a, b in pairwise(pts):
        size = math.hypot(b[0] - a[0], b[1] - a[1])
        way.append(((b[0] - a[0]) / size, (b[1] - a[1]) / size, size) if size > 0 else None)

    def past(i: int, j: int) -> float:
        """How far stretch ``i`` runs on into ``j``."""
        u, v = way[i], way[j] if 0 <= j < n else None
        if u is None or v is None:
            return 0.0
        half = math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1]))) / 2
        return width / 2 * min(1.0, math.tan(half))

    for i, (a, b) in enumerate(pairwise(pts)):
        u = way[i]
        if u is None:
            yield a, b
            continue
        s, t = past(i, i - 1) / u[2], past(i, i + 1) / u[2]
        yield (tuple(p - s * (q - p) for p, q in zip(a, b, strict=True)),
               tuple(q + t * (q - p) for p, q in zip(a, b, strict=True)))  # fmt: skip


_SEAMS = 1500  # a line that closes a gap between two parts of a face: a view's size over this


def _paint(d: Drawing, piece: Piece, face: Surface, fill: str, edge: str, look: str, *,
           seam: float = 1.0) -> None:  # fmt: skip
    """Draw a face in one shape when it is whole, or its parts and then its own edges. Lines up to
    ``seam`` wide close the gaps between the parts."""
    if face.width:
        d.add(*(Polyline(p, stroke=edge, width=face.width) for p in piece.parts))
        return
    if piece.whole and not face.holes:
        d.add(Polygon(tuple((x, y) for x, y, _ in face.outline), fill=fill, stroke=edge,
                      width=1.0, style=look))  # fmt: skip
        return
    all_of_it = bool(piece.loop) and (piece.whole or not look)  # glass would be painted twice
    fills = (piece.loop,) if all_of_it else piece.parts
    d.add(*(Polygon(p, fill=fill, stroke=None, style=look) for p in fills))
    if not look and not all_of_it:  # a line of the fill's color closes the hairline of a cut
        d.add(*(Polyline(cut, stroke=fill, width=w) for cut, w in _seams(piece, seam)))
    d.add(*(Polyline(ends, stroke=edge, width=1.0) for ends in piece.edges))


def _seams(piece: Piece, widest: float) -> list[tuple[tuple, float]]:
    """The cuts between a face's parts, each as a line and its width. The line is as thin and as
    short as it has to be to stay on the parts beside it: a thin face, such as the cut end of a pipe
    or the side of a rod, is drawn no thicker than it is."""
    own = set(piece.edges)
    beside: dict[tuple, tuple[float, float, float]] = {}  # its width, and the slope at each end
    once = set[tuple]()  # cuts with a part of this piece on one side only
    for p in piece.parts:
        area2 = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise((*p, p[0]))))
        for i, a in enumerate(p):
            b, size = p[(i + 1) % len(p)], math.dist(a, p[(i + 1) % len(p)])
            if (a, b) in own or size <= 0:
                continue
            at_a, at_b = _slope(p[i - 1], a, b), _slope(p[(i + 2) % len(p)], b, a)
            if a > b:
                a, b, at_a, at_b = b, a, at_b, at_a
            once ^= {(a, b)}
            w, i_a, i_b = beside.get((a, b), (widest, 0.0, 0.0))
            beside[a, b] = min(w, area2 / size / 2), max(i_a, at_a), max(i_b, at_b)
    out = []
    for (a, b), (w, at_a, at_b) in beside.items():
        size = math.dist(a, b)
        if (a, b) in once:  # the rest of the face is drawn at another time, or there is none
            w = min(w, 1.0)
        if at_a + at_b > 0:
            w = min(w, size / (at_a + at_b))  # half the line is left
        s, t = w / 2 * at_a / size, w / 2 * at_b / size
        line = ((a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1])),
                (b[0] + t * (a[0] - b[0]), b[1] + t * (a[1] - b[1])))  # fmt: skip
        if w > 0:
            out.append((line, w))
    return out


def _slope(before: tuple, a: tuple, b: tuple) -> float:
    """How fast the side that meets a cut at its end ``a`` leans over it: 0 when square or away."""
    u, v = (b[0] - a[0], b[1] - a[1]), (before[0] - a[0], before[1] - a[1])
    across, along = abs(u[0] * v[1] - u[1] * v[0]), u[0] * v[0] + u[1] * v[1]
    return max(0.0, along / across) if across > 0 else 0.0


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
                   for p in (g.path if g.kind == "disk" else (q for f, _ in _faces(g) for q in f))),
                  default=0.0)  # fmt: skip
        u, v, _ = project(_world(e, (0.0, 0.0, top)))
        d.add(Text(u, v - size, e.name, size, color="#111111", halo="#ffffff",
                   halo_width=size / 8))  # fmt: skip
