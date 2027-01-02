"""Synthetic sheets that look like a vector PDF plotted from AutoCAD, with a known answer, for
testing the takeoff (#1242).

``autocad_sheet(seed)`` is ``revit.revit_sheet``'s counterpart for the way a technology drawing is
often drafted in AutoCAD. It has the same answer (a ``RevitSheet``) and the same bare page: strokes
in no useful order, with nothing that says what they belong to. What is different was seen on a set
of such sheets for real telecom rooms, and nothing of those sheets is copied:

* **solid walls**: each wall is filled in gray, plotted as triangles, with no heavy outline;
* **a plywood lining** inside the side walls, a line 19 mm off the wall;
* **a door** that opens into the room or out of it, its swing in short straight pieces;
* **an alcove** the room opens to, as wide as a cabinet is deep or wider;
* **open racks that look the same from both sides**, with an arrow beside each at its front and no
  name on the plan;
* **names in a panel of their own**, inside each rack's outline on the elevation;
* **dimension lines that run on** 76 mm past their ticks, which are thick and plot as slivers;
* **trays in solid lines on a plan of their own**, the room drawn again beside the floor plan;
* **clearance zones** in dashed lines in front of and behind the racks;
* **wall equipment**: shallow boxes on a wall, such as a grounding busbar and a panel.

The same seed gives the same bytes; ``VERSION`` changes whenever it would not. Everything on the
sheet is made up, and the sheet says so. It credits ictdesign.dev and carries the notice
"© <year> ictdesign.dev · CC BY 4.0". Needs ``ictdesign[pdf,markups]``.

>>> s = autocad_sheet(3)
>>> len(s.layout.racks), s.scale, len(s.layout.floor.outline), len(s.layout.pathways)
(4, '1:50', 8, 2)
"""

import math
import random
from dataclasses import replace
from itertools import pairwise

from ..draw.partmap import Page, Part, PartMap, View
from ..draw.sheets import Scale, paper, scale
from ..spaces.floor import Floor, Keepout, Layout, Pathway, PlacedRack, rect
from ..spaces.racks import Rack, RackType
from .revit import (
    _TURN,
    GRAY,
    Box,
    Point,
    RevitSheet,
    RevitSheetError,
    _box,
    _length_text,
    _opening,
    _Plot,
    _scaled,
    _sheet_box,
    _title,
    _title_block,
    _turned,
    _write,
)

__all__ = ["PROBLEMS", "VERSION", "autocad_sheet"]

VERSION = 1  # bump whenever the same seed would give a different sheet or answer

# What the seed may plant: racks too close to the wall in front of them or behind them.
PROBLEMS = ("front", "rear")

RACK_W_MM, RACK_D_MM, RACK_H_MM = 520.0, 380.0, 2135.0  # an open 2-post rack on its base
GAP_MM = 250.0  # a vertical manager between two racks
WALL_MM = 150.0
LINING_MM = 19.0  # 3/4 in plywood
DOOR_MM = 915.0
LEAF_MM = 40.0
TRAY_MM = 305.0
OVERRUN_MM = 76.2  # how far a dimension line runs on past its last tick
ZONE_MM = {"front": 900.0, "rear": 600.0}  # the clearance zones drawn
_THIN, _MEDIUM = 0.13, 0.25  # one pen for the walls' edges, one for what is in the room
_AWAY_MM = 320.0  # how far right of the floor plan the overhead plan is, on paper


def _walls(width: float, top: float, depth: float, alcove: Point, door: tuple[float, float]
           ) -> list[Box]:  # fmt: skip
    """The solid walls round the room, its alcove and its doorway, before the room is turned. The
    side walls stand back by their lining."""
    t, out = WALL_MM, LINING_MM
    west, east, south = -out, width + out, top + depth
    a0, a1 = alcove
    return [
        (west - t, top - t, west, south + t),
        (east, top - t, east + t, south + t),
        (west, top - t, a0, top),
        (a1, top - t, east, top),
        (a0 - t, -t, a0, top - t),
        (a1, -t, a1 + t, top - t),
        (a0, -t, a1, 0.0),
        (west, south, door[0], south + t),
        (door[1], south, east, south + t),
    ]


