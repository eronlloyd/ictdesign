"""The parts makers sell for fiber raceway: which fittings, exits and size adapters each size has,
and the maker's catalog number for each (#1081).

``data/raceway_parts.toml`` lists the parts of two systems, CommScope FiberGuide and Panduit
FiberRunner, by the raceway's size and the piece as the parts list names it. The library's own
products stay generic, so a design does not depend on a maker until the parts are ordered:

>>> [m.slug for m in makers()]
['fiberguide', 'fiberrunner']
>>> [p.number for p in parts() if p.slug == "12x4-tee-6x4"]
['FGS-MHRT-F/B', 'FRT12X4W6LYL']

``adapters`` finds how to get from one size to another, through a size between where no one makes a
direct adapter:

>>> adapters("24x4", "6x4")
('24x4', '12x4', '6x4')

``junction`` works out what is made where raceways of several sizes meet. A tee or a cross is in the
largest size, with its branch in the smallest exit it is made with that takes the branch, and
adapters do the rest. A bend is in the smaller of the two sizes, with the adapters on the larger
run. A 4 x 4 in raceway off the side of a 12 x 4 in one takes a tee with a 6 x 4 in branch and an
adapter:

>>> tee = junction("tee", ((1, 0), (-1, 0), (0, 1)), ("12x4", "12x4", "4x4"))
>>> tee.body, tee.mouths, tee.chains
('12x4', ('12x4', '12x4', '6x4'), ((), (), ('6x4', '4x4')))

``order_list`` gives a layout's raceway parts by one maker's catalog numbers, with its straight runs
cut at that maker's length, and says which parts it does not make.

The figures and numbers are facts from makers' public documents that need validation. FiberGuide is
a trademark of CommScope, and FiberRunner of Panduit.
"""

from __future__ import annotations

import math
from collections import Counter, deque
from dataclasses import dataclass, replace
from functools import cache
from typing import TYPE_CHECKING, Any

from .. import data
from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import EPS, PARALLEL
from ..units import ft_to_m

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from collections.abc import Sequence

    from ..spaces.floor import Layout
    from ..spaces.raised_floor import RaisedFloor
    from .components import Component

__all__ = ["RacewayPartError", "Maker", "RacewayPart", "Junction", "OrderLine", "makers", "parts",
           "part", "fittings", "adapters", "adapter_length_mm", "leg_mm", "cut_in", "junction",
           "size_slug", "piece", "order_list"]  # fmt: skip


class RacewayPartError(ICTDesignError):
    """A maker or a size with no raceway parts in the data."""


@dataclass(frozen=True, slots=True)
class Maker:
    """A maker of fiber raceway: its ``name`` and the length its straight sections come in."""

    slug: str
    name: str
    section_mm: float
    source: str


@dataclass(frozen=True, slots=True)
class RacewayPart:
    """One part a maker sells: its ``slug`` (size and piece, ``12x4-tee-6x4``), catalog
    ``number`` in yellow, and its outside size where the maker publishes it."""

    maker: str
    slug: str
    number: str
    height_mm: float | None
    width_mm: float | None
    length_mm: float | None
    source: str
    apart_mm: float | None = None  # between the centers of a dual adapter's two narrow ends

    @property
    def size(self) -> str:
        """The raceway it fits, ``12x4``."""
        return self.slug.partition("-")[0]

    @property
    def piece(self) -> str:
        """What it is, ``tee-6x4``."""
        return self.slug.partition("-")[2]


@dataclass(frozen=True, slots=True)
class Junction:
    """What is made where raceways meet: a fitting of size ``body``, the size at each of its
    ``mouths``, and the ``chains`` of sizes the adapters on each arm go through from the mouth out
    (empty where the raceway has the mouth's own size). All are in the order of the arms."""

    body: str
    mouths: tuple[str, ...]
    chains: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class OrderLine:
    """One line of an order: how many of a part, by the maker's ``number`` ("" where the maker
    has none for it), with its ``slug`` and ``name``."""

    quantity: int
    number: str
    slug: str
    name: str


