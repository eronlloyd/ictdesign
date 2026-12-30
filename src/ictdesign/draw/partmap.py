"""Where every part landed on a sheet: the *part map* a PDF carries so a markup, a
measurement or a detection can be tied back to the drawing (#444 phase 2, #717 phase 1).

A ``PartMap`` lists, for each page, the sheet it shows, its size, each view placed on it (its
box, scale and the transform from the view's drawing to the sheet) and each part (a shape,
group or placed component with a ``Meta`` id): its id, kind, title and box on the sheet. Boxes
are ``(x, y, width, height)`` in millimeters from the sheet's top left, y down, as
``markups.Markup.box_mm`` gives them, so a markup and a part compare directly.

``part_map(drawings)`` makes one from pages (no optional dependency); ``SheetSet.part_map``
adds the views. ``draw.pdf.pdf_pages(..., part_map=...)`` embeds it in the PDF twice, as an
embedded file named ``ictdesign-parts.json`` and per page in the page's ``PieceInfo``, so a
viewer that keeps one keeps the map; ``markups.read_part_map`` reads it back and
``markups.locate`` ties a markup to its sheet, view, model position and parts.

>>> from ictdesign.draw import Drawing, Meta, Rect
>>> d = Drawing(view=(0, 0, 420, 297), anchor="T-101").add(
...     Rect(40, 45, 40, 20, meta=Meta(id="rack-A01", kind="rack")))
>>> pm = part_map([d])
>>> [(p.id, p.kind, p.box_mm) for p in pm.pages[0].parts]
[('rack-A01', 'rack', (40.0, 45.0, 40.0, 20.0))]
>>> PartMap.from_json(pm.to_json()) == pm
True
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .._reading import json_data
from ..errors import ICTDesignError
from .drawing import Drawing
from .lower import ClipOp, GroupOp, lower
from .transform import Transform

__all__ = ["FILE_NAME", "FORMAT", "PIECE", "VERSION", "Page", "Part", "PartMap",
           "PartMapError", "View", "page_map", "part_map"]  # fmt: skip

FORMAT = "ictdesign.part-map"
OLD_FORMAT = "ictdesign-part-map"  # written before 0.7, with "version" in place of "schema"
VERSION = 1  # the part map's schema
FILE_NAME = "ictdesign-parts.json"  # the embedded file's name
PIECE = "ictdesign"  # the page's PieceInfo key
Box = tuple[float, float, float, float]
_IN_TO_MM = 25.4


class PartMapError(ICTDesignError):
    """Data that isn't a part map this library can read."""


def _r(v: float) -> float:
    return round(v, 2) + 0.0  # + 0.0 turns -0.0 into 0.0


def _box(x0: float, y0: float, x1: float, y1: float) -> Box:
    return (_r(x0), _r(y0), _r(x1 - x0), _r(y1 - y0))


@dataclass(frozen=True, slots=True)
class Part:
    """A part on a sheet: its ``Meta`` id and kind, its title, its box on the sheet (mm, y
    down) and the number of the view it is in (``""`` when it is outside every view, such
    as the title block)."""

    id: str
    kind: str = ""
    box_mm: Box = (0.0, 0.0, 0.0, 0.0)
    title: str = ""
    view: str = ""
    seal: str = field(default="", compare=False)  # its fingerprint (markups.seal)

    @property
    def center_mm(self) -> tuple[float, float]:
        """The middle of its box."""
        x, y, w, h = self.box_mm
        return x + w / 2, y + h / 2


