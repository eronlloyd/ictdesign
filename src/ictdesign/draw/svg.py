"""SVG output, with the standard library only.

Shapes carry their ``Meta`` as ``data-id``, ``data-kind`` and ``data-<key>`` attributes and
their titles as ``<title>`` (hover text and an accessible name), so a page can make parts
interactive with a small script and no framework. Components are written once in ``<defs>``
and placed with ``<use>``. Nothing is styled inline, so the SVG works under a strict
Content-Security-Policy. A file (``svg_file``) carries the characters it uses from the bundled
fonts (``draw.text``) in a ``<style>``, so it looks the same on every machine; an editor such as
Inkscape doesn't read them there and shows IBM Plex if it is installed.

A part with a link (``Meta.href``, see ``draw.links``) is wrapped in ``<a href="…">``, and a
drawing with an ``anchor`` takes it as the root's ``id``.

A drawing with layers (see ``Drawing.layer_tree``) is written as Inkscape layers: a group for
each, bottom to top, with ``inkscape:groupmode="layer"``, its label as ``inkscape:label``, its
name as ``data-layer`` (for a page's script or stylesheet) and an id from its name, sublayers
nested inside their parent. Other SVG viewers draw the groups as usual.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import math
import re
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape, quoteattr, unescape

from ..errors import ICTDesignError
from ..units import MM_PER_IN as _MM_PER_IN
from .drawing import SEP, Drawing
from .lower import (
    NO_META,
    ClipOp,
    GroupOp,
    ImageOp,
    PathOp,
    TextOp,
    as_rect,
    lower,
    lower_items,
)
from .pictures import media_type
from .shapes import Anchor, Component, Group, Meta, Slot, Style
from .text import (
    FONT_FILE,
    FONT_NAME,
    LINE_SPACING,
    MATH_FILE,
    MATH_NAME,
    SYMBOL_FILE,
    baselines,
    font_of,
)
from .transform import _f
from .truetype import font


def to_svg(drawing: Drawing, css_class: str = "", *, standalone: bool = False,
           theme: dict[str, Style] | None = None, id_prefix: str = "", classes: bool = False,
           class_prefix: str = "d-", interactive: bool = False,
           layers: bool = True, fonts: bool = False) -> str:  # fmt: skip
    """The drawing as an ``<svg>`` element.

    ``standalone`` adds the namespace and a physical size for a file; ``id_prefix`` keeps
    component ids unique when a page holds several drawings; ``theme`` overrides named styles.
    ``classes`` also gives every shape with a named style the class ``<class_prefix><name>``, so
    a page's stylesheet can restyle it (a dark theme, a highlight) over the colors written as
    attributes, which stay as the fallback. ``interactive`` marks the drawing for the optional
    script (``interactive_script()``): hover, select, keyboard focus and a ``draw:select``
    event for parts that carry a ``Meta`` id. ``layers`` writes the drawing's layers as
    Inkscape layers; ``False`` keeps the content in drawing order, without them.
    ``fonts`` embeds the characters the drawing uses, so it looks the same where the fonts
    aren't installed; a page that holds several drawings can serve the fonts once instead.
    A shape whose style has ``scales`` is in a group with them as ``data-scales``, in units of the
    drawing to a millimeter on paper; the interactive script hides it at other scales.

    Parameters
    ----------
    drawing
        The drawing.
    css_class
        A class for the ``<svg>`` element.
    standalone
        Whether to add the namespace and a physical size, for a file.
    theme
        Named styles that override the drawing's.
    id_prefix
        A prefix for component ids, unique to the drawing on a page.
    classes
        Whether to give each shape with a named style the class ``<class_prefix><name>``.
    class_prefix
        The prefix of those classes.
    interactive
        Whether to mark the drawing for the interactive script.
    layers
        Whether to write the layers as Inkscape layers.
    fonts
        Whether to embed the characters of the bundled fonts that the drawing uses.

    Returns
    -------
    str
        The SVG text.
    """
    out, r = _write(drawing, css_class, standalone, theme, id_prefix, classes, class_prefix,
                    interactive, layers)  # fmt: skip
    svg = "".join(out)
    css = font_css(r.used) if fonts else ""
    return _with_style(svg, css) if css else svg


def font_css(used: dict[str, set[str]]) -> str:
    """``@font-face`` rules that embed characters of the bundled fonts, as ``to_svg`` writes
    them: a small font of each file's characters, as a ``data:`` address.

    Parameters
    ----------
    used
        A font file of ``draw.text`` to the characters to embed from it.

    Returns
    -------
    str
        The CSS, empty for no characters.

    Examples
    --------
    >>> from ictdesign.draw.text import FONT_FILE
    >>> font_css({FONT_FILE: set("Rack")})[:44]
    "@font-face{font-family:'ictdesign Sans';src:"
    """
    return "".join(
        f"@font-face{{font-family:'{name}';src:url(data:font/ttf;base64,"
        f"{_embedded(file, ''.join(sorted(used[file])))}) format('truetype')}}"
        for file, name in _FAMILIES.items() if used.get(file))  # fmt: skip


@functools.lru_cache(maxsize=256)
def _embedded(file: str, chars: str) -> str:
    small = font(file).subset(chars, _FAMILIES[file], _NOTICES[file])
    return base64.b64encode(small).decode("ascii")


def to_svg_fragment(drawing: Drawing, part: str, *, wrap: bool = False,
                    theme: dict[str, Style] | None = None, id_prefix: str = "",
                    classes: bool = False, class_prefix: str = "d-",
                    layers: bool = True) -> str:  # fmt: skip
    """One part of the drawing, the one whose ``Meta`` id is ``part``, as ``to_svg`` with the
    same options writes it in the whole drawing: the same element, transforms, classes,
    data and clip ids, so it drops into the page's copy of the drawing in place of the old
    one. A server redraws the drawing with a part changed (a screen's reading, a port's
    state, a cord) and sends only that part, for HTMX to swap
    (``hx-swap="outerHTML"`` on ``[data-id="<part>"]``).

    ``wrap`` puts it in an ``<svg>`` element, so a page parsing the response as HTML still
    makes SVG elements of it; select the part out of it with ``hx-select``. Components a
    part places are referred to in the page's ``<defs>``, so give the same ``id_prefix``.

    Parameters
    ----------
    drawing
        The drawing.
    part
        The part's ``Meta`` id.
    wrap
        Whether to put it in an ``<svg>`` element.
    theme
        Named styles that override the drawing's, as given to ``to_svg``.
    id_prefix
        The id prefix given to ``to_svg``.
    classes
        As given to ``to_svg``.
    class_prefix
        As given to ``to_svg``.
    layers
        As given to ``to_svg``.

    Returns
    -------
    str
        The part's SVG text.

    Raises
    ------
    FragmentError
        If no part has the id, or it is written more than once (a group whose shapes are on
        several layers is written once a layer: keep a part you swap on one layer, or pass
        ``layers=False`` to both).
    """
    out, r = _write(drawing, "", False, theme, id_prefix, classes, class_prefix, False, layers,
                    part)  # fmt: skip
    if len(r.spans) != 1:
        found = "isn't in the drawing" if not r.spans else f"is written {len(r.spans)} times"
        fix = ("give the part a Meta id" if not r.spans
               else "keep it on one layer, or write the drawing with layers=False")  # fmt: skip
        raise FragmentError(f"Part {part!r} {found}: {fix}.")
    start, end = r.spans[0]
    body = "".join(out[start:end])
    return f'<svg xmlns="http://www.w3.org/2000/svg">{body}</svg>' if wrap else body


class FragmentError(ICTDesignError):
    """A part that can't be written alone: not in the drawing, or written more than once."""


