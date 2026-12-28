"""The figures of the design guide *Power and cooling for a dense hall* that explain an idea rather
than draw a design: the way one rack's energy takes, in as power and out as heat, and the two loops
that carry the heat away.

    python examples/guides/power_cooling.py [out_dir]

Writes ``energy-path.svg`` and ``two-loops.svg``, with their credit, notice and license in the
files' metadata. The rack's load is a row of ``data/planning.toml``; the guide's other images are
drawn by its own code blocks (``scripts/docs_outputs.py``).
"""

import sys
from pathlib import Path

from ictdesign.draw import MUTED, Drawing, Line, Rect, Text, standard_layers, svg_file
from ictdesign.planning.reference import system
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice
from ictdesign.spaces.cooling import split

WIDTH_MM = 180.0
INK, PAPER, OPEN = "#1f2933", "#f4f3ef", "#ffffff"
POWER, LIQUID, AIR = "#6250d6", "#2a78d6", "#c2590a"
BOX_W, BOX_H = 34.0, 17.0


def label(x, y, text, size=3.1, color=INK, anchor="middle") -> Text:
    return Text(x, y, text, size, color=color, anchor=anchor, layer="labels")


def box(x, y, head, below, w=BOX_W, h=BOX_H, color=INK) -> list:
    """A step: its name, and under it what it does."""
    return [Rect(x, y, w, h, fill=PAPER, stroke=color, width=0.45, rx=1.0, layer="equipment"),
            label(x + w / 2, y + 6, head, 3.2),
            label(x + w / 2, y + 11.5, below, 2.6, MUTED)]  # fmt: skip


def arrow(x1, y1, x2, y2, color) -> Line:
    return Line(x1, y1, x2, y2, stroke=color, width=0.9, arrow="end", layer="cabling")


def energy_path() -> Drawing:
    """One GB200 rack's energy: power in along the top, heat out along the two rows below."""
    row = system("dgx-gb200")
    s = split(row.rack_kw, row.liquid_fraction)
    left, middle, near = 0.0, 48.0, 96.0
    rack_x, rack_w = 146.0, WIDTH_MM - 146.0
    power_y, liquid_y, air_y = 9.0, 40.0, 71.0
    foot = air_y + BOX_H
    out: list = [
        *box(left, power_y, "Utility", "and generators", color=POWER),
        *box(middle, power_y, "Switchgear, UPS", "in separate paths", color=POWER),
        *box(near, power_y, "Busway", "and a tap box", color=POWER),
        *box(near, liquid_y, "Cooling unit (CDU)", "pumps, heat exchanger", color=LIQUID),
        *box(near, air_y, "Air handler", "or a rear door", color=AIR),
        *box(middle, liquid_y, "Facility water", "the building's loop", color=LIQUID),
    ]
    out += [Rect(left, liquid_y, BOX_W, foot - liquid_y, fill=PAPER, stroke=INK, width=0.45, rx=1.0,
                 layer="equipment"),
            label(17, liquid_y + 20, "Outdoors", 3.2),
            label(17, liquid_y + 25.5, "dry coolers, towers", 2.6, MUTED),
            label(17, liquid_y + 30, "or chillers", 2.6, MUTED),
            Rect(rack_x, power_y, rack_w, foot - power_y, fill=OPEN, stroke=INK, width=0.7, rx=1.0,
                 layer="equipment"),
            label(rack_x + rack_w / 2, 41, "One rack", 3.8),
            label(rack_x + rack_w / 2, 47, "turns all of it", 2.8, MUTED),
            label(rack_x + rack_w / 2, 51.5, "into heat", 2.8, MUTED)]  # fmt: skip
    mid = BOX_H / 2
    # power, left to right
    out += [arrow(x, power_y + mid, x + 48 - BOX_W, power_y + mid, POWER) for x in (34, 82)]
    out += [arrow(130, power_y + mid, rack_x, power_y + mid, POWER)]
    # heat, right to left
    out += [arrow(rack_x, liquid_y + mid, 130, liquid_y + mid, LIQUID),
            arrow(near, liquid_y + mid, 82, liquid_y + mid, LIQUID),
            arrow(middle, liquid_y + mid, 34, liquid_y + mid, LIQUID),
            arrow(rack_x, air_y + mid, 130, air_y + mid, AIR),
            Line(near, air_y + mid, 64.55, air_y + mid, stroke=AIR, width=0.9, layer="cabling"),
            arrow(65, air_y + mid, 65, liquid_y + BOX_H, AIR)]  # fmt: skip
    for y, kw, what, color in ((power_y, s.heat_kw, "power", POWER),
                               (liquid_y, s.liquid_kw, "liquid", LIQUID),
                               (air_y, s.air_kw, "air", AIR)):  # fmt: skip
        out += [label(138, y + mid - 4, f"{kw:g} kW", 3.0, color),
                label(138, y + mid + 4, what, 2.7, color)]  # fmt: skip
    out += [label(0, power_y - 5, "In as power", 3.4, POWER, "start"),
            label(48, liquid_y - 5, "Out as heat", 3.4, INK, "start")]  # fmt: skip
    return page(out, foot + 4, "The way one rack's energy takes")


def two_loops() -> Drawing:
    """The racks' coolant and the building's water, which meet only in the cooling unit."""
    top, high = 12.0, 50.0
    hot_y, cold_y = top + 12, top + high - 12
    boxes = ((0.0, 36.0, "Outdoors", ("dry coolers", "or chillers")),
             (72.0, 36.0, "Cooling unit", ("heat crosses here,", "the liquids don't mix")),
             (144.0, 36.0, "Racks", ("cold plates", "on the chips")))  # fmt: skip
    out: list = []
    for x, w, head, lines in boxes:
        out += [Rect(x, top, w, high, fill=PAPER, stroke=INK, width=0.45, rx=1.0,
                     layer="equipment"),
                label(x + w / 2, top + 23, head, 3.6)]  # fmt: skip
        out += [label(x + w / 2, top + 29 + 4.5 * n, line, 2.7, MUTED)
                for n, line in enumerate(lines)]  # fmt: skip
    for x, name, warm, cool in ((36.0, "Building loop", 45, 35), (108.0, "Rack loop", 50, 40)):
        mid_x = x + 18
        out += [arrow(x + 36, hot_y, x, hot_y, AIR), arrow(x, cold_y, x + 36, cold_y, LIQUID),
                label(mid_x, top - 5, name, 3.6),
                label(mid_x, hot_y - 4, f"{warm} °C", 3.4, AIR),
                label(mid_x, cold_y + 6, f"{cool} °C", 3.4, LIQUID)]  # fmt: skip
    return page(out, top + high + 4, "Two loops that never mix")


def page(out: list, height: float, title: str) -> Drawing:
    """The figure on a white ground, with the notice under it."""
    d = Drawing(view=(-4, -4, WIDTH_MM + 8, height + 12), units="mm",
                title=title,
                layers=standard_layers("frame", "equipment", "cabling", "labels", "notes"),
                stroke=0.3, font=3.2)  # fmt: skip
    d.add(Rect(-4, -4, WIDTH_MM + 8, height + 12, fill=OPEN, stroke=OPEN, layer="frame"), *out,
          Text(WIDTH_MM, height + 5, notice(YEAR), 2.4, color=MUTED, anchor="end",
               layer="notes"))  # fmt: skip
    return d


def drawings() -> dict[str, Drawing]:
    return {"energy-path.svg": energy_path(), "two-loops.svg": two_loops()}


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
