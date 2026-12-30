"""J-hooks: how many cables each size holds, the load on it, and what fastens it.

A hook can be within its cable count and over its load, and the clip that holds it to a rod or
a pedestal is often weaker than the hook. So ``check_hook`` checks three things together, at
the distance between hooks that is really built: the **count** of cables, the load on the
**hook**, and the load on its **fastener**. ``check_tree`` does the same for hooks stacked on
one bracket, which has a load limit of its own, and ``check_hooks`` for every J-hook pathway
of a layout.

The counts and ratings are by maker, in ``data/jhooks.toml`` with their sources. With no
``maker`` given, each check takes the lowest of the makers on file, so any of them will do.
Makers list Cat 5e, Cat 6 and Cat 6A. A cable they don't list may fill ``OTHER_FILL_PCT`` of the
hook's round cross section, a design default well below their counts.

>>> from ictdesign.cabling.cables import CableLine
>>> hook_count(2, "cat6a"), hook_count(2, "cat6a", maker="nvent")
(25, 35)
>>> found = check_hook(4, [CableLine.of("cat5e", 300)], spacing_m=1.5, maker="eaton")
>>> found.cables, found.holds, found.cable_kg, found.hook_kg
(300, 300, 14.73, 13.61)
>>> [p.kind for p in found.problems]
['hook-load', 'fastener-load']

Loops, U-hooks, double J-hooks, slings and bridle rings are ``open_supports``. Each is a product
too, such as ``generic:u-hook-8``, and ``check_open`` checks one. Some have no published load, and
the check says so:

>>> found = check_open("u-hook-8", [CableLine.of("cat6a", 200)])
>>> found.holds, found.cable_kg, [p.kind for p in found.problems]
(215, 14.51, ['load-unknown'])

Every figure needs validation (pending) against the product bought.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import combinations, pairwise
from typing import TYPE_CHECKING

from .. import data
from .._frozen import read_only
from ..errors import ICTDesignError
from ..precision import EPS, fmt
from ..problems import Problem
from ..units import in2_to_mm2, in_to_mm, lb_to_kg

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine
    from ..spaces.floor import Layout
    from .components import Component

__all__ = [
    "MAX_SPACING_M", "OTHER_FILL_PCT", "SPACING_M", "Fastener", "HookCheck", "HookError",
    "HookRating", "OpenSupport", "Tree", "TreeCheck", "check_climbs", "check_hook",
    "check_hooks", "check_open",
    "check_tree", "fastener", "fasteners", "holds", "holds_open", "hook_count", "hook_ratings",
    "makers", "open_supports", "size_text", "sizes_in", "trees",
]  # fmt: skip

SPACING_M = 1.2192  # 4 ft: the library's default distance between hooks
MAX_SPACING_M = 1.524  # 5 ft
_SPACING_SOURCE = (
    "ANSI/TIA-569-E: non-continuous supports of open cable at most 1.5 m (5 ft) "
    "apart, as nVent, Panduit and Belden cite it (needs validation, pending)"
)
OTHER_FILL_PCT = 40.0  # data/ceiling_assumptions.toml hook-fill
_STACK_ALONG_MM, _STACK_ACROSS_MM = 50.0, 150.0  # hooks this close in plan share a bracket


class HookError(ICTDesignError):
    """A hook size, maker or fastener that the library has no figures for."""


@dataclass(frozen=True, slots=True)
class HookRating:
    """One maker's hook: its ``size_in``, how many cables of each type it is listed for
    (``counts``) and the load it is rated for."""

    maker: str
    size_in: float
    counts: tuple[tuple[str, int], ...]
    load_kg: float
    source: str


@dataclass(frozen=True, slots=True)
class Fastener:
    """What holds a hook to the building: the ``structure`` it takes, its rated load, the
    ``higher_kg`` its maker gives elsewhere for the same part, the largest hook it is made for,
    and whether it needs a support wire of its own (``extra_wire``)."""

    slug: str
    maker: str
    name: str
    structure: str
    load_kg: float
    source: str
    higher_kg: float | None = None
    largest_hook_in: float | None = None
    extra_wire: bool = False


@dataclass(frozen=True, slots=True)
class OpenSupport:
    """A loop, U-hook, double J-hook, sling or bridle ring: its ``width_in``, how many cables of
    each type it is listed for, the area cables may lie in, and its rated load with its own
    mounting (None where its maker publishes none)."""

    slug: str
    name: str
    maker: str
    width_in: float
    counts: tuple[tuple[str, int], ...]
    area_mm2: float
    load_kg: float | None
    source: str


@dataclass(frozen=True, slots=True)
class Tree:
    """Hooks stacked on one bracket: how many ``sides`` and ``tiers`` it comes with at most, the
    load each hook adds to what it may carry, and the most it may carry (``most_kg``)."""

    slug: str
    name: str
    fastener: str
    sides: int
    tiers: int
    per_hook_kg: float
    most_kg: float | None
    source: str

    def load_kg(self, hooks: int) -> float:
        """What a tree of this many hooks may carry."""
        return min(self.per_hook_kg * hooks, self.most_kg or math.inf)


@dataclass(frozen=True, slots=True)
class HookCheck:
    """One hook checked: the ``cables`` on it and how many of that mix it ``holds``, the weight of
    cable on it (``cable_kg``, over ``spacing_m``) with its ratings (None where there is none), and
    the ``problems``."""

    name: str
    size_in: float
    cables: int
    holds: int
    spacing_m: float
    cable_kg: float
    hook_kg: float | None
    fastener_kg: float | None
    problems: tuple[Problem, ...]


@dataclass(frozen=True, slots=True)
class TreeCheck:
    """A tree checked: each of its ``hooks``, all their cable (``cable_kg``), the most the tree may
    carry (``tree_kg``), and every problem found."""

    name: str
    hooks: tuple[HookCheck, ...]
    cable_kg: float
    tree_kg: float
    problems: tuple[Problem, ...]


@cache
def _hooks() -> tuple[HookRating, ...]:
    return tuple(HookRating(r["maker"], r["size_in"], tuple(r["counts"].items()),
                            round(lb_to_kg(r["load_lb"]), 2), r["source"])
                 for r in data.rows("jhooks", "hook"))  # fmt: skip


@cache
def fasteners() -> tuple[Fastener, ...]:
    """Every maker's fasteners."""
    return tuple(Fastener(r["kind"], r["maker"], r["name"], r["structure"],
                          round(lb_to_kg(r["load_lb"]), 2), r["source"],
                          round(lb_to_kg(r["higher_lb"]), 2) if "higher_lb" in r else None,
                          r.get("largest_hook_in"), r.get("extra_wire", False))
                 for r in data.rows("jhooks", "fastener"))  # fmt: skip