class FrameError(ICTDesignError):
    """Frames that can't be animated: none, a time missing or not positive, or a still frame
    that isn't one of them."""


def _write(drawing: Drawing, css_class: str, standalone: bool, theme, id_prefix: str,
           classes: bool, class_prefix: str, interactive: bool, layers: bool,
           part: str = "") -> tuple[list[str], _Renderer]:  # fmt: skip
    """The pieces of the drawing's SVG, and the renderer that wrote them (which knows where
    ``part`` is among them)."""
    x, y, w, h = drawing.view
    tree = drawing.layer_tree() if layers else ()
    locked = any(n.layer.locked for top in tree for n in top.walk())
    out = [
        f'<svg viewBox="{_f(x)} {_f(y)} {_f(w)} {_f(h)}" role="img"',
        f" id={quoteattr(drawing.anchor)}" if drawing.anchor else "",
        f" class={quoteattr(css_class)}" if css_class else "",
        " data-draw-interactive" if interactive else "",
        ' xmlns="http://www.w3.org/2000/svg"' if standalone else "",
        f' xmlns:inkscape="{_INKSCAPE}"' if tree else "",
        f' xmlns:sodipodi="{_SODIPODI}"' if locked else "",
        f' width="{_f(w)}{drawing.units}" height="{_f(h)}{drawing.units}"' if standalone else "",
        f' font-family="{_FONT_FAMILY}">',
        f"<title>{escape(drawing.title)}</title>" if drawing.title else "",
        f"<desc>{escape(drawing.desc)}</desc>" if drawing.desc else "",
    ]
    r = _Renderer(drawing, theme, id_prefix, class_prefix if classes else None, part)
    components = drawing.components()
    if components:
        out.append("<defs>")
        for c in components:
            out.append(f'<g id="{r.component_id(c)}">')
            r.ops(lower_items(drawing, c.items, theme=theme, hidden=True), out)
            out.append("</g>")
        out.append("</defs>")
    r.ops(lower(drawing, theme, layers=layers, tree=tree, hidden=True), out)
    out.append("</svg>")
    return out, r


