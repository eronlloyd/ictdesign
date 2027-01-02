"""Two pages of the density report (``routing.density_report``) for a hall that is built and run in
parts: what hangs at each pod's door, and when the trays run out as the phases go in.

* ``door_pages(case)``, where the study names its pods (``TrayRecords.pods``): for each pod, the
  tray over its racks cut where it is fullest, with its cables drawn to scale and every tray at the
  same scale. Pods whose trays carry the same are drawn once.
* ``phase_page(case)``, where its cables go in over more than one phase: the fullest tray as each
  phase leaves it, what there is to decide before the phase that takes it over its limit, and a row
  of figures for each phase.

>>> from ictdesign.routing.tray_records import example, run
>>> case = run(example())
>>> [p.d.title for p in (*door_pages(case), phase_page(case))]
['What hangs at each pod’s door', 'Phase by phase: when the trays run out']
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..draw import Circle, text_width, truncate
from ..precision import EPS, fmt
from ..spaces.keys import rack_key, rack_name
from .assign import _carrier
from .branch_views import STATUS_COLORS
from .density_report import (
    _CABLE,
    _FOOT,
    _INK,
    _MARGIN,
    _MOST_CABLES,
    _MOST_SHARE,
    _MUTED,
    _RULE,
    _WIDTH,
    OVER_COLOR,
    _listed,
    _loads_at,
    _many,
    _Page,
    _state,
    _Tray,
    _trays,
    _wider,
    share_words,
)

if TYPE_CHECKING:
    from ..geometry.plan import Box
    from .tray_records import TrayCase
    from .tray_study import Load, TrayStudy

__all__ = ["door_pages", "phase_page"]

_KINDS = ("#5b6b7a", _CABLE, "#d98e04", "#6a4fb3", "#1d8a6b")  # assemblies, as they come
_MORE = "#a3abb3"  # those past the colors there are
_DOORS = 4  # trays to a page
_DOOR_MM = 38.0  # from one to the next
_NEAR_MM = 600.0  # how far past its racks a pod's trays are looked at
_BARS = 10  # phases in the chart


# --- pod doors ------------------------------------------------------------


@dataclass(frozen=True)
class _Door:
    """The tray at the door of ``pods``, cut: the tray there, its inside size, how high a pile
    stands at its limit, its cables by kind, and the other trays over the same racks."""

    pods: tuple[str, ...]
    tray: _Tray
    wide_mm: float
    deep_mm: float
    limit_mm: float | None
    kinds: tuple[tuple[str, float, int], ...]  # name, outside diameter, how many
    others: tuple[tuple[str, float], ...]  # name and fill


def _pct(value: float) -> str:
    """A fill, without the space the report's other pages leave out too."""
    return f"{fmt(value, 'fill_pct', unit=False)}%"


def _kind(assembly: str) -> str:
    """An assembly's name without its stock length, which makes no difference to a tray."""
    return re.sub(r", [\d.]+ m$", "", assembly)


def _served(study: TrayStudy, racks: set[str]) -> dict[tuple[str, int], set[str]]:
    """The trays that lead to these racks, with the routes that leave each of them there."""
    out: dict[tuple[str, int], set[str]] = {}
    for x in study.loads:
        r = study.routes[x.route]
        on = [e.pathway for e in r.edges if e.kind == "run"]
        for end, k in ((r.a, 0), (r.b, -1)):
            if on and end in racks:
                out.setdefault((on[k], x.tier), set()).add(x.route)
    return out


