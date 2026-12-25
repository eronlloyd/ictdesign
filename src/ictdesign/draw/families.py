"""Families of plan symbols, and the legend of the ones a drawing uses.

A ``Family`` is a discipline's set of plan symbols: each ``FamilySymbol`` is a slug, the words
a legend gives it and the layer it goes on, drawn at any size as a ``Component``, so SVG writes
it once in ``<defs>`` and DXF as a block, with one ``Use`` (one insert) for each device. Two
families ship, ``av`` (displays, projectors and screens, speakers, microphones, cameras, touch
panels, room schedulers, floor boxes, wall plates and backboxes) and ``security`` (fixed, PTZ
and multi-sensor cameras, readers, keypads, locks, door position switches, request-to-exit
devices, panels, power supplies and intrusion sensors); ``Family`` makes another.

``place`` puts a symbol at a point, turned and tagged, on its layer, with a ``Meta`` whose kind
names the family and symbol, so a page, a schedule or a check can find every camera:

>>> from ictdesign.draw import Drawing
>>> sec = family("security")
>>> d = Drawing().add(
...     sec.place("camera-fixed", (1000, 1000), facing_deg=-45, tag="C1"),
...     sec.place("reader", (3000, 500), tag="R1"),
...     sec.place("camera-fixed", (5000, 1000), tag="C2"),
... )
>>> [u.meta.kind for u in d.items]
['security.camera-fixed', 'security.reader', 'security.camera-fixed']
>>> d.items[1].layer
'security/access'

``legend_entries`` lists the symbols a drawing places, each once, in its family's order, as
entries for ``draw.sheets.Legend`` (a sample in a 12 × 5 mm box and its words), so a legend
never shows a symbol the plan doesn't use; ``SheetSet.symbols`` adds them to the general sheet:

>>> [text for _, text in legend_entries(d)]
['Camera, fixed', 'Card reader']

The symbols are this library's own simple marks (a letter code in an outline, as most offices
draw them), not any standard's figures; a firm with its own standard makes its own ``Family``.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from math import cos, radians, sin
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from .drawing import INK
from .shapes import Circle, Component, Group, Line, Meta, Polygon, Rect, Text, Use
from .transform import Transform

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from . import Drawing


__all__ = ["Family", "FamilyError", "FamilySymbol", "families", "family", "legend_entries"]

PAPER = "#ffffff"
SIZE = 400.0  # a symbol's default size across, in drawing units (8 mm at 1:50)


class FamilyError(ICTDesignError, ValueError):
    """A family or symbol that doesn't exist, or one defined twice."""


Draw = Callable[[float], tuple]  # size across -> shapes centered on (0, 0)


@dataclass(frozen=True, slots=True)
class FamilySymbol:
    """One symbol of a family: its ``slug``, the words a legend gives it (``name``), the
    ``layer`` it goes on, and ``draw``, which gives its shapes ``size`` across, centered on
    (0, 0), facing east (0°) where it faces anywhere. A symbol that faces (a camera, a wall
    speaker, a motion sensor) carries no letters, so it reads however it is turned; the rest
    are placed unturned."""

    slug: str
    name: str
    layer: str
    draw: Draw