def svg_file(drawing: Drawing, theme: dict[str, Style] | None = None, *,
             animate: bool = False, metadata: str | dict[str, str] = "",
             fonts: bool = True, design: Any = None, packed: bool = False) -> bytes:  # fmt: skip
    """A standalone SVG file, at full size in the drawing's units.

    ``metadata`` is written as the file's ``<metadata>``: text, or Dublin Core terms in RDF
    from a dict of ``title``, ``creator``, ``publisher``, ``date``, ``rights`` and ``source``,
    with ``license`` (a URL) as the Creative Commons ``cc:license`` that Inkscape reads. Without
    it the file says what the drawing's ``about`` does.

    ``design`` embeds the design the drawing was made from, so ``draw.embed.read_design`` opens
    the SVG as a design again. It says more than the drawing shows, so nothing is embedded
    unless given; ``draw.embed.strip_design`` takes it out of a copy to share.

    Parameters
    ----------
    drawing
        The drawing.
    theme
        Named styles that override the drawing's.
    animate
        Whether to write the parts' state animations in the file.
    metadata
        Text, or a dict of Dublin Core terms and ``license``, for the file's ``<metadata>``.
    fonts
        Whether to embed the characters of the bundled fonts that the drawing uses, some
        kilobytes, so the file looks the same where the fonts aren't installed.
    design
        The design to embed: a model ``ictdesign.serialize`` writes, or a list of them.
    packed
        Whether to pack the embedded design (gzip, then base64) rather than write it as JSON
        that can be read.

    Returns
    -------
    bytes
        The SVG file's bytes.

    Examples
    --------
    >>> b"<cc:license rdf:resource=" in svg_file(Drawing(), metadata={
    ...     "rights": "CC BY 4.0", "license": "https://creativecommons.org/licenses/by/4.0/"})
    True

    ``animate`` writes the parts' states with their animations (a link light blinking, a
    fault flashing) in a ``<style>`` in the file, from ``draw.states.state_css``, so the file
    moves where it is shown as an image (``<img>``, a docs page). A viewer that prefers
    reduced motion, or one without CSS, shows each part's still look. A page that puts SVG
    inline under a strict Content-Security-Policy serves ``state_css`` as a file instead, and a
    site that sends one with the SVG file itself adds the file's ``style_hashes`` to it.

    >>> from ictdesign.draw import Circle, Drawing, Meta, Style
    >>> d = Drawing(styles={"led": Style(fill="#7a7872"),
    ...                     "led:fault": Style(fill="#e8a33d", animation="blink-fast")})
    >>> d.add(Circle(5, 5, 1, style="led", meta=Meta.of("p1", "led", state="fault")))
    Drawing(...)
    >>> b"@keyframes ictdraw-blink-fast" in svg_file(d, animate=True)
    True
    """
    if not animate:
        body = to_svg(drawing, standalone=True, theme=theme, fonts=fonts)
    else:
        from .states import state_css

        css = state_css(drawing, theme)
        body = to_svg(drawing, standalone=True, theme=theme, classes=True, fonts=fonts)
        if css:
            body = _with_style(body, css)
    return _file(body, metadata or drawing.about, design, packed)


def _file(body: str, metadata: str | dict[str, str] = "", design: Any = None,
          packed: bool = False) -> bytes:  # fmt: skip
    """An SVG element as a file, with its metadata and the design it carries."""
    if metadata:
        end = body.index(">") + 1  # the root tag's end: attribute values escape ">"
        body = f"{body[:end]}<metadata>{_metadata(metadata)}</metadata>{body[end:]}"
    if design is not None:
        from .embed import into_svg

        body = into_svg(body, design, packed=packed)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n").encode("utf-8")


@dataclass(frozen=True, slots=True)
class _Motion(Group):
    """Shapes that a rule of the file's stylesheet moves (``draw.animate``): a group of class
    ``css``. With ``trace`` its lines are given a length of 1, for a dash to run along them, and
    ``tip`` is the class of their arrowheads. With a ``mask`` (its box) the first item is what
    the class traces, and the others show only where it has been."""

    css: str = ""
    trace: bool = False
    tip: str = ""
    mask: tuple[float, float, float, float] | None = None