@cache
@read_only
def open_supports() -> dict[str, OpenSupport]:
    """Every other support of open cable, by slug.

    >>> list(open_supports())[:4]
    ['u-hook-8', 'u-hook-12', 'double-jhook-7', 'sling-6x4']
    """
    return {
        s: OpenSupport(s, r["name"], r["maker"], r["width_in"], tuple(r.get("counts", {}).items()),
                       in2_to_mm2(r["area_in2"]) if "area_in2" in r
                       else math.pi / 4 * in_to_mm(r["width_in"]) ** 2,
                       round(lb_to_kg(r["load_lb"]), 2) if "load_lb" in r else None, r["source"])
        for s, r in data.by_slug("jhooks", "open").items()
    }  # fmt: skip


@cache
@read_only
def trees() -> dict[str, Tree]:
    """Every J-hook tree, by slug."""
    return {
        s: Tree(s, r["name"], r["fastener"], r["sides"], r["tiers"],
                round(lb_to_kg(r["load_lb_per_hook"]), 2),
                round(lb_to_kg(r["most_lb"]), 2) if "most_lb" in r else None, r["source"])
        for s, r in data.by_slug("jhooks", "tree").items()
    }  # fmt: skip


def makers() -> tuple[str, ...]:
    """The makers with hooks on file.

    >>> makers()
    ('nvent', 'panduit', 'eaton')
    """
    return tuple(dict.fromkeys(h.maker for h in _hooks()))


def sizes_in(maker: str = "") -> tuple[float, ...]:
    """The hook sizes on file, in inches: all of them, or one maker's.

    >>> sizes_in()
    (0.75, 1, 1.3125, 2, 3, 4)
    """
    return tuple(sorted({h.size_in for h in _hooks() if maker in ("", h.maker)}))


def _maker(maker: str) -> None:
    if maker and maker not in makers():
        raise HookError(f"No J-hooks by {maker!r}: use one of {', '.join(makers())}.")


