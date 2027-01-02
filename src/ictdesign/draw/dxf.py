"""DXF output through ezdxf, an optional dependency: ``pip install ictdesign[dxf]``.

The drawing is written at full size in its units (AutoCAD 2018 format). Layers carry over
with their settings (see ``Layer``): a sublayer ``"cabling/fiber"`` becomes ``"cabling-fiber"``,
as CAD names have no slash and no nesting; its label is the layer's description; hidden layers
are off, unprintable ones don't plot and locked ones are locked. Components become blocks
placed by INSERTs, closed shapes with a ``Hatch`` style are hatched, translucent fills (a
``Style.opacity`` under 1) are solid hatches with that transparency, dimensions are native
DIMENSIONs and soil is a native EARTH hatch, so it stays editable in CAD.
DXF has y up, so the drawing is flipped on the way out. Circles must not be scaled unevenly.

With ``design=``, the file carries the design it was drawn from (``draw.embed``) and each entity
names the part it draws, which ``read_parts`` gives back, also from a drawing it was copied into.
"""

import io
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..data import rows
from ..errors import ICTDesignError
from .drawing import (
    SEP,
    Drawing,
    _linetypes,
    arc_points,
    arrow_shaft,
    arrowheads,
    check_layer_name,
    earth_pieces,
    hex6,
)
from .shapes import (
    MARKS,
    STYLED,
    Arc,
    Circle,
    Component,
    Curve,
    Dim,
    Earth,
    Group,
    Line,
    Meta,
    Picture,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    TextBackground,
    Use,
)
from .symbols import Pieces, layer_style, shape_points, symbol_parts
from .text import CAP_HEIGHT, FONT_FILE, MATH_FILE, baselines, plain, text_width
from .transform import Transform

_SYMBOLIZED = (Rect, Circle, Polygon, Polyline, Curve, Arc, Line)  # shapes a symbol can draw

_FLIP = Transform.scale(1, -1)
_ALIGN = {"start": "LEFT", "middle": "CENTER", "end": "RIGHT"}  # on the baseline
APPID = "ICTDESIGN"  # the application name of the extended data on entities
_LONGEST = 255  # bytes in one string of extended data
_ATTACH = {"start": 1, "middle": 2, "end": 3}  # MTEXT top left, center and right


def complex_pattern(pattern: Sequence[float], text: str, size: float) -> str:
    """A complex line type's pattern, in AutoCAD's form: ``text`` ``size`` high centered in
    the first gap of ``pattern`` (lengths in the line's widths), kept upright (``U=0``).

    >>> complex_pattern((24, -8), "X", 4)
    'A,24,-4,["X",STANDARD,S=4,U=0,X=-1.226,Y=-1.396],-4'
    """
    first = next(i for i, v in enumerate(pattern) if v < 0)
    half = abs(pattern[first]) / 2
    x, y = -text_width(text, size) / 2, -CAP_HEIGHT * size / 2
    shape = f'["{text}",STANDARD,S={size:g},U=0,X={x:.4g},Y={y:.4g}]'
    parts = [f"{v:g}" for v in pattern[:first]]
    parts += [f"{-half:g}", shape, f"{-half:g}", *(f"{v:g}" for v in pattern[first + 1 :])]
    return "A," + ",".join(parts)


def _ezdxf():
    try:
        import ezdxf  # noqa: F401
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("DXF output needs ezdxf: pip install ictdesign[dxf]") from e


def _m44(t: Transform):
    from ezdxf.math import Matrix44

    return Matrix44([t.a, t.b, 0, 0, t.c, t.d, 0, 0, 0, 0, 1, 0, t.e, t.f, 0, 1])


def layer_name(name: str) -> str:
    """A layer's name in DXF: sublayers joined with a hyphen (``"cabling-fiber"``).

    Parameters
    ----------
    name
        The layer's name, sublayers joined with ``/``.

    Returns
    -------
    str
        The name in DXF.
    """
    return check_layer_name(name).replace(SEP, "-")


def block_name(c: Component) -> str:
    """A component's name as a DXF block name: letters, digits, ``-`` and ``_`` kept, anything
    else replaced by ``_``.

    Parameters
    ----------
    c
        The component.

    Returns
    -------
    str
    """
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in c.name)


