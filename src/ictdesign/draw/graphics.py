"""Static graphics: a photo, a maker's detail or a page of somebody else's PDF on a sheet, beside
the views of the model and never mistaken for one.

``read_graphic`` reads a PNG, JPEG, SVG or PDF file as a drawing of one part: of kind ``"static"``,
on the layer ``static`` or one you name, with its credit. Show it as any other drawing, in a
``View``:

>>> from ictdesign.draw.graphics import read_graphic
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> svg = '<svg viewBox="0 0 30 10"><path fill="#a00" d="M0 0H30V10H0Z"/></svg>'
>>> detail = read_graphic(svg, "anchor-detail", title="Anchor detail", by="Example Anchors",
...                       license="Used with permission")
>>> sheet = Sheet("T-501", "Details", [View(detail, (60, 60, 200, 100), title="Anchor detail")])
>>> sheets = SheetSet(Project("Example building"), [sheet], cover=False, index_number="")
>>> sheets.check()
[]

What sets it apart from a view of the model:

- **Credit.** Who made it, its source, license and date are printed under the view and said in the
  file's metadata. The notice of the sheet covers only the rest.
- **One part.** A part map, a markup and a comparison know it by its ``id`` as one thing, however
  much artwork is in it. It is no object of the design, so nothing counts it.
- **Scale.** It is not to scale, unless ``width_mm`` says how wide what it shows is in life.
- **Checks.** A set's ``check`` asks for a license, and says when a picture is too coarse for the
  size it is printed at.
- **Links.** A file's own links are left behind. ``href`` gives the whole graphic one.

A photo's own notes, such as where it was taken, are not read into the drawing
(``draw.pictures.cleaned``). A PDF's page stays lines and letters in PDF output, and is a
picture in the others. To put a graphic inside another drawing, use ``draw.screens.screen``.
"""

import hashlib
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import ICTDesignError
from ..units import MM_PER_IN
from ._pdf_page import PageError, read_page
from .drawing import SEP, STANDARD_LAYERS, Drawing, Layer, check_layer_name
from .logos import LogoError, read_logo
from .pictures import PictureError, cleaned, size_px
from .shapes import Group, Meta, Picture, Style, Use
from .transform import Transform

__all__ = ["KIND", "LAYER", "Credit", "GraphicError", "credits", "print_ppi", "read_graphic"]

KIND = "static"  # the ``Meta.kind`` of a static graphic
LAYER = "static"  # the layer it is on
_PX_PER_IN = 96  # CSS's: how large a picture with no size of its own is drawn


class GraphicError(ICTDesignError):
    """A file that can't be read as a static graphic."""


@dataclass(frozen=True, slots=True)
class Credit:
    """Whose work a static graphic is: its ``id`` and ``title``, who made it (``by``), where it is
    from (``source``), its ``license`` and its ``date``."""

    id: str
    title: str = ""
    by: str = ""
    source: str = ""
    license: str = ""
    date: str = ""

    @property
    def text(self) -> str:
        """The credit as it is printed; empty when nothing is known.

        >>> Credit("p1", "Site photo", "J. Doe", license="CC-BY-4.0", date="2026-12-01").text
        'Site photo: J. Doe, 2026-12-01. License: CC-BY-4.0.'
        """
        made = ", ".join(t for t in (self.by, self.date) if t)
        source = f"Source: {self.source}" if self.source else ""
        terms = f"License: {self.license}" if self.license else ""
        said = " ".join(f"{t.rstrip('.')}." for t in (made, source, terms) if t)
        return f"{self.title or self.id}: {said}" if said else ""


