"""The figures of the design guide *Designing a telecommunications room* that explain an idea
rather than draw a design: a section through the building, the 100 m channel, and how the
cabling is nested.

    python examples/guides/telecom_room.py [out_dir]

Writes ``building-section.svg``, ``channel.svg`` and ``building-levels.svg``, each with its
credit, notice and license in the file's metadata. The counts are the guide's own design; the
guide's other images are drawn by its own code blocks (``scripts/docs_outputs.py``).
"""

import sys
from pathlib import Path

from ictdesign.cabling.horizontal import link_rules
from ictdesign.draw import MUTED, Drawing, Line, Rect, Text, standard_layers, svg_file
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice

FLOORS, ROWS, DESKS_IN_ROW, OUTLETS, JACKS = 5, 8, 9, 84, 2  # the guide's design
WIDTH_MM = 180.0
INK, PAPER, OPEN, CORE = "#1f2933", "#f4f3ef", "#ffffff", "#e4e2db"
ROOM, HORIZONTAL, PATH_A, PATH_B, CORD = "#6250d6", "#2a78d6", "#b86e00", "#1baf7a", "#1f2933"


def box(x, y, w, h, fill=PAPER, stroke=INK, width=0.35, rx=0.0) -> Rect:
    return Rect(x, y, w, h, fill=fill, stroke=stroke, width=width, rx=rx, layer="equipment")


def label(x, y, text, size=3.2, color=INK, anchor="middle") -> Text:
    return Text(x, y, text, size, color=color, anchor=anchor, layer="labels")


def link(x1, y1, x2, y2, color=INK, width=0.4, arrow=None) -> Line:
    return Line(x1, y1, x2, y2, stroke=color, width=width, arrow=arrow, layer="cabling")


def sheet(title: str, height_mm: float, items: list) -> Drawing:
    """A figure ``WIDTH_MM`` wide on white, with the notice at its foot."""
    d = Drawing(view=(-4, -4, WIDTH_MM + 8, height_mm + 12), units="mm", title=title,
                layers=standard_layers("frame", "equipment", "cabling", "labels", "notes"),
                stroke=0.3, font=3.2)  # fmt: skip
    d.add(Rect(-4, -4, WIDTH_MM + 8, height_mm + 12, fill="#ffffff", stroke="#ffffff",
               layer="frame"), *items,
          Text(WIDTH_MM, height_mm + 5, notice(YEAR), 2.4, color=MUTED, anchor="end",
               layer="notes"))  # fmt: skip
    return d


def building_section() -> Drawing:
    """The equipment room, the two risers, the rooms stacked over it and a floor's cables."""
    x0, x1, top, h, room_x, room_w = 22.0, 162.0, 6.0, 18.0, 76.0, 32.0
    out: list = []
    for i in range(FLOORS):
        level = FLOORS - i
        y = top + i * h
        out += [box(x0, y, x1 - x0, h, OPEN), label(x0 - 3, y + h / 2, f"Level {level}", 3.0,
                                                    MUTED, "end")]  # fmt: skip
        ground = level == 1
        out.append(box(room_x, y + 4.5, room_w, h - 4.5, CORE, ROOM, 0.5))
        out.append(label(room_x + room_w / 2, y + 11.5, "ER-1" if ground else f"TR-{level}", 3.4))
        if ground:
            out += [
                link(4, y + 13, room_x, y + 13, INK, 0.6),
                label(room_x - 2, y + 9.5, "service providers’ cables", 2.8, MUTED, "end"),
            ]
            continue
        for side in (-1, 1):  # the ceiling run, with a drop to each desk
            edge = room_x if side < 0 else room_x + room_w
            far = x0 + 5 if side < 0 else x1 - 5
            out.append(link(edge, y + 6.5, far, y + 6.5, HORIZONTAL, 0.6))
            for k in range(5):
                x = far - side * 10.5 * k
                out += [link(x, y + 6.5, x, y + 13.4, HORIZONTAL, 0.35),
                        box(x - 3, y + 13.4, 6, 0.9, INK, INK, 0.1),
                        link(x - 2.4, y + 14, x - 2.4, y + h, INK, 0.25),
                        link(x + 2.4, y + 14, x + 2.4, y + h, INK, 0.25)]  # fmt: skip
    bottom = top + (FLOORS - 1) * h + 8
    for x, hue in ((room_x + 4, PATH_A), (room_x + room_w - 4, PATH_B)):
        out.append(link(x, top + 9, x, bottom, hue, 1.1))
    y = top + FLOORS * h + 8
    for x, hue, text in ((x0, HORIZONTAL, "horizontal cabling"), (66, PATH_A, "backbone, path A"),
                         (108, PATH_B, "backbone, path B")):  # fmt: skip
        out += [link(x, y, x + 7, y, hue, 1.1), label(x + 9, y, text, 2.9, MUTED, "start")]
    return sheet("A telecommunications room on every floor", y + 4, out)