def _doors(case: TrayCase) -> list[_Door]:
    """Each pod's door, the pods in the order the study names them."""
    study, state = case.study, _state(case.study)
    boxes = {rack_key(study.layout, r): r.box_mm for r in study.layout.racks}
    keys = {rack_name(study.layout, r): rack_key(study.layout, r) for r in study.layout.racks}
    nodes = study.graph.nodes
    ways = {w.name: w for w in study.layout.pathways}
    out: dict[tuple[object, ...], _Door] = {}
    for pod, names in case.pods.items():
        racks = {keys[n] for n in names}
        if not racks:
            continue
        held = [boxes[k] for k in racks]
        x0, y0 = (min(b[i] for b in held) - _NEAR_MM for i in (0, 1))
        x1, y1 = (max(b[i] for b in held) + _NEAR_MM for i in (2, 3))
        served = _served(study, racks)

        def near(t: _Tray, box: Box = (x0, y0, x1, y1)) -> bool:
            (ax, ay), (bx, by) = (nodes[n].at[:2] for n in (t.stretch.edge.a, t.stretch.edge.b))
            return (min(ax, bx) <= box[2] and max(ax, bx) >= box[0]
                    and min(ay, by) <= box[3] and max(ay, by) >= box[1])  # fmt: skip

        own = [t for t in _trays(study, within=near) if (t.fill.pathway, t.fill.tier) in served]
        if not own:
            continue
        t = own[0]
        way = ways[t.fill.pathway].tray_tier(t.fill.tier)
        kinds: dict[str, tuple[float, int]] = {}
        for name, n in t.fill.loads:
            k = _kind(name)
            kinds[k] = (study.assemblies[name].cable.od_mm, kinds.get(k, (0.0, 0))[1] + n)
        limit = t.fill.limit_pct
        door = _Door((pod,), t, way.width_mm, way.depth_mm,
                     None if _carrier(way) == "conduit" else
                     (limit or 0.0) / 100 * way.depth_mm / state.packing,
                     tuple((k, od, n) for k, (od, n) in sorted(kinds.items())),
                     tuple((o.name, o.fill.fill_pct) for o in own[1:]))  # fmt: skip
        same = (door.wide_mm, door.deep_mm, door.limit_mm, door.kinds, t.fill.status,
                tuple(f for _, f in door.others))  # fmt: skip
        was = out.get(same)
        out[same] = door if was is None else replace(was, pods=(*was.pods, pod))
    return list(out.values())


def _colors(doors: list[_Door]) -> dict[str, str]:
    """A color for each kind of cable, those with the most cables first."""
    most: Counter[str] = Counter()
    for d in doors:
        for name, _, n in d.kinds:
            most[name] += n
    return {name: _KINDS[i] if i < len(_KINDS) else _MORE
            for i, name in enumerate(sorted(most, key=lambda k: (-most[k], k)))}  # fmt: skip


def door_pages(case: TrayCase) -> list[_Page]:
    """The pages of pod doors, four trays to a page.

    Parameters
    ----------
    case
        The study, run.

    Returns
    -------
    list
        The pages, none where the study names no pods or no cable goes to them.
    """
    doors = _doors(case)
    colors = _colors(doors)
    packing = _state(case.study).packing
    pages = []
    for i in range(0, len(doors), _DOORS):
        p = _Page("What hangs at each pod’s door" + (", continued" if i else ""),
                  "The tray over each pod, cut where it is fullest over the pod’s own racks. Every "
                  "cable is there, and all of it is to one scale.", case.records.name)  # fmt: skip
        k = min(158.0 / max(d.wide_mm for d in doors),
                25.0 / max(max(d.deep_mm, d.limit_mm or 0.0) for d in doors))  # fmt: skip
        y = p.y + 3.0
        for d in doors[i : i + _DOORS]:
            _door(p, d, y, k, packing, colors)
            y += _DOOR_MM
        _key(p, doors[i : i + _DOORS], colors, y + 1.0, packing)
        pages.append(p)
    return pages