@dataclass(frozen=True)
class Family:
    """A discipline's plan symbols, by slug, in the order a legend lists them."""

    name: str
    symbols: tuple[FamilySymbol, ...]
    _by_slug: dict[str, FamilySymbol] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        by: dict[str, FamilySymbol] = {}
        for s in self.symbols:
            if s.slug in by:
                raise FamilyError(f"Family {self.name!r} has symbol {s.slug!r} twice.")
            by[s.slug] = s
        object.__setattr__(self, "_by_slug", by)

    def slugs(self) -> tuple[str, ...]:
        """Every symbol's slug, in legend order."""
        return tuple(s.slug for s in self.symbols)

    def symbol(self, slug: str) -> FamilySymbol:
        """The symbol ``slug``."""
        try:
            return self._by_slug[slug]
        except KeyError:
            raise FamilyError(f"Family {self.name!r} has no symbol {slug!r}; use one of "
                              f"{', '.join(self.slugs())}.") from None  # fmt: skip

    def component(self, slug: str, size: float = SIZE) -> Component:
        """The symbol ``slug`` drawn ``size`` across as a component, named
        ``<family>.<slug>`` (with ``@<size>`` for a size other than the default)."""
        s = self.symbol(slug)
        name = f"{self.name}.{slug}" + ("" if size == SIZE else f"@{size:g}")
        return Component(name, tuple(s.draw(size)), s.name)

    def place(self, slug: str, at: tuple[float, float], *, facing_deg: float = 0.0,
              size: float = SIZE, tag: str = "", layer: str = "",
              meta: Meta | None = None) -> Use:  # fmt: skip
        """The symbol ``slug`` placed at ``at``, turned to ``facing_deg`` (counter-clockwise
        from east, as seen on the page), on its layer (or ``layer``). Its ``Meta`` takes
        ``tag`` as its id and ``<family>.<slug>`` as its kind, unless ``meta`` is given."""
        s = self.symbol(slug)
        t = Transform.translate(*at) @ Transform.rotate(facing_deg)
        m = meta if meta is not None else Meta(tag, f"{self.name}.{slug}")
        title = f"{tag}: {s.name}" if tag else s.name
        return Use(self.component(slug, size), t, title, layer or s.layer, m)


# drawing helpers, all centered on (0, 0)
def _code(text: str, k: float) -> Text:
    return Text(0.0, 0.0, text, k, color=INK, valign="middle")


def _boxed(code: str, w: float = 1.0, h: float = 0.7, rx: float = 0.0) -> Draw:
    def draw(s: float) -> tuple:
        bw, bh = s * w, s * h
        k = s * 0.32 if len(code) < 3 else s * 0.24
        return (Rect(-bw / 2, -bh / 2, bw, bh, fill=PAPER, stroke=INK, width=s * 0.05,
                     rx=rx * s), _code(code, k))  # fmt: skip

    return draw


def _ringed(code: str) -> Draw:
    def draw(s: float) -> tuple:
        k = s * 0.36 if len(code) < 3 else s * 0.26
        return (Circle(0.0, 0.0, s / 2, fill=PAPER, stroke=INK, width=s * 0.05), _code(code, k))

    return draw


def _fan(s: float, deg: float = 50.0) -> Polygon:
    """A lens wedge from the body's front edge, facing east."""
    a = radians(deg / 2)
    r = s * 0.45
    x0 = s * 0.2
    return Polygon(((x0, 0.0), (x0 + r * cos(a), -r * sin(a)), (x0 + r * cos(a), r * sin(a))),
                   fill=PAPER, stroke=INK, width=s * 0.05)  # fmt: skip


def _camera(filled: bool = False) -> Draw:
    """A camera body with its lens wedge, facing east; no letters, so it reads turned."""

    def draw(s: float) -> tuple:
        body = Rect(-s * 0.5, -s * 0.2, s * 0.7, s * 0.4, fill=INK if filled else PAPER,
                    stroke=INK, width=s * 0.05)  # fmt: skip
        return (_fan(s), body)

    return draw


def _dome(code: str, ticks: int = 0) -> Draw:
    def draw(s: float) -> tuple:
        out: list = [Circle(0.0, 0.0, s / 2, fill=PAPER, stroke=INK, width=s * 0.05)]
        for i in range(ticks):
            a = radians(45 + 90 * i)
            out.append(Line(s * 0.5 * cos(a), s * 0.5 * sin(a), s * 0.7 * cos(a),
                            s * 0.7 * sin(a), stroke=INK, width=s * 0.05))  # fmt: skip
        out.append(_code(code, s * 0.26))
        return tuple(out)

    return draw


def _display(s: float) -> tuple:
    return (Rect(-s * 0.5, -s * 0.12, s, s * 0.24, fill=INK, stroke=INK, width=s * 0.04),
            Text(0.0, s * 0.35, "D", s * 0.3, color=INK, valign="middle"))  # fmt: skip


