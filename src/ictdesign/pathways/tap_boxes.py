"""Tap boxes: where each cabinet's circuits leave the busways over its row (#994, #1139).

A track busway feeds a cabinet through a tap box that plugs into it, with one circuit in each here.
``tap_boxes`` works out how many circuits a feed takes, chooses the smallest box that carries one,
and hangs each box under its busway as near over the middle of its cabinet as the boxes beside it
let it. No two are closer than their size, none hangs in a tray, another busway or what holds them
up, and a cabinet
with no room for one is named:

>>> from ictdesign.pathways.services import RowService, over_row
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> row = RackGroup("row-1", "Row 1")
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [PlacedRack(Rack(cabinet, name=f"A{n}"), 1000 + 600 * n, 1000, "south", row)
...          for n in range(1, 5)]
>>> lay = Layout(Floor("Hall", rect(0, 0, 6000, 4000), ceiling_mm=4500), racks=racks)
>>> lay = over_row(lay, "Row 1", [RowService("ac-busway", 500, 3000, name="Row 1 A")])
>>> boxes, problems = tap_boxes(lay, [Tap(f"A{n}", "Row 1 A", 50) for n in range(1, 5)])
>>> [(b.rack, b.size, b.box_mm[0]) for b in boxes]
[('A1', 'tap-63a', 1835.5), ('A2', 'tap-63a', 2293.5), ('A3', 'tap-63a', 2893.5), ('A4', 'tap-63a', 3351.5)]
>>> problems
[]

The first and the last keep off the hangers at the busway's ends. Two circuits for each cabinet
would take 826 mm of busway for every 600 mm of row:

>>> boxes, problems = tap_boxes(lay, [Tap(f"A{n}", "Row 1 A", 90) for n in range(1, 5)],
...                             size="tap-63a")
>>> len(boxes), problems[0].message
(4, 'Row 1 A has no room under it for 4 of its 8 tap boxes, for A1 and 2 more: each takes 413 mm of it, clear of its hangers.')

Sizes are in ``data/busway.toml``. The whips to the cabinets are ``pathways.connections``'s, and start
over the cabinet wherever its box is.
"""  # noqa: E501 (one line of output)

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..errors import pick
from ..geometry.plan import Box, bounding_box, boxes_overlap, grow_box
from ..precision import COINCIDENT_MM, EPS, fmt
from ..problems import Problem
from .services import as_made, as_pathways, nearest_lane

if TYPE_CHECKING:
    from ..spaces.floor import Layout, Pathway

__all__ = ["Tap", "TapBox", "tap_boxes", "tap_kg_per_m", "tap_size"]

_LAYERS = (", and something hangs too close below. Larger busways, or fewer, would hang side "
           "by side with room under each")  # fmt: skip
_GAP_MM = 10.0  # between a box and the strut or rod that holds a busway up
_BESIDE = 0.5  # how far past its cabinet's sides a box may hang, as a share of the width


@dataclass(frozen=True, slots=True)
class Tap:
    """What a cabinet, by name, takes from one busway (``run``): ``amperage_a`` is the rating its
    circuits need together."""

    rack: str
    run: str
    amperage_a: float


@dataclass(frozen=True, slots=True)
class TapBox:
    """One tap box under a busway: the ``run`` it plugs into, the ``rack`` and which of its
    circuits there it feeds, its ``size`` in ``data/busway.toml``, its box in plan, the height of
    its underside, its own height and its weight."""

    name: str
    run: str
    rack: str
    circuit: int
    size: str
    box_mm: Box
    elevation_mm: float
    height_mm: float
    weight_kg: float


