"""Civil features from a sheet's linework (#743, phases 3 and 4).

``classify(paths, calibration)`` sorts the paths of a vector page (``linework.read_linework``)
into civil features by the rules of ``data/underlay.toml``, tried in order: by layer name
first, as a CAD export keeps them, then by stroke color for a project's own rules. Each
``Feature`` holds its points on the site grid (mm, through the ``Calibration``), its kind, the
layer it came from and, for an existing buried line, the ``pathways.locates`` kind it is
checked as and the depth assumed of it, since a plan view gives none.

A ``Civil`` holds a sheet's features with its words on the site grid, and gives what the
other checks need: the roadway outlines (``pavement``), the right-of-way lines, the buildings'
footprints and the existing utilities as ``pathways.locates.Utility`` (``utilities``), each
named by the label nearest it (``EX 6" G``) and sized by the inches that label gives.

>>> from ictdesign.underlay import calibrate, linework, synth
>>> s = synth(3)
>>> words = linework.read_words(s.pdf)
>>> cal = calibrate.from_scale(calibrate.read_scale(words), s.to_page((0, 0)), (0, 0))
>>> civil = read_civil(s.pdf, cal)
>>> sorted({f.kind for f in civil.features})[:5]
['building', 'centerline', 'curb', 'duct-bank', 'electric']
>>> [(u.name, u.kind, u.size_mm) for u in civil.utilities()][:2]
[('EX 12" W', 'water', 304.8), ('EX 6" G', 'gas', 152.4)]
"""

from __future__ import annotations

import fnmatch
import itertools
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path as FilePath
from typing import Any

from .. import data
from .._reading import toml
from ..errors import ICTDesignError
from ..geometry.plan import inside
from .calibrate import Calibration
from .linework import Path, Word, read_linework, read_words

__all__ = ["FeatureError", "Rule", "Rules", "Feature", "SiteWord", "Civil", "rules", "classify",
           "read_civil", "distance_to_line"]  # fmt: skip

Point = tuple[float, float]
_LABEL_REACH_MM = 6000.0  # how far a utility's label may be from its line
_CHAR_WIDTH_FACTOR = 0.55  # a character's mean width, in multiples of the text size


class FeatureError(ICTDesignError):
    """A rules file the library can't take."""


@dataclass(frozen=True, slots=True)
class Rule:
    """One row of the rules: the ``kind`` a matching path is, the ``layers`` (glob patterns)
    and ``strokes`` (hex colors) that match, the ``pathways.locates`` ``utility`` kind and
    assumed ``depth_mm`` of an existing buried line, whether it is ``proposed``, and its
    ``source``."""

    kind: str
    layers: tuple[str, ...] = ()
    strokes: tuple[str, ...] = ()
    utility: str = ""
    depth_mm: float = 0.0
    proposed: bool = False
    source: str = ""

    def matches(self, path: Path) -> bool:
        """Whether a path is of this rule's kind."""
        layer = path.layer.upper()
        if layer and any(fnmatch.fnmatchcase(layer, p.upper()) for p in self.layers):
            return True
        color = (path.stroke or path.fill).lower()
        return bool(color) and color in (s.lower() for s in self.strokes)


@dataclass(frozen=True, slots=True)
class Rules:
    """Rules in order; the first that matches a path wins."""

    rows: tuple[Rule, ...]

    def kind_of(self, path: Path) -> Rule | None:
        """The rule a path matches, or None."""
        return next((r for r in self.rows if r.matches(path)), None)

    @classmethod
    def load(cls, path: str | FilePath, *, then_library: bool = True) -> Rules:
        """A project's rules from a TOML file of ``[[feature]]`` rows, tried before the
        library's own unless ``then_library`` is False.

        Parameters
        ----------
        path
            The file.
        then_library
            Whether to try the library's rules after these.

        Returns
        -------
        Rules
            The rules.
        """
        name = FilePath(path).name
        text = FilePath(path).read_text(encoding="utf-8")
        found = toml(text, f"{name} can't be read as TOML", FeatureError).get("feature", [])
        own = tuple(_rule(r) for r in found)
        return cls(own + (rules().rows if then_library else ()))


def _rule(r: dict) -> Rule:
    if "kind" not in r:
        raise FeatureError(f"A [[feature]] row has no kind: {r}")
    return Rule(r["kind"], tuple(r.get("layers", ())), tuple(r.get("strokes", ())),
                r.get("utility", ""), float(r.get("depth_mm", 0.0)),
                bool(r.get("proposed", False)), r.get("source", ""))  # fmt: skip


@cache
def rules() -> Rules:
    """The library's rules, ``data/underlay.toml``."""
    return Rules(tuple(_rule(r) for r in data.rows("underlay", "feature")))


@dataclass(frozen=True, slots=True)
class Feature:
    """A civil feature on the site grid: its ``kind``, ``points`` (mm), whether ``closed``,
    the ``layer`` it came from, the ``rule`` that sorted it and its line width on the sheet."""

    kind: str
    points: tuple[Point, ...]
    closed: bool
    layer: str
    rule: Rule
    width_pt: float = 0.0


@dataclass(frozen=True, slots=True)
class SiteWord:
    """A word of the sheet placed on the site grid: its text, where it starts, its angle, its
    size on the sheet and its ``center`` (estimated from its length, as the page gives no
    widths)."""

    text: str
    point: Point
    angle_deg: float
    size_pt: float
    center: Point = (0.0, 0.0)