def _door(p: _Page, d: _Door, y: float, k: float, packing: float, colors: dict[str, str]) -> None:
    t, x0 = d.tray, _MARGIN + 1.0
    base, wide = y + 25.0, d.wide_mm * k
    if d.limit_mm is None:
        p.text(x0, y + 12.0, "A conduit, so it is not drawn as a tray.", 2.8, _MUTED)
    else:
        _pile(p, d, x0, base, k, packing, colors)
        for x1, y1, x2, y2 in ((0.0, d.deep_mm, 0.0, 0.0), (0.0, 0.0, d.wide_mm, 0.0),
                               (d.wide_mm, 0.0, d.wide_mm, d.deep_mm)):  # fmt: skip
            p.line(x0 + x1 * k, base - y1 * k, x0 + x2 * k, base - y2 * k, _INK, 0.7)
        up = base - d.limit_mm * k
        p.line(x0 - 2.0, up, x0 + wide + 2.0, up, OVER_COLOR, 0.35, dash=(1.6, 1.1))
    x = _MARGIN + 168.0
    room = _MARGIN + _WIDTH - x
    p.text(x, y + 3.0, truncate(_listed(list(d.pods), 4), 3.9, room), 3.9)
    color = STATUS_COLORS[t.fill.status]
    fill = f"{_pct(t.fill.fill_pct)} fill"
    p.text(x, y + 9.3, fill, 4.4, color)
    target = t.fill.target_pct
    says = f"{share_words(t.share)} of its limit"
    if t.over:
        says += ", OVER"
    elif target and t.fill.fill_pct > target:
        says += f", past the {target:g}% target"
    at = x + text_width(fill, 4.4) + 3.0
    p.text(at, y + 9.3, truncate(says, 2.8, _MARGIN + _WIDTH - at), 2.8, color)
    rows = [f"{n:,} × {name}, {fmt(od, "od_mm")}" for name, od, n in
            sorted(d.kinds, key=lambda z: -z[1] * z[1] * z[2])]  # fmt: skip
    if len(rows) > 3:
        rows = [*rows[:2], f"and {len(rows) - 2} other kinds"]
    cut = f"Cut in {t.name}" + ("; the others are alike" if len(d.pods) > 1 else "")
    y += 14.3
    for row in rows:
        p.text(x, y, truncate(row, 2.8, room), 2.8)
        y += 4.0
    p.text(x, y, truncate(cut, 2.6, room), 2.6, _MUTED)
    if d.others:
        name, fill_pct = d.others[0]
        more = f" and {len(d.others) - 1} more" if len(d.others) > 1 else ""
        p.text(x, y + 3.8, truncate(f"Also {name}, {_pct(fill_pct)} fill{more}", 2.6, room), 2.6,
               _MUTED)  # fmt: skip


def _pile(p: _Page, d: _Door, x0: float, base: float, k: float, packing: float,
          colors: dict[str, str]) -> None:  # fmt: skip
    """The cables, each kind side by side with the others and as wide as its share of the area.
    Too many to tell apart are drawn as the block they take."""
    area = [math.pi / 4 * od * od * n for _, od, n in d.kinds]
    high = sum(area) / packing / d.wide_mm
    many = sum(n for _, _, n in d.kinds) > _MOST_CABLES
    for (name, od, n), a in zip(d.kinds, area, strict=True):
        wide = d.wide_mm * a / sum(area)
        if many:
            p.box(x0, base - high * k, wide * k, high * k, colors[name],
                  title=f"{n:,} × {name}")  # fmt: skip
        else:
            pitch = od * math.sqrt(math.pi / 4 / packing)
            cols = max(int(wide / pitch), 1)
            for i in range(n):
                row, col = divmod(i, cols)
                p.d.add(Circle(x0 + (col + 0.5) * wide / cols * k, base - (row + 0.5) * pitch * k,
                               od / 2 * k, fill=colors[name], stroke="none"))  # fmt: skip
        x0 += wide * k