def svg_frames(frames: list[Drawing], *, frame_s: float | list[float] = 1.5,
               theme: dict[str, Style] | None = None, still: int = -1,
               title: str = "") -> bytes:  # fmt: skip
    """A standalone SVG file that shows the drawings one after another, as an animation that
    loops: a port's light coming on as a module is seated, cords patched one by one, a
    screen before and after a test. Each frame is shown for ``frame_s`` seconds (one time
    for all, or one for each frame), and its parts' states keep their animations as
    ``svg_file(animate=True)`` writes them. Every option is a keyword.

    The file is drawn at the first frame's size, and each frame fills it, so give the frames
    the same view (draw them by one function, changing only states and what is added). A
    viewer that prefers reduced motion, or one without CSS animations, shows only the frame
    ``still`` (the last, by default), so the file is a fair still image too. Pure SVG and CSS,
    with no script: it plays where it is shown as an image.

    Parameters
    ----------
    frames
        The drawings, in order.
    frame_s
        How long each frame shows, in seconds: one time for all, or one each.
    theme
        Named styles that override the drawings'.
    still
        The frame shown without animation; the last by default.
    title
        The file's title.

    Returns
    -------
    bytes
        The SVG file's bytes.

    Raises
    ------
    FrameError
        If there are no frames, ``frame_s`` doesn't give one time for each, a time isn't
        positive, or ``still`` isn't a frame.

    Examples
    --------
    >>> from ictdesign.draw import Circle, Drawing, Style
    >>> frames = [Drawing(view=(0, 0, 10, 10)).add(Circle(5, 5, r, fill="#2e9e44"))
    ...           for r in (1, 2, 3)]
    >>> svg = svg_frames(frames, frame_s=[1, 1, 2]).decode()
    >>> svg.count('class="ictdraw-frame ictdraw-frame-')
    3
    >>> print(svg.split("<style>")[1].splitlines()[1])  # doctest: +ELLIPSIS
    @keyframes ictdraw-frame-1 { 0% { visibility: hidden; } 25% { visibility: visible; } 50% ...
    """
    if not frames:
        raise FrameError("Give at least one frame.")
    n = len(frames)
    if isinstance(frame_s, int | float):
        times = [float(frame_s)] * n
    else:
        times = [float(t) for t in frame_s]
    if len(times) != n or any(not t > 0 for t in times):
        raise FrameError(f"Give one positive time for each of the {n} frames, or one for all.")
    if not -n <= still < n:
        raise FrameError(f"still is {still}, but there are {n} frames.")
    still %= n
    from .states import state_css

    total = sum(times)
    x, y, w, h = frames[0].view
    units = frames[0].units
    used: dict[str, set[str]] = {}
    keyframes, shown, states, body = [], [], [], []
    start = 0.0
    for i, d in enumerate(frames):
        # Each frame's own ids and classes, so frames with different styles can't clash.
        prefix = f"f{i}-"
        out, r = _write(d, f"ictdraw-frame ictdraw-frame-{i}", False, theme, prefix, True,
                        prefix, False, True)  # fmt: skip
        body.append("".join(out))
        for file, chars in r.used.items():
            used.setdefault(file, set()).update(chars)
        states += state_css(d, theme, class_prefix=prefix).splitlines()
        a, b = 100 * start / total, 100 * (start + times[i]) / total
        steps = ["0% { visibility: hidden; }"] if a > 0 else []
        steps.append(f"{_f(a)}% {{ visibility: visible; }}")
        if b < 100:
            steps.append(f"{_f(b)}% {{ visibility: hidden; }}")
        keyframes.append(f"@keyframes ictdraw-frame-{i} {{ {' '.join(steps)} }}")
        shown.append(f".ictdraw-frame-{i} {{ animation: ictdraw-frame-{i} {_f(total)}s "
                     "step-end infinite; }")  # fmt: skip
        start += times[i]
    css = [*keyframes, ".ictdraw-frame { visibility: hidden; }",
           f".ictdraw-frame-{still} {{ visibility: visible; }}",
           "@media (prefers-reduced-motion: no-preference) { " + " ".join(shown) + " }",
           *dict.fromkeys(states)]  # fmt: skip
    label = title or frames[still].title
    out = [
        f'<svg viewBox="{_f(x)} {_f(y)} {_f(w)} {_f(h)}" role="img"'
        f' xmlns="http://www.w3.org/2000/svg" width="{_f(w)}{units}" height="{_f(h)}{units}">',
        f"<title>{escape(label)}</title>" if label else "",
        "<style>" + font_css(used) + escape("\n".join(css)) + "</style>",
        *body,
        "</svg>",
    ]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + "".join(out) + "\n").encode("utf-8")


_DC_TERMS = ("title", "creator", "publisher", "date", "rights", "source", "identifier")


def _metadata(metadata: str | dict[str, str]) -> str:
    if isinstance(metadata, str):
        return escape(metadata)
    unknown = set(metadata) - {*_DC_TERMS, "license"}
    if unknown:
        raise ICTDesignError(f"No metadata term {sorted(unknown)[0]!r}; use "
                         f"{', '.join((*_DC_TERMS, 'license'))}.")  # fmt: skip
    terms = "".join(f"<dc:{k}>{escape(metadata[k])}</dc:{k}>" for k in _DC_TERMS if k in metadata)
    if "license" in metadata:
        terms += f"<cc:license rdf:resource={quoteattr(metadata['license'])}/>"
    return ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:cc="http://creativecommons.org/ns#">'
            f'<cc:Work rdf:about="">{terms}</cc:Work></rdf:RDF>')  # fmt: skip


def _with_style(svg: str, css: str) -> str:
    """The SVG element with a ``<style>`` holding ``css`` as its first child."""
    at = svg.index(">") + 1
    return svg[:at] + "<style>" + escape(css) + "</style>" + svg[at:]