def read_graphic(
    file: str | Path | bytes,
    id: str,
    *,
    title: str = "",
    by: str = "",
    source: str = "",
    license: str = "",
    date: str = "",
    href: str = "",
    width_mm: float | None = None,
    page: int = 1,
    layer: str = LAYER,
) -> Drawing:
    """A static graphic from a file, as a drawing of one part.

    Parameters
    ----------
    file
        A PNG, JPEG, SVG or PDF file: its path, its bytes, or an SVG as text.
    id
        Its id, which no other part of the set has.
    title
        What it shows; an SVG's own title, or the id, when empty.
    by
        Who made it.
    source
        Where it is from, such as a document's number or a web address.
    license
        What lets you use it: a license's short name (``CC-BY-4.0``), or the words of a permission.
    date
        When it was made, or the edition used.
    href
        A link for the whole of it (``Meta.href``).
    width_mm
        How wide what it shows is in life, for a view at a scale. Without it, its view is not to
        scale.
    page
        The page of a PDF to show, from 1. Needs ``ictdesign[markups]``, as writing it in a PDF
        does.
    layer
        The layer it is on. A sublayer, such as ``static/photos``, groups it with others and still
        switches with ``static``; any other layer will do too.

    Returns
    -------
    Drawing
        The graphic, on its ``layer``. Its units are millimeters.

    Raises
    ------
    GraphicError
        When the file is of another kind, damaged, or an SVG with something a drawing can't show
        the same, such as text or a gradient: the message names all of it. So is a PDF page with
        markups, fields or hidden layers, which are no part of the page itself.
    """
    if not id:
        raise GraphicError("give the graphic an id")
    if width_mm is not None and not width_mm > 0:
        raise GraphicError(f"a graphic's width in life is more than 0, not {width_mm!r} mm")
    check_layer_name(layer)
    data = _bytes(file)
    if page != 1 and not data.startswith(b"%PDF"):
        raise GraphicError("only a PDF has pages to choose from")
    styles: dict[str, Style] = {}
    clip = None
    try:
        if _is_svg(data):
            art = read_logo(data.decode("utf-8"))
            vx, vy, wide, high = art.view
            items, styles, own = tuple(art.items), art.styles, art.title
            digest = hashlib.sha256(data).hexdigest()
            box = art.bounds()
            if box and (box[0] < vx or box[1] < vy or box[2] > vx + wide or box[3] > vy + high):
                clip = art.view
        elif data.startswith(b"%PDF"):
            pdf, drawn, size = read_page(data, page)
            vx, vy, own = 0.0, 0.0, ""
            wide, high = (pt * MM_PER_IN / 72 for pt in size)  # as large as its paper
            picture = Picture(0.0, 0.0, wide, high, cleaned(drawn), pdf=pdf)
            items, digest = (picture,), picture.sha256
        else:
            data = cleaned(data)
            px = size_px(data)
            vx, vy, own = 0.0, 0.0, ""
            wide, high = (n * MM_PER_IN / _PX_PER_IN for n in px)
            picture = Picture(0.0, 0.0, wide, high, data)
            items, digest = (picture,), picture.sha256
    except (LogoError, PageError, PictureError, UnicodeDecodeError) as exc:
        name = file if isinstance(file, Path) else id
        raise GraphicError(f"can't read the graphic {name}: {exc}") from None
    k = width_mm / wide if width_mm else 1.0
    title = title or own or id
    said = {"by": by, "source": source, "license": license, "date": date,
            "scale": "" if width_mm else "NTS", "sha256": digest}  # fmt: skip
    meta = Meta(id, KIND, tuple((key, v) for key, v in said.items() if v), href=href)
    place = Transform.scale(k) @ Transform.translate(-vx, -vy)
    group = Group(items, place, title, layer, meta, clip)
    credit = Credit(id, title, by, source, license, date)
    about = {"title": title, "creator": by, "date": date, "source": source, "rights": credit.text}
    return Drawing(view=(0.0, 0.0, wide * k, high * k), title=title, stroke=0.25 * k,
                   layers=_layers(layer), styles=styles,
                   about={key: v for key, v in about.items() if v}).add(group)  # fmt: skip