@cache
def makers() -> tuple[Maker, ...]:
    """The makers in the data.

    Returns
    -------
    tuple[Maker, ...]
        The makers.
    """
    return tuple(Maker(r["slug"], r["name"], ft_to_m(r["section_ft"]) * 1000, r["source"])
                 for r in data.rows("raceway_parts", "maker"))  # fmt: skip


@cache
def _parts() -> tuple[RacewayPart, ...]:
    return tuple(RacewayPart(r["maker"], r["part"], r["number"], r.get("height_mm"),
                             r.get("width_mm"), r.get("length_mm"), r["source"],
                             r.get("apart_mm"))
                 for r in data.rows("raceway_parts", "part"))  # fmt: skip


def parts(maker: str = "") -> tuple[RacewayPart, ...]:
    """The parts in the data.

    Parameters
    ----------
    maker
        Only this maker's, by its slug.

    Returns
    -------
    tuple[RacewayPart, ...]
        The parts.
    """
    if maker and maker not in {m.slug for m in makers()}:
        raise RacewayPartError(f"“{maker}” is not a raceway maker in the data; use one of "
                               f"{', '.join(m.slug for m in makers())}.")  # fmt: skip
    return tuple(p for p in _parts() if not maker or p.maker == maker)


def part(slug: str, maker: str = "") -> RacewayPart | None:
    """A part by its size and piece.

    Parameters
    ----------
    slug
        Such as ``12x4-bend-90``.
    maker
        Only this maker's.

    Returns
    -------
    RacewayPart | None
        The first maker's part, or None where no one makes it.
    """
    return next((p for p in parts(maker) if p.slug == slug), None)


_SHORT = {"vertical-inside-bend": "up", "vertical-outside-bend": "down"}


@cache
def fittings(size: str, maker: str = "") -> tuple[str, ...]:
    """The bends, tees and crosses made in a size: a flat turn (``bend-45``, ``bend-90``), one up
    or down (``up-45``, ``down-90``), and tees and crosses, full or with a smaller branch
    (``tee``, ``tee-6x4``).

    Parameters
    ----------
    size
        The raceway's size, ``12x4``.
    maker
        Only this maker's.

    Returns
    -------
    tuple[str, ...]
        The fittings.
    """
    out = []
    for p in parts(maker):
        if p.size != size:
            continue
        name = p.piece
        for long, short in _SHORT.items():
            name = name.replace(long, short)
        kind, _, rest = name.partition("-")
        turned = kind in ("bend", "up", "down") and rest.isdigit()
        branched = kind in ("tee", "cross") and (not rest or _is_size(rest))
        if turned or branched:
            out.append(name)
    return tuple(dict.fromkeys(out))


def _is_size(text: str) -> bool:
    wide, x, deep = text.partition("x")
    return bool(x) and wide.isdigit() and deep.isdigit()


def _inches(size: str) -> tuple[int, int]:
    wide, _, deep = size.partition("x")
    return int(wide), int(deep)


def _area(size: str) -> int:
    wide, deep = _inches(size)
    return wide * deep


@cache
def _joined(maker: str) -> dict[str, tuple[str, ...]]:
    """The sizes each size has an adapter to."""
    out: dict[str, dict[str, None]] = {}
    for p in parts(maker):
        kind, _, other = p.piece.partition("-")
        if kind == "reducer" and _is_size(other):
            out.setdefault(p.size, {})[other] = None
            out.setdefault(other, {})[p.size] = None
    return {k: tuple(v) for k, v in out.items()}


@cache
def adapters(a: str, b: str, maker: str = "") -> tuple[str, ...] | None:
    """The sizes the fewest adapters go through from one size to another.

    Parameters
    ----------
    a
        The size to start from.
    b
        The size to reach.
    maker
        Only this maker's adapters.

    Returns
    -------
    tuple[str, ...] | None
        The sizes, both ends included, or None where no adapters join them.
    """
    paths: deque[tuple[str, ...]] = deque([(a,)])
    seen = {a}
    while paths:
        path = paths.popleft()
        if path[-1] == b:
            return path
        for other in _joined(maker).get(path[-1], ()):
            if other not in seen:
                seen.add(other)
                paths.append((*path, other))
    return None