def classify(paths: Iterable[Path], calibration: Calibration,
             rule_set: Rules | None = None) -> list[Feature]:  # fmt: skip
    """The paths that are civil features, on the site grid, in drawing order.

    Parameters
    ----------
    paths
        The page's paths.
    calibration
        The page's tie to the site grid.
    rule_set
        The rules; the library's when None.

    Returns
    -------
    list[Feature]
        The features; a path no rule matches is left out.
    """
    rs = rule_set or rules()
    out = []
    for p in paths:
        r = rs.kind_of(p)
        if r is None:
            continue
        pts = tuple(tuple(round(v, 1) for v in calibration.to_site(q)) for q in p.points)
        out.append(Feature(r.kind, pts, p.closed, p.layer, r, p.width_pt))  # type: ignore[arg-type]
    return out


def distance_to_line(point: Point, points: Sequence[Point], closed: bool = False) -> float:
    """The least distance from a point to a polyline (or outline, ``closed``).

    Parameters
    ----------
    point
        The point.
    points
        The line's points.
    closed
        Whether the last point joins the first.

    Returns
    -------
    float
        The distance, in the points' units.
    """
    pts = (*points, points[0]) if closed else tuple(points)
    best = math.inf
    for (ax, ay), (bx, by) in itertools.pairwise(pts):
        dx, dy = bx - ax, by - ay
        k = dx * dx + dy * dy
        t = 0.0 if k == 0 else max(0.0, min(1.0, ((point[0] - ax) * dx + (point[1] - ay) * dy) / k))
        best = min(best, math.hypot(point[0] - ax - t * dx, point[1] - ay - t * dy))
    return best


_INCHES = re.compile(r"(\d+(?:\.\d+)?)\s*(?:\"|”|IN\b)")


@dataclass
class Civil:
    """A civil sheet read onto the site grid: its ``features``, ``words`` and the
    ``calibration`` that placed them."""

    features: list[Feature]
    words: list[SiteWord]
    calibration: Calibration
    notes: list[str] = field(default_factory=list)  # what reading assumed or couldn't do

    def of(self, *kinds: str) -> list[Feature]:
        """The features of the given kinds."""
        return [f for f in self.features if f.kind in kinds]

    def pavement(self) -> list[tuple[Point, ...]]:
        """The roadway: every closed outline on a pavement layer."""
        return [f.points for f in self.of("pavement") if f.closed and len(f.points) >= 3]

    def in_roadway(self, point: Point) -> bool:
        """Whether a site point is in the roadway."""
        return any(inside(point, p) for p in self.pavement())

    def buildings(self) -> list[tuple[str, tuple[Point, ...]]]:
        """Each closed building outline with the name written inside it (``Building 1`` ...
        when none is)."""
        out = []
        for i, f in enumerate(self.of("building"), 1):
            if not f.closed:
                continue
            name = next((w.text for w in self.words if inside(w.point, f.points)
                         and w.text.upper().startswith("BUILDING")), f"Building {i}")  # fmt: skip
            out.append((name.title(), f.points))
        return out

    def label_near(self, points: Sequence[Point], pattern: str | re.Pattern = r".",
                   reach_mm: float = _LABEL_REACH_MM) -> SiteWord | None:  # fmt: skip
        """The word matching ``pattern`` nearest a line, within ``reach_mm``, or None."""
        rx = re.compile(pattern) if isinstance(pattern, str) else pattern
        best, best_d = None, reach_mm
        for w in self.words:
            if not rx.search(w.text):
                continue
            d = distance_to_line(w.center, points)
            if d < best_d:
                best, best_d = w, d
        return best

    def utilities(self) -> list:
        """The existing buried utilities as ``pathways.locates.Utility``: named by the label
        nearest each (``EX 6" G``), sized by the inches it gives, at the depth its rule
        assumes."""
        from ..pathways.locates import Utility

        out, seen = [], set()
        for i, f in enumerate(self.features, 1):
            r = f.rule
            if not r.utility or r.proposed:
                continue
            w = self.label_near(f.points, r"^EX\b|^EXIST")
            name = w.text if w and w.text not in seen else f"{f.kind}-{i}"
            seen.add(name)
            m = _INCHES.search(w.text) if w else None
            size = round(float(m.group(1)) * 25.4, 1) if m else 0.0
            out.append(Utility(name, r.utility, f.points, -r.depth_mm, size,
                               label=w.text if w else ""))  # fmt: skip
        return out


def read_civil(pdf: Any, calibration: Calibration, page: int = 0, *,
               rule_set: Rules | None = None) -> Civil:  # fmt: skip
    """A civil sheet's features and words on the site grid.

    Parameters
    ----------
    pdf
        The PDF: bytes or a path.
    calibration
        The page's tie to the site grid.
    page
        The page, from 0.
    rule_set
        The rules; the library's when None.

    Returns
    -------
    Civil
        The features and words, and notes on what reading couldn't do.
    """
    paths = read_linework(pdf, page)
    words: list[Word] = read_words(pdf, page)
    feats = classify(paths, calibration, rule_set)
    site_words = []
    for w in words:
        half = _CHAR_WIDTH_FACTOR * w.size_pt * len(w.text) / 2
        a = math.radians(w.angle_deg)
        mid = (w.x_pt + half * math.cos(a), w.y_pt + half * math.sin(a))
        site_words.append(SiteWord(w.text, calibration.to_site((w.x_pt, w.y_pt)),
                                   w.angle_deg + calibration.rotation_deg, w.size_pt,
                                   calibration.to_site(mid)))  # fmt: skip
    notes = []
    if not paths:
        notes.append("The page has no linework: a scanned sheet, an underlay only.")
    elif not feats:
        notes.append(
            "No path matched a rule: the sheet has no layers named as the rules "
            "expect; give rules of the project's own (Rules.load)."
        )
    if paths and not words:
        notes.append("The page has no text: labels drawn as linework (SHX fonts) can't be read.")
    return Civil(feats, site_words, calibration, notes)
