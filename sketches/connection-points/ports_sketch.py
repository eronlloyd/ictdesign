"""Throwaway sketch for #529's connection points: ports on a tray, a cabinet and a conduit,
and what join() would report for each pair. Not library code: only the drawing primitives
are the library's. Run from the repo root: uv run python sketches/connection-points/ports_sketch.py
"""

import math
from dataclasses import dataclass

from ictdesign.draw import Circle, Drawing, Line, Polygon, Rect, Text, svg_file


@dataclass(frozen=True)
class Port:
    """A connection point: where (mm, plan x east, y south, z up), which way it faces
    (outward unit vector), its kind and size, and what it mates with."""

    owner: str
    name: str
    at: tuple[float, float, float]
    facing: tuple[float, float, float]
    kind: str
    size: str
    mates: tuple[str, ...]


def join(a: Port, b: Port, gap_mm: float = 0.0) -> tuple[str, list[str]]:
    """What joining b onto a needs: the move that mates them, and the problems."""
    problems = []
    if b.kind not in a.mates:
        problems.append(f"{a.kind} does not mate with {b.kind}: needs an adapter")
    elif a.size != b.size:
        problems.append(f"sizes differ ({a.size} and {b.size}): needs a reducer")
    dot = sum(p * q for p, q in zip(a.facing, b.facing))
    if dot > -0.999:
        problems.append(f"not facing each other: {math.degrees(math.acos(max(-1, min(1, dot)))):.0f} deg apart")
    want = tuple(p + f * gap_mm for p, f in zip(a.at, a.facing))
    move = tuple(round(w - q) for w, q in zip(want, b.at))
    return f"move {b.owner} by ({move[0]}, {move[1]}, {move[2]}) mm", problems


TRAY = ("tray-end", "tray-tee-arm")
A_end = Port("Tray A", "east", (4000, 1000, 2400), (1, 0, 0), "tray-end", "300x100", TRAY)
B_end = Port("Tray B", "west", (4035, 1020, 2400), (-1, 0, 0), "tray-end", "300x100", TRAY)
fall = Port("Tray A", "drop A01", (2000, 1152, 2400), (0, 0, -1), "drop", "waterfall 4 in",
            ("cable-entry",))
entry = Port("Cab A01", "top entry", (2000, 1200, 2000), (0, 0, 1), "cable-entry", "waterfall 4 in",
             ("drop",))
side = Port("Tray B", "side", (5500, 1150, 2450), (0, 1, 0), "tray-side", "300x100",
            ("conduit-adapter",))
conduit = Port("Conduit C1", "end", (5500, 1800, 2450), (0, -1, 0), "conduit-end", "1 in",
               ("conduit-end", "box-knockout"))

d = Drawing(title="")
INK, MUTED, PORT, BAD, OK = "#343a40", "#adb5bd", "#1971c2", "#c92a2a", "#2b8a3e"


def arrow(p: Port, length=260, color=PORT, shift=0.0):
    x, y, _ = p.at
    if shift:  # drawn off the port, with a tick back to it, when two ports coincide
        d.add(Line(x, y, x, y + shift, stroke=color, width=8))
        y += shift
    fx, fy, fz = p.facing
    if abs(fz) > 0.5:  # vertical: a dot for up, a cross for down, as on a plan
        d.add(Circle(x, y, 70, stroke=color, width=14))
        if fz > 0:
            d.add(Circle(x, y, 22, fill=color))
        else:
            d.add(Line(x - 50, y - 50, x + 50, y + 50, stroke=color, width=14))
            d.add(Line(x - 50, y + 50, x + 50, y - 50, stroke=color, width=14))
        return
    ex, ey = x + fx * length, y + fy * length
    d.add(Line(x, y, ex, ey, stroke=color, width=16))
    nx, ny = -fy, fx
    d.add(Polygon(((ex + fx * 80, ey + fy * 80), (ex + nx * 50, ey + ny * 50),
                   (ex - nx * 50, ey - ny * 50)), fill=color))
    d.add(Circle(x, y, 40, fill="#ffffff", stroke=color, width=14))


def label(x, y, text, color=PORT, anchor="start", size=95):
    d.add(Text(x, y, text, size, color=color, anchor=anchor))


# Tray A, Tray B (35 mm off and 20 mm across), cabinet A01 under Tray A, conduit to Tray B's side
d.add(Rect(500, 850, 3500, 300, stroke=INK, width=12, fill="#f1f3f5"))
label(600, 800, "Tray A  300 x 100 at 2400", INK, size=110)
d.add(Rect(4035, 870, 2600, 300, stroke=INK, width=12, fill="#f1f3f5"))
label(5000, 800, "Tray B  300 x 100 at 2400", INK, size=110)
d.add(Rect(1700, 1200, 600, 1070, stroke=MUTED, width=12))
label(2000, 2380, "Cab A01 (top 2000)", MUTED, "middle")
d.add(Line(5500, 1800, 5500, 2700, stroke=INK, width=40))
label(5560, 2600, "Conduit C1  1 in", INK)

arrow(A_end, shift=-110)
arrow(B_end, shift=130)
arrow(side, length=200)
arrow(conduit, length=200)
arrow(fall)
arrow(entry, color=OK)
label(3950, 800, "tray-end east", anchor="end")
label(3700, 1300, "tray-end west", anchor="end")
label(2150, 1700, "drop  (waterfall, down)")
label(2150, 1850, "cable-entry  (cabinet top, up)", OK)
label(5620, 1500, "tray-side")
label(5620, 2050, "conduit-end")

# The three joins and what join() reports
rows = [("Tray A east + Tray B west", *join(A_end, B_end)),
        ("Tray A drop A01 + Cab A01 top", *join(fall, entry, gap_mm=400)),
        ("Tray B side + Conduit C1 end", *join(side, conduit))]
y = 3100
label(500, y, "join(a, b): the move that mates b to a, and what is wrong", INK, size=120)
for name, move, problems in rows:
    y += 200
    label(500, y, name, INK, size=100)
    label(2700, y, move, INK, size=100)
    text = "; ".join(problems) if problems else "mates: same kind family, same size, facing"
    label(4900, y, text, BAD if problems else OK, size=100)
d.fit(margin=150)
open("sketches/connection-points/ports.svg", "wb").write(svg_file(d))
for r in rows:
    print(r)