def tap_size(amperage_a: float, size: str = "") -> tuple[str, int]:
    """The tap box for a feed, and how many it takes, one for each circuit.

    >>> tap_size(50), tap_size(115), tap_size(200), tap_size(115, "tap-63a")
    (('tap-63a', 1), ('tap-125a', 1), ('tap-125a', 2), ('tap-63a', 2))

    Parameters
    ----------
    amperage_a
        The rating the feed needs.
    size
        A size to use; by default the smallest that carries it in one circuit, or the largest.

    Returns
    -------
    tuple[str, int]
        The size's slug and the number of boxes.
    """
    known = by_slug("busway", "tap_box")
    if not size:
        by = sorted(known, key=lambda k: known[k]["amperage_a"])
        size = next((k for k in by if known[k]["amperage_a"] >= amperage_a - EPS), by[-1])
    each = pick(known, size, "tap box")["amperage_a"]
    return size, max(1, math.ceil(amperage_a / each - EPS))


def tap_boxes(layout: Layout, taps: Iterable[Tap], *,
              size: str = "") -> tuple[list[TapBox], list[Problem]]:  # fmt: skip
    """A tap box for each circuit from the busways to the cabinets.

    Parameters
    ----------
    layout
        The layout, with its busways over the rows.
    taps
        What each cabinet takes from which busway.
    size
        The size of box; by default the smallest that does for each feed.

    Returns
    -------
    tuple[list[TapBox], list[Problem]]
        The boxes, and a ``tap-box`` warning for each busway that has no room for some of them,
        which names their cabinets.
    """
    from ..spaces.keys import rack_name

    held = _supports(layout)
    ways = [as_made(w) for w in [*layout.pathways, *as_pathways(layout)] if w.elevation_mm >= 0]
    runs = {w.name: w for w in ways if w.product.startswith("busway:")}
    racks = {rack_name(layout, p): p.box_mm for p in layout.racks}
    by: dict[str, list[Tap]] = defaultdict(list)
    for t in taps:
        if t.run in runs and t.rack in racks:
            by[t.run].append(t)
    out: list[TapBox] = []
    problems = []
    for name, mine in by.items():
        made, missing, long = _on(runs[name], mine, racks, ways, held, size)
        out += made
        if missing:
            who = list(dict.fromkeys(missing))
            some = f"{who[0]} and {len(who) - 1} more" if len(who) > 2 else " and ".join(who)
            n = len(missing)
            problems.append(Problem(
                "tap-box", f"{name} has no room under it for {n} of its {n + len(made)} tap boxes, "
                f"for {some}: each takes {fmt(long, 'length_mm', places=0)} of it, "
                f"clear of its hangers{'' if made else _LAYERS}.", (name, *who),
                "warning"))  # fmt: skip
    return out, problems


def tap_kg_per_m(layout: Layout) -> dict[str, float]:
    """What the tap boxes under each busway add to a meter of it, and the risers and valves on each
    pipe (``service_fittings``), by the run's name.

    Parameters
    ----------
    layout
        The layout, with its ``tap_boxes`` and ``service_fittings``.

    Returns
    -------
    dict[str, float]
        The weight of them over its length, in kg/m; no entry for a run with none.
    """
    if not (layout.tap_boxes or layout.service_fittings):
        return {}
    long = {r.name: math.dist(*r.points) / 1000 for r in layout.service_runs}
    long |= {w.name: sum(math.dist(a, b) for a, b in pairwise(w.points)) / 1000
             for w in layout.pathways}  # fmt: skip
    kg: dict[str, float] = defaultdict(float)
    each = [(b.run, b.weight_kg) for b in layout.tap_boxes]
    for run, weight_kg in each + [(f.run, f.weight_kg) for f in layout.service_fittings]:
        if long.get(run):
            kg[run] += weight_kg / long[run]
    return dict(kg)


def _supports(layout: Layout) -> list[tuple[Box, float, float]]:
    """The struts and rods of the trapezes over the floor: each one's box and heights."""
    from ..supports.strut import rod
    from .trapezes import trapezes

    out = []
    for t in trapezes(layout, share=True):
        for m in t.frame.members:
            line = t.at.point(*m.start), t.at.point(*m.end)
            out.append((grow_box(bounding_box(line), m.section.width_mm / 2), m.underside_mm,
                        m.z_mm))  # fmt: skip
        for h in t.frame.hangers:
            at = t.at.point(h.x_mm, h.y_mm)
            out.append((grow_box((*at, *at), rod(h.size).diameter_mm / 2), h.bottom_mm, h.top_mm))
    return out