def style_hashes(svg: bytes | str) -> tuple[str, ...]:
    """What a Content-Security-Policy's ``style-src`` needs to let an SVG file use the
    stylesheets in it: the hash of each, as the policy writes it, in quotes.

    A policy such as ``style-src 'self'`` that a site sends with its SVG files stops the
    ``<style>`` in them, so an animated one (``svg_file(animate=True)``, ``Timeline.svg``,
    ``svg_frames``) stays still. Each file has its own hashes, and they change when the file is
    made again. The characters of the fonts in a file also need ``font-src data:``; without it
    the file uses the viewer's own fonts.

    Parameters
    ----------
    svg
        A file that this library wrote.

    Returns
    -------
    tuple[str, ...]
        The hashes, empty for a file with no stylesheet.

    Examples
    --------
    >>> from ictdesign.draw import Circle, Drawing
    >>> frames = [Drawing(view=(0, 0, 10, 10)).add(Circle(5, 5, r)) for r in (1, 2)]
    >>> policy = "default-src 'none'; style-src " + " ".join(style_hashes(svg_frames(frames)))
    >>> policy[:38], policy.endswith("='")
    ("default-src 'none'; style-src 'sha256-", True)
    """
    text = svg.decode("utf-8") if isinstance(svg, bytes) else svg
    found = []
    for css in _STYLE_TAG.findall(text):
        digest = hashlib.sha256(unescape(css).encode("utf-8")).digest()
        found.append(f"'sha256-{base64.b64encode(digest).decode('ascii')}'")
    return tuple(dict.fromkeys(found))


_STYLE_TAG = re.compile(r"<style\b[^>]*>(.*?)</style>", re.DOTALL)
_KEY = re.compile(r"[^a-z0-9-]+")
# The names the embedded fonts have in an SVG. They are not the fonts' own, which their license
# reserves for the fonts as published, and so never pick up another version that is installed.
_FAMILIES = {FONT_FILE: "ictdesign Sans", MATH_FILE: "ictdesign Math",
             SYMBOL_FILE: "ictdesign Symbols"}  # fmt: skip
_PLEX = (
    "Copyright IBM Corp. A subset of {}, SIL Open Font License 1.1 (https://openfontlicense.org)"
)
_NOTICES = {FONT_FILE: _PLEX.format(FONT_NAME), MATH_FILE: _PLEX.format(MATH_NAME),
            SYMBOL_FILE: "Copyright Bitstream, Inc. A subset of DejaVu Sans, "
                         "https://dejavu-fonts.github.io/License.html"}  # fmt: skip
# The embedded fonts first, then the installed ones, then what most machines have.
_BEHIND = f"'ictdesign Symbols', '{FONT_NAME}'"
_FONT_FAMILY = f"'ictdesign Sans', 'ictdesign Math', {_BEHIND}, Helvetica, Arial, sans-serif"
_MATH_FAMILY = f"'ictdesign Math', 'ictdesign Sans', '{MATH_NAME}', serif"
_HIDDEN = ("", ' display="none"')  # a shape whose style isn't visible, for a state to show
_INKSCAPE = "http://www.inkscape.org/namespaces/inkscape"
_SODIPODI = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"


_MARKUP = re.compile(r"""[&<>"\n\r\t]""")  # what ``quoteattr`` has to do something about


def _quoted(text: str) -> str:
    """``quoteattr``, quicker for the names and numbers that hold nothing to escape. A drawing of
    racks has over 100,000 of them."""
    return quoteattr(text) if _MARKUP.search(text) else f'"{text}"'


@functools.lru_cache(maxsize=1024)
def _data_name(key: str) -> str:
    """What follows ``data-`` for a key of a part's data, empty for one that isn't written."""
    name = _KEY.sub("-", key.lower()).strip("-")
    return "" if name in ("id", "kind", "state", "state-label") else name


def _meta_attrs(meta: Meta) -> str:
    """``data-`` attributes for a part's meta.

    Parameters
    ----------
    meta
        The part's meta.

    Returns
    -------
    str
        The attributes, as SVG text.
    """
    if not meta:
        return ""
    attrs = []
    if meta.id:
        attrs.append(f" data-id={_quoted(meta.id)}")
    if meta.kind:
        attrs.append(f" data-kind={_quoted(meta.kind)}")
    for key, value in meta.data:
        if name := _data_name(key):
            attrs.append(f" data-{name}={_quoted(value)}")
    if meta.state:
        attrs.append(f" data-state={quoteattr(meta.state)}")
        attrs.append(f" data-state-label={quoteattr(meta.state_label or meta.state)}")
    return "".join(attrs)


def mark(it: Anchor | Slot) -> str:
    """An ``Anchor`` as a zero-radius ``<circle>`` (drawn by no viewer, placed by the
    transforms around it, so a page can find where it is on screen) or a ``Slot`` as an
    unfilled ``<rect>``, with its data as ``data-`` attributes.

    Parameters
    ----------
    it
        The anchor or slot.

    Returns
    -------
    str
        The element, as SVG text.
    """
    words = " ".join(it.accepts)
    if isinstance(it, Anchor):
        head = (f'<circle cx="{_f(it.x)}" cy="{_f(it.y)}" r="0" fill="none"'
                f" data-anchor={quoteattr(it.name)}"
                f' data-direction="{_f(it.direction)}"')  # fmt: skip
        for key in ("connector", "gender", "polarity"):
            if getattr(it, key):
                head += f" data-{key}={quoteattr(getattr(it, key))}"
        tag = "circle"
    else:
        head = (f'<rect x="{_f(it.x)}" y="{_f(it.y)}" width="{_f(it.w)}" height="{_f(it.h)}"'
                f' fill="none" data-slot={quoteattr(it.name)}')  # fmt: skip
        tag = "rect"
    if words:
        head += f" data-accepts={quoteattr(words)}"
    return head + _close(tag, it.title)