@dataclass(frozen=True, slots=True)
class PartTag:
    """The part an entity draws: the ``id``, ``kind`` and ``data`` of its ``Meta`` (a device's
    name, a cable's ends), the first 12 digits of its ``design``'s hash
    (``draw.embed.Embedded.id``), and the entity's own ``handle``, ``type`` and ``layer`` in
    the file. ``block`` names the block it is in, if any."""

    id: str
    kind: str = ""
    design: str = ""
    handle: str = ""
    type: str = ""
    layer: str = ""
    block: str = ""
    data: tuple[tuple[str, str], ...] = ()


def read_parts(source: bytes | str | Path) -> list[PartTag]:
    """The parts named by a DXF's entities, when ``to_dxf`` wrote them with ``design=``. An
    entity keeps its part when it is copied into another drawing by a program that keeps
    extended data, so the parts can be known where the design itself was left behind.

    Parameters
    ----------
    source
        The file's bytes or path.

    Returns
    -------
    list[PartTag]
        One for each entity that names a part: those in the model, then those in blocks.

    Raises
    ------
    draw.embed.EmbedError
        The file is not a DXF that can be read.

    Examples
    --------
    >>> from ictdesign.design import Design
    >>> from ictdesign.draw import Drawing, Meta, Rect
    >>> d = Drawing().add(Rect(0, 0, 60, 20, meta=Meta("FP-A1", "device")))
    >>> [(p.id, p.kind, p.type) for p in read_parts(to_dxf(d, design=Design("Level 1")))]
    [('FP-A1', 'device', 'LWPOLYLINE')]
    """
    from .embed import _source, load_dxf

    return part_tags(load_dxf(_source(source)))


def part_tags(doc: Any) -> list[PartTag]:
    """The parts an open ezdxf document's entities name, as ``read_parts`` gives them.

    Parameters
    ----------
    doc
        The ezdxf document.

    Returns
    -------
    list[PartTag]
        One for each entity that names a part.
    """
    out = []
    spaces = [("", doc.modelspace())]
    spaces += [(b.name, b) for b in doc.blocks if not b.is_any_layout]
    for block, space in spaces:
        for e in space:
            if not e.has_xdata(APPID):
                continue
            said = dict(str(t.value).partition("=")[::2] for t in e.get_xdata(APPID)
                        if t.code == 1000)  # fmt: skip
            if said.get("id"):
                data = tuple((k[5:], v) for k, v in said.items() if k.startswith("data."))
                out.append(PartTag(said["id"], said.get("kind", ""), said.get("design", ""),
                                   e.dxf.handle, e.dxftype(), e.dxf.layer, block,
                                   data))  # fmt: skip
    return out


def _picture_name(it: Picture) -> str:
    """The file a DXF names for a picture: the same picture has the same name.

    Parameters
    ----------
    it
        The picture.

    Returns
    -------
    str
        The file's name, such as ``picture-0a1b2c3d4e5f.jpg``.
    """
    ending = "png" if it.media_type == "image/png" else "jpg"
    return f"picture-{it.sha256[:12]}.{ending}"


def dxf_pictures(drawing: Drawing) -> dict[str, bytes]:
    """The pictures a DXF of the drawing names, to write in the same folder. ``Drawing.save``
    does; do it yourself with the bytes ``to_dxf`` returns.

    Parameters
    ----------
    drawing
        The drawing.

    Returns
    -------
    dict[str, bytes]
        Each file's name and bytes.
    """
    return {_picture_name(it): it.data for it, _, _ in drawing.walk() if isinstance(it, Picture)}


