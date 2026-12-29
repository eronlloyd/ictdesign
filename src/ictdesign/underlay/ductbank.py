"""A proposed duct bank read off a civil sheet into a site model (#743, phase 7).

``read_ductbank(civil)`` turns the duct bank a civil sheet proposes into a ``spaces.site.Site``
the rest of the library can check and route through:

* each closed outline on a structure layer is a hand hole or maintenance hole
  (``pathways.structures.Structure``) at its center, its tag the ``HH-n`` or ``MH-n`` written
  nearest it and its type the one of ``data/osp_structures.toml`` whose inside size matches
  the outline (and whose rating its label names, when two do);
* each line on a duct bank layer is a run (``pathways.underground.DuctRoute``) between the
  structures or buildings its ends reach, its name, ducts, trade size and cover read from its
  callout (``D-2: (4) 4" PVC DUCT BANK, 36" MIN COVER``); what a callout leaves out keeps the
  defaults, and is noted;
* the buildings (``spaces.site.SiteBuilding``) and the existing utilities
  (``Civil.utilities``) come along, so the duct bank's clearances can be checked.

``Reading.notes`` says what was assumed: a callout not found, an end that reaches nothing, a
structure whose size matches no type.

>>> from ictdesign.underlay import calibrate, linework, synth
>>> from ictdesign.underlay.features import read_civil
>>> s = synth(3, problems=("ducts",))
>>> cal = calibrate.two_points(s.to_page((0, 0)), (0, 0), s.to_page((100000, 0)), (100000, 0))
>>> r = read_ductbank(read_civil(s.pdf, cal))
>>> [(w.name, w.a, w.b, w.ducts) for w in r.site.pathways][:2]
[('D-1', 'Building A', 'MH-1', 2), ('D-2', 'MH-1', 'MH-2', 2)]
>>> [s.tag for s in r.site.structures], r.notes[0][:40]
(['MH-1', 'MH-2', 'MH-3', 'MH-4'], "Sweeps aren't shown on a plan: taken as ")
"""

import math
import re
from dataclasses import dataclass, field
from typing import Any

from ..geometry.plan import area_and_centroid, inside
from .features import Civil, distance_to_line

__all__ = ["Callout", "Reading", "parse_callout", "read_ductbank", "END_REACH_MM"]

Point = tuple[float, float]
END_REACH_MM = 1500.0  # how far a run's end may stop from the structure or building it meets
_TAG_REACH_MM = 8000.0  # how far a structure's tag may be written from it
_SIZE_TOLERANCE_MM = 60.0  # how near an outline's size must be to a structure type's
TRADE_MM = {"2": 53, "3": 78, "4": 103, "5": 129, "6": 155}  # trade size (in) -> metric designator

_CALLOUT = re.compile(
    r"^(?P<name>[A-Z]{1,3}-?\d+[A-Z]?)\s*:\s*\((?P<ducts>\d+)\)\s*(?P<size>\d)\s*(?:\"|”|IN)"
    r"(?P<rest>.*)$", re.I)  # fmt: skip
_COVER = re.compile(r"(\d+(?:\.\d+)?)\s*(?:\"|”|IN)\s*(?:MIN\.?\s*)?COVER", re.I)
_TAG = re.compile(r"^(?:HH|MH|PB|VLT)-?\d+[A-Z]?$", re.I)
_TIER = re.compile(r"\b(TIER[- ]?\d+|T\d{1,2}|H-?20)\b", re.I)


@dataclass(frozen=True, slots=True)
class Callout:
    """A duct bank run's callout: its ``name``, ``ducts``, trade ``size_in``, ``cover_mm``
    (None when not given), whether it is concrete ``encased`` and the ``text`` read."""

    name: str
    ducts: int
    size_in: str
    cover_mm: float | None
    encased: bool
    text: str


def parse_callout(text: str) -> Callout | None:
    """A run's callout, or None if the text isn't one.

    Parameters
    ----------
    text
        The text.

    Returns
    -------
    Callout | None
        The callout.

    Examples
    --------
    >>> c = parse_callout('D-2: (4) 4" PVC DUCT BANK, 36" MIN COVER')
    >>> c.name, c.ducts, c.size_in, c.cover_mm, c.encased
    ('D-2', 4, '4', 914.4, True)
    """
    m = _CALLOUT.match(text.strip())
    if not m:
        return None
    rest = m.group("rest")
    c = _COVER.search(rest)
    return Callout(
        m.group("name").upper(),
        int(m.group("ducts")),
        m.group("size"),
        round(float(c.group(1)) * 25.4, 1) if c else None,
        bool(re.search(r"DUCT\s*BANK|ENCASED|CONC", rest, re.I)),
        text.strip(),
    )


@dataclass
class Reading:
    """What was read: the ``site`` with its structures, runs, buildings and utilities, each
    run's ``callouts`` by name and ``notes`` on what was assumed."""

    site: Any  # spaces.site.Site
    callouts: dict[str, Callout] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _least_sweep_mm(size: int) -> float:
    """The least sweep radius the TIA-758 rule of ``pathways.underground`` allows a duct, mm,
    rounded up to a whole inch."""
    from ..pathways.underground import DuctRoute, rule

    inside_mm = DuctRoute("x", ((0, 0), (1, 0)), size=size).inside_mm
    return math.ceil(rule().sweep_factor * inside_mm / 25.4) * 25.4


def _type_for(width_mm: float, length_mm: float, label: str) -> str:
    from ..pathways.structures import structure_types

    tier = _TIER.search(label)
    want = re.sub(r"[^A-Z0-9]", "", tier.group(1).upper()).replace("TIER", "T") if tier else ""
    fits = []
    for t in structure_types():
        d = max(abs(t.inside_width_mm - width_mm), abs(t.inside_length_mm - length_mm))
        if d <= _SIZE_TOLERANCE_MM:
            rating = re.sub(r"[^A-Z0-9]", "", t.rating.upper()).replace("TIER", "T")
            fits.append((rating != want, d, t.slug))
    return min(fits)[2] if fits else ""