def _key(p: _Page, doors: list[_Door], colors: dict[str, str], y: float, packing: float) -> None:
    x = _MARGIN + 1.0
    here = {name for d in doors for name, _, _ in d.kinds}
    for name, color in colors.items():
        if name not in here or color == _MORE:
            continue
        w = 9.0 + text_width(name, 2.7)
        if x + w > _MARGIN + _WIDTH:
            x, y = _MARGIN + 1.0, y + 4.6
        p.d.add(Circle(x + 1.5, y - 1.0, 1.5, fill=color, stroke="none"))
        p.text(x + 4.3, y, name, 2.7)
        x += w
    if any(colors[n] == _MORE for n in here):
        p.d.add(Circle(x + 1.5, y - 1.0, 1.5, fill=_MORE, stroke="none"))
        p.text(x + 4.3, y, "Other kinds", 2.7)
    y += 5.0
    p.line(_MARGIN, y - 0.9, _MARGIN + 9.0, y - 0.9, OVER_COLOR, 0.35, dash=(1.6, 1.1))
    says = (f"How high the cables stand at the tray’s limit, if they take {_pct(100 * packing)} of "
            "the pile’s area (a design default).")  # fmt: skip
    if any(sum(n for _, _, n in d.kinds) > _MOST_CABLES for d in doors):
        says += f" More than {_MOST_CABLES:,} cables are drawn as a block."
    p.block(_MARGIN + 11.0, y, says, 2.7, _WIDTH - 11.0, _MUTED)


# --- the buildout ------------------------------------------------------------


@dataclass(frozen=True)
class _Phase:
    """What one phase adds and what it leaves: its ``loads``, the racks it reaches first, the
    ``fullest`` tray once it is in with the ``share`` of its final limit in use, and how far its
    cables reach."""

    phase: int
    name: str
    loads: tuple[Load, ...]
    racks: int
    fullest: str
    share: float
    longest_m: float
    spare_m: float | None


def _built(case: TrayCase) -> list[_Phase]:
    study = case.study
    keys = {rack_name(study.layout, r): rack_key(study.layout, r) for r in study.layout.racks}
    pod_of = {keys[n]: pod for pod, names in case.pods.items() for n in names}
    ends_up = {(t.fill.pathway, t.fill.tier): t for t in _trays(study)}
    out: list[_Phase] = []
    seen: set[str] = set()
    for q in study.phases:
        loads = tuple(x for x in study.loads if x.phase == q)
        ends = {end for x in loads for end in (study.routes[x.route].a, study.routes[x.route].b)}
        pods = {pod_of[k] for k in ends if k in pod_of}
        label = f"Phase {q}" + (f", {min(pods)}" if len(pods) == 1 else "")
        shares = []
        for f in study.fills(phase=q):
            last = ends_up.get((f.pathway, f.tier))
            if f.fill_pct and last is not None and last.fill.limit_pct:
                shares.append((100 * f.fill_pct / last.fill.limit_pct, last.name))
        share, fullest = max(shares, default=(0.0, ""))
        mine = {(x.route, x.assembly) for x in loads}
        reach = [r for r in case.reaches if (r.route, r.assembly) in mine]
        spare = [r.spare_m for r in reach if r.spare_m is not None]
        out.append(_Phase(q, label, loads, len(ends - seen), fullest, share,
                          max((r.needs_m for r in reach), default=0.0),
                          min(spare, default=None)))  # fmt: skip
        seen |= ends
    return out


def phase_page(case: TrayCase) -> _Page | None:
    """The page of the buildout.

    Parameters
    ----------
    case
        The study, run.

    Returns
    -------
    _Page or None
        The page; None for a study of one phase, or where no tray has room to measure.
    """
    study = case.study
    t = next((t for t in _trays(study) if math.isfinite(t.share)), None)
    if t is None or len(study.phases) < 2:
        return None
    built = _built(case)
    p = _Page("Phase by phase: when the trays run out",
              f"{t.name} is the closest to its limit. This is how it fills up, and what each phase "
              "brings.", case.records.name)  # fmt: skip
    top = p.y + 3.0
    adds = _adds(study, t)
    _bars(p, t, adds, top)
    _decide(p, study, t, adds, _MARGIN + 142.0, top)
    _table(p, built, top + 84.0)
    return p


def _adds(study: TrayStudy, t: _Tray) -> dict[int, float]:
    """What each phase adds to a tray where it is fullest, as a share of its limit in percent."""
    out = dict.fromkeys(study.phases, 0.0)
    for x, part in _loads_at(study, t.stretch):
        out[x.phase] += part
    return out