def _within(shape: list, window: list) -> list[tuple[float, float]]:
    """The part of a convex outline inside another convex one (Sutherland-Hodgman)."""
    turn = sum(a[0] * b[1] - b[0] * a[1] for a, b in
               zip(window, window[1:] + window[:1], strict=True))  # fmt: skip
    for a, b in zip(window, window[1:] + window[:1], strict=True):
        side = [((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) * turn
                for p in shape]  # fmt: skip
        cut = []
        for i, (p, s) in enumerate(zip(shape, side, strict=True)):
            q, r = shape[i - 1], side[i - 1]
            if (s >= 0) != (r >= 0):
                k = r / (r - s)
                cut.append((q[0] + k * (p[0] - q[0]), q[1] + k * (p[1] - q[1])))
            if s >= 0:
                cut.append(p)
        shape = cut
    return shape


def to_dxf(
    drawing: Drawing,
    theme: dict[str, Style] | None = None,
    *,
    layer_names: Mapping[str, str] | Callable[[str], str | None] | None = None,
    design: Any = None,
) -> bytes:
    """The drawing as DXF text, encoded UTF-8. ``layer_names`` maps a layer to the name it
    takes in CAD (a dict, or a function returning ``None`` to keep the usual name), for a
    project's layer standard.

    ``design`` embeds the design the drawing was made from, so ``draw.embed.read_design`` opens
    the DXF as a design again, and names on each entity the part it draws (``read_parts``). It
    says more than the drawing shows, so nothing is embedded unless given;
    ``draw.embed.strip_design`` takes it out of a copy to share.

    Parameters
    ----------
    drawing
        The drawing.
    theme
        Named styles that override the drawing's.
    layer_names
        A dict of layer to CAD name, or a function of the layer returning a name or None.
    design
        The design to embed: a model ``ictdesign.serialize`` writes, or a list of them.

    Returns
    -------
    bytes
        The DXF file's bytes.
    """
    _ezdxf()
    import ezdxf
    from ezdxf import units
    from ezdxf.enums import TextEntityAlignment

    doc = ezdxf.new("R2018", setup=True)
    doc.units = units.MM if drawing.units == "mm" else units.IN
    doc.styles.get("Standard").dxf.font = Path(FONT_FILE).name  # the outputs' face, if installed
    doc.styles.add("Math", font=Path(MATH_FILE).name)  # an equation's
    doc.header["$MEASUREMENT"] = 1 if drawing.units == "mm" else 0

    def rename(name: str) -> str | None:
        if layer_names is None:
            return None
        return layer_names(name) if callable(layer_names) else layer_names.get(name)

    def layer(name: str) -> str:
        cad = rename(name) or layer_name(name)
        if cad not in doc.layers:
            settings = drawing.layer(name)
            attribs = {"linetype": settings.linetype} if settings.linetype else {}
            entry = doc.layers.add(cad, color=settings.color, dxfattribs=attribs)
            if settings.label:
                entry.description = settings.label
            if not settings.visible:
                entry.off()
            if settings.locked:
                entry.lock()
            if not settings.printable:
                entry.dxf.plot = 0
        return cad

    for name, pattern in _linetypes().items():  # ISO 128-2 proportions, a width of one unit
        if not pattern:
            continue
        if name in doc.linetypes:
            doc.linetypes.remove(name)
        row = next(r for r in rows("linetypes", "linetype") if r["name"] == name)
        length = sum(abs(v) for v in pattern)
        if row.get("text"):  # a complex line type: the text in the middle of the first gap
            doc.linetypes.add(name, complex_pattern(pattern, row["text"], row["text_size"]),
                              description=row["description"], length=length)  # fmt: skip
            continue
        doc.linetypes.add(name, [length, *pattern],
                          description=f"{row['description']} (ISO 128-2)")  # fmt: skip
    for name in drawing.layers:
        layer(name)

    patterns: dict[tuple[float, ...], str] = {}
    images: dict[str, Any] = {}  # the pictures' definitions, by file name
    windows: list[list[tuple[float, float]]] = []  # the clips of the groups being drawn

    def pattern_linetype(pattern: tuple[float, ...]) -> str:
        """A line type for a ``Style.pattern`` or a symbol layer's, in drawing units."""
        if pattern not in patterns:
            name = f"ICTD-{len(patterns) + 1}"
            dashes = [v if i % 2 == 0 else -v for i, v in enumerate(pattern)]
            doc.linetypes.add(name, [sum(pattern), *dashes],
                              description="Dash pattern from a drawing's style")  # fmt: skip
            patterns[pattern] = name
        return patterns[pattern]

    font = drawing.font
    stamp = ""  # the design's id, which every tagged entity names
    if design is not None:
        from .embed import record_id

        stamp = record_id(design)
        doc.appids.add(APPID)

    def tag(space, start: int, meta: Meta) -> None:
        """Name the part on the entities added since ``start``, but for those that name one
        already: a part inside this one. What extended data can't hold (over 255 bytes, or
        with a line break) is left out, and the part with it when that is its id."""
        said = [f"{k}={v}" for k, v in
                (("design", stamp), ("id", meta.id), ("kind", meta.kind)) if v]  # fmt: skip
        said += [f"data.{k}={v}" for k, v in meta.data]
        said = [v for v in said if v.isprintable() and len(v.encode()) <= _LONGEST]
        if f"id={meta.id}" not in said:
            return
        for i in range(start, len(space)):
            if not space[i].has_xdata(APPID):
                space[i].set_xdata(APPID, [(1000, v) for v in said])

    def emit(space, items, *how) -> None:
        if design is None:
            draw(space, items, *how)
            return
        for it in items:
            start = len(space)
            draw(space, (it,), *how)
            meta = getattr(it, "meta", None)
            if meta is not None and meta.id:
                tag(space, start, meta)

    def draw(space, items, t: Transform, inherited: str, in_block: bool, state: str = ""):
        """Add items to a layout or block. ``t`` maps item coordinates to the space's (y down);
        the flip to DXF's y up is applied last. ``state`` is the state of the part the items
        are in (``Meta.state``): they take its looks, and a component placed in a state is
        drawn in place rather than as its block, which has the looks of no state."""
        world = _FLIP @ t
        k = t.scale_factor
        turn = -1.0 if world.mirrored else 1.0  # arcs run the other way once mirrored

        # Entities are written in world coordinates rather than transformed afterwards: a
        # mirrored transform (as the flip to y up is) would give circles and polylines a
        # downward extrusion, which CAD programs show with odd coordinates.
        def P(x, y):
            return world.apply(x, y)

        def xyb(pts):
            return [(*P(x, y), b * turn) for x, y, b in pts]

        def radius(r, it):
            if not t.is_similarity:
                raise ICTDesignError(f"{type(it).__name__} cannot be scaled unevenly in DXF.")
            return r * k

        def attrs(it, s: Style | None = None, color: str | None = None):
            a: dict[str, object] = {"layer": layer(drawing.layer_of(it, inherited or "0"))}
            if s is not None and s.pattern:  # lengths in drawing units: scale them by k
                a["linetype"] = pattern_linetype(tuple(s.pattern))
                a["ltscale"] = k
            elif s is not None and s.linetype:  # the pattern is in widths: scale it by this one's
                a["linetype"] = s.linetype.upper()
                a["ltscale"] = (s.width if s.width is not None else drawing.stroke) * k
            elif s is not None and s.dash:  # the library's dash: 6 of the drawing's widths
                a["linetype"] = "DASHED"
                a["ltscale"] = drawing.stroke * k / 2
            if color:
                a["true_color"] = int(hex6(color)[1:], 16)
            return a

        def hatch(it, s: Style, add_path):
            h = s.hatch
            if h is None:
                return
            entity = space.add_hatch(color=h.color if h.color is not None else 256,
                                     dxfattribs=attrs(it))  # fmt: skip
            if h.pattern.upper() == "SOLID":
                true = hex6(s.fill) if s.cad_color and s.fill and h.color is None else None
                entity.set_solid_fill(
                    color=h.color if h.color is not None else 256,
                    rgb=tuple(int(true[i : i + 2], 16) for i in (1, 3, 5)) if true else None,
                )
            else:
                entity.set_pattern_fill(h.pattern, scale=h.scale, angle=h.angle,
                                        color=h.color if h.color is not None else 256)  # fmt: skip
            add_path(entity)

        def translucent(it, s: Style, add_path):
            """A fill drawn see-through (``Style.opacity`` under 1) as a solid hatch in its
            color with the matching DXF transparency, so overlapping fans read in CAD too."""
            if s.hatch is not None or not s.fill or s.opacity is None or s.opacity >= 1:
                return
            e = space.add_hatch(dxfattribs=attrs(it, None, s.fill))
            e.set_solid_fill(color=256, rgb=tuple(int(hex6(s.fill)[i:i + 2], 16)
                                                  for i in (1, 3, 5)))  # fmt: skip
            e.transparency = 1.0 - max(0.0, s.opacity)
            add_path(e)

        def draw_part(it, look: Style, pts, closed: bool):
            """One part of a symbol: a solid hatch for its fill, a polyline of its width and
            color for its stroke."""
            if look.fill and closed and len(pts) > 2:
                e = space.add_hatch(dxfattribs=attrs(it, None, look.fill))
                e.set_solid_fill(color=256, rgb=tuple(int(hex6(look.fill)[i:i + 2], 16)
                                                      for i in (1, 3, 5)))  # fmt: skip
                e.paths.add_polyline_path(pts, is_closed=True)
            if look.stroke:
                width = look.width if look.width is not None else drawing.stroke
                a = attrs(it, look, look.stroke) | {"const_width": width * k}
                space.add_lwpolyline(pts, close=closed, dxfattribs=a)

        def label_backing(it: Text, s: Style, bg: TextBackground):
            """A label's background, and its shadow, as a symbol part each (CAD text has no
            shadow of its own; a shadow under letters alone is left out)."""
            from .lower import SHADOW_FRACTION, TextOp, label_box

            rows = tuple(baselines(it.text, it.size, valign=it.valign,
                                   line_spacing=it.line_spacing))  # fmt: skip
            op = TextOp(it.x, it.y, it.text, rows, it.size, "", it.anchor, it.rotate)
            box = label_box(op, bg)
            if s.shadow is not None:
                sh = s.shadow
                dx = it.size * SHADOW_FRACTION if sh.dx is None else sh.dx
                dy = it.size * SHADOW_FRACTION if sh.dy is None else sh.dy
                draw_part(it, Style(fill=sh.color), [P(x + dx, y + dy) for x, y in box], True)
            draw_part(it, Style(fill=bg.fill, stroke=bg.stroke, width=bg.width),
                      [P(x, y) for x, y in box], True)  # fmt: skip

        def symbolized(it, s: Style):
            """Each layer of the shape's symbol as entities: a polyline of the layer's width
            and color, a solid hatch for a fill, one for each marker or hash; then the shape's
            own hatch."""
            closed = isinstance(it, (Rect, Circle, Polygon))
            points = shape_points(it)
            for sym, moved in symbol_parts(s.symbol or (), points, closed, type(it).__name__):
                look = layer_style(sym)
                if isinstance(moved, Pieces):
                    for run, shut in moved.runs:
                        draw_part(it, look, [P(x, y) for x, y in run], shut)
                    continue
                draw_part(it, look, [P(x, y) for x, y in (points if moved is None else moved)],
                          closed)  # fmt: skip
            if isinstance(it, Line) and it.arrow:
                width = s.width if s.width is not None else drawing.stroke
                tip = next((lay.stroke for lay in reversed(s.symbol or ()) if lay.stroke), s.stroke)
                for head in arrowheads(it, max(width * 6, font * 0.6)):
                    e = space.add_hatch(dxfattribs=attrs(it, None, tip))
                    e.paths.add_polyline_path([P(x, y) for x, y in head], is_closed=True)
            if closed:
                hatch(it, s, lambda e: e.paths.add_polyline_path(
                    [P(x, y) for x, y in points], is_closed=True))  # fmt: skip

        def picture(it: Picture):
            """A picture as a reference to its file (``dxf_pictures``), cut to the clipped group
            it is in."""
            wide, high = it.size_px
            name = _picture_name(it)
            if name not in images:
                images[name] = doc.add_image_def(filename=name, size_in_pixel=(wide, high))
            foot, right, top = P(it.x, it.y + it.h), P(it.x + it.w, it.y + it.h), P(it.x, it.y)
            e = space.add_image(images[name], insert=foot, size_in_units=(1, 1),
                                dxfattribs=attrs(it))  # fmt: skip
            e.dxf.u_pixel = ((right[0] - foot[0]) / wide, (right[1] - foot[1]) / wide, 0)
            e.dxf.v_pixel = ((top[0] - foot[0]) / high, (top[1] - foot[1]) / high, 0)
            if not windows:
                return
            pixels = Transform(it.w / wide, 0, 0, it.h / high, it.x, it.y)
            back = (world @ pixels).inverse()
            shown = [(0.0, 0.0), (wide, 0.0), (wide, high), (0.0, high)]
            for window in windows:
                shown = _within(shown, [back.apply(*p) for p in window])
            if len(shown) < 3:
                space.delete_entity(e)
                return
            e.set_boundary_path([(px - 0.5, py - 0.5) for px, py in shown])
            e.dxf.clipping = 1

        for it in items:
            if isinstance(it, STYLED):
                s = drawing.style(it, theme, state=state)
                if s.visible is False:
                    continue
                if s.symbol and isinstance(it, _SYMBOLIZED):
                    symbolized(it, s)
                    continue
            if isinstance(it, MARKS):  # data for a page: nothing to draw
                continue
            if isinstance(it, Group):
                kids = it.items
                if it.clip is not None:  # CAD has no clip to use: cut the geometry
                    from .sheets import clip

                    x, y, w, h = it.clip
                    at = world @ it.transform
                    windows.append(
                        [at.apply(*p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
                    )

                    kids = tuple(c for kid in kids for c in clip(kid, it.clip))
                emit(space, kids, t @ it.transform, drawing.layer_of(it, inherited), in_block,
                     it.meta.state or state)  # fmt: skip
                if it.clip is not None:
                    windows.pop()
            elif isinstance(it, Use) and (it.meta.state or state):
                emit(space, it.component.items, t @ it.transform, drawing.layer_of(it, inherited),
                     in_block, it.meta.state or state)  # fmt: skip
            elif isinstance(it, Use):
                name = block_name(it.component)
                on = layer(drawing.layer_of(it, inherited or "0"))
                ref = space.add_blockref(name, (0, 0), dxfattribs={"layer": on})
                place = _FLIP @ t @ it.transform @ _FLIP  # the block is already flipped inside
                if not place.is_identity:
                    ref.transform(_m44(place))
            elif isinstance(it, Earth):
                # One hatch per rectangle around the holes: hatch islands are read
                # inconsistently by CAD programs, plain rectangles are not.
                for rx, ry, rw, rh in earth_pieces(it):
                    e = space.add_hatch(color=52, dxfattribs=attrs(it))
                    e.set_pattern_fill("EARTH", scale=it.tile * 4)  # its tile is 1/4 unit
                    corners = [P(rx, ry), P(rx + rw, ry), P(rx + rw, ry + rh), P(rx, ry + rh)]
                    e.paths.add_polyline_path(corners, is_closed=True, flags=1)
            elif isinstance(it, (Rect, Polygon)):
                s = drawing.style(it, theme, state=state)
                local = _rect_xyb(it) if isinstance(it, Rect) else [(x, y, 0) for x, y in it.points]
                pts = xyb(local)
                translucent(
                    it, s, lambda e, pts=pts: e.paths.add_polyline_path(pts, is_closed=True)
                )
                if s.stroke or s.hatch is None or s.hatch.outline:
                    color = (s.stroke or s.fill) if s.cad_color else None
                    space.add_lwpolyline(pts, format="xyb", close=True,
                                         dxfattribs=attrs(it, s, color))  # fmt: skip
                hatch(it, s, lambda e, pts=pts: e.paths.add_polyline_path(pts, is_closed=True))
            elif isinstance(it, Circle):
                s = drawing.style(it, theme, state=state)
                if s.stroke or s.hatch is None or s.hatch.outline:
                    color = (s.stroke or s.fill) if s.cad_color else None
                    space.add_circle(P(it.cx, it.cy), radius(it.r, it),
                                     dxfattribs=attrs(it, s, color))  # fmt: skip

                def arc_path(e, it=it):
                    e.paths.add_edge_path().add_arc(P(it.cx, it.cy), radius(it.r, it), 0, 360)

                translucent(it, s, arc_path)
                hatch(it, s, arc_path)
            elif isinstance(it, Ring):
                color = it.stroke if it.cad_color else None
                for r in (it.r_outer, it.r_inner):
                    space.add_circle(P(it.cx, it.cy), radius(r, it),
                                     dxfattribs=attrs(it, None, color))  # fmt: skip
            elif isinstance(it, Curve):  # a spline with the curve's own control points
                s = drawing.style(it, theme, state=state)
                color = s.stroke if s.cad_color else None
                n = (len(it.points) - 1) // 3
                knots = [0] * 4 + [i for i in range(1, n) for _ in range(3)] + [n] * 4
                space.add_open_spline([P(x, y) for x, y in it.points], degree=3, knots=knots,
                                      dxfattribs=attrs(it, s, color))  # fmt: skip
            elif isinstance(it, (Polyline, Arc)):
                s = drawing.style(it, theme, state=state)
                pts = it.points if isinstance(it, Polyline) else arc_points(it)
                color = s.stroke if s.cad_color else None
                space.add_lwpolyline([P(x, y) for x, y in pts], dxfattribs=attrs(it, s, color))
            elif isinstance(it, Line):
                s = drawing.style(it, theme, state=state)
                color = s.stroke if s.cad_color else None
                width = s.width if s.width is not None else drawing.stroke
                size = max(width * 6, font * 0.6)  # an arrowhead's length
                a = arrow_shaft(it, size)
                space.add_line(P(a.x1, a.y1), P(a.x2, a.y2), dxfattribs=attrs(it, s, color))
                for head in arrowheads(it, size):
                    e = space.add_hatch(dxfattribs=attrs(it))
                    e.paths.add_polyline_path([P(x, y) for x, y in head], is_closed=True)
            elif isinstance(it, Text):
                look = drawing.style(it, theme, state=state)
                if look.background is not None:  # a solid hatch and outline under the text
                    label_backing(it, look, look.background)
                spin = Transform.rotate(it.rotate)
                rotation = (t @ spin).rotation
                rows = baselines(it.text, it.size, valign=it.valign, line_spacing=it.line_spacing)
                # DXF text heights are of the capitals; placed by the first baseline (TEXT)
                # or the top of the capitals (MTEXT, for more than one line).
                below = rows[0][1] - (it.size * CAP_HEIGHT if len(rows) > 1 else 0.0)
                ox, oy = spin.vector(0.0, below)
                at = P(it.x + ox, it.y + oy)
                a = attrs(it) | {"rotation": rotation}
                if it.face == "math":
                    a["style"] = "Math"
                if len(rows) == 1:
                    e = space.add_text(plain(it.text), height=it.size * CAP_HEIGHT * k,
                                       dxfattribs=a)  # fmt: skip
                    e.set_placement(at, align=TextEntityAlignment[_ALIGN[it.anchor]])
                else:
                    e = space.add_mtext(plain(it.text), dxfattribs=a | {
                        "char_height": it.size * CAP_HEIGHT * k,
                        "insert": at, "attachment_point": _ATTACH[it.anchor],
                        # MTEXT's single spacing is 5/3 of the capitals' height.
                        "line_spacing_factor": it.line_spacing / (CAP_HEIGHT * 5 / 3),
                    })  # fmt: skip
            elif isinstance(it, Picture):
                picture(it)
            elif isinstance(it, Dim):
                if it.vertical:
                    base = (it.x1 + it.offset, (it.y1 + it.y2) / 2)
                    angle = 90.0
                else:
                    base = ((it.x1 + it.x2) / 2, it.y1 - it.offset)
                    angle = 0.0
                dfont = it.size or font
                dim = space.add_linear_dim(
                    base=world.apply(*base), p1=world.apply(it.x1, it.y1),
                    p2=world.apply(it.x2, it.y2), angle=angle + t.rotation, text=it.text,
                    dxfattribs=attrs(it),
                    override={"dimtxt": dfont * 0.7 * k, "dimasz": dfont * 0.5 * k,
                              "dimexe": dfont * 0.3 * k, "dimexo": dfont * 0.2 * k,
                              "dimtsz": dfont * 0.4 * k, "dimgap": dfont * 0.2 * k},
                )  # fmt: skip
                dim.render()
            else:
                raise TypeError(f"Cannot draw {type(it).__name__}.")

    for c in drawing.components():
        block = doc.blocks.new(name=block_name(c))
        emit(block, c.items, Transform(), "0", True)
    emit(doc.modelspace(), drawing.items, Transform(), "0", False)
    if design is not None:
        from .embed import into_dxf

        into_dxf(doc, design)
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")


def _rect_xyb(it: Rect) -> list[tuple[float, float, float]]:
    """A rectangle's corners as (x, y, bulge), its corners rounded to ``rx`` by arcs. In y-down
    coordinates the corners run clockwise on the page, which turns anticlockwise once flipped."""
    import math

    x0, x1, y0, y1 = it.x, it.x + it.w, it.y + it.h, it.y  # y0: bottom on the page
    r = min(it.rx, it.w / 2, it.h / 2)
    if r <= 0:
        return [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)]
    b = -math.tan(math.pi / 8)  # a quarter circle; negative as the flip reverses it
    pts = [(x0 + r, y0, 0), (x1 - r, y0, b), (x1, y0 - r, 0), (x1, y1 + r, b),
           (x1 - r, y1, 0), (x0 + r, y1, b), (x0, y1 + r, 0), (x0, y0 - r, b)]  # fmt: skip
    n = len(pts)
    return [pt for i, pt in enumerate(pts)  # drop zero-length straight sides
            if math.dist(pt[:2], pts[(i + 1) % n][:2]) > 1e-9 or pt[2]]  # fmt: skip
