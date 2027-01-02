"""The density report of a tray study (``routing.tray_records``), for everyone who has a say in
the trays and not only those who design them: a few letter pages that say what the fill limit is,
which trays are close to it or over, where that is on the floor, and what would clear it.

``density_pages(case)`` draws the pages and ``density_pdf(case)`` writes them:

1. **What the fill limit is**, with the study's own tray and cable drawn to scale at the target, at
   the limit and past it.
2. **The summary**: every tray, the closest to its limit first, phase by phase.
3. **The bottleneck map**: the floor plan with each stretch of tray colored by how much of its
   limit is in use, a plan for each tray tier.
4. **Fill along the way**, one page for each start rack: the fill a cable passes from there to the
   end of each row, drawn like a road's elevation profile.
5. **Who fills the fullest trays**: their cables by the cabinet they go to, against the limit, and
   the changes that would clear an overfull one, each run through the study again.
6. Where the study names its pods: **the hall as a seating chart**, the cables that land in each
   rack; **what hangs at each pod's door**; **the trays as a subway map**, a stop for each pod; and,
   where it has more than one phase, **phase by phase** (``routing.density_maps``,
   ``routing.density_pods``).

Every page measures the same thing: the *share of the limit*, the fill divided by that tray's own
limit, so 100% is full whether the limit is 50% fill or the 16% that lets a pulling grip pass. The
numbered drawings behind it are ``routing.tray_report``'s sheet set.

>>> from ictdesign.routing.tray_records import example, run
>>> for page in density_pages(run(example())):
...     print(page.title)
What the fill limit is, and why it matters
2 of 5 trays are over their limit
Bottleneck map
Fill along the way from MDA
Who fills MDA feed
What hangs at each pod’s door
Phase by phase: when the trays run out
"""

from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ..cabling.cables import CableLine
from ..draw import Circle, Drawing, Line, Polygon, Rect, Text, text_width, truncate, wrap
from ..pathways.components import components, runs
from ..pathways.tray import STANDARDS
from ..precision import EPS
from ..spaces.hall import stacked
from ..spaces.keys import rack_key, rack_name
from .assign import _carrier, _State
from .branch_views import _FLAT, STATUS_COLORS, _fitting, _name, _plan_line, _ribbon, _straight
from .branches import Branch, _judge, _key

if TYPE_CHECKING:
    from .tray_records import TrayCase
    from .tray_study import Load, Stretch, TierFill, TrayStudy

__all__ = ["OVER_COLOR", "SHARE_COLORS", "density_pages", "density_pdf", "limit_share",
           "share_color", "share_words"]  # fmt: skip

PAGE_MM = (279.4, 215.9)  # US letter, landscape
_MARGIN, _WIDTH = 12.7, 254.0
_TOP, _FOOT = 14.0, 208.0  # the line under the header; the footer's baseline
_INK, _MUTED, _RULE = "#191919", "#5c636a", "#d5d9dd"
_OK, _DENSE, OVER_COLOR = (STATUS_COLORS[k] for k in ("ok", "dense", "over"))
SHARE_COLORS = ((25.0, "#cde2fb"), (50.0, "#9ec5f4"), (75.0, "#5598e7"), (100.0, "#1c5cab"))
_CABLE = "#257de0"
_REST = "Others"  # the cables of a grouped tray that do not end at the rack most of them share
_MOST_SHARE = 250.0  # charts are cut off here; the figure beside the bar is not
_KEYED = 8  # phases named one by one in a key
_MOST_CABLES = 1200  # drawn one by one in the first page's trays
_WIDEST_MM, _WIDTH_STEP_MM = 914.4, 152.4  # tray widths: every 6 in up to 36 in (NEMA VE 1)


# --- what the pages share ------------------------------------------------------------


class _Page:
    """A page with its header, title and footer; ``y`` is where its body begins."""

    def __init__(self, title: str, lede: str, name: str):
        self.d = Drawing(view=(0.0, 0.0, *PAGE_MM), title=title, desc=lede)
        self.text(_MARGIN, 11.0, f"Cable tray density report · {name}", 2.6, _MUTED)
        self.line(_MARGIN, _TOP, _MARGIN + _WIDTH, _TOP)
        self.y = self.block(_MARGIN, 22.5, title, 5.8, _WIDTH)
        self.y = self.block(_MARGIN, self.y - 0.5, lede, 3.3, _WIDTH, _MUTED) + 2.0

    def text(self, x: float, y: float, s: str, size: float = 2.9, color: str = _INK,
             anchor: str = "start", **more) -> None:  # fmt: skip
        self.d.add(Text(x, y, s, size, color=color, anchor=anchor, valign="baseline", **more))

    def block(self, x: float, y: float, s: str, size: float, width: float,
              color: str = _INK) -> float:  # fmt: skip
        """Text wrapped to ``width``, its first baseline at ``y``; returns the next one."""
        for row in wrap(s, size, width):
            self.text(x, y, row, size, color)
            y += 1.35 * size
        return y

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str = _RULE,
             width: float = 0.25, **more) -> None:  # fmt: skip
        self.d.add(Line(x1, y1, x2, y2, stroke=color, width=width, **more))

    def box(self, x: float, y: float, w: float, h: float, fill: str, **more) -> None:
        self.d.add(Rect(x, y, max(w, 0.0), h, fill=fill, **{"stroke": "none", **more}))


@dataclass(frozen=True)
class _Tray:
    """A tray tier where the most of its limit is in use: its ``name``, the ``stretch`` there and
    the ``share`` of the limit, in percent."""

    name: str
    stretch: Stretch
    share: float

    @property
    def fill(self) -> TierFill:
        return self.stretch.fill

    @property
    def over(self) -> bool:
        return self.fill.status == "over"


def limit_share(f: TierFill) -> float:
    """The share of its limit a fill is, in percent; infinite where nothing more may pass."""
    if not f.fill_pct:
        return 0.0
    return 100 * f.fill_pct / f.limit_pct if f.limit_pct else math.inf


def share_words(share: float) -> str:
    """A share in words: whole percents, but never 100% for one a little over or under."""
    if math.isinf(share):
        return "No room"
    if 0 < share < 0.5:
        return "<1%"
    return f"{share:.1f}%" if round(share) == 100 and share != 100 else f"{share:,.0f}%"


def share_color(share: float, over: bool) -> str:
    """The color of a share of the limit, in percent: ``SHARE_COLORS``, or red when it is over."""
    if over:
        return OVER_COLOR
    return next((c for most, c in SHARE_COLORS if share <= most), SHARE_COLORS[-1][1])


def _fill_color(f: TierFill) -> str:
    return STATUS_COLORS[f.status]


def _many(n: int, one: str) -> str:
    return f"{n:,} {one}{'' if n == 1 else 's'}"