def _sides(points) -> tuple[float, float, float]:
    """An outline's short side, long side and the long side's direction (degrees)."""
    a, b, c = points[0], points[1], points[2]
    s1, s2 = math.dist(a, b), math.dist(b, c)
    (p, q) = (a, b) if s1 >= s2 else (b, c)
    ang = math.degrees(math.atan2(-(q[1] - p[1]), q[0] - p[0])) % 180
    return min(s1, s2), max(s1, s2), ang


def read_ductbank(civil: Civil, *, name: str = "Civil sheet") -> Reading:
    """The proposed duct bank on a civil sheet, as a site.

    Parameters
    ----------
    civil
        The sheet's features and words (``features.read_civil``).
    name
        The site's name.

    Returns
    -------
    Reading
        The site, the callouts and what was assumed.
    """
    from ..pathways.structures import Structure
    from ..pathways.underground import DuctRoute
    from ..spaces.site import Site, SiteBuilding

    notes: list[str] = []
    site = Site(name)
    for bname, fp in civil.buildings():
        site.buildings.append(SiteBuilding(bname, fp))
    used: set[str] = set()
    for i, f in enumerate(civil.of("structure"), 1):
        if not f.closed or len(f.points) < 3:
            continue
        _, (cx, cy) = area_and_centroid(f.points)
        short, long_, ang = _sides(f.points)
        tag_w = None
        best = _TAG_REACH_MM
        for w in civil.words:
            if _TAG.match(w.text) and w.text.upper() not in used:
                d = math.dist(w.point, (cx, cy))
                if d < best:
                    tag_w, best = w, d
        tag = tag_w.text.upper() if tag_w else f"HH-{i}?"
        if not tag_w:
            notes.append(f"A structure at ({cx / 1000:.1f}, {cy / 1000:.1f}) m has no tag near "
                         f"it; called {tag}.")  # fmt: skip
        used.add(tag)
        label = civil.label_near(
            [(cx, cy)], r"HAND\s*HOLE|MANHOLE|MAINTENANCE|VAULT", _TAG_REACH_MM
        )
        slug = _type_for(short, long_, label.text if label else "")
        if not slug:
            slug = "handhole-30x48x36-t22"
            notes.append(f"{tag}: {short:.0f} × {long_:.0f} mm inside matches no structure type; "
                         f"taken as {slug}.")  # fmt: skip
        site.structures.append(Structure(tag, round(cx, 1), round(cy, 1), slug,
                                         rotation_deg=round(ang, 3)))  # fmt: skip
    ends: list[tuple[str, Point | None, tuple[Point, ...]]] = [
        (s.tag, s.point, ()) for s in site.structures
    ]
    ends += [(b.name, None, b.footprint) for b in site.buildings]

    def end_at(p: Point) -> str:
        best, best_d = "", END_REACH_MM
        for tag, at, fp in ends:
            if at is not None:
                d = math.dist(p, at)
            else:
                d = 0.0 if inside(p, fp) else distance_to_line(p, fp, closed=True)
            if d < best_d:
                best, best_d = tag, d
        return best

    callouts: dict[str, Callout] = {}
    runs = [f for f in civil.of("duct-bank") if len(f.points) >= 2]
    words = [(w, c) for w in civil.words if (c := parse_callout(w.text))]
    pairs = sorted((distance_to_line(w.center, f.points), i, j)
                   for i, f in enumerate(runs) for j, (w, _) in enumerate(words))  # fmt: skip
    named: dict[int, Callout] = {}
    taken: set[int] = set()
    for _, i, j in pairs:  # nearest first, each callout to one run
        if i not in named and j not in taken:
            named[i] = words[j][1]
            taken.add(j)
    sweep_note = None
    for i, f in enumerate(runs, 1):
        pts = f.points
        nearest = named.get(i - 1)
        a, b = end_at(pts[0]), end_at(pts[-1])
        if nearest is None:
            notes.append(f"Run {i} has no callout; taken as one 4 in duct.")
            nearest = Callout(f"D-{i}?", 1, "4", None, False, "")
        for end, p in ((a, pts[0]), (b, pts[-1])):
            if not end:
                notes.append(f"{nearest.name}'s end at ({p[0] / 1000:.1f}, {p[1] / 1000:.1f}) m "
                             "reaches no structure or building.")  # fmt: skip
        if nearest.cover_mm is None:
            notes.append(f"{nearest.name}'s callout gives no cover; taken as 610 mm (24 in).")
        callouts[nearest.name] = nearest
        cover = nearest.cover_mm if nearest.cover_mm is not None else 610.0
        rows = 2 if nearest.ducts >= 4 and nearest.ducts % 2 == 0 else 1
        size = TRADE_MM.get(nearest.size_in, 103)
        sweep = _least_sweep_mm(size)
        if sweep_note is None:
            sweep_note = (
                f"Sweeps aren't shown on a plan: taken as the least the TIA-758 rule "
                f"allows ({sweep:.0f} mm for {nearest.size_in} in duct); specify them."
            )
            notes.append(sweep_note)
        site.pathways.append(DuctRoute(
            nearest.name, pts, a=a, b=b,
            formation="duct-bank" if nearest.encased else "direct-buried",
            ducts=nearest.ducts, rows=rows, size=size, sweep_radius_mm=sweep,
            elevation_mm=-cover, source_id=f.layer))  # fmt: skip
    site.utilities.extend(civil.utilities())
    return Reading(site, callouts, notes)