def _bars(p: _Page, t: _Tray, adds: dict[int, float], y: float) -> None:
    p.text(_MARGIN, y, truncate(f"{t.name} as each phase goes in", 3.7, 130.0), 3.7)
    p.text(_MARGIN, y + 4.8, "Share of its limit in use", 2.7, _MUTED)
    x0, base, high = _MARGIN + 11.0, y + 66.0, 50.0
    peak = min(max(100.0, t.share), _MOST_SHARE) * 1.08
    k = high / peak
    shown = list(adds)[-_BARS:]
    wide = 116.0 / max(len(shown), 3)
    end = x0 + wide * len(shown)
    for v in (0, 50, 100):
        full = v == 100
        p.line(x0, base - v * k, end, base - v * k, _INK if full else _RULE, 0.45 if full else 0.25)
        p.text(x0 - 1.5, base - v * k + 0.9, f"{v}%", 2.6, _INK if full else _MUTED, "end")
    had = sum(v for q, v in adds.items() if q not in shown)
    for i, q in enumerate(shown):
        x, w = x0 + (i + 0.16) * wide, 0.68 * wide
        now = had + adds[q]
        low, up = (min(v, peak) * k for v in (had, now))
        past = now > 100 * (1 + EPS)
        p.box(x, base - low, w, low, "#c3cad1")
        if up > low:
            p.box(x, base - up, w, up - low, OVER_COLOR if past else "#1c5cab",
                  title=f"Phase {q} adds {share_words(adds[q])} of the limit")  # fmt: skip
        says = share_words(now) + (" OVER" if past and wide > 15 else "")
        p.text(x + w / 2, base - up - 1.5, says, 2.9 if wide > 11 else 2.4,
               OVER_COLOR if past else _INK, "middle", halo="#ffffff", halo_width=0.7)  # fmt: skip
        p.text(x + w / 2, base + 4.2, f"Phase {q}" if wide > 15 else str(q), 2.7, _INK, "middle")
        had = now
    says = "The darker part is what the phase adds; gray was there before."
    if len(adds) > len(shown):
        says += f" The {len(adds) - len(shown)} phases before are in the gray."
    p.text(_MARGIN, base + 9.6, says, 2.6, _MUTED)


def _decide(p: _Page, study: TrayStudy, t: _Tray, adds: dict[int, float], x: float,
            y: float) -> None:  # fmt: skip
    wide = _MARGIN + _WIDTH - x
    done, over = 0.0, None
    for q, v in adds.items():
        if done + v > 100 * (1 + EPS):
            over = q
            break
        done += v
    says = []
    if over is None:
        head = "Every phase fits"
        says.append(f"With all {len(adds)} phases in, {share_words(t.share)} of the limit is used.")
        if t.over:
            head = "There is area left, but not depth"
            says.append("The cables stack deeper than the tray’s rule allows.")
        elif t.fill.target_pct and t.fill.fill_pct > t.fill.target_pct:
            says.append(f"The tray is past the {t.fill.target_pct:g}% target for a new "
                        "installation.")  # fmt: skip
    else:
        head = f"What to decide before phase {over}"
        before = [q for q in adds if q < over]
        if before:
            one = len(before) == 1
            named = f"Phase {before[0]}" if one else f"Phases {before[0]} to {before[-1]}"
            says.append(f"{named} {'uses' if one else 'use'} "
                        f"{share_words(done)} of the limit, and phase {over} adds "
                        f"{share_words(adds[over])}.")  # fmt: skip
        else:
            says.append(f"The first phase alone is {share_words(adds[over])} of the limit.")
        by: defaultdict[str, float] = defaultdict(float)
        for load, part in _loads_at(study, t.stretch):
            if load.phase == over:
                by[load.assembly] += part
        name, most = max(by.items(), key=lambda z: (z[1], z[0]))
        count = sum(z.quantity for z, _ in _loads_at(study, t.stretch)
                    if z.phase == over and z.assembly == name)  # fmt: skip
        extra = math.ceil((done + adds[over] - 100) * count / most - EPS)
        if extra <= count:
            says.append(f"That is {extra:,} of phase {over}’s {count:,} × {name} more than fit.")
        else:
            says.append(f"Leaving out all {count:,} × {name} of phase {over} is not enough.")
        if by_grip := t.fill.limited_by:
            first = min(z.phase for z, _ in _loads_at(study, t.stretch) if z.assembly == by_grip)
            says.append(f"The limit is {_pct(t.fill.limit_pct or 0.0)} because the pulling grip on "
                        f"{by_grip}, which goes in from phase {first}, must slide over the cables "
                        "already there. Pull it in first and the tray holds more.")  # fmt: skip
        if wider := _wider(study, t):
            says.append(f"{wider[0]}, and all of it uses {share_words(wider[2])} of the limit.")
        says.append("The tray is easiest to change while it is nearly empty. The page on who fills "
                    "it compares the ways to clear it.")  # fmt: skip
    p.text(x, y, truncate(head, 3.7, wide), 3.7, OVER_COLOR if t.over else _INK)
    y += 7.0
    for row in says:
        p.text(x, y, "•", 3.0)
        y = p.block(x + 3.5, y, row, 3.0, wide - 3.5) + 1.8