def hook_ratings(size_in: float, maker: str = "") -> tuple[HookRating, ...]:
    """Every rating on file for hooks of a size: all makers', or one's."""
    _maker(maker)
    found = tuple(h for h in _hooks()
                  if abs(h.size_in - size_in) <= EPS and maker in ("", h.maker))  # fmt: skip
    if not found:
        sizes = ", ".join(f"{s:g}" for s in sizes_in(maker))
        raise HookError(f"No {size_in:g} in J-hook{' by ' + maker if maker else ''} on file: the "
                        f"sizes are {sizes} in.")  # fmt: skip
    return found


def hook_count(size_in: float, cable_type: str, maker: str = "") -> int | None:
    """How many cables of one type a hook is listed for, the lowest of the makers when none is
    named; None when no maker lists that type for the size."""
    counts = [dict(h.counts)[cable_type] for h in hook_ratings(size_in, maker)
              if cable_type in dict(h.counts)]  # fmt: skip
    return min(counts, default=None)


def fastener(slug: str, maker: str = "") -> Fastener:
    """A fastener by slug: one maker's, or the lowest rated of the makers', with the smallest
    ``largest_hook_in`` any of them gives.

    >>> fastener("rod-clip").load_kg, fastener("rod-clip", "eaton").load_kg
    (6.8, 11.34)
    """
    _maker(maker)
    every = [f for f in fasteners() if f.slug == slug]
    if not every:
        slugs = ", ".join(dict.fromkeys(f.slug for f in fasteners()))
        raise HookError(f"No J-hook fastener {slug!r}: use one of {slugs}.")
    found = [f for f in every if maker in ("", f.maker)] or every
    low = min(found, key=lambda f: f.load_kg)
    largest = min((f.largest_hook_in for f in found if f.largest_hook_in), default=None)
    return replace(low, largest_hook_in=largest, extra_wire=any(f.extra_wire for f in found))


def _share(area_mm2: float, line: CableLine, count: int | None, fill_pct: float | None) -> float:
    """The share of a support one cable of a line takes up, by its count or else by area."""
    if count and fill_pct is None:
        return 1 / count
    pct = OTHER_FILL_PCT if fill_pct is None else fill_pct
    return line.area_each_mm2 / (area_mm2 * pct / 100)


def _holds(lines: Sequence[CableLine], share: Callable[[CableLine], float]) -> int:
    n = sum(ln.count for ln in lines)
    return math.floor(n / sum(share(ln) * ln.count for ln in lines) + EPS) if n else 0


def _open(slug: str) -> OpenSupport:
    if slug not in open_supports():
        raise HookError(f"No open cable support {slug!r}: use one of {', '.join(open_supports())}.")
    return open_supports()[slug]


def holds_open(slug: str, lines: Sequence[CableLine], *, fill_pct: float | None = None) -> int:
    """How many cables of the lines' mix one of ``open_supports`` holds.

    >>> from ictdesign.cabling.cables import CableLine
    >>> [holds_open(s, [CableLine.of("cat6a", 1)]) for s in ("sling-6x4", "loop-5")]
    [210, 111]
    """
    one = _open(slug)
    counts = dict(one.counts)
    return _holds(lines, lambda ln: _share(one.area_mm2, ln, counts.get(ln.cable_type or ""),
                                           fill_pct))  # fmt: skip


def holds(size_in: float, lines: Sequence[CableLine], maker: str = "", *,
          fill_pct: float | None = None) -> int:  # fmt: skip
    """How many cables of the lines' mix a hook holds.

    Parameters
    ----------
    size_in
        The hook's size in inches.
    lines
        The cables; only their proportions matter.
    maker
        Whose counts to use; the lowest on file when empty.
    fill_pct
        A fill limit to use for every cable in place of the makers' counts, as an owner's
        standard may ask.

    Returns
    -------
    int
        The count, 0 with no cables.

    Examples
    --------
    >>> from ictdesign.cabling.cables import CableLine
    >>> mix = [CableLine.of("cat6", 30), CableLine.of("cat6a", 10)]
    >>> holds(2, mix), holds(2, mix, fill_pct=25)
    (38, 16)
    """
    area_mm2 = math.pi / 4 * in_to_mm(size_in) ** 2
    return _holds(lines, lambda ln: _share(
        area_mm2, ln, hook_count(size_in, ln.cable_type, maker) if ln.cable_type else None,
        fill_pct))  # fmt: skip