def _solid(plot: _Plot, box: Box) -> None:
    """A filled wall: two triangles, each with a hairline round it in the same gray."""
    x0, y0, x1, y1 = box
    for tri in (((x0, y0), (x1, y0), (x0, y1)), ((x1, y0), (x1, y1), (x0, y1))):
        plot.fills.append((tri, GRAY))
        for a, b in pairwise((*tri, tri[0])):
            plot.line(a, b, 0.0, GRAY, rough=False)


def _sliver(plot: _Plot, x: float, y: float) -> None:
    """A dimension's tick: a stroke at 45° so thick that it is plotted as its outline."""
    r, half = 1.1, 0.15
    a, b = (x - r, y + r), (x + r, y - r)
    ring = [(a[0] - half, a[1] - half), (b[0] - half, b[1] - half),
            (b[0] + half, b[1] + half), (a[0] + half, a[1] + half)]  # fmt: skip
    for p, q in zip(ring, ring[1:] + ring[:1], strict=True):
        plot.line(p, q, _THIN, rough=False)


def _dimension(plot: _Plot, stops: list[float], on: list[float], at: float, level: bool,
               imperial: bool, over: float) -> None:  # fmt: skip
    """A dimension string at ``at`` on the sheet, its line running on by ``over``."""

    def pt(u: float, v: float) -> Point:
        return (u, v) if level else (v, u)

    plot.line(pt(on[0] - over, at), pt(on[-1] + over, at), _THIN, rough=False)
    for u in on:
        plot.line(pt(u, at - over), pt(u, at + 8), _THIN, rough=False)
        _sliver(plot, *pt(u, at))
    for (s0, s1), (u0, u1) in zip(pairwise(stops), pairwise(on), strict=True):
        x, y = pt((u0 + u1) / 2, at - 1.0)
        plot.text(x, y, _length_text(s1 - s0, imperial), 2.0, up=not level)


def _elevation(plot: _Plot, x: float, y: float, s: Scale, names: list[str]) -> None:
    """The racks from the front, side by side, each one's name in a panel inside its outline."""
    k = 1 / s.ratio
    w, h = RACK_W_MM * k, RACK_H_MM * k
    for n, name in enumerate(names):
        x0 = x + n * (RACK_W_MM + GAP_MM) * k
        boxes = ((x0, y, w, h), (x0 + 2, y + h - 10, w - 4, 6), (x0 + 2, y, w - 4, h - 12))
        for box in boxes:
            for a, b in _box(*box):
                plot.line(a, b, _MEDIUM, rough=False)
        plot.text(x0 + w / 2, y + h - 6, name, 2.4)