def _table(p: _Page, built: list[_Phase], y: float) -> None:
    cols = ((0.0, "Phase", 38.0), (40.0, "New racks", 0.0), (60.0, "Cables added", 94.0),
            (156.0, "Fullest tray once it is in", 52.0), (226.0, "Longest need", 0.0),
            (254.0, "Least spare", 0.0))  # fmt: skip
    right = {"New racks": 54.0, "Longest need": 232.0, "Least spare": 254.0}
    for x, head, _ in cols:
        at = right.get(head)
        p.text(_MARGIN + (x if at is None else at), y, head, 2.6, _MUTED,
               "start" if at is None else "end")  # fmt: skip
    most = int((_FOOT - y - 13.0) // 6.2)
    shown = built if len(built) <= most else built[: most - 1]
    for b in shown:
        p.line(_MARGIN, y + 1.9, _MARGIN + _WIDTH, y + 1.9)
        y += 6.2
        count: Counter[str] = Counter()
        for load in b.loads:
            count[_kind(load.assembly)] += load.quantity
        p.text(_MARGIN, y, truncate(b.name, 2.9, 38.0), 2.9)
        p.text(_MARGIN + 54.0, y, str(b.racks), 2.9, anchor="end")
        mix = _listed([f"{n:,} × {c}" for c, n in count.most_common()], 3)
        p.text(_MARGIN + 60.0, y, truncate(mix, 2.9, 92.0), 2.9)
        if b.fullest:
            past = b.share > 100 * (1 + EPS)
            share = share_words(b.share) + (" OVER" if past else "")
            w = text_width(share, 2.9)
            p.text(_MARGIN + 156.0, y, share, 2.9, OVER_COLOR if past else _INK)
            p.text(_MARGIN + 158.0 + w, y, truncate(b.fullest, 2.9, 54.0 - w), 2.9)
        p.text(_MARGIN + 232.0, y, fmt(b.longest_m, "length_m"), 2.9, anchor="end")
        if b.spare_m is not None:
            p.text(_MARGIN + 254.0, y, fmt(b.spare_m, "length_m"), 2.9,
                   OVER_COLOR if b.spare_m < 0 else _INK, "end")  # fmt: skip
    says = (
        "Every phase is measured against the limit there is once all of them are in. Lengths run "
        "from port to port, or from rack top to rack top where the ports aren’t known."
    )
    if len(shown) < len(built):
        says = f"And {_many(len(built) - len(shown), 'more phase')}. " + says
    p.block(_MARGIN, y + 6.0, says, 2.6, _WIDTH, _MUTED)