def _listed(names: list[str], most: int = 6) -> str:
    """Names in a sentence, the first few of a long list."""
    if len(names) > most:
        return f"{', '.join(names[:most])} and {len(names) - most:,} more"
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _trays(study: TrayStudy, within: Callable[[_Tray], bool] | None = None) -> list[_Tray]:
    """Every tray tier with cables at its worst stretch, those over first, then by share. Only the
    stretches ``within`` picks, if it is given."""
    worst: dict[tuple[str, int], _Tray] = {}
    stacks = study.stacks
    for s in study.stretches():
        f = s.fill
        if not f.fill_pct:  # nothing there, or a carrier with no fill rule
            continue
        name = f"{f.pathway}, tray tier {f.tier}" if stacks[f.pathway] > 1 else f.pathway
        t = _Tray(name, s, limit_share(f))
        if within is not None and not within(t):
            continue
        was = worst.get((f.pathway, f.tier))
        if was is None or (t.over, t.share) > (was.over, was.share):
            worst[f.pathway, f.tier] = t
    return sorted(worst.values(), key=lambda t: (not t.over, -t.share, t.name))


def _loads_at(study: TrayStudy, s: Stretch) -> list[tuple[Load, float]]:
    """What lies in a stretch: each load and the share of the tray's limit it takes."""
    here = _key(s.edge)
    got = [x for x in study.loads if x.tier == s.fill.tier
           and any(_key(e) == here for e in study.routes[x.route].edges)]  # fmt: skip
    area = [study.assemblies[x.assembly].cable.area_total_mm2 * x.quantity for x in got]
    each = limit_share(s.fill) / sum(area)
    return [(x, a * each) for x, a in zip(got, area, strict=True)]


def _state(study: TrayStudy) -> _State:
    return _State(study.layout, study.standard, study.fill_limit_pct, study.conduits, 0.0)


def _mix(share: float, a: str = "#c3ccd5", b: str = "#4d5b69") -> str:
    pairs = zip((a[1:3], a[3:5], a[5:]), (b[1:3], b[3:5], b[5:]), strict=True)
    return "#" + "".join(f"{round(int(p, 16) + (int(q, 16) - int(p, 16)) * share):02x}"
                         for p, q in pairs)  # fmt: skip


def _phases(study: TrayStudy) -> dict[int, str]:
    """Each phase's shade, the last the darkest."""
    n = len(study.phases)
    return {p: _mix(1.0 if n == 1 else k / (n - 1)) for k, p in enumerate(study.phases)}


def _phase_key(p: _Page, x: float, y: float, shades: dict[int, str]) -> float:
    """The phases' shades from ``x`` on; returns where the next entry goes. Many phases are one
    row of shades, from the first to the last."""
    if len(shades) > _KEYED:
        first, last = f"Phase {min(shades)}", f"{max(shades)}"
        p.text(x, y, first, 2.7)
        x += text_width(first, 2.7) + 1.5
        for color in shades.values():
            p.box(x, y - 2.6, 3.4, 3.2, color)
            x += 3.4
        p.text(x + 1.5, y, last, 2.7)
        return x + 6.2 + text_width(last, 2.7)
    for phase, color in shades.items():
        p.box(x, y - 2.6, 3.4, 3.2, color)
        p.text(x + 4.8, y, f"Phase {phase}", 2.7)
        x += 9.5 + text_width(f"Phase {phase}", 2.7)
    return x


# --- the pages ------------------------------------------------------------


def _limit_page(case: TrayCase, trays: list[_Tray]) -> _Page:
    """What the fill limit is: one tray of the study at its target, at its limit and past it."""
    study, state = case.study, _state(case.study)
    p = _Page("What the fill limit is, and why it matters",
              "Read this first. The rest of the report measures every tray against its limit.",
              case.records.name)  # fmt: skip
    wide, deep, limit, goal, name = 609.6, 101.6, 50.0, 25.0, ""
    cable = CableLine.of("cat6a", 1, label="Cat 6A cable")
    most: Counter[str] = Counter()
    for load in study.loads:
        most[load.assembly] += load.quantity
    for t in trays:
        way = next(w for w in study.layout.pathways if w.name == t.fill.pathway)
        way = way.tray_tier(t.fill.tier)
        if _carrier(way) == "conduit":
            continue
        own = study.assemblies[most.most_common(1)[0][0]].cable
        tray = state.tray(t.fill.pathway, t.fill.tier)
        _, rule, target, _, _ = _judge(state, tray, [own], STANDARDS[study.standard].target)
        wide, deep, limit, goal, name = way.width_mm, way.depth_mm, rule, target or rule / 2, t.name
        if wide * deep * (limit + 15) / 100 / own.area_total_mm2 <= _MOST_CABLES:
            cable = own
        break
    y = p.block(_MARGIN, p.y, "Fill is the area of all the cables in a tray, divided by the area "
                "inside the tray. It sounds as if 100% should be the limit. It isn’t, because "
                "round cables can’t fill a square tray.", 3.4, _WIDTH)  # fmt: skip
    k = min(118.0 / wide, 19.5 / deep)
    has_target = STANDARDS[study.standard].target is not None
    rows = (
        (goal, f"{goal:g}%: {'the target on day one' if has_target else 'half the limit'}",
         "Leaves as much room again for later.", _OK),
        (limit, f"{limit:g}%: the limit", "No cable may be added past this.", _DENSE),
        (limit + 15, f"{limit + 15:g}%: over the limit", "The next change has nowhere to go.",
         OVER_COLOR),
    )  # fmt: skip
    y += 2.0
    for pct, head, says, color in rows:
        n = max(round(wide * deep * pct / 100 / cable.area_total_mm2), 1)
        high = pct / 100 * deep / state.packing
        base = y + max(high, deep) * k + 1.0
        _heap(p, _MARGIN + 1.0, base, k, wide, n, cable.od_mm, state.packing)
        for x1, y1, x2, y2 in (
            (0.0, deep, 0.0, 0.0), (0.0, 0.0, wide, 0.0), (wide, 0.0, wide, deep)
        ):  # fmt: skip
            p.line(_MARGIN + 1 + x1 * k, base - y1 * k, _MARGIN + 1 + x2 * k, base - y2 * k,
                   _INK, 0.7)  # fmt: skip
        x = _MARGIN + 1 + wide * k + 8
        top = base - deep * k + 3.5
        p.text(x, top, head, 4.2, color)
        p.text(x, top + 5.5, says, 3.1)
        share = high / deep
        stands = ("above the tray’s sides" if share > 1
                  else f"{100 * share:.0f}% of the way up the tray’s sides")  # fmt: skip
        p.text(x, top + 10.5, truncate(f"{n:,} × {cable.label or 'cable'}, {cable.od_mm:.1f} mm "
                                       "across:", 2.8, 266 - x), 2.8, _MUTED)  # fmt: skip
        p.text(x, top + 14.5, f"a pile about {high:.0f} mm deep, {stands}.", 2.8, _MUTED)
        y = base + 8.0
    y += 1.0
    p.line(_MARGIN, y, _MARGIN + _WIDTH, y)
    p.text(_MARGIN, y + 6.5, "Why it matters", 4.0)
    air = round(100 * (1 - state.packing))
    reasons = (
        ("Round cables leave gaps", f"About {air}% of a loose pile is air, so a half-full tray "
         "already looks full."),
        ("Weight adds up", "Too much load strains the tray and its supports, and presses on the "
         "cables at the bottom."),
        ("People need to get in", "Past the limit, a crew can’t add or remove one cable without "
         "disturbing live ones."),
        ("Some cables make heat", "Cables that also carry power run warmer when they are packed "
         "tightly together."),
    )  # fmt: skip
    ends = []
    for i, (head, says) in enumerate(reasons):
        x = _MARGIN + i * 64.5
        p.text(x, y + 13.5, head, 3.1)
        ends.append(p.block(x, y + 18.0, says, 2.8, 58.5, _MUTED))
    y = max(ends) + 5.0
    grips = [t for t in trays if t.fill.limited_by]
    if grips:
        f = min(grips, key=lambda t: t.fill.limit_pct or 0.0).fill
        grip = study.assemblies[f.limited_by].grip_od_mm
        y = p.block(_MARGIN, y, "Cables with factory-fitted connectors need more room. The pulling "
                    f"grip on {f.limited_by} is {grip:.0f} mm across and must slide over the "
                    f"cables already there, so the limit in {_listed([t.name for t in grips], 3)} "
                    f"is as low as {f.limit_pct:.0f}%.", 3.0, _WIDTH) + 1.5  # fmt: skip
    basis = (STANDARDS[study.standard].label if study.fill_limit_pct is None
            else "the project’s own")  # fmt: skip
    note = f"Drawn to scale{', as ' + name if name else ''}, with cables taking "
    note += f"{100 - air}% of the pile’s area (a design default). Limit: {basis}."
    if grips:
        note += " The limit for a pulling grip is an ictdesign.dev estimate, not a standard’s."
    p.block(_MARGIN, y, note + " Confirm limits with the authority having jurisdiction.", 2.5,
            _WIDTH, _MUTED)  # fmt: skip
    return p