def _projector(s: float) -> tuple:
    beam = Polygon(((s * 0.15, 0.0), (s * 0.5, -s * 0.35), (s * 0.5, s * 0.35)), fill=PAPER,
                   stroke=INK, width=s * 0.04)  # fmt: skip
    return (beam, Rect(-s * 0.5, -s * 0.22, s * 0.65, s * 0.44, fill=PAPER, stroke=INK,
                       width=s * 0.05), Text(-s * 0.18, 0.0, "P", s * 0.3, color=INK,
                                             valign="middle"))  # fmt: skip


def _screen(s: float) -> tuple:
    return (Line(-s * 0.5, 0.0, s * 0.5, 0.0, stroke=INK, width=s * 0.08),
            Line(-s * 0.5, -s * 0.12, -s * 0.5, s * 0.12, stroke=INK, width=s * 0.05),
            Line(s * 0.5, -s * 0.12, s * 0.5, s * 0.12, stroke=INK, width=s * 0.05),
            Text(0.0, s * 0.32, "SCR", s * 0.22, color=INK, valign="middle"))  # fmt: skip


def _ceiling_speaker(s: float) -> tuple:
    r = s / 2
    return (Circle(0.0, 0.0, r, fill=PAPER, stroke=INK, width=s * 0.05),
            Line(-r * 0.7, -r * 0.7, r * 0.7, r * 0.7, stroke=INK, width=s * 0.04),
            Line(-r * 0.7, r * 0.7, r * 0.7, -r * 0.7, stroke=INK, width=s * 0.04))  # fmt: skip


def _wedge(cx: float, cy: float, r: float, start: float, end: float, w: float,
           steps: int = 12) -> Polygon:  # fmt: skip
    """A filled wedge of a circle, counter-clockwise on the page from ``start`` to ``end``."""
    pts = [(cx, cy)] + [
        (cx + r * cos(radians(start + (end - start) * i / steps)),
         cy - r * sin(radians(start + (end - start) * i / steps))) for i in range(steps + 1)
    ]  # fmt: skip
    return Polygon(tuple(pts), fill=PAPER, stroke=INK, width=w)


def _wall_speaker(s: float) -> tuple:
    """A half circle off the wall, facing east, its flat side on the wall; no letters, so it
    reads turned."""
    r = s / 2
    return (_wedge(-r * 0.4, 0.0, r, -90.0, 90.0, s * 0.05),
            _wedge(-r * 0.4, 0.0, r * 0.45, -90.0, 90.0, s * 0.04),
            Line(-r * 0.4, -r, -r * 0.4, r, stroke=INK, width=s * 0.06))  # fmt: skip


def _floor_box(s: float) -> tuple:
    h, k = s / 2, s * 0.32
    return (Rect(-h, -h, s, s, fill=PAPER, stroke=INK, width=s * 0.05),
            Rect(-k, -k, 2 * k, 2 * k, fill=PAPER, stroke=INK, width=s * 0.03),
            _code("FB", s * 0.24))  # fmt: skip


def _motion(s: float) -> tuple:
    r = s / 2  # a detector and the wedge it watches, facing east
    return (
        _wedge(-r * 0.5, 0.0, r * 1.1, -40.0, 40.0, s * 0.04),
        Circle(-r * 0.5, 0.0, r * 0.35, fill=INK, stroke=INK, width=s * 0.05),
    )