def size_text(size_in: float) -> str:
    """A hook's size as makers write it.

    >>> size_text(1.3125), size_text(4)
    ('1-5/16 in', '4 in')
    """
    whole, part = divmod(round(size_in * 16), 16)
    if not part:
        return f"{whole} in"
    k = math.gcd(part, 16)
    return f"{str(whole) + '-' if whole else ''}{part // k}/{16 // k} in"


def _weight(name: str, lines: Sequence[CableLine], spacing_m: float) -> tuple[float, list[Problem]]:
    unknown = [ln.label for ln in lines if ln.weight_kg_per_m is None]
    kg = sum(ln.weight_total_kg_per_m or 0.0 for ln in lines) * spacing_m
    if not unknown:
        return round(kg, 2), []
    return round(kg, 2), [
        Problem("cable-weight", f"{name}: no weight for {', '.join(unknown)}, so the load is too "
                "low: give weight_kg_per_m.", (name,), "warning")
    ]  # fmt: skip


def check_hook(size_in: float, lines: Sequence[CableLine], spacing_m: float = SPACING_M, *,
               fastener: str = "beam-clamp", maker: str = "", name: str = "J-hook",
               fill_pct: float | None = None) -> HookCheck:  # fmt: skip
    """Check one hook of a run: the count of cables, the load on the hook and on its fastener.

    Parameters
    ----------
    size_in
        The hook's size in inches.
    lines
        The cables on it.
    spacing_m
        The distance between hooks as built: each carries that length of cable.
    fastener
        What holds it, a slug of ``fasteners``.
    maker
        Whose figures to use; the lowest on file for each when empty.
    name
        What to call it in the problems.
    fill_pct
        A fill limit in place of the makers' counts.

    Returns
    -------
    HookCheck
        The figures and problems: ``hook-count``, ``hook-load``, ``fastener-load``,
        ``hook-fastener`` (not made for each other), ``hook-wire`` (needs its own support
        wire), ``hook-spacing`` and ``cable-weight``.
    """
    held = _fastener(fastener, maker)
    found, problems = _check_one(size_in, lines, spacing_m, held, maker, name, fill_pct)
    if found.cable_kg > held.load_kg + EPS:
        problems.append(Problem("fastener-load", f"{name}: {fmt(found.cable_kg, 'kg')} of cable on "
                                f"its {_lower(held.name)}, over the "
                                f"{fmt(held.load_kg, 'kg')} rating: bring the hooks closer or "
                                "use another fastener.", (name,),
                                source=held.source))  # fmt: skip
    return replace(found, problems=tuple(problems))


def check_open(slug: str, lines: Sequence[CableLine], spacing_m: float = SPACING_M, *,
               name: str = "", fill_pct: float | None = None) -> HookCheck:  # fmt: skip
    """Check a loop, U-hook, double J-hook, sling or bridle ring: its count and its load.

    Parameters
    ----------
    slug
        The support, one of ``open_supports``.
    lines
        The cables on it.
    spacing_m
        The distance between supports as built.
    name
        What to call it in the problems; its own name when empty.
    fill_pct
        A fill limit in place of the maker's counts.

    Returns
    -------
    HookCheck
        The figures and problems: ``hook-count``, ``hook-load``, ``load-unknown`` (its maker
        publishes no load), ``hook-spacing`` and ``cable-weight``.
    """
    one = _open(slug)
    label = f"{name} ({one.name})" if name else one.name
    name = name or one.name
    n, most = sum(ln.count for ln in lines), holds_open(slug, lines, fill_pct=fill_pct)
    kg, problems = _weight(name, lines, spacing_m)
    if n > most:
        problems.append(Problem("hook-count", f"{label}: {n} cables, and it holds {most}: "
                                "use a larger one or add a parallel run.", (name,),
                                source=one.source))  # fmt: skip
    if one.load_kg is None and n:
        problems.append(Problem("load-unknown", f"{label}: its maker publishes no load "
                                f"rating, and it carries {fmt(kg, 'kg')}: ask for one.", (name,),
                                "warning", one.source))  # fmt: skip
    elif one.load_kg is not None and kg > one.load_kg + EPS:
        problems.append(Problem("hook-load", f"{label}: {fmt(kg, 'kg')} of cable, over its "
                                f"{fmt(one.load_kg, 'kg')} rating: bring the supports closer or "
                                "add a parallel run.", (name,), source=one.source))  # fmt: skip
    if spacing_m > MAX_SPACING_M + EPS:
        problems.append(Problem("hook-spacing", f"{name}: supports {fmt(spacing_m, 'm')} apart, "
                                f"more than {MAX_SPACING_M:g} m.", (name,),
                                source=_SPACING_SOURCE))  # fmt: skip
    return HookCheck(name, one.width_in, n, most, spacing_m, kg, one.load_kg, one.load_kg,
                     tuple(problems))  # fmt: skip