def _heap(p: _Page, x: float, base: float, k: float, wide: float, n: int, od: float,
          packing: float) -> None:  # fmt: skip
    """``n`` cables lying in rows across a tray, spaced so they take ``packing`` of the pile."""
    pitch = od * math.sqrt(math.pi / 4 / packing)
    cols = max(int(wide / pitch), 1)
    for i in range(n):
        row, col = divmod(i, cols)
        p.d.add(Circle(x + (col + 0.5) * wide / cols * k, base - (row + 0.5) * pitch * k,
                       od / 2 * k, fill=_CABLE, stroke="none"))  # fmt: skip


def _summary_page(case: TrayCase, trays: list[_Tray]) -> _Page:
    study = case.study
    over = [t for t in trays if t.over]
    # the tray tiers over their limit are what the bars show; the rest is listed below them
    others = [x for x in case.problems if not any(x.startswith(f"{t.fill.pathway}, tray tier "
              f"{t.fill.tier}: ") for t in over)]  # fmt: skip
    if not trays:
        title, lede = "No tray here has a fill limit", "Nothing to measure."
    elif over:
        f = over[0].fill
        title = (f"{over[0].name} is over its limit" if len(trays) == 1 else
                 f"{len(over)} of {len(trays)} trays {'is' if len(over) == 1 else 'are'} over "
                 f"{'its' if len(over) == 1 else 'their'} limit")  # fmt: skip
        lede = f"The worst is {over[0].name}: {_many(f.cables, 'cable')} fill {f.fill_pct:.1f}% of "
        lede += f"it, and its limit is {f.limit_pct:.1f}%"
        lede += f", so the grip on {f.limited_by} can pass." if f.limited_by else "."
    else:
        title = "Every tray is within its limit"
        f = trays[0].fill
        used = share_words(trays[0].share)
        lede = (f"The fullest is {trays[0].name}, which uses {used} of its limit "
                f"with {_many(f.cables, 'cable')}.")  # fmt: skip
    p = _Page(title, " ".join([lede, *case.records.notes]), case.records.name)
    if not trays:
        return p
    phases = study.phases
    first = next((q for q in phases
                  if any(f.status == "over" for f in study.fills(phase=q))), None)  # fmt: skip
    worst = trays[0]
    tiles = [
        (share_words(worst.share), "of its limit used", truncate(worst.name, 2.7, 54.0),
         OVER_COLOR if worst.over else _OK),
        (f"{len(over)} of {len(trays)}", f"tray{'' if len(trays) == 1 else 's'} over the limit",
         "Counting each tray tier in use", OVER_COLOR if over else _OK),
    ]  # fmt: skip
    if len(phases) > 1 and over:
        tiles.append((f"Phase {first}", "is when one first goes over", "As each phase leaves them",
                      _INK) if first else
                     ("Order", "is what puts it over", "Only when a trunk is pulled in last",
                      _INK))  # fmt: skip
    else:
        n = sum(x.quantity for x in study.loads)
        tiles.append(
            (
                f"{n:,}",
                f"cable{'' if n == 1 else 's'} in the trays",
                f"On {_many(len({x.route for x in study.loads}), 'route')}",
                _INK,
            )
        )
    tiles.append(
        (
            str(len(others)),
            f"other problem{'' if len(others) == 1 else 's'}",
            "Listed below" if others else "Every cable reaches",
            OVER_COLOR if others else _OK,
        )
    )
    y = p.y - 2.0
    for i, (big, says, more, color) in enumerate(tiles):
        x = _MARGIN + i * 64.3
        p.box(x, y, 61.1, 25.0, "#ffffff", rx=1.5, stroke=_RULE, width=0.3)
        p.text(x + 3.5, y + 10.0, big, 6.6, color)
        p.text(x + 3.5, y + 16.0, says, 3.0)
        p.text(x + 3.5, y + 21.0, more, 2.7, _MUTED)
    y += 34.0
    p.text(_MARGIN, y, "How much of its own limit each tray uses, at its fullest point", 3.7)
    listed = others[:3]
    y += 9.0
    space = _FOOT - 20.0 - (10.0 + 4.0 * 2 * len(listed) if listed else 0.0) - y
    room = int(space // 7.0)
    shown = trays if len(trays) <= room else trays[: room - 1]
    pitch = min(space / max(len(shown), 1), 10.0)
    left, right = _MARGIN + 60.0, _MARGIN + _WIDTH - 66.0
    top = min(max(100.0, *(t.share for t in shown)), _MOST_SHARE)
    k = (right - left) / top
    bottom = y + pitch * len(shown)
    for v in (0, 25, 50, 75, 100):
        full = v == 100
        p.line(left + v * k, y, left + v * k, bottom, _INK if full else _RULE, 0.4 if full else 0.2)
        p.text(left + v * k, y - 1.5, f"{v}%", 2.5, _INK if full else _MUTED, "middle")
    shades = _phases(study)
    for t in shown:
        mid = y + pitch / 2
        p.text(_MARGIN, mid + 1.1, truncate(t.name, 3.0, 57.0), 3.0)
        by: dict[int, float] = defaultdict(float)
        for load, part in _loads_at(study, t.stretch):
            by[load.phase] += part if math.isfinite(part) else _MOST_SHARE
        at = 0.0
        for phase in phases:
            a, at = at, min(at + by[phase], top)
            p.box(left + a * k, mid - 2.4, (at - a) * k, 4.8, shades[phase])
        if at > 100:
            p.box(left + 100 * k, mid - 2.4, (at - 100) * k, 4.8, OVER_COLOR)
        f = t.fill
        say = (
            f"{share_words(t.share)}{', OVER' if t.share > 100 else ', TOO DEEP' if t.over else ''}"
        )
        x = left + at * k + 2.0
        halo: dict[str, Any] = {"halo": "#ffffff", "halo_width": 0.7}
        p.text(x, mid + 1.1, say, 2.9, OVER_COLOR if t.over else _INK, **halo)
        p.text(x + text_width(say, 2.9) + 2.0, mid + 1.1,
               f"{f.fill_pct:.1f}% fill, {_many(f.cables, 'cable')}", 2.6, _MUTED,
               **halo)  # fmt: skip
        y += pitch
    if len(shown) < len(trays):
        rest = trays[len(shown)]
        p.text(_MARGIN, y + 4.5, f"And {_many(len(trays) - len(shown), 'more tray')}, none past "
               f"{share_words(rest.share)} of its limit.", 2.8, _MUTED)  # fmt: skip
        y += pitch
    x = left
    y += 5.0
    if len(phases) > 1:
        x = _phase_key(p, x, y, shades)
    if any(t.share > 100 for t in shown):
        p.box(x, y - 2.6, 3.4, 3.2, OVER_COLOR)
        p.text(x + 4.8, y, "Past the limit", 2.7)
    if len(phases) > 1:
        y += 4.8
        says = "Every phase is measured against the limit there is once all of them are in."
        p.text(left, y, says, 2.7, _MUTED)
    if listed:
        y += 11.0
        p.line(_MARGIN, y - 5.5, _MARGIN + _WIDTH, y - 5.5)
        more = (
            "" if len(others) <= 3 else f" (3 of {len(others):,}; the drawing set lists them all)"
        )
        p.text(_MARGIN, y, f"Other problems{more}", 3.1)
        y += 5.0
        for said in listed:
            for row in wrap(said, 2.7, _WIDTH)[:2]:
                p.text(_MARGIN, y, row, 2.7)
                y += 4.0
    return p


# --- the map ------------------------------------------------------------


def _levels(study: TrayStudy) -> dict[tuple[str, int], tuple[int, int]]:
    """Which plan each tray tier of each tray is drawn on: how many trays run under it, then its
    own tray tier. Trays drawn one over another as pathways of their own count as well as those
    a route stacks."""
    used = study.stacks
    ways = sorted((w for w in study.layout.pathways
                   if w.name in used or (w.kind == "overhead" and w.service != "power")),
                  key=lambda w: w.elevation_mm)  # fmt: skip
    under: dict[str, int] = {}
    for i, w in enumerate(ways):
        under[w.name] = max((under[v.name] + 1 for v in ways[:i]
                             if v.elevation_mm < w.elevation_mm and stacked(v, w)),
                            default=0)  # fmt: skip
    return {(name, v): (n, v) for name, n in under.items()
            for v in range(1, used.get(name, 1) + 1)}  # fmt: skip


_GAP, _HEAD = 8.0, 7.0  # between two plans of a page, and over one for its name


@dataclass(frozen=True)
class _View:
    """Where a plan lands on the page: the floor's corner (``x0``, ``y0``) at (``ox``, ``oy``),
    ``k`` page millimeters to a millimeter."""

    x0: float
    y0: float
    ox: float
    oy: float
    k: float

    def __call__(self, q) -> tuple[float, float]:
        return self.ox + (q[0] - self.x0) * self.k, self.oy + (q[1] - self.y0) * self.k


def _plan_scale(cols: int, n: int, wide: float, deep: float, room: float) -> float:
    """The scale ``n`` plans of a floor ``wide`` by ``deep`` fit at in ``cols`` columns."""
    rows = -(-n // cols)
    return min((_WIDTH - _GAP * (cols - 1)) / cols / wide, (room / rows - _HEAD - 4.0) / deep)


def _map_pages(case: TrayCase, trays: list[_Tray]) -> list[_Page]:
    study, lay = case.study, case.study.layout
    level = _levels(study)
    plans = sorted(set(level.values()))
    stretches = study.stretches()
    pieces = [c for c in runs(components(lay)) if c.kind in _FLAT or c.kind == "segment"]
    corners = [q for r in lay.racks for q in (r.box_mm[:2], r.box_mm[2:])]
    corners += [q for w in lay.pathways if (w.name, 1) in level
                for b in w.boxes() for q in (b[:2], b[2:])]  # fmt: skip
    x0, y0 = (min(q[i] for q in corners) for i in (0, 1))
    x1, y1 = (max(q[i] for q in corners) for i in (0, 1))
    worst = trays[0] if trays else None
    if worst is None:
        lede = "No tray here has a fill limit to measure against."
    else:
        lede = "Each stretch of tray is colored by how much of its own limit is in use. "
        lede += f"The tightest spot is {worst.name}." if len(trays) > 1 else ""
    pages = []
    for batch in itertools.batched(plans, 4):
        p = _Page("Bottleneck map", lede.strip(), case.records.name)
        pages.append(p)
        top, bottom = p.y - 1.0, _FOOT - 15.0
        n, size = len(batch), (x1 - x0, y1 - y0, bottom - top)
        k, cols = max((_plan_scale(c, n, *size), c) for c in range(1, n + 1))
        w, h = (_WIDTH - _GAP * (cols - 1)) / cols, (bottom - top) / -(-n // cols)
        for i, plan in enumerate(batch):
            x, y = _MARGIN + (i % cols) * (w + _GAP), top + (i // cols) * h
            here = {name for name, at in level.items() if at == plan}
            if len(plans) > 1:
                level_no = plans.index(plan) + 1
                put = {c for x_ in stretches if (x_.fill.pathway, x_.fill.tier) in here
                       for c, _ in x_.fill.loads}  # fmt: skip
                says = f"Tray tier {level_no}{', the lowest' if level_no == 1 else ''}: "
                says += _listed(sorted(put), 3) if put else "empty"
                p.text(x, y + 3.0, truncate(says, 3.3, w), 3.3)
            ox = x + (w - (x1 - x0) * k) / 2
            _plan(p, case, here, [s for s in stretches if (s.fill.pathway, s.fill.tier) in here],
                  [t for t in trays if (t.fill.pathway, t.fill.tier) in here], pieces,
                  _View(x0, y0, ox, y + _HEAD, k))  # fmt: skip
        _map_key(p, _FOOT - 8.0)
    return pages


def _map_key(p: _Page, y: float) -> None:
    p.text(_MARGIN, y, "Share of the tray’s own limit in use:", 2.7, _MUTED)
    x = _MARGIN + text_width("Share of the tray’s own limit in use:", 2.7) + 4.0
    was = 0.0
    keys = [("#ffffff", "no cables, or a fitting")]
    for most, color in SHARE_COLORS:
        keys.append((color, f"up to {most:g}%" if not was else f"{was:g} to {most:g}%"))
        was = most
    for color, says in [*keys, (OVER_COLOR, "OVER the limit")]:
        p.box(x, y - 2.6, 3.6, 3.2, color, stroke="#adb5bd", width=0.2, layer="legend")
        p.text(x + 5.0, y, says, 2.7, layer="legend")
        x += 10.0 + text_width(says, 2.7)


def _plan(p: _Page, case: TrayCase, here, stretches, trays, pieces, at: _View) -> None:
    """One plan of the map: the racks, the trays of one tray tier and their share of the limit.
    ``at`` takes a point of the floor to the page."""
    lay, k = case.study.layout, at.k
    drawn = {name for name, _ in here}
    starts = set(case.starts)
    for r in lay.racks:
        (ax, ay), (bx, by) = at(r.box_mm[:2]), at(r.box_mm[2:])
        name = rack_name(lay, r)
        p.box(ax, ay, bx - ax, by - ay, "#dfe3e6", stroke="#ffffff", width=0.15, title=name)
    for c in pieces:
        flat = c.kind in _FLAT
        if drawn & set(c.pathways if flat else (c.pathway,)):
            shape = _fitting(c, 1.0) if flat else _straight(c, 1.0)
            if shape:
                p.d.add(Polygon(tuple(at(q) for q in shape), fill="#ffffff", stroke="#adb5bd",
                                width=0.2))  # fmt: skip
    wide = {w.name: w.width_mm for w in lay.pathways}
    for s in stretches:
        line, half = _plan_line([(s.edge, s.edge.a)]), wide[s.fill.pathway] / 2
        band = _ribbon(line, (-half, half), (-half, half)) if len(line) > 1 else []
        if band:
            share = limit_share(s.fill)
            tip = f"{s.fill.pathway}: {share_words(share)} of its limit, {s.fill.cables:,} cables"
            p.d.add(Polygon(tuple(at(q) for q in band), stroke="none", title=tip,
                            fill=share_color(share, s.fill.status == "over")))  # fmt: skip
    taken: list[tuple[float, float, float, float]] = []
    things = [(*at(r.box_mm[:2]), *at(r.box_mm[2:])) for r in lay.racks]
    racks = len(things)
    for way in lay.pathways:
        if way.name in drawn:
            things += [(*at(b[:2]), *at(b[2:])) for b in way.boxes()]

    def clear(x: float, y: float, w: float, h: float, free: bool = False) -> bool:
        """Whether a label fits there, off the racks and trays too when it has to be ``free``;
        if so it is taken."""
        box = (x - w / 2 - 0.4, y - h / 2 - 0.4, x + w / 2 + 0.4, y + h / 2 + 0.4)
        if free and any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3]
                        for b in things):  # fmt: skip
            return False
        if any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in taken):
            return False
        taken.append(box)
        return True

    for t in trays:
        (ax, ay), *_, (bx, by) = (at(q) for q in _plan_line([(t.stretch.edge, t.stretch.edge.a)]))
        x, y, across = (ax + bx) / 2, (ay + by) / 2, wide[t.fill.pathway] * k
        size, says = 2.9, share_words(t.share)
        w, turn = text_width(says, size), 0.0
        upright = abs(by - ay) > abs(bx - ax)
        if upright and w > across - 0.8:
            turn = 90.0
        color = share_color(t.share, t.over)
        if (
            across < 1.05 * size
            or (w if turn or not upright else size) > math.dist((ax, ay), (bx, by)) - 0.4
        ):
            # too narrow or short a stretch to write on: beside it, with a line to it
            for off, side in itertools.product((0.0, 0.6 * w, -0.6 * w, 1.2 * w), (-1, 1)):
                far = side * (across / 2 + (0.6 * w if upright else size) + 2.0)
                lx, ly = (x + far, y + off) if upright else (x + off, y + far)
                if clear(lx, ly, w, size, free=True):
                    tone = OVER_COLOR if t.over else _INK
                    near = far - side * ((w / 2 if upright else size / 2) + 0.4)
                    p.line(x, y, *((x + near, ly) if upright else (lx, y + near)), tone, 0.3)
                    p.d.add(Text(lx, ly, says, size, color=tone, title=t.name))
                    break
            else:
                off = None
            if off is not None:
                continue
        inside = across > size * 1.05
        dark = inside and (t.over or t.share > 50)
        box = (size, w) if turn else (w, size)
        if clear(x, y, *box):
            p.d.add(Text(x, y, says, size, color="#ffffff" if dark else _INK, rotate=turn,
                         halo=color if inside else "#ffffff", halo_width=0.5,
                         title=t.name))  # fmt: skip
    # one size for every rack's name, small enough for the longest; none when that can't be read
    wide_mm = {i: r.box_mm[2] - r.box_mm[0] if r.facing in ("north", "south")
               else r.box_mm[3] - r.box_mm[1] for i, r in enumerate(lay.racks)}  # fmt: skip
    size = min([2.6, *((wide_mm[i] * k - 0.3) / text_width(rack_name(lay, r), 1.0)
                       for i, r in enumerate(lay.racks))])  # fmt: skip
    for r in lay.racks:
        name = rack_name(lay, r)
        own = max(size, 2.2) if name in starts else size
        if own < 1.1:
            continue
        (ax, ay), (bx, by) = at(r.box_mm[:2]), at(r.box_mm[2:])
        turn = 0.0 if r.facing in ("north", "south") else 90.0
        w, h = text_width(name, own), own
        # the rear of the rack, its middle or its front: the first with no tray over it
        x, y = (ax + bx) / 2, (ay + by) / 2
        if turn:
            w, h = h, w
            spots = [(x + d * ((bx - ax) / 2 - 0.8 * own), y) for d in (1, 0, -1)]
        else:
            spots = [(x, y + d * ((by - ay) / 2 - 0.8 * own)) for d in (1, 0, -1)]
        if r.facing in ("south", "east"):
            spots.reverse()
        trays_over = things[racks:]
        x, y = next((q for q in spots if not any(
            q[0] - w / 2 < b[2] and b[0] < q[0] + w / 2 and q[1] - h / 2 < b[3]
            and b[1] < q[1] + h / 2 for b in trays_over)), spots[0])  # fmt: skip
        if clear(x, y, w, h):
            p.d.add(Text(x, y, name, own, color=_INK, rotate=turn, halo="#dfe3e6",
                         halo_width=0.4))  # fmt: skip


# --- the way there ------------------------------------------------------------


@dataclass(frozen=True)
class _Stop:
    """A stretch of a way out from the start: from ``a`` to ``b`` mm, its ``share`` of the limit,
    whether it is ``over``, and the ``branch`` it is on."""

    a: float
    b: float
    share: float
    over: bool
    branch: Branch


def _ways(tree) -> list[tuple[Branch, int, list[_Stop]]]:
    """The way to every branch that reaches a rack, by tray tier: the fullest of these first."""
    out = []
    for leaf in tree.branches:
        if not any(x.branch is None for x in leaf.exits):
            continue
        chain = [leaf]
        while chain[0].parent is not None:
            chain.insert(0, tree.branch(chain[0].parent))
        for v in range(1, max(b.tiers for b in chain) + 1):
            stops: list[_Stop] = []
            for b, child in itertools.zip_longest(chain, chain[1:]):
                end = (
                    b.end_mm
                    if child is None
                    else next(x.at_mm for x in b.exits if x.branch == child.number)
                )
                for s in b.steps:
                    if s.start_mm < end and v <= len(s.tiers) and s.tiers[v - 1].fill_pct:
                        t = s.tiers[v - 1]
                        share = 100 * t.fill_pct / t.limit_pct if t.limit_pct else math.inf
                        stops.append(_Stop(s.start_mm, min(s.end_mm, end), share,
                                           t.status == "over", b))  # fmt: skip
            if any(s.branch is leaf for s in stops):
                out.append((leaf, v, stops))

    def rank(way):
        own = [s for s in way[2] if s.branch is way[0]]
        return -max((s.over, s.share) for s in own)[1], way[0].number, way[1]

    return sorted(out, key=rank)


def _way_page(case: TrayCase, start: str) -> _Page:
    """The fill along each way out from ``start``, the six fullest."""
    tree = case.study.branches(start)
    ways = _ways(tree)
    p = _Page(f"Fill along the way from {start}",
              "Read each chart like a road’s elevation profile, from left to right as a cable "
              "travels. A tall block is a tight spot, and a step down is where cables leave.",
              case.records.name)  # fmt: skip
    shown = ways[:6]
    if not shown:
        p.text(_MARGIN, p.y + 4, "No tray on the way has a fill limit.", 3.3)
        return p
    top = min(max(s.share for w in shown for s in w[2]), _MOST_SHARE)
    top = max(top * 1.12, 115.0)
    far = max(s.b for w in shown for s in w[2])
    cols = min(len(shown), 3)
    rows = -(-len(shown) // cols)
    pitch, tall = _WIDTH / cols, min((_FOOT - 14.0 - p.y) / rows, 105.0)
    if cols < 3:
        pitch = _WIDTH / 2
    for i, (leaf, v, stops) in enumerate(shown):
        x, y = _MARGIN + 9.0 + (i % cols) * pitch, p.y + (i // cols) * tall
        w, h = pitch - 15.0, tall - 20.0
        name = f"To {_name(leaf)}" + (f", tray tier {v}" if leaf.tiers > 1 else "")
        p.text(x, y + 2.5, truncate(name, 3.3, w), 3.3)
        _profile(p, case, tree, stops, x, y + 7.0, w, h, w / far, h / top)
    y = _FOOT - 7.0
    says = ("The black line is each tray’s own limit, and red is over it. Distances are to scale."
            + (f" {_many(len(ways) - 6, 'more way')} out not shown, none fuller where it ends."
               if len(ways) > 6 else ""))  # fmt: skip
    p.text(_MARGIN, y, says, 2.7, _MUTED)
    return p


def _profile(p: _Page, case: TrayCase, tree, stops: list[_Stop], x: float, y: float, w: float,
             h: float, kx: float, ky: float) -> None:  # fmt: skip
    base, most = y + h, h / ky
    p.line(x, base - 50 * ky, x + w, base - 50 * ky)
    for v in (0, 50, 100):
        p.text(x - 1.2, base - v * ky + 0.9, f"{v}%", 2.4, _INK if v == 100 else _MUTED, "end")
    for s, after in itertools.zip_longest(stops, stops[1:]):
        end = after.a if after else s.b
        high = min(s.share, most) * ky
        p.box(x + s.a * kx, base - high, (end - s.a) * kx - 0.2, high,
              OVER_COLOR if s.over else "#86b6ef")  # fmt: skip
    p.line(x, base - 100 * ky, x + w, base - 100 * ky, _INK, 0.35)
    p.line(x, base, x + w, base, "#868e96")
    said: list[tuple[bool, float, _Stop]] = []  # the fullest stretch on each tray
    for b, group in itertools.groupby(stops, key=lambda s: s.branch.number):
        own = list(group)
        s = own[0]
        top = max(own, key=lambda q: (q.over, q.share))
        said.append((top.over, top.share, top))
        if b != stops[-1].branch.number:  # a tray on the way, named under its stretch
            a, z = x + s.a * kx, x + own[-1].b * kx
            name = s.branch.pathway
            free = a > x + text_width(tree.name(tree.start), 2.5) + 1.0
            if free and text_width(name, 2.3) < z - a:
                p.text((a + z) / 2, base + 3.6, name, 2.3, _MUTED, "middle")
    boxes: list[tuple[float, float, float, float]] = []
    for _, share, s in sorted(said, key=lambda q: (not q[0], -q[1])):
        says, at = share_words(share), x + s.a * kx + 0.4
        line = base - min(share, most) * ky - 1.0
        box = (at, line - 2.6, at + text_width(says, 2.8) + 0.6, line + 0.6)
        if not any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3]
                   for o in boxes):  # fmt: skip
            boxes.append(box)
            p.text(at, line, says, 2.8, OVER_COLOR if s.over else _INK, halo="#ffffff",
                   halo_width=0.5)  # fmt: skip
    start = tree.name(tree.start)
    p.text(x, base + 3.6, start, 2.5)
    clear = x + text_width(start, 2.5) + 1.0
    leaf = stops[-1].branch
    ends = [(e.at_mm, tree.name(e.to)) for e in leaf.exits if e.branch is None]
    for k, (at, near) in enumerate(itertools.groupby(sorted(ends), key=lambda e: e[0])):
        px = x + at * kx
        p.line(px, base, px, base + 1.0, "#868e96")
        says = "/".join(n for _, n in near)
        half = text_width(says, 2.4) / 2
        low = 3.6 if px - half > clear or not k else 0.0
        if low and px - half > clear:
            p.text(px, base + low, says, 2.4, _INK, "middle")
            clear = px + half + 0.8


# --- who fills it ------------------------------------------------------------


@dataclass(frozen=True)
class _Part:
    """A block of a tray's fill: the ``name`` of where its cables go, their ``phase``, how many
    there are, the ``share`` of the limit they take, and the ``loads`` they are."""

    name: str
    phase: int
    cables: int
    share: float
    loads: tuple[Load, ...]


def _parts(study: TrayStudy, t: _Tray) -> tuple[str, list[_Part]]:
    """The cables of a tray by the cabinet they go to, in the order they go in, and the rack most
    of them share. Where that makes too many to tell apart, by the last tray they run in."""
    names = {rack_key(study.layout, r): rack_name(study.layout, r) for r in study.layout.racks}
    got = _loads_at(study, t.stretch)
    ends: defaultdict[str, float] = defaultdict(float)
    for x, part in got:
        for k in (study.routes[x.route].a, study.routes[x.route].b):
            ends[k] += min(part, 1e6)
    hub = max(ends, key=lambda k: (ends[k], k))

    def place(x: Load, rows: bool) -> str:
        r = study.routes[x.route]
        if hub not in (r.a, r.b):
            if rows:
                return _REST
            return f"{names[r.a]} to {names[r.b]}"
        if rows:
            on = [e.pathway for e in r.edges if e.kind == "run"]
            return on[-1] if hub == r.a else on[0]
        return names[r.b if hub == r.a else r.a]

    def group(rows: bool) -> list[_Part]:
        held: dict[tuple[int, str], list] = defaultdict(list)
        for x, part in got:
            held[x.phase, place(x, rows)].append((x, part))
        return [_Part(name, phase, sum(x.quantity for x, _ in own), sum(s for _, s in own),
                      tuple(x for x, _ in own))
                for (phase, name), own in sorted(held.items(), key=lambda z: z[0])]  # fmt: skip

    out = group(False)
    return names[hub], out if len(out) <= 30 else group(True)


def _who_page(case: TrayCase, trays: list[_Tray]) -> _Page:
    study = case.study
    worst = trays[0]
    p = _Page(f"Who fills {worst.name}",
              "The same tray, divided by where its cables go, in the order they go in. This is the "
              "page for deciding what to move.", case.records.name)  # fmt: skip
    shades = _phases(study)
    y = p.y + 1.0
    kept: list[_Part] = []
    pair = [worst, *(t for t in trays[1:] if t.fill.loads != worst.fill.loads)][:2]
    for t in pair:
        hub, parts = _parts(study, t)
        kept = kept or parts
        mix = _listed([f"{n:,} × {c}" for c, n in t.fill.loads], 4)
        p.text(
            _MARGIN, y, truncate(f"{t.name}: {share_words(t.share)} of its limit", 3.7, _WIDTH), 3.7
        )
        p.text(_MARGIN, y + 4.6, truncate(f"{mix}. Each block is what goes to one place"
               f"{' from ' + hub if len(parts) > 1 else ''}, with its number of cables.", 2.7,
               _WIDTH), 2.7, _MUTED)  # fmt: skip
        _strip(p, t, parts, shades, y + 10.0)
        y += 36.0
    if len(study.phases) > 1:
        _phase_key(p, _MARGIN, y - 1.0, shades)
        y += 5.0
    y += 1.0
    p.line(_MARGIN, y, _MARGIN + _WIDTH, y)
    y += 7.0
    if worst.over:
        _options(p, case, worst, kept, y)
    else:
        _room(p, study, pair, y)
    return p


def _strip(p: _Page, t: _Tray, parts: list[_Part], shades, y: float) -> None:
    total = min(t.share, _MOST_SHARE)
    whole = t.share if math.isfinite(t.share) else None
    k = _WIDTH / max(total, 100.0)
    if whole and whole > total:
        k = _WIDTH / whole
    each = sum(q.cables for q in parts)
    x = _MARGIN
    limit = _MARGIN + (100 * k if whole else 0.0)
    for q in parts:
        w = q.share * k if whole else _WIDTH * q.cables / each
        color = shades[q.phase]
        p.box(x, y, w - min(0.4, 0.15 * w), 12.0, color,
              title=f"{q.name}: {_many(q.cables, 'cable')}, phase {q.phase}")  # fmt: skip
        ink = "#ffffff" if sum(int(color[i : i + 2], 16) for i in (1, 3, 5)) < 460 else _INK
        a, z = x, x + w - 0.4  # the words keep to one side of the limit's line
        if a < limit < z:
            a, z = (a, limit - 0.4) if limit - a > z - limit else (limit + 0.4, z)
        for text, dy, size in ((q.name, 5.2, 2.7), (f"{q.cables:,}", 9.4, 2.5)):
            if text_width(text, size) < z - a - 0.6:
                p.text((a + z) / 2, y + dy, text, size, ink, "middle")
        x += w
    color = OVER_COLOR if t.over else _INK
    p.line(limit, y - 2.5, limit, y + 14.5, color, 0.6)
    says = f"Limit: {t.fill.limit_pct:.1f}% fill"
    if t.share > 100:
        says += ". What is right of this line does not fit"
    w = text_width(says, 2.8)
    left = limit - w - 1.0 >= _MARGIN
    p.text(limit - 1.0 if left else limit + 1.0, y + 17.0, says, 2.8, color,
           "end" if left else "start")  # fmt: skip


def _without(study: TrayStudy, loads: set[Load]) -> TrayStudy:
    return replace(study, loads=tuple(x for x in study.loads if x not in loads))


def _now(study: TrayStudy, pathway: str) -> _Tray | None:
    """The tray's worst tray tier in another case of the study."""
    return next((t for t in _trays(study) if t.fill.pathway == pathway), None)


def _fixes(study: TrayStudy, t: _Tray, parts: list[_Part]) -> list[tuple[str, _Tray | None]]:
    """Changes that could clear an overfull tray, each with the tray as the study finds it then
    (None when it is left empty)."""
    out: list[tuple[str, _Tray | None]] = []
    way = t.fill.pathway
    # the fewest blocks whose cables would have to go another way
    gone: set[Load] = set()
    names: list[str] = []
    left = t.share
    for q in sorted(parts, key=lambda q: (-q.share, -q.phase, q.name)):
        if q.name == _REST:
            continue
        gone |= set(q.loads)
        names.append(q.name)
        left -= q.share
        if left <= 100 or not math.isfinite(t.share):
            now = _now(_without(study, gone), way)
            if now is None or not now.over:
                if len(names) < len(parts):
                    n = sum(x.quantity for x in gone)
                    names = list(dict.fromkeys(names))
                    out.append((f"Send the {_many(n, 'cable')} of {_listed(names, 4)} another way",
                                now))  # fmt: skip
                break
    here = _loads_at(study, t.stretch)
    if held := {x for x, _ in here if x.assembly == t.fill.limited_by}:
        n = sum(x.quantity for x in held)
        now = _now(_without(study, held), way)
        if now is None or not now.over:
            out.insert(0, (f"Send only the {n:,} × {t.fill.limited_by} another way", now))
    routes = {x.route for x, _ in here}
    out.append(("Add a tray tier along these routes and share the cables evenly",
                _now(study.add_tier(*routes).spread(*routes), way)))  # fmt: skip
    if t.fill.limited_by:
        bare = {k: replace(a, grip_od_mm=None) for k, a in study.assemblies.items()}
        out.append(("Lay every cable in from above, so no pulling grip has to pass",
                    _now(replace(study, assemblies=bare), way)))  # fmt: skip
    return out


def _wider(study: TrayStudy, t: _Tray) -> tuple[str, float, float] | None:
    """The next tray width that would be enough, with its fill and share, by proportion."""
    way = next(w for w in study.layout.pathways if w.name == t.fill.pathway)
    way = way.tray_tier(t.fill.tier)
    if _carrier(way) == "conduit" or not math.isfinite(t.share):
        return None
    steps = math.ceil(way.width_mm * t.share / 100 / _WIDTH_STEP_MM - EPS)
    wide = steps * _WIDTH_STEP_MM
    if wide <= way.width_mm or wide > _WIDEST_MM:
        return None
    less = way.width_mm / wide
    says = f"Make it {wide:.0f} mm ({steps * 6} in) wide and as deep, up from {way.width_mm:.0f} mm"
    return says, t.fill.fill_pct * less, t.share * less


def _options(p: _Page, case: TrayCase, t: _Tray, parts: list[_Part], y: float) -> None:
    study = case.study
    p.text(_MARGIN, y, "What would clear it", 4.0)
    rows = [("As planned", t.fill.fill_pct, t.fill.limit_pct, t.share, True)]
    for says, now in _fixes(study, t, parts):
        rows.append((says, now.fill.fill_pct, now.fill.limit_pct, now.share, now.over) if now
                    else (says, 0.0, None, 0.0, False))  # fmt: skip
    if wider := _wider(study, t):
        rows.insert(2, (wider[0], wider[1], t.fill.limit_pct, wider[2], wider[2] > 100))
    cols = (_MARGIN + 164.0, _MARGIN + 186.0, _MARGIN + 212.0)
    y += 6.5
    for x, head in zip(cols, ("Fill", "Limit", "Share of limit"), strict=True):
        p.text(x, y, head, 2.6, _MUTED, "end")
    p.text(cols[2] + 6.0, y, "Verdict", 2.6, _MUTED)
    p.text(_MARGIN, y, "Change, one at a time", 2.6, _MUTED)
    for says, fill, limit, share, over in rows:
        p.line(_MARGIN, y + 2.0, _MARGIN + _WIDTH, y + 2.0)
        y += 6.5
        p.text(_MARGIN, y, truncate(says, 2.9, 150.0), 2.9)
        cells = (f"{fill:.1f}%", "" if limit is None else f"{limit:.1f}%", share_words(share))
        for x, cell in zip(cols, cells, strict=True):
            p.text(x, y, cell, 2.9, _INK, "end")
        p.text(cols[2] + 6.0, y, "Still OVER" if over and says != "As planned" else
               "OVER the limit" if over else "Under the limit", 2.9,
               OVER_COLOR if over else _OK)  # fmt: skip
    p.block(_MARGIN, y + 6.0, f"Each row is {t.name} at its fullest point once that change is "
            "made, from the study run again"
            + (", except the wider tray, which is worked out by proportion" if wider else "")
            + ". Check what a change does to the other trays before choosing it.",
            2.6, _WIDTH, _MUTED)  # fmt: skip


def _room(p: _Page, study: TrayStudy, trays: list[_Tray], y: float) -> None:
    p.text(_MARGIN, y, "Room left before the limit", 4.0)
    y += 7.0
    for t in trays:
        name, _ = max(t.fill.loads, key=lambda z: (z[1], z[0]))
        area = sum(study.assemblies[c].cable.area_total_mm2 * n for c, n in t.fill.loads)
        one = study.assemblies[name].cable.area_total_mm2
        n = math.floor(area * (100 / t.share - 1) / one + EPS)
        dense = t.fill.target_pct and t.fill.fill_pct > t.fill.target_pct
        says = f"{t.name}: about {n:,} more of {name}, if nothing else is added."
        if dense:
            says += f" It is past the {t.fill.target_pct:g}% target for a new installation."
        y = p.block(_MARGIN, y, says, 3.0, _WIDTH, _fill_color(t.fill) if dense else _INK) + 1.0


# --- the report ------------------------------------------------------------


def density_pages(case: TrayCase) -> list[Drawing]:
    """The report's pages, US letter in landscape, in mm at full size.

    Parameters
    ----------
    case
        The study, run (``tray_records.run``).

    Returns
    -------
    list[Drawing]
        The pages, in order.
    """
    from ..refsheets.layout import notice
    from .density_maps import backbone_pages, seating_pages
    from .density_pods import door_pages, phase_page

    trays = _trays(case.study)
    pages = [_limit_page(case, trays), _summary_page(case, trays), *_map_pages(case, trays)]
    pages += [_way_page(case, s) for s in case.starts]
    if trays:
        pages.append(_who_page(case, trays))
    pages += [*seating_pages(case), *door_pages(case), *backbone_pages(case)]
    if buildout := phase_page(case):
        pages.append(buildout)
    for i, p in enumerate(pages, 1):
        p.text(_MARGIN, _FOOT, notice(), 2.5, _MUTED)
        p.text(_MARGIN + _WIDTH, _FOOT, f"Page {i} of {len(pages)}", 2.5, _MUTED, "end")
    return [p.d for p in pages]


def density_pdf(case: TrayCase) -> bytes:
    """The report as a PDF, a page a drawing, the same bytes for the same study.

    Parameters
    ----------
    case
        The study, run (``tray_records.run``).

    Returns
    -------
    bytes
        The PDF file's bytes.
    """
    from ..draw.pdf import pdf_pages
    from ..refsheets.layout import notice

    return pdf_pages(density_pages(case), f"Cable tray density report: {case.records.name}",
                     invariant=True, outline=True, subject=notice())  # fmt: skip
