"""Ports as connection points, and places that take parts, as data for a live page.

An ``Anchor`` marks where a plug, cord or mating part connects to a part (a port, a jack, a
transceiver cage, a cord's end) and a ``Slot`` where a part goes (a rack unit, a cassette
bay). They are placed in a part's items like shapes, so they move with it, and they draw
nothing: SVG writes them as data (``data-anchor``, ``data-slot`` and the rest) for a page
to find, and the server finds them here, in drawing coordinates, to draw a cord or place a
part.

The library writes anchors and slots and checks a proposed connection or placement, with a
reason for each problem; dragging, snapping, the keyboard path and keeping track of what is
connected are the app's.

>>> from ictdesign.draw import Anchor, Component, Drawing, Meta, Rect, Use, translate
>>> jack = Component("lc-port", (Rect(0, 0, 6, 8), Anchor("front", 3, 8, 270, "lc-upc", "female")))
>>> d = Drawing().add(Use(jack, translate(20, 5), meta=Meta.of("pp1-1", "port")))
>>> a = find(d, "pp1-1:front")
>>> a.x, a.y, a.direction
(23.0, 13.0, 270.0)
>>> plug = Anchor("a", 0, 0, 90, "lc-apc", "male")
>>> [p.message for p in check_connection(a.anchor, plug)]
['An APC end face (lc-apc) meets a UPC one (lc-upc): angled and flat polish must not be mated.']
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from ..errors import ICTDesignError
from ..problems import Problem as BaseProblem
from .drawing import Drawing
from .shapes import Anchor, Group, Slot, Use
from .transform import IDENTITY, Transform

__all__ = [
    "AnchorError", "PlacedAnchor", "PlacedSlot", "Problem", "ProblemKind",
    "anchors", "check_connection", "check_fit", "find", "slots",
]  # fmt: skip

ProblemKind = Literal["same", "gender", "connector", "polish", "polarity", "fit"]
POLISHES = ("pc", "upc", "apc")  # NetBox's polished port types end in one: "lc-apc"


class AnchorError(ICTDesignError):
    """An anchor or slot that isn't in the drawing, or two of a part with one name."""


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Why a connection or placement is wrong: its ``kind`` and a ``message`` that says
    what to change."""

    kind: ProblemKind


@dataclass(frozen=True, slots=True)
class PlacedAnchor:
    """An anchor where it is in the drawing: the ``part`` it is on (the id of the nearest
    part with a ``Meta`` id around it, "" for none), and its position and ``direction`` in
    drawing coordinates."""

    part: str
    anchor: Anchor
    x: float
    y: float
    direction: float

    @property
    def ref(self) -> str:
        """``"<part>:<anchor>"``, as ``find`` takes it."""
        return f"{self.part}:{self.anchor.name}"


@dataclass(frozen=True, slots=True)
class PlacedSlot:
    """A slot where it is in the drawing: the ``part`` it is on and the box it covers
    (x0, y0, x1, y1) in drawing coordinates."""

    part: str
    slot: Slot
    box: tuple[float, float, float, float]

    @property
    def ref(self) -> str:
        """``"<part>:<slot>"``."""
        return f"{self.part}:{self.slot.name}"


def _walk(items, t: Transform, part: str) -> Iterator[tuple[object, Transform, str]]:
    for it in items:
        if isinstance(it, Group):
            yield from _walk(it.items, t @ it.transform, it.meta.id or part)
        elif isinstance(it, Use):
            yield from _walk(it.component.items, t @ it.transform, it.meta.id or part)
        elif isinstance(it, (Anchor, Slot)):
            yield it, t, part


def anchors(drawing: Drawing) -> list[PlacedAnchor]:
    """Every anchor in the drawing, in drawing order, components expanded.

    Parameters
    ----------
    drawing
        The drawing to search, components and their placements included.

    Returns
    -------
    list[PlacedAnchor]
        Each anchor where it is in the drawing.

    Parameters
    ----------
    drawing
        The drawing to search, placed components included.

    Returns
    -------
    list[PlacedAnchor]
        Each anchor where it is in the drawing.

    Raises
    ------
    AnchorError
        If a part has two anchors of one name, so a reference to one would be ambiguous.
    """
    out, seen = [], set()
    for it, t, part in _walk(drawing.items, IDENTITY, ""):
        if not isinstance(it, Anchor):
            continue
        x, y = t.apply(it.x, it.y)
        a = math.radians(it.direction)
        dx, dy = t.vector(math.cos(a), -math.sin(a))
        placed = PlacedAnchor(part, it, x, y, _degrees(math.atan2(-dy, dx)))
        if placed.ref in seen:
            raise AnchorError(f"Part {part!r} has two anchors named {it.name!r}; name each "
                              "anchor of a part once.")  # fmt: skip
        seen.add(placed.ref)
        out.append(placed)
    return out


def slots(drawing: Drawing) -> list[PlacedSlot]:
    """Every slot in the drawing, in drawing order, components expanded.

    Parameters
    ----------
    drawing
        The drawing to search, placed components included.

    Returns
    -------
    list[PlacedSlot]
        Each slot where it is in the drawing.
    """
    out = []
    for it, t, part in _walk(drawing.items, IDENTITY, ""):
        if isinstance(it, Slot):
            pts = [t.apply(x, y) for x in (it.x, it.x + it.w) for y in (it.y, it.y + it.h)]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            out.append(PlacedSlot(part, it, (min(xs), min(ys), max(xs), max(ys))))
    return out


def find(drawing: Drawing, ref: str) -> PlacedAnchor:
    """The anchor ``ref`` (``"<part id>:<anchor name>"``) where it is in the drawing.

    Parameters
    ----------
    drawing
        The drawing to search.
    ref
        The anchor's reference, ``"<part id>:<anchor name>"``.

    Returns
    -------
    PlacedAnchor
        The anchor, placed.

    Raises
    ------
    AnchorError
        If there is no such anchor.
    """
    for placed in anchors(drawing):
        if placed.ref == ref:
            return placed
    raise AnchorError(f"No anchor {ref!r} in the drawing; refer to one as "
                      "'<part id>:<anchor name>'.")  # fmt: skip


def check_connection(a: Anchor | PlacedAnchor, b: Anchor | PlacedAnchor) -> list[Problem]:
    """What is wrong with connecting ``a`` to ``b`` (a plug into a port, a cord's end to a
        jack, two parts that mate); empty when they mate. Each side's ``accepts`` (else its own
        connector, of either polish when one says none) must take the other's connector, an APC
        end face must not meet a UPC one, two of one ``gender`` can't mate, and duplex
        ``polarity`` A must meet B.

    Parameters
    ----------
    a
        One side: an anchor, or an anchor placed in a drawing.
    b
        The other side.

    Returns
    -------
    list[Problem]
        Each reason they can't connect; empty when they mate.

    Examples
    --------
        >>> from ictdesign.draw import Anchor
        >>> port = Anchor("p", 0, 0, connector="lc", gender="female", polarity="A")
        >>> [p.kind for p in check_connection(port, Anchor("q", 0, 0, connector="lc", gender="male",
        ...                                                polarity="B"))]
        []
        >>> [p.message for p in check_connection(port, Anchor("q", 0, 0, connector="sc",
        ...                                                   gender="female", polarity="A"))]
        ['p takes lc, not sc.', 'p and q are both female: they need a cord or adapter between \
    them.', 'p and q are both polarity A: transmit would meet transmit. A meets B in TIA-568.']
    """
    pa, pb = (x.anchor if isinstance(x, PlacedAnchor) else x for x in (a, b))
    out: list[Problem] = []
    if a is b or (isinstance(a, PlacedAnchor) and isinstance(b, PlacedAnchor) and a.ref == b.ref):
        return [Problem("same", f"{pa.name} can't connect to itself.")]
    for one, other in ((pa, pb), (pb, pa)):
        if one.accepts and other.connector and other.connector not in one.accepts:
            out.append(Problem("connector", f"{one.name} takes {', '.join(one.accepts)}, not "
                                            f"{other.connector}."))  # fmt: skip
    (base_a, polish_a), (base_b, polish_b) = _split(pa.connector), _split(pb.connector)
    if not (pa.accepts or pb.accepts) and pa.connector and pb.connector and base_a != base_b:
        out.append(Problem("connector", f"{pa.name} takes {pa.connector}, not "
                                        f"{pb.connector}."))  # fmt: skip
    if polish_a and polish_b and polish_a != polish_b and "apc" in (polish_a, polish_b):
        apc, flat = (pa, pb) if polish_a == "apc" else (pb, pa)
        out.append(Problem("polish", f"An APC end face ({apc.connector}) meets a "
                                     f"{_split(flat.connector)[1].upper()} one "
                                     f"({flat.connector}): angled and flat polish must not be "
                                     "mated."))  # fmt: skip
    if pa.gender and pa.gender == pb.gender:
        fix = ("they need a cord or adapter between them" if pa.gender == "female"
               else "they need a port or adapter between them")  # fmt: skip
        out.append(Problem("gender", f"{pa.name} and {pb.name} are both {pa.gender}: {fix}."))
    if pa.polarity and pa.polarity == pb.polarity:
        out.append(Problem("polarity", f"{pa.name} and {pb.name} are both polarity "
                                       f"{pa.polarity}: transmit would meet transmit. A meets "
                                       "B in TIA-568."))  # fmt: skip
    return out


def check_fit(slot: Slot | PlacedSlot, kind: str) -> list[Problem]:
    """What is wrong with putting a part of ``kind`` (its ``Meta.kind`` or form factor) in
    ``slot``; empty when it fits.

    Parameters
    ----------
    slot
        The slot (a cage, a bay), or a slot placed in a drawing.
    kind
        The part's ``Meta.kind`` or form factor.

    Returns
    -------
    list[Problem]
        Each reason it doesn't fit; empty when it fits.

    Examples
    --------
    >>> from ictdesign.draw import Slot
    >>> [p.message for p in check_fit(Slot("cage-1", 0, 0, 14, 9, ("sfp", "sfp28")), "qsfp28")]
    ['cage-1 takes sfp, sfp28, not qsfp28.']
    """
    s = slot.slot if isinstance(slot, PlacedSlot) else slot
    if s.accepts and kind not in s.accepts:
        return [Problem("fit", f"{s.name} takes {', '.join(s.accepts)}, not {kind}.")]
    return []


def _split(connector: str) -> tuple[str, str]:
    base, _, finish = connector.rpartition("-")
    return (base, finish) if base and finish in POLISHES else (connector, "")


def _degrees(d: float) -> float:
    d = round(math.degrees(d), 9) % 360
    return d + 0.0  # no -0.0