def _layers(name: str) -> dict[str, Layer]:
    """The layer a graphic is on, as its drawing declares it."""
    if name.split(SEP)[0] != LAYER:
        return {name: STANDARD_LAYERS.get(name, Layer(8))}
    return {LAYER: Layer(8, label="Static graphics")} | ({} if name == LAYER else {name: Layer(8)})


def _bytes(file: str | Path | bytes) -> bytes:
    if isinstance(file, bytes):
        return file
    if isinstance(file, str) and "<" in file:
        return file.encode()
    try:
        return Path(file).read_bytes()
    except OSError as exc:
        raise GraphicError(f"can't read the graphic {file}: {exc.strerror}") from None


def _is_svg(data: bytes) -> bool:
    return re.match(rb"(\xef\xbb\xbf)?\s*<", data) is not None


def graphics(items: Iterable[Any]) -> Iterator[Group]:
    """The static graphics among ``items`` and in their groups, outermost only."""
    for it in items:
        if isinstance(it, Group):
            if it.meta.kind == KIND:
                yield it
            else:
                yield from graphics(it.items)
        elif isinstance(it, Use):
            yield from graphics(it.component.items)


def credits(drawing: Drawing) -> list[Credit]:
    """The credit of every static graphic in a drawing, each once, in drawing order.

    Parameters
    ----------
    drawing
        The drawing, or a page of a sheet set.

    Returns
    -------
    list[Credit]
        The credits.
    """
    found: dict[Credit, None] = {}
    for g in graphics(drawing.items):
        said = dict(g.meta.data)
        words = {k: said.get(k, "") for k in ("by", "source", "license", "date")}
        found[Credit(g.meta.id, g.title, **words)] = None
    return list(found)


def unscaled(drawing: Drawing) -> bool:
    """Whether a drawing is a static graphic alone, with no known size in life."""
    return bool(drawing.items) and all(
        isinstance(it, Group) and it.meta.kind == KIND and ("scale", "NTS") in it.meta.data
        for it in drawing.items
    )


def with_credits(about: dict[str, str], found: Iterable[Credit]) -> dict[str, str]:
    """What a file says of itself (``Drawing.about``) when it holds static graphics: its rights
    name what the notice doesn't cover, and no one license is claimed for all of it."""
    apart = [c.text or f"{c.title or c.id}: no credit given." for c in found]
    if not apart:
        return about
    out = {k: v for k, v in about.items() if k != "license"}
    notice = f"{out['rights']}, except: " if out.get("rights") else ""
    return {**out, "rights": notice + " ".join(apart)}


def print_ppi(drawing: Drawing) -> list[tuple[str, float]]:
    """How fine each picture in a drawing is at the size it is drawn, in pixels per inch. A PDF's
    page isn't one: it prints as lines.

    Parameters
    ----------
    drawing
        The drawing, or a page of a sheet set.

    Returns
    -------
    list[tuple[str, float]]
        Each picture's title and its pixels per inch, the coarser way of the two.
    """
    k = MM_PER_IN if drawing.units == "in" else 1.0
    out = []

    def visit(items: Iterable[Any], t: Transform, name: str) -> None:
        for it in items:
            if isinstance(it, (Group, Use)):
                inner = it.items if isinstance(it, Group) else it.component.items
                visit(inner, t @ it.transform, it.title or name)
            elif isinstance(it, Picture) and not it.pdf and it.w > 0 and it.h > 0:
                wide, high = it.size_px
                x, y = t.vector(it.w * k, 0), t.vector(0, it.h * k)
                long = (x[0] ** 2 + x[1] ** 2) ** 0.5, (y[0] ** 2 + y[1] ** 2) ** 0.5
                if min(long) > 0:
                    ppi = min(wide / long[0], high / long[1]) * MM_PER_IN
                    out.append((it.title or name or "A picture", ppi))

    visit(drawing.items, Transform(), "")
    return out