def autocad_sheet(seed: int, *, problems: tuple[str, ...] | None = None, rotate: int | None = None,
                  text: str = "font", print_scale: float = 1.0) -> RevitSheet:  # fmt: skip
    """A synthetic telecom room sheet in the style of an AutoCAD plot, the same for the same
    ``seed``.

    Parameters
    ----------
    seed
        The seed; the generator draws only from its own ``random.Random(seed)``.
    problems
        Which ``PROBLEMS`` to plant; none or one of them, chosen by the seed, when None.
    rotate
        The page's ``/Rotate``: 0, 90, 180 or 270; chosen by the seed when None.
    text
        ``"font"`` for lettering a reader can extract, ``"outlines"`` for filled shapes.
    print_scale
        The size of the print: 0.5 for a half-size set.

    Returns
    -------
    RevitSheet
        The PDF and its answer, the same record as ``revit_sheet`` gives. The ``example`` is a rack
        of the plan, whose symbol doesn't say which side is its front.

    Raises
    ------
    RevitSheetError
        For an unknown problem, a turn that isn't a quarter turn, an unknown ``text`` or a
        ``print_scale`` that isn't above 0.
    """
    from ..refsheets.layout import notice

    rng = random.Random(seed)
    pick = rng.choice(("", *PROBLEMS))
    turn = rng.choice((0, 90, 270))
    planted = {pick} - {""} if problems is None else set(problems)
    if planted - set(PROBLEMS):
        raise RevitSheetError(f"Plant any of {', '.join(PROBLEMS)}; not "
                              f"{', '.join(sorted(planted))}.")  # fmt: skip
    rotate = turn if rotate is None else rotate
    if rotate not in (0, 90, 180, 270):
        raise RevitSheetError(f"A page turns by 0, 90, 180 or 270 degrees, not {rotate}.")
    if text not in ("font", "outlines"):
        raise RevitSheetError(f"Text is 'font' or 'outlines', not {text!r}.")
    if not print_scale > 0:
        raise RevitSheetError(f"A print scale is above 0, not {print_scale:g}.")

    text_notice = notice()
    imperial = rng.random() < 0.6
    s = scale('1/4" = 1\'-0"' if imperial else "1:50")
    other = scale('1/2" = 1\'-0"' if imperial else "1:20")
    k = 1 / s.ratio
    plot = _Plot(rng)

    # The room before it is turned: the alcove opens from its north side, and the racks face south.
    count = rng.randint(2, 5)
    rear = 450.0 if "rear" in planted else float(rng.choice((750, 900)))
    front = 750.0 if "front" in planted else float(rng.choice((1200, 1500)))
    row = count * RACK_W_MM + (count - 1) * GAP_MM
    row_x = float(rng.choice((900, 1050)))
    width = row_x + row + 1650.0
    top = float(rng.choice((600, 900)))  # how deep the alcove is
    depth = rear + RACK_D_MM + front
    wide = float(rng.choice((1200, 1500)))
    alcove = (row_x + 150, row_x + 150 + wide)
    whole = top + depth  # the alcove and the room
    jamb = width - DOOR_MM - 200.0
    racks = [(f"R{n + 1}", row_x + n * (RACK_W_MM + GAP_MM), top + rear) for n in range(count)]
    walls_ = _walls(width, top, depth, alcove, (jamb, jamb + DOOR_MM))
    outline = [(0.0, top), (alcove[0], top), (alcove[0], 0.0), (alcove[1], 0.0), (alcove[1], top),
               (width, top), (width, whole), (0.0, whole)]  # fmt: skip
    # Shallow boxes on the walls, clear of the racks' zones: a busbar, and a panel by the door.
    mounted = [("TGB", (width - 700.0, top, width - 200.0, top + 60.0)),
               ("PANEL", (0.0, top + 100.0, 110.0, top + 500.0))]  # fmt: skip

    turns = rng.randint(0, 3)
    room_w, room_d = (width, whole) if turns % 2 == 0 else (whole, width)
    ox, oy = 70.0, 70.0

    def turned(p: Point) -> Point:
        return _turned(p, turns, width, whole)

    def turned_box(b: Box) -> Box:
        (ax, ay), (bx, by) = turned(b[:2]), turned(b[2:])
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)

    def place(p: Point) -> Point:
        return ox + p[0] * k, oy + p[1] * k

    def drawn(p: Point, view: int = 0) -> Point:
        """A point of the room before its turn, on the floor plan (0) or the overhead plan (1)."""
        x, y = place(turned(p))
        return x + view * _AWAY_MM, y

    def on_view(b: Box, view: int = 0) -> Box:
        x0, y0, x1, y1 = turned_box(b)
        (px, py), (qx, qy) = place((x0, y0)), place((x1, y1))
        return px + view * _AWAY_MM, py, qx + view * _AWAY_MM, qy

    for view in (0, 1):
        for w in walls_:
            _solid(plot, on_view(w, view))
        for x in (0.0, width):
            plot.line(drawn((x, top), view), drawn((x, whole), view), _THIN)

    # The door: its leaf open into the corridor or the room, the swing in short straight pieces.
    # A leaf in the room is a thin box, which could be taken for a wall.
    inward = rng.random() < 0.5
    face, way = (whole, -1) if inward else (whole + WALL_MM, 1)
    hinge, closed = (jamb, face), (jamb + DOOR_MM, face)
    swing = [(hinge[0] + DOOR_MM * math.cos(i * math.pi / 32),
              hinge[1] + way * DOOR_MM * math.sin(i * math.pi / 32))
             for i in range(17)]  # fmt: skip
    for a, b in pairwise(swing):
        plot.line(drawn(a), drawn(b), _THIN, rough=False)
    plot.line(drawn(hinge), drawn((jamb, face + way * DOOR_MM)), _MEDIUM, rough=False)
    if inward:
        back, end = jamb - LEAF_MM, face - DOOR_MM
        for a, b in (((jamb, end), (back, end)), ((back, end), (back, face))):
            plot.line(drawn(a), drawn(b), _MEDIUM, rough=False)

    for _name, x, y in racks:
        for a, b in (*_box(0, 0, RACK_W_MM, RACK_D_MM), ((0, 75), (RACK_W_MM, 75)),
                     ((0, RACK_D_MM - 75), (RACK_W_MM, RACK_D_MM - 75))):  # fmt: skip
            plot.line(drawn((x + a[0], y + a[1])), drawn((x + b[0], y + b[1])), _MEDIUM)
        # The arrow, its tip at the rack: it stands at the side the rack is worked on from.
        tip = (x + RACK_W_MM / 2, y + RACK_D_MM + 90)
        for dx in (-75, 75):
            plot.line(drawn((tip[0] + dx, tip[1] + 75)), drawn(tip), _THIN, rough=False)
    x0, x1, y0 = row_x, row_x + row, top + rear
    for zone in ((x0, y0 + RACK_D_MM, x1, y0 + RACK_D_MM + ZONE_MM["front"]),
                 (x0, y0 - ZONE_MM["rear"], x1, y0)):  # fmt: skip
        bx = on_view(zone)
        for a, b in _box(bx[0], bx[1], bx[2] - bx[0], bx[3] - bx[1]):
            plot.dashed(a, b, _THIN, dash=2.5, gap=1.2)
    for name, room_box in mounted:
        bx = on_view(room_box)
        for p, q in _box(bx[0], bx[1], bx[2] - bx[0], bx[3] - bx[1]):
            plot.line(p, q, _MEDIUM, rough=False)
        # Its name stands beside it, toward the middle of the room.
        (cx, cy), (mx, my) = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2), drawn((width / 2, whole))
        if bx[2] - bx[0] > bx[3] - bx[1]:
            plot.text(cx, cy + (4.5 if cy < my else -3), name, 1.6)
        else:
            plot.text(cx + math.copysign(5, mx - cx), cy + 0.5, name, 1.6)

    # The trays, on the overhead plan: one over the racks from wall to wall, one down from it.
    mid = y0 + RACK_D_MM / 2
    down = row_x + row + 400.0
    half = TRAY_MM / 2
    runs = [((0.0, mid), (width, mid)), ((down, mid + half), (down, whole))]
    for a, b in runs:
        level = a[1] == b[1]
        u = (0, half) if level else (half, 0)
        for sign in (-1, 1):
            plot.line(drawn((a[0] + sign * u[0], a[1] + sign * u[1]), 1),
                      drawn((b[0] + sign * u[0], b[1] + sign * u[1]), 1), _THIN)  # fmt: skip
        long = math.dist(a, b)
        for n in range(int((long - 100) // 229) + 1):
            for at in (100 + n * 229, 125 + n * 229):  # a rung is two lines
                if at >= long:
                    continue
                p = (a[0] + at, a[1]) if level else (a[0], a[1] + at)
                plot.line(drawn((p[0] - u[0], p[1] - u[1]), 1),
                          drawn((p[0] + u[0], p[1] + u[1]), 1), _THIN, rough=False)  # fmt: skip

    rack_box = {name: turned_box((x, y, x + RACK_W_MM, y + RACK_D_MM)) for name, x, y in racks}
    edges = list(rack_box.values())
    xs = sorted({0.0, min(b[0] for b in edges), max(b[2] for b in edges), room_w})
    ys = sorted({0.0, min(b[1] for b in edges), max(b[3] for b in edges), room_d})
    # A string stands clear of the door's swing, whichever side of the room the door is on.
    off = [(WALL_MM + LINING_MM + (DOOR_MM if turns == side else 0)) * k + 14 for side in (2, 1)]
    _dimension(plot, xs, [place((v, 0.0))[0] for v in xs], oy - off[0], True, imperial,
               OVERRUN_MM * k)  # fmt: skip
    _dimension(plot, ys, [place((0.0, v))[1] for v in ys], ox - off[1], False, imperial,
               OVERRUN_MM * k)  # fmt: skip

    sheet_w, sheet_h = paper("ARCH D").width_mm, paper("ARCH D").height_mm
    below = oy + (room_d + WALL_MM + DOOR_MM) * k + 40
    for n, name in enumerate(("TELECOM ROOM FLOOR PLAN", "TELECOM ROOM OVERHEAD PLAN")):
        _title(plot, 40 + n * _AWAY_MM, below, str(n + 1), name, s.label)
    names = [name for name, _, _ in racks]
    _elevation(plot, 60, 400, other, names)
    _title(plot, 40, 400 + RACK_H_MM / other.ratio + 20, "3", "RACK ELEVATIONS", other.label)
    _title_block(plot, sheet_w, sheet_h, seed, text_notice)

    facing = "south"
    for _ in range(turns):
        facing = _TURN[facing]
    shape = [turned(p) for p in outline]
    if turns % 4:  # keep the walls' numbers running from the corner nearest the top left
        start = min(range(8), key=lambda n: (shape[n][1], shape[n][0]))
        shape = shape[start:] + shape[:start]
    floor = Floor("Telecom room 1A-104", tuple(shape))
    boxes = {name: turned_box(b) for name, b in mounted}
    floor.keepouts = [Keepout(name, rect(b[0], b[1], b[2] - b[0], b[3] - b[1]), "equipment")
                      for name, b in boxes.items()]  # fmt: skip
    model = RackType("2-post rack on its base, 45U", 45, outer_width_mm=RACK_W_MM,
                     outer_depth_mm=RACK_D_MM, outer_height_mm=RACK_H_MM,
                     source="Made up for a synthetic sheet")  # fmt: skip
    layout = Layout(floor, name="Telecom room 1A-104")
    layout.racks = [PlacedRack(Rack(model, name=n), b[0], b[1], facing)
                    for n, b in rack_box.items()]  # fmt: skip
    layout.pathways = [Pathway(f"Tray {n}", tuple(sorted((turned(a), turned(b)))),
                               width_mm=TRAY_MM, elevation_mm=RACK_H_MM + 300, carrier="ladder")
                       for n, (a, b) in enumerate(runs, 1)]  # fmt: skip
    door = turned_box((jamb, whole, jamb + DOOR_MM, whole + WALL_MM))
    opening = replace(
        _opening(floor.outline, door, turned(hinge), turned(closed)),
        swing="in" if inward else "out",
    )

    ps = print_scale
    parts = [Part(n, "rack", _scaled(_sheet_box(b, place), ps), n, "1")
             for n, b in rack_box.items()]  # fmt: skip
    parts += [Part(n, "wall equipment", _scaled(_sheet_box(b, place), ps), n, "1")
              for n, b in boxes.items()]  # fmt: skip
    plan = (ox, oy, room_w * k, room_d * k)
    shown = View("1", _scaled(plan, ps), s.label, s.ratio / ps,
                (k * ps, 0.0, 0.0, k * ps, ox * ps, oy * ps),
                "Telecom room floor plan")  # fmt: skip
    pmap = PartMap((Page(0, "T-401", (sheet_w * ps, sheet_h * ps), (shown,), tuple(parts)),))
    pdf = _write(plot, (sheet_w, sheet_h), rotate=rotate, text=text, print_scale=ps,
                 title=f"Synthetic building {seed} · T-401", text_notice=text_notice)  # fmt: skip
    return RevitSheet(seed, VERSION, pdf, "T-401", s.label, s.ratio / ps, layout, (opening,),
                      parts[0].box_mm, pmap, tuple(p for p in PROBLEMS if p in planted),
                      text_notice)  # fmt: skip