@dataclass(frozen=True, slots=True)
class View:
    """A view placed on a sheet: its number and title, the box its drawing takes on the
    sheet (mm, y down), its scale (``label``, and ``ratio``, 0 when not to scale), the units
    of its drawing, its ``ref`` and the ``transform`` (a, b, c, d, e, f) from the drawing's
    units to sheet mm."""

    number: str
    box_mm: Box
    scale: str = ""
    ratio: float = 0.0
    transform: tuple[float, float, float, float, float, float] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    title: str = ""
    units: str = "mm"
    ref: str = ""

    def contains(self, x_mm: float, y_mm: float) -> bool:
        """Whether a point on the sheet is in the view's box."""
        x, y, w, h = self.box_mm
        return x <= x_mm <= x + w and y <= y_mm <= y + h

    def to_model(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        """A point on the sheet in the view's drawing, in its units: where a markup points
        in the plan.

        >>> v = View("1", (10, 10, 100, 50), "1:50", 50.0, (0.02, 0, 0, 0.02, 10, 10))
        >>> v.to_model(30, 20)
        (1000.0, 500.0)
        """
        a, b, c, d, e, f = self.transform
        det = a * d - b * c
        u, v = x_mm - e, y_mm - f
        return (_r((d * u - c * v) / det), _r((a * v - b * u) / det))


@dataclass(frozen=True, slots=True)
class Page:
    """One page of the map: its index (from 0), the sheet it shows, its size in mm, its
    views and its parts."""

    index: int
    sheet: str = ""
    size_mm: tuple[float, float] = (0.0, 0.0)
    views: tuple[View, ...] = ()
    parts: tuple[Part, ...] = ()
    seal: str = field(default="", compare=False)  # the page's fingerprint (markups.seal)
    objects: int = field(default=0, compare=False)  # how many objects it covers

    def part(self, id: str) -> Part | None:
        """The part with this id, or None."""
        return next((p for p in self.parts if p.id == id), None)

    def view_at(self, x_mm: float, y_mm: float) -> View | None:
        """The view a point on the sheet falls in: the last one listed, as a PDF viewer
        picks among overlapping viewports."""
        return next((v for v in reversed(self.views) if v.contains(x_mm, y_mm)), None)


@dataclass(frozen=True, slots=True)
class PartMap:
    """Where every part landed on every page of a PDF."""

    pages: tuple[Page, ...] = ()
    producer: str = "ictdesign.dev"
    version: int = VERSION
    extra: dict = field(default_factory=dict, compare=False, repr=False)

    def page(self, index: int) -> Page | None:
        """The page at this index (from 0), or None."""
        return next((p for p in self.pages if p.index == index), None)

    def to_dict(self) -> dict:
        """The map as plain data, for JSON."""
        return {
            "format": FORMAT, "schema": self.version, "producer": self.producer,
            "pages": [_page_dict(p) for p in self.pages],
        }  # fmt: skip

    def to_json(self) -> str:
        """The map as compact JSON, the same text for the same map."""
        return json.dumps(self.to_dict(), separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict) -> PartMap:
        """A map from ``to_dict``'s data. Raises ``PartMapError`` for anything else."""
        if not isinstance(data, dict):
            raise PartMapError("Not a part map: it isn't an object.")
        if data.get("format") not in (FORMAT, OLD_FORMAT):
            raise PartMapError(f"Not a part map: format is {data.get('format')!r}.")
        schema = data.get("schema", data.get("version", VERSION))
        if isinstance(schema, bool) or not isinstance(schema, int) or schema < 1:
            raise PartMapError(f"A part map's schema is a whole number, not {schema!r}.")
        if schema > VERSION:
            raise PartMapError(f"Part map schema {schema} is newer than this library.")
        return cls(tuple(_page_from(p) for p in data.get("pages", ())),
                   data.get("producer", ""), schema)  # fmt: skip

    @classmethod
    def from_json(cls, text: str | bytes) -> PartMap:
        """A map from ``to_json``'s text."""
        return cls.from_dict(json_data(text, "Not a part map", PartMapError))


def _part_dict(q: Part) -> dict:
    d = {"id": q.id, "kind": q.kind, "title": q.title, "box_mm": list(q.box_mm),
         "view": q.view}  # fmt: skip
    if q.seal:
        d["seal"] = q.seal
    return d


def _page_dict(p: Page) -> dict:
    d = {
        "index": p.index, "sheet": p.sheet, "size_mm": list(p.size_mm),
        "views": [{"number": v.number, "title": v.title, "box_mm": list(v.box_mm),
                   "scale": v.scale, "ratio": v.ratio, "transform": list(v.transform),
                   "units": v.units, "ref": v.ref} for v in p.views],
        "parts": [_part_dict(q) for q in p.parts],
    }  # fmt: skip
    if p.seal:
        d["seal"] = {"sha256": p.seal, "objects": p.objects, "method": "ictdesign-seal-1"}
    return d


def _page_from(d: dict) -> Page:
    views = tuple(View(v["number"], tuple(v["box_mm"]), v.get("scale", ""),
                       float(v.get("ratio", 0.0)), tuple(v.get("transform", _IDENTITY_T)),
                       v.get("title", ""), v.get("units", "mm"), v.get("ref", ""))
                  for v in d.get("views", ()))  # fmt: skip
    parts = tuple(Part(q["id"], q.get("kind", ""), tuple(q["box_mm"]), q.get("title", ""),
                       q.get("view", ""), q.get("seal", ""))
                  for q in d.get("parts", ()))  # fmt: skip
    sealed = d.get("seal") or {}
    return Page(int(d["index"]), d.get("sheet", ""), tuple(d.get("size_mm", (0.0, 0.0))),
                views, parts, sealed.get("sha256", ""), int(sealed.get("objects", 0)))  # fmt: skip


_IDENTITY_T = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _parts(ops, to_sheet: Transform) -> dict[str, list]:
    """Every part in ``ops`` with a ``Meta`` id: id -> [kind, title, x0, y0, x1, y1], its
    boxes on the sheet merged when it is drawn in several pieces."""
    from .pdf import _extent

    found: dict[str, list] = {}

    def note(meta, title: str, box, t: Transform) -> None:
        if box is None:
            return
        x0, y0, x1, y1 = box
        pts = [t.apply(x, y) for x in (x0, x1) for y in (y0, y1)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if meta.id not in found:
            found[meta.id] = [meta.kind, title, min(xs), min(ys), max(xs), max(ys)]
            return
        f = found[meta.id]
        f[0], f[1] = f[0] or meta.kind, f[1] or title
        f[2], f[3] = min(f[2], *xs), min(f[3], *ys)
        f[4], f[5] = max(f[4], *xs), max(f[5], *ys)

    def walk(items, t: Transform) -> None:
        for op in items:
            if isinstance(op, GroupOp):
                if op.meta.id:
                    note(op.meta, op.title, _extent(op), t)
                walk(op.items, t if op.transform.is_identity else t @ op.transform)
            elif isinstance(op, ClipOp):
                walk(op.items, t)
            else:
                meta = getattr(getattr(op, "source", None), "meta", None)
                if meta is not None and meta.id and not getattr(op, "role", ""):
                    title = getattr(op.source, "title", "")
                    note(meta, title, _extent(op), t)

    walk(ops, to_sheet)
    return found


def page_map(drawing: Drawing, index: int = 0, *, sheet: str = "",
             views: tuple[View, ...] | list[View] = ()) -> Page:  # fmt: skip
    """One page's map: the parts of ``drawing``, a whole page (its ``view`` is the sheet),
    with their boxes on the sheet in mm, each in the view (of ``views``) its middle falls in.
    ``sheet`` names the page, by default its ``anchor`` or its title.

    Parameters
    ----------
    drawing
        The page.
    index
        Its index in the PDF, from 0.
    sheet
        The sheet it shows.
    views
        The views placed on it.

    Returns
    -------
    Page
        The page's map.
    """
    k = _IN_TO_MM if drawing.units == "in" else 1.0
    vx, vy, vw, vh = drawing.view
    to_sheet = Transform(k, 0, 0, k, -vx * k, -vy * k)
    views = tuple(views)
    page = Page(index, sheet or drawing.anchor or drawing.title, (_r(vw * k), _r(vh * k)),
                views)  # fmt: skip
    parts = []
    for id_, (kind, title, x0, y0, x1, y1) in sorted(_parts(lower(drawing), to_sheet).items()):
        at = page.view_at((x0 + x1) / 2, (y0 + y1) / 2)
        parts.append(Part(id_, kind, _box(x0, y0, x1, y1), title, at.number if at else ""))
    return Page(page.index, page.sheet, page.size_mm, views, tuple(parts))


def part_map(
    drawings: list[Drawing],
    *,
    sheets: list[str] | None = None,
    views: list[tuple[View, ...]] | None = None,
) -> PartMap:
    """The map of a PDF made of ``drawings``, a page each, as ``draw.pdf.pdf_pages`` writes
    them. ``sheets`` and ``views`` give each page's sheet and views, as
    ``SheetSet.part_map`` does; without them a page is named by its anchor or title and has
    no views.

    Parameters
    ----------
    drawings
        The pages.
    sheets
        Each page's sheet number.
    views
        Each page's views.

    Returns
    -------
    PartMap
        The map.
    """
    return PartMap(tuple(
        page_map(d, i, sheet=(sheets[i] if sheets else ""), views=(views[i] if views else ()))
        for i, d in enumerate(drawings)
    ))  # fmt: skip