def class_name(style: str, prefix: str = "d-") -> str:
    """The CSS class ``to_svg(classes=True)`` gives shapes in a named style: ``"d-led"``.

    Parameters
    ----------
    style
        The style's name.
    prefix
        The class prefix.

    Returns
    -------
    str
        The class.
    """
    return prefix + _KEY.sub("-", style.lower()).strip("-")


def titled(title: str, meta: Meta) -> str:
    """A part's title with its state in words, so the state is read as text too, never by
    color alone: ``"Port 1 (Link up)"``.

    Parameters
    ----------
    title
        The part's title.
    meta
        Its meta, with its state.

    Returns
    -------
    str
        The title.
    """
    if not meta.state:
        return title
    label = meta.state_label or meta.state
    return f"{title} ({label})" if title else label


def _close(tag: str, title: str) -> str:
    return f"><title>{escape(title)}</title></{tag}>" if title else "/>"


class _Renderer:
    def __init__(self, drawing: Drawing, theme, prefix: str, class_prefix: str | None,
                 part: str = ""):  # fmt: skip
        self.d, self.theme, self.prefix = drawing, theme, prefix
        self.class_prefix = class_prefix
        self.clips = 0
        self.masks = 0
        self.motion: _Motion | None = None  # the traced lines being written
        self.part = part  # a part's id, to note where it is written (``to_svg_fragment``)
        self.spans: list[tuple[int, int]] = []
        self.used: dict[str, set[str]] = {}  # each font file's characters, to embed
        self.scales = ""  # the range of the shape being written

    def cls(self, source) -> str:
        """The class attribute for a shape's named style, when classes are on."""
        name = getattr(source, "style", "")
        if self.class_prefix is None or not name:
            return ""
        return f' class="{class_name(name, self.class_prefix)}"'

    def component_id(self, c: Component) -> str:
        return f"{self.prefix}c-" + _KEY.sub("-", c.name.lower()).strip("-")

    def layer_id(self, name: str) -> str:
        return f"{self.prefix}layer-" + _KEY.sub("-", name.replace(SEP, "--").lower()).strip("-")

    def scales_of(self, source) -> str:
        """The range of scales that a shape's named style shows it at, as units of the drawing to
        a millimeter on paper, so a page needn't know the unit; empty for all of them."""
        name = getattr(source, "style", "")
        for styles in (self.theme or {}, self.d.styles):
            if name in styles and (found := styles[name].scales) is not None:
                unit = _MM_PER_IN if self.d.units == "in" else 1.0
                return f"{_f(min(found) / unit)} {_f(max(found) / unit)}"
        return ""

    def ops(self, ops, out: list[str]) -> None:
        for op in ops:
            outer, own = self.scales, self.scales_of(getattr(op, "source", None))
            if own and own != outer:  # a group of its own: the shape can be hidden for other causes
                out.append(f'<g data-scales="{own}">')
                self.scales = own
                self.ops((op,), out)
                self.scales = outer
                out.append("</g>")
                continue
            start = len(out)
            href = _meta_of(op).href
            if href:  # checked when the meta was made: an allowed scheme or an anchor
                out.append(f"<a href={quoteattr(href)}>")
            if isinstance(op, PathOp):
                out.append(self.path(op))
            elif isinstance(op, TextOp):
                for ch in set(op.text) - {"\n"}:
                    self.used.setdefault(font_of(ch, op.face), set()).add(ch)
                meta = getattr(op.source, "meta", NO_META)
                attrs = self.cls(op.source) + _meta_attrs(meta) + _HIDDEN[op.hidden]
                out.append(_text(op, attrs, titled(getattr(op.source, "title", ""), meta)))
            elif isinstance(op, GroupOp):
                self.group(op, out)
            elif isinstance(op, ImageOp):
                out.append(_image(op))
            else:
                self.clip(op, out)
            if href:
                out.append("</a>")
            if self.part and _meta_of(op).id == self.part:
                self.spans.append((start, len(out)))

    def clip(self, op: ClipOp, out: list[str]) -> None:
        """What a clip holds, in a group drawn through a ``<clipPath>`` of the clip's path."""
        self.clips += 1
        key = f"{self.prefix}clip-{self.clips}"
        box = as_rect(op.segments)
        shape = (f'<rect x="{_f(box[0])}" y="{_f(box[1])}" width="{_f(box[2])}"'
                 f' height="{_f(box[3])}"/>' if box and not box[4]
                 else f'<path d="{_d(op.segments)}"/>')  # fmt: skip
        out.append(f'<clipPath id="{key}">{shape}</clipPath><g clip-path="url(#{key})">')
        self.ops(op.items, out)
        out.append("</g>")

    def group(self, op: GroupOp, out: list[str]) -> None:
        tr = "" if op.transform.is_identity else f' transform="{op.transform.svg()}"'
        if op.kind == "layer":
            self.layer(op, out)
        elif isinstance(op.source, (Anchor, Slot)):
            out.append(mark(op.source))
        elif isinstance(op.source, _Motion):
            self.moving(op, op.source, out)
        elif op.kind == "use" and op.state:  # drawn in its state, not as the component in <defs>
            out.append(f"<g{tr}{_meta_attrs(op.meta)}>")
            if op.title or op.meta.state:
                out.append(f"<title>{escape(titled(op.title, op.meta))}</title>")
            self.ops(op.items, out)
            out.append("</g>")
        elif op.kind == "use":
            href = self.prefix + "c-" + _KEY.sub("-", op.component.lower()).strip("-")
            out.append(f'<use href="#{href}"{tr}{_meta_attrs(op.meta)}'
                       + _close("use", titled(op.title, op.meta)))  # fmt: skip
        else:  # a group, or a shape drawn in parts
            cls = self.cls(op.source) if op.kind == "shape" else ""
            if op.opacity is not None:
                cls += f' opacity="{_f(op.opacity)}"'
            out.append(f"<g{tr}{cls}{_meta_attrs(op.meta)}>")
            title = titled(op.title, op.meta)
            if title:
                out.append(f"<title>{escape(title)}</title>")
            self.ops(op.items, out)
            out.append("</g>")

    def moving(self, op: GroupOp, it: _Motion, out: list[str]) -> None:
        """Shapes that the stylesheet moves; see ``_Motion``."""
        outer = self.motion
        if it.mask is None:
            out.append(f'<g class="{it.css}">')
            self.motion = it if it.trace else None
            self.ops(op.items, out)
        else:
            self.masks += 1
            key = f"{self.prefix}mask-{self.masks}"
            x, y, w, h = it.mask
            out.append(f'<mask id="{key}" class="{it.css}" maskUnits="userSpaceOnUse"'
                       f' x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}">')  # fmt: skip
            self.motion = it
            self.ops(op.items[:1], out)
            self.motion = None
            out.append(f'</mask><g mask="url(#{key})">')
            self.ops(op.items[1:], out)
        self.motion = outer
        out.append("</g>")

    def layer(self, op: GroupOp, out: list[str]) -> None:
        """An Inkscape layer: hidden ones get ``display="none"`` (an attribute, not a style, for
        a strict Content-Security-Policy) and locked ones ``sodipodi:insensitive``."""
        node = op.node
        if node is None:  # pragma: no cover - lowering gives every layer group its node
            raise ICTDesignError("A layer group without its layer.")
        out.append(
            f'<g id="{self.layer_id(node.name)}" inkscape:groupmode="layer"'
            f" inkscape:label={quoteattr(node.label)} data-layer={quoteattr(node.name)}"
            + ("" if node.layer.visible else ' display="none"')
            + (' sodipodi:insensitive="true"' if node.layer.locked else "")
            + ">"
        )  # fmt: skip
        self.ops(op.items, out)
        out.append("</g>")

    def path(self, op: PathOp) -> str:
        """A path as SVG's own rect, circle or line for a shape that is one, else a path."""
        tag = op.element[0] if op.element else "path"
        if tag == "rect":
            _, x, y, w, h, r = op.element
            geometry = (f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}"'
                        + (f' rx="{_f(r)}"' if r else ""))  # fmt: skip
        elif tag == "circle":
            _, cx, cy, r = op.element
            geometry = f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}"'
        elif tag == "line":
            _, x1, y1, x2, y2 = op.element
            geometry = f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}"'
        else:
            geometry = f'<path d="{_d(op.segments)}"'
        if tag == "line":
            attrs = self.stroke(op)
        elif op.role == "hatch" or (not op.role and not hasattr(op.source, "style")):
            attrs = self.stroke(op) + self.fill(op)  # strokes with no look of their own, as before
        else:
            attrs = self.fill(op) + self.stroke(op)
        attrs += _HIDDEN[op.hidden]
        if self.motion is not None:
            if op.role != "arrow":
                attrs += ' pathLength="1"'
            elif self.motion.tip:
                attrs += f' class="{self.motion.tip}"'
        if op.hatch:
            return f"{geometry}{attrs} data-hatch={quoteattr(op.hatch)}/>"
        if op.role:
            return f"{geometry}{attrs}/>"
        it = op.source
        meta = getattr(it, "meta", NO_META)
        attrs += self.cls(it) + _meta_attrs(meta)
        return geometry + attrs + _close(tag, titled(getattr(it, "title", ""), meta))

    @staticmethod
    def stroke(op: PathOp) -> str:
        if not op.stroke:
            return ""
        dash = f' stroke-dasharray="{" ".join(_f(v) for v in op.dash)}"' if op.dash else ""
        return f' stroke="{op.stroke}" stroke-width="{_f(op.width)}"{dash}'

    @staticmethod
    def fill(op: PathOp) -> str:
        if not (op.closed and op.fill):
            return ' fill="none"'
        alpha = f' fill-opacity="{_f(op.opacity)}"' if op.opacity is not None else ""
        return f' fill="{op.fill}"{alpha}'


