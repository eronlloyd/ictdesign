"""Display screens on equipment: a region that shows a drawing of its own, such as an OTDR's
trace, a fusion splicer's fiber view, a menu or a few lines of readings.

``screen`` puts a drawing in a box on a part: scaled to fit, clipped to the box, its styles
renamed for the screen so they can't clash with the equipment's. ``screen_text`` sets lines of
text to fit a fixed box, as a device's display does. Give the screen a ``Meta`` id and the
page can swap just the screen as the server redraws it
(``draw.svg.to_svg_fragment``); what the screen shows, and when, is the app's.

>>> from ictdesign.draw import Drawing, Line, Meta, Rect, Style
>>> trace = Drawing(view=(0, 0, 100, 50), styles={"trace": Style(stroke="#2e9e44")})
>>> trace.add(Line(0, 10, 100, 40, style="trace"))
Drawing(...)
>>> otdr = Drawing().add(Rect(0, 0, 120, 80, fill="#3a3936"))
>>> g = screen(otdr, trace, (10, 10, 80, 40), meta=Meta.of("otdr-screen", "screen"))
>>> g.clip, sorted(otdr.styles)
((10, 10, 80, 40), ['otdr-screen/trace'])
"""

from dataclasses import replace

from ..errors import ICTDesignError
from .drawing import Drawing
from .shapes import Component, Group, Meta, Rect, Text, Use
from .text import LINE_SPACING, truncate
from .transform import Transform

__all__ = ["FITS", "screen", "screen_text"]

FITS = ("contain", "fill")  # keep the content's shape (centered), or stretch it to the box
NO_META = Meta()


def screen(host: Drawing, content: Drawing, box: tuple[float, float, float, float], *,
           fit: str = "contain", background: str | None = None, meta: Meta = NO_META,
           title: str = "", layer: str = "") -> Group:  # fmt: skip
    """Show ``content`` (its ``view``) in ``box`` (x, y, width, height) of ``host``: add it
    to ``host`` and return the group it is in.

    ``fit`` keeps its shape, centered (``"contain"``), or stretches it to the box
    (``"fill"``); either way nothing shows outside the box. ``background`` fills the box
    behind it. The content's named styles are copied into ``host``'s under the screen's id
    (``"<id>/<style>"``, or ``"screen-<n>/<style>"`` without one, ``n`` its place in
    ``host``), and its components likewise, so a
    screen's ``"trace"`` and the panel's never meet. Line widths and text sizes are the
    content's, scaled with it: give its styles their widths.

    Parameters
    ----------
    host
        The drawing to show it in.
    content
        The drawing to show.
    box
        Where, in ``host``: (x, y, width, height).
    fit
        ``contain`` or ``fill``.
    background
        A fill behind it.
    meta
        The screen's id, kind and data.
    title
        A tooltip, in SVG.
    layer
        The layer it is on.

    Returns
    -------
    Group
        The group it is in, added to ``host``.

    Raises
    ------
    ValueError
        If ``fit`` isn't one of ``FITS``, or the box or the content's view is empty.
    """
    if fit not in FITS:
        raise ICTDesignError(f"fit must be one of {', '.join(FITS)}, not {fit!r}.")
    x, y, w, h = box
    vx, vy, vw, vh = content.view
    if w <= 0 or h <= 0 or vw <= 0 or vh <= 0:
        raise ICTDesignError("A screen's box and its content's view need a width and a height.")
    sx, sy = w / vw, h / vh
    ox = oy = 0.0
    if fit == "contain":
        sx = sy = min(sx, sy)
        ox, oy = (w - vw * sx) / 2, (h - vh * sy) / 2
    place = Transform.translate(x + ox, y + oy) @ Transform.scale(sx, sy)
    place = place @ Transform.translate(-vx, -vy)
    prefix = f"{meta.id or f'screen-{len(host.items) + 1}'}/"
    for name, style in content.styles.items():
        host.styles[prefix + name] = style
    items = _renamed(content.items, prefix, {})
    back = (Rect(x, y, w, h, fill=background),) if background else ()
    group = Group((*back, Group(items, place)), title=title or content.title, layer=layer,
                  meta=meta, clip=(x, y, w, h))  # fmt: skip
    host.add(group)
    return group


def screen_text(lines: list[str], box: tuple[float, float, float, float], rows: int = 0, *,
                size: float = 0.0, anchor: str = "start", style: str = "",
                color: str | None = None,
                line_spacing: float = LINE_SPACING) -> list[Text]:  # fmt: skip
    """``lines`` set in ``box`` (x, y, width, height) as a display shows them: ``rows`` lines
    high (by default as many as there are), each at the size that fits that many in the box
    (or ``size``), the ones too long cut short with an ellipsis, and lines past ``rows`` left
    off. ``anchor`` sets them from the left (``"start"``), centered or from the right.

    Parameters
    ----------
    lines
        The lines of text.
    box
        Where: (x, y, width, height).
    rows
        How many lines high; as many as there are by default.
    size
        The text size; the size that fits ``rows`` lines in the box by default.
    anchor
        ``start``, ``middle`` or ``end``.
    style
        A named style for the text.
    color
        Its color.
    line_spacing
        The distance between baselines, as a multiple of the size.

    Returns
    -------
    list[Text]
        Each line as a text shape.

    Examples
    --------
    >>> [t.text for t in screen_text(["RANGE 2 km", "PULSE 30 ns", "AVG 15 s"], (0, 0, 40, 12),
    ...                              rows=2)]
    ['RANGE 2 km', 'PULSE 30 ns']
    >>> screen_text(["1550 nm  0.19 dB/km"], (0, 0, 20, 4))[0].text
    '1550 nm  0…'
    """
    x, y, w, h = box
    rows = rows or len(lines) or 1
    size = size or h / (rows * line_spacing)
    at = {"start": x, "middle": x + w / 2, "end": x + w}[anchor]
    out = []
    for i, line in enumerate(lines[:rows]):
        top = y + i * size * line_spacing + (size * line_spacing - size) / 2
        out.append(Text(at, top, truncate(line, size, w), size, color, anchor, style=style,
                        valign="top"))  # fmt: skip
    return out


def _renamed(items, prefix: str, done: dict[str, Component]) -> tuple:
    """``items`` with their named styles and components under ``prefix``."""
    out = []
    for it in items:
        if isinstance(it, Group):
            it = replace(it, items=_renamed(it.items, prefix, done))
        elif isinstance(it, Use):
            c = it.component
            if c.name not in done:
                done[c.name] = Component(prefix + c.name, _renamed(c.items, prefix, done),
                                         c.title)  # fmt: skip
            it = replace(it, component=done[c.name])
        elif getattr(it, "style", ""):
            it = replace(it, style=prefix + it.style)
        out.append(it)
    return tuple(out)