def channel() -> Drawing:
    """The 100 m channel and the 90 m permanent link inside it."""
    most_m = link_rules().max_permanent_link_m
    y, h = 22.0, 14.0
    parts = ((0, 24, "Switch", OPEN), (40, 24, "Patch panel", OPEN),
             (118, 18, "Outlet", OPEN), (154, 26, "Computer", OPEN))  # fmt: skip
    out: list = [box(-1, 6, 68, 38, "#f7f6f2", MUTED, 0.25),
                 label(1, 10, "telecommunications room", 2.8, MUTED, "start"),
                 box(115, 6, 66, 38, "#f7f6f2", MUTED, 0.25),
                 label(117, 10, "work area", 2.8, MUTED, "start")]  # fmt: skip
    for x, w, name, fill in parts:
        out += [box(x, y - h / 2, w, h, fill), label(x + w / 2, y, name, 3.2)]
    out += [link(24, y, 40, y, CORD, 0.6), label(32, y + 11, "cord", 2.8, MUTED),
            link(64, y, 118, y, HORIZONTAL, 1.2),
            label(91, y - 4, "horizontal cable", 3.0, HORIZONTAL),
            link(136, y, 154, y, CORD, 0.6), label(145, y + 11, "cord", 2.8, MUTED)]  # fmt: skip
    for x, w, yy, hue, text in (
        (40, 96, 54, HORIZONTAL, f"permanent link: at most {most_m:g} m"),
        (24, 130, 66, INK, "channel: at most 100 m, cords included"),
    ):
        out += [link(x, yy, x + w, yy, hue, 0.6), link(x, yy - 2, x, yy + 2, hue, 0.5),
                link(x + w, yy - 2, x + w, yy + 2, hue, 0.5),
                label(x + w / 2, yy + 4.5, text, 3.2, hue)]  # fmt: skip
    return sheet("From the switch to the desk: 100 m", 74, out)


def building_levels() -> Drawing:
    """How the cabling is nested: a desk, a row, a floor, the building."""
    w, gap, top, h = 39.0, 8.0, 14.0, 50.0
    heads = ("Desk", "Row", "Floor", "Building")
    lines = (
        (f"{JACKS} jacks, {JACKS} cables", "one in use, one spare"),
        (f"{DESKS_IN_ROW} desks", f"{DESKS_IN_ROW * JACKS} cables on one line of hooks"),
        (f"{OUTLETS} outlets, {OUTLETS * JACKS} cables", "one telecom room"),
        (f"{FLOORS - 1} floors, {OUTLETS * (FLOORS - 1)} outlets", "one equipment room"),
    )
    out: list = []
    for i, (head, below) in enumerate(zip(heads, lines, strict=True)):
        x = i * (w + gap)
        out += [label(x + w / 2, 5, head, 3.6), box(x, top, w, h, OPEN)]
        out += [label(x + w / 2, top + h + 6 + 4.6 * k, t, 2.9, INK if k == 0 else MUTED)
                for k, t in enumerate(below)]  # fmt: skip
        if i:
            out.append(Line(x - gap + 1, top + h / 2, x - 1, top + h / 2, stroke=INK, width=0.4,
                            arrow="end", layer="labels"))  # fmt: skip
    out.append(box(7.5, top + 11, 24, 28, PAPER, INK, 0.4, 1))  # the faceplate
    for k in range(JACKS):
        out.append(box(11 + 9.5 * k, top + 20, 7.5, 9, HORIZONTAL if k == 0 else OPEN, HORIZONTAL,
                       0.5, 0.5))  # fmt: skip
    x = w + gap
    out.append(link(x + w / 2, top + 3, x + w / 2, top + h - 4, HORIZONTAL, 0.8))
    for k in range(DESKS_IN_ROW):
        y = top + 4 + 5 * k
        out += [box(x + 7, y - 1.6, 9, 3.4, PAPER), link(x + 16, y, x + w / 2, y, HORIZONTAL, 0.4)]
    x = 2 * (w + gap)
    out.append(box(x + 16, top + 20, 7, 8, ROOM, ROOM))
    for r in range(ROWS):
        rx = x + 2.4 + 3.1 * r + (11.2 if r >= ROWS / 2 else 0)
        for k in range(DESKS_IN_ROW):
            out.append(box(rx, top + 3.6 + 5 * k, 1.6, 2.6, HORIZONTAL, HORIZONTAL, 0.1))
    x = 3 * (w + gap)
    for level in range(FLOORS):
        y = top + 3 + 9 * level
        last = level == FLOORS - 1
        out += [box(x + 4, y, w - 8, 8, PAPER), box(x + 16, y + 1.5, 7, 5, INK if last else ROOM,
                                                    INK if last else ROOM)]  # fmt: skip
        for k in range(0 if last else 3):
            for bx in (x + 5.6 + 3.4 * k, x + 24.6 + 3.4 * k):
                out.append(box(bx, y + 3, 2.2, 2.2, HORIZONTAL, HORIZONTAL, 0.1))
    foot = top + h + 18
    for x, hue, text in ((0, HORIZONTAL, "in use, or a desk"), (47, ROOM, "telecom room"),
                         (108, INK, "equipment room")):  # fmt: skip
        out += [box(x, foot - 1.5, 5, 3, hue, hue), label(x + 7, foot, text, 2.9, MUTED, "start")]
    return sheet("How the cabling is nested", foot + 4, out)


def drawings() -> dict[str, Drawing]:
    return {
        "building-section.svg": building_section(),
        "channel.svg": channel(),
        "building-levels.svg": building_levels(),
    }


def files() -> dict[str, bytes]:
    """The figures as SVG files, with their metadata."""
    return {name: svg_file(d, metadata={
        "title": d.title, "creator": CREDIT, "publisher": CREDIT, "date": YEAR,
        "rights": notice(YEAR), "license": LICENSE_URL,
    }) for name, d in drawings().items()}  # fmt: skip


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files().items():
        (out / name).write_bytes(data)
        print(f"Wrote {out / name}")