def adapter_length_mm(a: str, b: str) -> float:
    """How long the adapter between two sizes is: as a maker publishes it, else as long as its wider
    end is wide (needs validation, pending).

    Parameters
    ----------
    a
        One size.
    b
        The other.

    Returns
    -------
    float
        The length.
    """
    big, small = sorted((a, b), key=_area, reverse=True)
    given = [p.length_mm for p in _parts() if p.slug == f"{big}-reducer-{small}"]
    return next((v for v in given if v is not None), max(_inches(a)[0], _inches(b)[0]) * 25.4)


def leg_mm(kind: str, size: str, angle_deg: float | None = None) -> float:
    """How far a fitting goes on straight past its curve before the next piece starts.

    Parameters
    ----------
    kind
        ``bend``, ``tee``, ``cross``, or ``vertical`` for an elbow up or down.
    size
        The raceway's size, ``12x4``.
    angle_deg
        An elbow's turn: they are made at 45 and 90 degrees, and one at any other angle has no leg.

    Returns
    -------
    float
        The length.
    """
    row = next((r for r in data.rows("raceway_parts", "leg") if size in r["sizes"]), None)
    if row is None:
        raise RacewayPartError(f"“{size}” is not a raceway size in the data.")
    if kind in ("tee", "cross"):
        return float(row["tee_mm"])
    made = next((a for a in (45, 90) if angle_deg is not None and abs(angle_deg - a) < 0.5), None)
    if made is None:
        return 0.0
    return float(row["vertical_mm" if kind == "vertical" else f"bend_{made}_mm"])


def _exit(kind: str, body: str, need: str) -> str:
    """The smallest branch a tee or cross of size ``body`` is made with that takes ``need``."""
    wide, deep = _inches(need)
    made = {body}
    for name in fittings(body):
        of, _, size = name.partition("-")
        if of == kind and size:
            made.add(size)
    fit = [s for s in made if _inches(s)[0] >= wide and _inches(s)[1] >= deep and adapters(s, need)]
    return min(fit, key=_area, default=body)


def cut_in(size: str, branch: str, maker: str = "") -> RacewayPart | None:
    """The tee that is cut into the side of a raceway already in place.

    Parameters
    ----------
    size
        The raceway it is cut into.
    branch
        The raceway that leaves it. One this size fits every raceway as wide, except where a maker
        sells one for ``size`` alone.
    maker
        Only this maker's.

    Returns
    -------
    RacewayPart | None
        The part, or None where no one makes it.
    """
    own = part(f"{size}-cut-in-tee-{branch}", maker)
    if own is not None or any(p.size == size and p.piece.startswith("cut-in-tee-")
                              for p in parts(maker)):  # fmt: skip
        return own
    (wide, deep), (across, down) = _inches(size), _inches(branch)
    return part(f"{branch}-cut-in-tee", maker) if across <= wide and down <= deep else None