def _fastener(slug: str, maker: str) -> Fastener:
    return fastener(slug, maker)


def _lower(s: str) -> str:
    return s[0].lower() + s[1:]


def _check_one(size_in: float, lines: Sequence[CableLine], spacing_m: float, held: Fastener,
               maker: str, name: str, fill_pct: float | None,
               ) -> tuple[HookCheck, list[Problem]]:  # fmt: skip
    """All of ``check_hook`` but the load on the fastener."""
    rated = min(hook_ratings(size_in, maker), key=lambda h: h.load_kg)
    n, most = sum(ln.count for ln in lines), holds(size_in, lines, maker, fill_pct=fill_pct)
    kg, problems = _weight(name, lines, spacing_m)
    size = size_text(size_in)
    if n > most:
        problems.append(Problem("hook-count", f"{name}: {n} cables, and the {size} hook "
                                f"holds {most}: use a larger hook or add a parallel run.",
                                (name,), source=rated.source))  # fmt: skip
    if kg > rated.load_kg + EPS:
        problems.append(Problem("hook-load", f"{name}: {fmt(kg, 'kg')} of cable on the "
                                f"{size} hook, over its {fmt(rated.load_kg, 'kg')} rating: "
                                "bring the hooks closer or add a parallel run.", (name,),
                                source=rated.source))  # fmt: skip
    if spacing_m > MAX_SPACING_M + EPS:
        problems.append(Problem("hook-spacing", f"{name}: hooks {fmt(spacing_m, 'm')} apart, more "
                                f"than {fmt(MAX_SPACING_M, 'm')}.", (name,),
                                source=_SPACING_SOURCE))  # fmt: skip
    if held.largest_hook_in and size_in > held.largest_hook_in + EPS:
        problems.append(Problem("hook-fastener", f"{name}: the {_lower(held.name)} is made for "
                                f"hooks up to {size_text(held.largest_hook_in)}, not "
                                f"{size}.", (name,), "warning", held.source))  # fmt: skip
    if held.extra_wire:
        problems.append(Problem("hook-wire", f"{name}: a hook on the {held.structure} needs a "
                                "support wire of its own.", (name,), "warning",
                                held.source))  # fmt: skip
    return HookCheck(name, size_in, n, most, spacing_m, kg, rated.load_kg, held.load_kg,
                     ()), problems  # fmt: skip


def check_tree(tree: str, tiers: Sequence[Sequence[tuple[float, Sequence[CableLine]]]],
               spacing_m: float = SPACING_M, *, maker: str = "",
               name: str = "J-hook tree") -> TreeCheck:  # fmt: skip
    """Check a tree of J-hooks: each hook, and all of them together on one bracket.

    Parameters
    ----------
    tree
        A slug of ``trees``: ``beam``, ``wall``, ``ceiling-3/8`` or ``ceiling-3/16``.
    tiers
        The hooks of each tier from the top, one a side: each its size in inches and its cables.
    spacing_m
        The distance between trees.
    maker
        Whose hooks; the lowest figures on file when empty. The trees' limits are nVent's.
    name
        What to call it in the problems.

    Returns
    -------
    TreeCheck
        Each hook's check, and the problems, with ``tree-load`` and ``tree-size`` for the tree.

    Examples
    --------
    >>> from ictdesign.cabling.cables import CableLine
    >>> data, security = [CableLine.of("cat6a", 60)], [CableLine.of("cat6", 30)]
    >>> t = check_tree("ceiling-3/16", [[(4, data), (4, data)], [(2, security)]])
    >>> t.cable_kg, t.tree_kg, t.problems
    (10.12, 81.65, ())
    """
    if tree not in trees():
        raise HookError(f"No J-hook tree {tree!r}: use one of {', '.join(trees())}.")
    kind = trees()[tree]
    held = replace(fastener(kind.fastener, maker), largest_hook_in=None, extra_wire=False)
    found: list[HookCheck] = []
    problems: list[Problem] = []
    for i, tier in enumerate(tiers, 1):
        for j, (size, lines) in enumerate(tier):
            label = f"{name} tier {i}{'ab'[j] if len(tier) == 2 else ''}"
            one, more = _check_one(size, lines, spacing_m, held, maker, label, None)
            found.append(replace(one, problems=tuple(more)))
            problems += more
    if len(tiers) > kind.tiers or any(len(t) > kind.sides for t in tiers):
        problems.append(Problem("tree-size", f"{name}: a {_lower(kind.name)[2:]} comes with up to "
                                f"{kind.tiers} tiers and {kind.sides} "
                                f"{'sides' if kind.sides > 1 else 'side'}.", (name,),
                                source=kind.source))  # fmt: skip
    kg, most = round(sum(h.cable_kg for h in found), 2), kind.load_kg(len(found))
    if kg > most + EPS:
        problems.append(Problem("tree-load", f"{name}: {fmt(kg, 'kg')} of cable, over the "
                                f"{fmt(most, 'kg')} the whole tree may carry.", (name,),
                                source=kind.source))  # fmt: skip
    return TreeCheck(name, tuple(found), kg, round(most, 2), tuple(problems))