def _meta_of(op) -> Meta:
    if isinstance(op, GroupOp):
        return op.meta
    if isinstance(op, PathOp) and op.role:
        return NO_META
    return getattr(getattr(op, "source", None), "meta", NO_META)


def _d(segments) -> str:
    """A path's ``d``, its arcs as ``A`` commands (a full circle as two half turns)."""
    out = []
    pen: tuple[float, float] | None = None
    for seg in segments:
        kind = seg[0]
        if kind in ("M", "L"):
            out.append(f"{kind}{_f(seg[1])} {_f(seg[2])}")
            pen = (seg[1], seg[2])
        elif kind == "A":
            _, cx, cy, r, start, sweep = seg
            first = _on_circle(cx, cy, r, start)
            if pen is None:
                out.append(f"M{_f(first[0])} {_f(first[1])}")
            elif math.dist(pen, first) > 1e-9:  # the line to the arc's start, as flatten draws
                out.append(f"L{_f(first[0])} {_f(first[1])}")
            parts = 2 if abs(sweep) >= 360 else 1
            step = sweep / parts
            flag = f"{int(abs(step) > 180)} {int(step < 0)}"  # large arc; clockwise on the page
            for i in range(1, parts + 1):
                pen = _on_circle(cx, cy, r, start + step * i)
                out.append(f"A{_f(r)} {_f(r)} 0 {flag} {_f(pen[0])} {_f(pen[1])}")
        elif kind == "C":
            out.append("C" + " ".join(_f(v) for v in seg[1:]))
            pen = (seg[5], seg[6])
        else:
            out.append("Z")
    return "".join(out)