@keywords("cut_in")
def junction(
    kind: str, arms: Sequence[tuple[float, float]], sizes: Sequence[str], *, cut_in: bool = False
) -> Junction | None:
    """What is made where raceways of these sizes meet.

    Parameters
    ----------
    kind
        ``bend``, ``tee``, ``cross``, or anything else for two runs in line.
    arms
        The direction of each run from the point, as unit vectors.
    sizes
        The size of each run.
    cut_in
        Whether a tee is cut into the side of the run through it, so that its branch has the size of
        the raceway it takes.

    Returns
    -------
    Junction | None
        The fitting and its adapters, or None where no adapters join the sizes. For two runs in line
        there is no fitting: the first arm's chain goes from its own size to the other's.
    """
    big, small = max(sizes, key=_area), min(sizes, key=_area)
    if kind not in ("bend", "tee", "cross"):
        chain = adapters(sizes[0], sizes[-1])
        if chain is None:
            return None
        return Junction(big, tuple(sizes), (chain if len(chain) > 1 else (), ()))
    if kind == "bend":
        body, mouths = small, tuple(small for _ in sizes)
    else:
        body = big
        across = _branches(arms, sizes, big)
        need = max((sizes[i] for i in across), key=_area, default=big)
        branch = need if cut_in else _exit(kind, body, need)
        mouths = tuple(branch if i in across else body for i in range(len(sizes)))
    chains = []
    for mouth, size in zip(mouths, sizes, strict=True):
        chain = adapters(mouth, size)
        if chain is None:
            return None
        chains.append(chain if len(chain) > 1 else ())
    return Junction(body, mouths, tuple(chains))


def _branches(
    arms: Sequence[tuple[float, float]], sizes: Sequence[str], big: str
) -> frozenset[int]:
    """The arms of a tee or cross that are its branches: not the straight run through it, which is
    the one with the largest raceway. None are where no two arms are in line."""
    lines = [(i, j) for i, a in enumerate(arms) for j, b in enumerate(arms)
             if i < j and a[0] * b[0] + a[1] * b[1] < -1 + PARALLEL]  # fmt: skip
    if not lines:
        return frozenset()
    i, j = max(lines, key=lambda ij: sum(sizes[k] == big for k in ij))
    return frozenset(range(len(arms))) - {i, j}


def size_slug(width_mm: float, depth_mm: float) -> str:
    """The raceway size with this inside width and depth.

    Parameters
    ----------
    width_mm
        The width.
    depth_mm
        The depth.

    Returns
    -------
    str
        Its slug, ``12x4``, or "" where no one makes it.
    """
    from .raceways import sizes

    return next((s.slug for s in sizes() if abs(s.width_mm - width_mm) < 1
                 and abs(s.depth_mm - depth_mm) < 1), "")  # fmt: skip


def _mouths(c: Component) -> tuple[str, ...]:
    """The size at each arm of a fitting, "" for one that is not made."""
    depths = c.arm_depths_mm or (c.depth_mm,) * len(c.arm_widths_mm)
    return tuple(size_slug(w, d) for w, d in zip(c.arm_widths_mm, depths, strict=True))


def piece(c: Component) -> str:
    """A raceway fitting as the parts list names it, with the smaller size it takes where it has
    one: ``tee-6x4``, ``reducer-6x4``, ``bend-90``.

    Parameters
    ----------
    c
        The fitting.

    Returns
    -------
    str
        The piece.
    """
    if c.kind == "bend" or c.kind in _SHORT:
        return f"{c.kind}-{90 if c.angle_deg is None else round(c.angle_deg)}"
    if c.kind not in ("tee", "cross", "reducer"):
        return c.kind
    if "cut-in-tee" in c.fitted:
        return f"cut-in-tee-{min((s for s in _mouths(c) if s), key=_area)}"
    side = ""
    if c.arm_offsets_mm:
        side = "-dual" if len(c.arms) > 2 else "-right" if c.arm_offsets_mm[0] > 0 else "-left"
    known = [s for s in _mouths(c) if s]
    small = min(known, key=_area, default="")
    own = size_slug(c.product.width_mm, c.product.depth_mm)
    return f"{c.kind}-{small}{side}" if small and small != own else c.kind


def _joints(c: Component, slug: str, count: int) -> list[str]:
    """The sizes of the junction kits a component takes: one for each of its arms, by the size
    there."""
    mouths = [m or slug for m in _mouths(c)] if c.arm_widths_mm else []
    return [mouths[i] if i < len(mouths) else slug for i in range(count)]