def check_hooks(layout: Layout, cables: Mapping[str, Sequence[CableLine]], *,
                fastener: str | Mapping[str, str] = "beam-clamp", maker: str = "",
                parts: Sequence[Component] | None = None) -> list[HookCheck]:  # fmt: skip
    """Check every J-hook pathway of a layout at the distance between its hooks.

    Loops, U-hooks, slings and the like are checked with ``check_open``, each on its own
    mounting. Hooks of different pathways that line up, one above another or back to back, are
    taken to share one bracket, which carries them all: a tree's where ``trees`` has one for
    the fastener, else the fastener itself.

    Parameters
    ----------
    layout
        The layout.
    cables
        The cables in each J-hook pathway, by its name; a pathway left out is empty.
    fastener
        What holds the hooks (a slug of ``fasteners``), for all of them or by pathway name.
    maker
        Whose figures to use; the lowest on file when empty.
    parts
        The layout's components, when already worked out.

    Returns
    -------
    list[HookCheck]
        The most loaded hook of each pathway, by name.
    """
    from .components import components

    hooks: dict[str, list[Component]] = {}
    for c in components(layout) if parts is None else parts:
        if c.kind == "jhook":
            hooks.setdefault(c.pathway, []).append(c)
    unknown = sorted(set(cables) - set(hooks))
    if unknown:
        raise HookError(f"Not a J-hook pathway of the layout: {', '.join(unknown)}.")
    _borrow_ends(layout, hooks)
    out = []
    kg_per_m = {n: sum(ln.weight_total_kg_per_m or 0.0 for ln in cables.get(n, ())) for n in hooks}
    reach = {n: _reaches(own) for n, own in hooks.items()}
    for name in [n for n, own in hooks.items() if own[0].product.slug in open_supports()]:
        own = hooks.pop(name)  # it has its own mounting, so it shares no bracket
        gaps = [math.dist(a.points[0], b.points[0]) / 1000 for a, b in pairwise(own)]
        out.append(check_open(own[0].product.slug, cables.get(name, ()),
                              round(max(gaps, default=0.0), 3), name=name))  # fmt: skip
    for name, own in sorted(hooks.items()):
        slug = fastener if isinstance(fastener, str) else fastener.get(name, "beam-clamp")
        held = _fastener(slug, maker)
        gaps = [math.dist(a.points[0], b.points[0]) / 1000 for a, b in pairwise(own)]
        size = min(sizes_in(), key=lambda s: abs(in_to_mm(s) - own[0].width_mm))
        one, problems = _check_one(size, cables.get(name, ()), round(max(gaps, default=0.0), 3),
                                   held, maker, name, None)  # fmt: skip
        worst, sharing = 0.0, []
        for i, c in enumerate(own):
            also = {n: j for n, others in hooks.items() if n != name
                    for j, o in enumerate(others) if o is c or _stacked(c, o)}  # fmt: skip
            kg = kg_per_m[name] * reach[name][i]
            kg += sum(kg_per_m[n] * reach[n][j] for n, j in also.items())
            if kg > worst + EPS:
                worst = kg
                sharing = sorted(n for n, j in also.items() if hooks[n][j] is not c)
        most, on, source = held.load_kg, _lower(held.name), held.source
        shared = [t for t in trees().values() if t.fastener == slug] if sharing else []
        if shared:  # a tree's own bracket, in place of a single hook's fastener
            tree = min(shared, key=lambda t: t.load_kg(len(sharing) + 1))
            most, on, source = tree.load_kg(len(sharing) + 1), "bracket", tree.source
        if worst > most + EPS:
            others = f" with {', '.join(sharing)}" if sharing else ""
            problems.append(Problem("tree-load" if shared else "fastener-load",
                                    f"{name}{others}: {fmt(worst, 'kg')} of cable on one {on}, "
                                    f"over the {fmt(most, 'kg')} rating: bring the hooks closer or "
                                    "use another fastener.", (name, *sharing),
                                    source=source))  # fmt: skip
        out.append(replace(one, problems=tuple(problems)))
    return sorted(out, key=lambda c: c.name)