def _on(w: Pathway, taps: Sequence[Tap], racks: dict[str, Box], ways: Sequence[Pathway],
        held: Sequence[tuple[Box, float, float]],
        size: str) -> tuple[list[TapBox], list[str], float]:  # fmt: skip
    """The boxes under one busway, the cabinets that got none for a circuit, and the longest."""
    (ax, ay), (bx, by) = w.points[0], w.points[-1]
    k = 0 if ay == by else 1  # the axis it runs along
    at, (lo, hi) = (ay if k == 0 else ax), sorted((ax, bx) if k == 0 else (ay, by))
    jobs = []  # the last place it may end, the first it may start, where it is wanted
    for t in taps:
        slug, many = tap_size(t.amperage_a, size)
        row, box = by_slug("busway", "tap_box")[slug], racks[t.rack]
        a, b = box[k], box[k + 2]
        long, past = float(row["length_mm"]), (b - a) * _BESIDE
        for n in range(many):
            want = (a + b) / 2 + (n - (many - 1) / 2) * long
            jobs.append((min(b + past, hi), max(a - past, lo), want, n + 1, t.rack, slug))
    placed: list[tuple[float, float, tuple[float, float, float, int, str, str]]] = []
    missing, longest, free = [], 0.0, lo
    shut: dict[str, list[tuple[float, float]]] = {}
    for job in sorted(jobs, key=lambda j: (j[2], j[4])):
        end, start, _, _, rack, slug = job
        row = by_slug("busway", "tap_box")[slug]
        long, longest = float(row["length_mm"]), max(longest, float(row["length_mm"]))
        if slug not in shut:
            shut[slug] = _in_the_way(w, at, k, row, ways, held)
        first = max(start, free)
        mid = nearest_lane(first + long / 2, long / 2, (first, end), shut[slug])
        if end - first < long - COINCIDENT_MM or mid is None:
            missing.append(rack)
            continue
        placed.append((mid - long / 2, long, job))
        free = mid + long / 2
    out = []
    after = math.inf
    for x, long, (end, _, want, n, rack, slug) in reversed(placed):  # each back over its cabinet
        mid = nearest_lane(max(want, x + long / 2), long / 2, (x, min(end, after)), shut[slug])
        x = x if mid is None else mid - long / 2
        after = x
        row = by_slug("busway", "tap_box")[slug]
        half, high = row["width_mm"] / 2, float(row["height_mm"])
        box = (x, at - half, x + long, at + half) if k == 0 else (at - half, x, at + half, x + long)
        out.append(TapBox(f"{rack} tap {w.name.rpartition(' ')[2]}{f'-{n}' * (n > 1)}", w.name,
                          rack, n, slug, _tidy(box),
                          round(w.elevation_mm - high, 1), high,
                          float(row["weight_kg"])))  # fmt: skip
    return out[::-1], missing, longest


def _tidy(b: Box) -> Box:
    return round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1)


def _in_the_way(w: Pathway, at: float, k: int, row: dict[str, Any], ways: Sequence[Pathway],
                held: Sequence[tuple[Box, float, float]]) -> list[tuple[float, float]]:  # fmt: skip
    """The stretches of a busway that something hangs too close under."""
    half, low = row["width_mm"] / 2, w.elevation_mm - row["height_mm"]
    lane = [0.0, 0.0, 0.0, 0.0]
    lane[k], lane[k + 2], lane[1 - k], lane[3 - k] = -math.inf, math.inf, at - half, at + half
    strip = (lane[0], lane[1], lane[2], lane[3])
    out = [(b[k], b[k + 2]) for o in ways if o.name != w.name
           and o.elevation_mm < w.elevation_mm and o.elevation_mm + o.depth_mm > low
           for b in o.boxes() if boxes_overlap(strip, b)]  # fmt: skip
    return out + [(b[k] - _GAP_MM, b[k + 2] + _GAP_MM) for b, under, top in held
                  if under < w.elevation_mm and top > low and boxes_overlap(strip, b)]  # fmt: skip