_AV = Family("av", (
    FamilySymbol("display", "Flat panel display", "av/displays", _display),
    FamilySymbol("projector", "Projector", "av/displays", _projector),
    FamilySymbol("screen", "Projection screen", "av/displays", _screen),
    FamilySymbol("ceiling-speaker", "Ceiling speaker", "av/audio", _ceiling_speaker),
    FamilySymbol("wall-speaker", "Wall speaker", "av/audio", _wall_speaker),
    FamilySymbol("microphone", "Microphone", "av/audio", _ringed("MIC")),
    FamilySymbol("camera", "Conference camera", "av/video", _camera(filled=True)),
    FamilySymbol("touch-panel", "Touch panel", "av/control", _boxed("TP", 1.0, 0.7, 0.1)),
    FamilySymbol("room-scheduler", "Room scheduler", "av/control", _boxed("RS", 1.0, 0.7, 0.1)),
    FamilySymbol("floor-box", "Floor box", "av/infrastructure", _floor_box),
    FamilySymbol("wall-plate", "A/V wall plate", "av/infrastructure", _boxed("AV", 0.8, 0.5)),
    FamilySymbol("backbox", "Backbox", "av/infrastructure", _boxed("BB", 0.7, 0.7)),
))  # fmt: skip

_SECURITY = Family("security", (
    FamilySymbol("camera-fixed", "Camera, fixed", "security/video", _camera()),
    FamilySymbol("camera-ptz", "Camera, pan-tilt-zoom", "security/video", _dome("PTZ")),
    FamilySymbol("camera-multi", "Camera, multi-sensor", "security/video", _dome("MS", 4)),
    FamilySymbol("reader", "Card reader", "security/access", _boxed("R", 0.6, 0.8)),
    FamilySymbol("keypad", "Keypad", "security/access", _boxed("K", 0.6, 0.8)),
    FamilySymbol("lock", "Electrified lock", "security/doors", _boxed("EL", 0.8, 0.5)),
    FamilySymbol("door-position", "Door position switch", "security/doors", _ringed("DC")),
    FamilySymbol("rex", "Request-to-exit device", "security/doors", _ringed("RX")),
    FamilySymbol("panel", "Access control panel", "security/access", _boxed("ACP", 1.2, 0.6)),
    FamilySymbol("power-supply", "Power supply", "security/access", _boxed("PS", 1.0, 0.6)),
    FamilySymbol("motion", "Motion sensor", "security/intrusion", _motion),
    FamilySymbol("glass-break", "Glass-break sensor", "security/intrusion", _ringed("GB")),
))  # fmt: skip

_FAMILIES = {f.name: f for f in (_AV, _SECURITY)}


def families() -> tuple[str, ...]:
    """The names of the families that ship.

    Returns
    -------
    tuple[str, ...]
        ``("av", "security")``.
    """
    return tuple(_FAMILIES)


def family(name: str) -> Family:
    """The family ``name``.

    Parameters
    ----------
    name
        ``av`` or ``security``.

    Returns
    -------
    Family
        The family.
    """
    try:
        return _FAMILIES[name]
    except KeyError:
        raise FamilyError(f"No symbol family {name!r}; use one of {', '.join(_FAMILIES)}."
                          ) from None  # fmt: skip


def _uses(items) -> Iterator[Use]:
    for it in items:
        if isinstance(it, Group):
            yield from _uses(it.items)
        elif isinstance(it, Use):
            yield it
            yield from _uses(it.component.items)


def legend_entries(drawing: "Drawing", extra: tuple[Family, ...] = ()) -> list[tuple[list, str]]:
    """The family symbols ``drawing`` places, each once, by family then in each family's
    order, as legend entries: a sample 5 mm across in a 12 × 5 mm box, and its words.

    Parameters
    ----------
    drawing
        A ``Drawing``.
    extra
        Families of your own to look for, besides those that ship.

    Returns
    -------
    list[tuple[list, str]]
        Entries for ``draw.sheets.Legend``.
    """
    fams = {**_FAMILIES, **{f.name: f for f in extra}}
    used: set[tuple[str, str]] = set()
    for u in _uses(drawing.items):
        name, _, rest = u.component.name.partition(".")
        slug = rest.split("@", 1)[0]
        if name in fams and slug in fams[name].slugs():
            used.add((name, slug))
    out: list[tuple[list, str]] = []
    for fam in fams.values():
        for s in fam.symbols:
            if (fam.name, s.slug) in used:
                sample = Group(tuple(s.draw(5.0)), Transform.translate(6.0, 2.5))
                out.append(([sample], s.name))
    return out