def _borrow_ends(layout: Layout, hooks: dict[str, list[Component]]) -> None:
    """Give each pathway the hook at its end that belongs to the pathway it runs on into, so its
    last span and that hook's load are counted."""
    from .components import SNAP_MM

    drawn = {n: list(own) for n, own in hooks.items()}

    def there(p: Sequence[float], own: Sequence[Component]) -> Component | None:
        return next((c for c in own if math.dist(c.points[0][:2], p) <= SNAP_MM), None)

    for w in layout.pathways:
        if w.name not in drawn:
            continue
        for p, at in ((w.points[0], 0), (w.points[-1], len(hooks[w.name]) + 1)):
            if there(p, drawn[w.name]):
                continue
            lent = next((c for n, own in drawn.items() if n != w.name and (c := there(p, own))
                         and c.product == drawn[w.name][0].product), None)  # fmt: skip
            if lent is not None:
                hooks[w.name].insert(at, lent)


def check_climbs(layout: Layout, names: Collection[str]) -> list[Problem]:
    """Every place where a J-hook pathway goes up or down to another one more steeply than
    45°, taken over the way to the next hook. A hook holds a cable up from below; it does not
    hold one that hangs down past it, so a vertical run needs a conduit, a tray or a cable grip.

    Parameters
    ----------
    layout
        The layout.
    names
        The J-hook pathways to check.

    Returns
    -------
    list[Problem]
        A ``climb`` problem for each such place.
    """
    from .components import SNAP_MM, carrier_of

    ways = [w for w in layout.pathways if w.name in names and carrier_of(w)[0] == "jhook"]
    out = []
    for a, b in combinations(ways, 2):
        prod = carrier_of(a)[1]
        most = (prod.spacing_m or prod.span_m) * 1000
        rise = abs(a.elevation_mm - b.elevation_mm)
        if rise <= most + EPS:
            continue
        for p in (a.points[0], a.points[-1]):
            if min(math.dist(p, b.points[0]), math.dist(p, b.points[-1])) <= SNAP_MM:
                out.append(Problem(
                    "climb", f"{a.name} to {b.name} goes straight up {fmt(rise, 'mm', places=0)}"
                    ": a hook holds cable from below, not cable that hangs past it. Take the "
                    "cables up in a conduit or a tray.", (a.name, b.name),
                    source="Ours: no steeper than 45° between two hooks (needs validation)",
                ))  # fmt: skip
    return out


def _reaches(own: Sequence[Component]) -> list[float]:
    """The length of cable on each hook of a pathway, in meters: half the way to each side."""
    gaps = [math.dist(a.points[0], b.points[0]) / 2000 for a, b in pairwise(own)]
    return [(gaps[i - 1] if i else 0.0) + (gaps[i] if i < len(gaps) else 0.0)
            for i in range(len(own))]  # fmt: skip


def _stacked(a: Component, b: Component) -> bool:
    """Whether two hooks are on one bracket: beside each other in plan on runs side by side."""
    (ax, ay, _), (bx, by, _) = a.points[0], b.points[0]
    (ux, uy), (vx, vy) = a.arms[0], b.arms[0]
    along, across = (bx - ax) * ux + (by - ay) * uy, (bx - ax) * uy - (by - ay) * ux
    return (abs(ux * vy - uy * vx) <= EPS and abs(along) <= _STACK_ALONG_MM
            and abs(across) <= _STACK_ACROSS_MM)  # fmt: skip