@keywords("expandable")
def order_list(layout: Layout, maker: str, *, expandable: bool = False,
               raised_floor: RaisedFloor | None = None) -> tuple[OrderLine, ...]:  # fmt: skip
    """A layout's fiber raceway as an order from one maker. Its straight runs are cut at that
    maker's length, except on a pathway that sets its own (``Pathway.section_mm``). The bracket
    that holds it to a trapeze has no number, since that depends on the strut; one that hangs from
    its own rod has (``Pathway.held_by``). Rods and struts are in ``assemblies.bom``.

    Parameters
    ----------
    layout
        The layout.
    maker
        The maker's slug.
    expandable
        Whether a run's last length, where it is one the maker's expandable section covers, is that
        section and not a straight one cut on site.
    raised_floor
        The raised floor the raceways run under, whose pedestals hold those with a
        ``post-bracket``.

    Returns
    -------
    tuple[OrderLine, ...]
        The lines, by size and part, those with no number last.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3500))
    >>> hall.pathways.append(Pathway("FR-1", ((1000, 1000), (7000, 1000), (7000, 5000)),
    ...                              product="generic:raceway-6x4", elevation_mm=2600))
    >>> for line in order_list(hall, "fiberrunner")[:3]:
    ...     print(line.quantity, line.number, line.slug)
    1 FRRA6X4LYL 6x4-bend-90
    3 FRBC6X4LYL 6x4-junction
    4 FR6X4YL10 6x4-straight
    """
    from .assemblies import occurrences
    from .components import carrier_of

    own = next((m for m in makers() if m.slug == maker), None)
    if own is None:
        parts(maker)  # says which makers there are
        return ()
    cut = replace(layout, pathways=[
        replace(w, section_mm=own.section_mm)
        if w.section_mm is None and carrier_of(w)[0] == "raceway" else w
        for w in layout.pathways])  # fmt: skip
    count: Counter[tuple[str, str]] = Counter()
    from .components import components

    pieces = components(cut)
    if raised_floor is not None:
        from .underfloor import on_posts

        pieces = on_posts(raised_floor, cut, pieces)
    for c, occurrence in _with_types(pieces, occurrences(cut, pieces)):
        size = size_slug(c.product.width_mm, c.product.depth_mm)
        name = size or f"{c.product.width_mm:g}x{c.product.depth_mm:g}mm"
        for line in occurrence.lines:
            if not line.part.slug.startswith("generic:raceway-"):
                continue  # rods, struts and nuts are not the raceway maker's
            slug = line.part.slug.removeprefix("generic:raceway-")
            if slug == "junction":
                for at in _joints(c, name, round(line.quantity)):
                    count[f"{at}-junction", "Raceway junction kit"] += 1
                continue
            if expandable and slug.endswith("-straight") and c.kind == "segment" and _expands(
                    size, maker, c.length_mm):  # fmt: skip
                count[f"{size}-expandable", "Expandable section"] += 1
                continue
            each = 1 if line.part.unit != "each" else math.ceil(line.quantity - EPS)
            label = line.part.name.partition(", generic:")[0]
            count[slug, label] += each
    lines = []
    for (slug, label), n in count.items():
        size, _, branch = slug.partition("-cut-in-tee-")
        found = cut_in(size, branch, maker) if branch else part(slug, maker)
        lines.append(OrderLine(n, found.number if found else "", slug, label))
    return tuple(sorted(lines, key=lambda x: (not x.number, _order(x.slug))))


def _expands(size: str, maker: str, length_mm: float) -> bool:
    given = data.load("raceway_parts")["expandable"]["length_mm"]
    return given[0] <= length_mm <= given[1] and part(f"{size}-expandable", maker) is not None


def _order(slug: str) -> tuple[int, str]:
    size = slug.partition("-")[0]
    return (_area(size) if _is_size(size) else 0), slug


def _with_types(comps: Sequence[Component], made: Sequence[Any]) -> list[tuple[Component, Any]]:
    types = {o.key: o.type for o in made}
    return [(c, types[c.key]) for c in comps if c.carrier == "raceway" and c.key in types]