def _on_circle(cx: float, cy: float, r: float, degrees: float) -> tuple[float, float]:
    a = math.radians(degrees)
    return cx + r * math.cos(a), cy - r * math.sin(a)


def _image(op: ImageOp) -> str:
    """A picture, its file inside the SVG."""
    it = op.source
    meta, title = getattr(it, "meta", NO_META), getattr(it, "title", "")
    data = base64.b64encode(op.data).decode("ascii")
    return (
        f'<image x="{_f(op.x)}" y="{_f(op.y)}" width="{_f(op.w)}" height="{_f(op.h)}"'
        f' preserveAspectRatio="none" href="data:{media_type(op.data)};base64,{data}"'
        f"{_HIDDEN[op.hidden]}{_meta_attrs(meta)}" + _close("image", titled(title, meta))
    )


def _text(op: TextOp, attrs: str, title: str = "") -> str:
    """A ``<text>`` element on the baselines ``lower`` set it on, with its ``title``."""
    x, y, rows = op.x, op.y, op.rows
    transform = f' transform="rotate({_f(-op.rotate)} {_f(x)} {_f(y)})"' if op.rotate else ""
    head = f'<text x="{_f(x)}" y="{_f(y + rows[0][1])}" font-size="{_f(op.size)}"'
    if op.face == "math":
        head += f' font-family="{_MATH_FAMILY}"'
    head += f' fill="{op.color}" text-anchor="{op.anchor}"{transform}{attrs}'
    if op.halo:  # stroked under the fill: half the stroke shows past the letters
        head += (f' stroke="{op.halo}" stroke-width="{_f(2 * op.halo_width)}"'
                 ' stroke-linejoin="round" paint-order="stroke"')  # fmt: skip
    head += ">"
    if title:
        head += f"<title>{escape(title)}</title>"
    if len(rows) == 1:
        return head + f"{escape(op.text)}</text>"
    spans = "".join(f'<tspan x="{_f(x)}" y="{_f(y + below)}">{escape(row)}</tspan>'
                    for row, below in rows)  # fmt: skip
    return head + spans + "</text>"


def svg_text(
    x: float,
    y: float,
    text: str,
    size: float,
    color: str,
    anchor: str,
    rotate: float,
    *,
    attrs: str = "",
    valign: str = "middle",
    line_spacing: float = LINE_SPACING,
) -> str:
    """A ``<text>`` element set on its baselines (``draw.text.baselines``), so it lines up
    with the PDF and PNG; one ``<tspan>`` a line when there are more than one.

    Parameters
    ----------
    x
        Where, across.
    y
        Where, down.
    text
        The text, its lines split at newlines.
    size
        The text size.
    color
        Its color.
    anchor
        ``start``, ``middle`` or ``end``.
    rotate
        Its rotation, in degrees.
    attrs
        More attributes, as SVG text.
    valign
        ``top``, ``middle``, ``bottom`` or ``baseline``.
    line_spacing
        The distance between baselines, as a multiple of the size.

    Returns
    -------
    str
        The element, as SVG text.
    """
    transform = f' transform="rotate({_f(-rotate)} {_f(x)} {_f(y)})"' if rotate else ""
    rows = baselines(text, size, valign=valign, line_spacing=line_spacing)
    head = f'<text x="{_f(x)}" y="{_f(y + rows[0][1])}" font-size="{_f(size)}" fill="{color}"'
    head += f' text-anchor="{anchor}"{transform}{attrs}>'
    if len(rows) == 1:
        return head + f"{escape(text)}</text>"
    spans = "".join(f'<tspan x="{_f(x)}" y="{_f(y + below)}">{escape(row)}</tspan>'
                    for row, below in rows)  # fmt: skip
    return head + spans + "</text>"
