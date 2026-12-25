"""The figures of the design guide *Designing a PON for a neighborhood* that explain an idea
rather than draw a design: how the network is nested, the way light takes from the central
office to a home, how a splitter divides it, and how the homes on one splitter share a fiber.

    python examples/guides/pon_neighborhood.py [out_dir]

Writes ``network-levels.svg``, ``light-path.svg``, ``splitter-stages.svg`` and
``sharing.svg``, each with its credit, notice and license in the file's metadata. The counts are
the guide's own design (``network.pon.ftth``); the guide's other images are drawn by its own
code blocks (``scripts/docs_outputs.py``).
"""

import math
import sys
from pathlib import Path

from ictdesign.draw import (
    MUTED,
    Circle,
    Drawing,
    Line,
    Polygon,
    Rect,
    Text,
    standard_layers,
    svg_file,
)
from ictdesign.draw.chart import PALETTE
from ictdesign.network.pon.ftth import usable
from ictdesign.optical.components import pon_splitter
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice

SPLIT, FAT_PORTS, SPARE_PCT = 32, 8, 15
HOMES, HUBS, FATS, SPLITTERS = 500, 4, 27, 5  # the guide's design; FATs and splitters per hub
WIDTH_MM = 180.0
INK, PAPER, HOME, HUB, OPEN = "#1f2933", "#f4f3ef", "#1baf7a", "#6250d6", "#ffffff"
FEEDER, DISTRIBUTION, DROP, OFFICE = "#1f2933", "#2a78d6", "#1baf7a", "#b86e00"
SPARE = "#c9c7c0"


def box(x, y, w, h, fill=PAPER, stroke=INK, width=0.35, rx=1.0) -> Rect:
    return Rect(x, y, w, h, fill=fill, stroke=stroke, width=width, rx=rx, layer="equipment")


def label(x, y, text, size=3.2, color=INK, anchor="middle") -> Text:
    return Text(x, y, text, size, color=color, anchor=anchor, layer="labels")


def link(x1, y1, x2, y2, color="#b9b7b0", width=0.3, arrow=None) -> Line:
    return Line(x1, y1, x2, y2, stroke=color, width=width, arrow=arrow, layer="cabling")


def splitter(x, y, w=8.0, h=12.0) -> Polygon:
    """A splitter's symbol: a trapezoid that widens toward its outputs, on ``(x, y)``."""
    return Polygon(((x, y - h / 5), (x + w, y - h / 2), (x + w, y + h / 2), (x, y + h / 5)),
                   fill=HUB, stroke=HUB, width=0.3, layer="equipment")  # fmt: skip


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


def network_levels() -> Drawing:
    """How the network is nested: a terminal, a splitter, a serving area, the neighborhood."""
    per_fat, per_splitter = usable(FAT_PORTS, SPARE_PCT), usable(SPLIT, SPARE_PCT)
    w, gap, top, h = 39.0, 8.0, 14.0, 50.0
    heads = ("Terminal", "Splitter", "Serving area", "Neighborhood")
    lines = ((f"up to {per_fat} homes", f"{FAT_PORTS} ports, {FAT_PORTS - per_fat} kept spare"),
             (f"up to {per_splitter} homes", f"{SPLIT} outputs, one OLT port"),
             (f"about {HOMES // HUBS} homes", f"{SPLITTERS} splitters in one hub"),
             (f"{HOMES} homes", f"{HUBS} hubs, one central office"))  # fmt: skip
    out: list = []
    for i, (head, below) in enumerate(zip(heads, lines, strict=True)):
        x = i * (w + gap)
        out += [label(x + w / 2, 5, head, 3.6), box(x, top, w, h)]
        out += [label(x + w / 2, top + h + 6 + 4.6 * k, t, 3.1, INK if k == 0 else MUTED)
                for k, t in enumerate(below)]  # fmt: skip
        if i:
            out.append(Line(x - gap + 1, top + h / 2, x - 1, top + h / 2, stroke=INK, width=0.4,
                            arrow="end", layer="labels"))  # fmt: skip
    for k in range(FAT_PORTS):
        hue = HOME if k < per_fat else SPARE
        out.append(box(4.5 + 8 * (k % 4), top + 11 + 16 * (k // 4), 6, 12, hue, hue))
    x = w + gap
    for k in range(SPLIT):
        hue = HOME if k < per_splitter else SPARE
        out.append(
            box(x + 3.9 + 8 * (k % 4), top + 4.2 + 5.3 * (k // 4), 7, 4.4, hue, hue, 0.1, 0.4)
        )
    x = 2 * (w + gap)
    for s in range(SPLITTERS):  # five columns of 25 homes
        for k in range(HOMES // HUBS // SPLITTERS):
            out.append(box(x + 3.4 + 6.8 * s + 1.0 * (k % 5), top + 5 + 8.2 * (k // 5), 0.8, 6.6,
                           HOME, HOME, 0.05, 0.1))  # fmt: skip
    x = 3 * (w + gap)
    for a in range(HUBS):
        x0, y0 = x + 3 + 17 * (a % 2), top + 4 + 22 * (a // 2)
        out.append(box(x0, y0, 16, 20, OPEN, HUB, 0.3, 0.6))
        for k in range(HOMES // HUBS):
            out.append(box(x0 + 1.1 + 1.1 * (k % 13), y0 + 1.2 + 1.8 * (k // 13), 0.8, 1.3, HOME,
                           HOME, 0.05, 0.1))  # fmt: skip
    foot = top + h + 18
    out += [box(0, foot - 1.5, 5, 3, HOME, HOME),
            label(7, foot, "homes and businesses", 2.9, MUTED, "start"),
            box(44, foot - 1.5, 5, 3, SPARE, SPARE),
            label(51, foot, "kept spare", 2.9, MUTED, "start")]  # fmt: skip
    return sheet("How the network is nested", foot + 4, out)


def light_path() -> Drawing:
    """The way light takes from the central office to a home, part by part."""
    y, top, h = 34.0, 18.0, 32.0
    out: list = [box(0, top, 32, h), label(16, top - 4, "Central office", 3.6),
                 box(3, y - 6, 11, 12, OFFICE, OFFICE), label(8.5, y, "OLT", 3.0, "#ffffff"),
                 box(18, y - 6, 11, 12, OPEN), label(23.5, y, "ODF", 3.0),
                 box(148, top, 32, h), label(164, top - 4, "Home", 3.6),
                 box(158, y - 6, 12, 12, HOME, HOME), label(164, y, "ONT", 3.0, "#ffffff"),
                 box(70, top, 30, h), label(85, top - 4, "Hub (FDH)", 3.6),
                 label(85, y + 11, f"1:{SPLIT}", 3.0)]  # fmt: skip
    out += [link(14, y, 18, y, FEEDER, 0.6), link(29, y, 81, y, FEEDER, 0.6)]
    out += [Circle(51, y, 3.2, fill=OPEN, stroke=INK, width=0.4, layer="equipment"),
            label(51, top - 4, "Splice case", 3.2), link(51, y - 4, 51, top - 1)]  # fmt: skip
    out.append(splitter(81, y))
    for k in range(5):  # a few of the outputs; one goes to the home
        dy = (k - 2) * 2.4
        out.append(link(89, y + dy, 100 if k != 2 else 125, y + dy, DISTRIBUTION,
                        0.6 if k == 2 else 0.35))  # fmt: skip
    out += [box(121, y - 5, 9, 10, OPEN), label(125.5, top - 4, "Terminal (FAT)", 3.2),
            link(125.5, y - 6, 125.5, top - 1), link(130, y, 158, y, DROP, 0.6)]  # fmt: skip
    for k in range(4):
        out.append(
            box(122.4 + 3.4 * (k % 2), y - 3.4 + 3.8 * (k // 2), 2.6, 3, PAPER, INK, 0.2, 0.3)
        )
    y2 = top + h + 8
    spans = ((29, 81, FEEDER, "Feeder", "one fiber for up to 32 homes"),
             (89, 121, DISTRIBUTION, "Distribution", "one fiber for each home"),
             (130, 158, DROP, "Drop", "one short cable"))  # fmt: skip
    for x0, x1, color, name, note in spans:
        out += [link(x0, y2, x1, y2, color, 0.8), link(x0, y2 - 2, x0, y2 + 2, color, 0.5),
                link(x1, y2 - 2, x1, y2 + 2, color, 0.5),
                label((x0 + x1) / 2, y2 + 5, name, 3.4, color),
                label((x0 + x1) / 2, y2 + 10, note, 2.8, MUTED)]  # fmt: skip
    out.append(label(90, y2 + 19, "Nothing between the OLT and the ONT takes power: that is the "
                     "“passive” in passive optical network.", 3.0))  # fmt: skip
    return sheet("From the central office to a home", y2 + 22, out)


def splitter_stages() -> Drawing:
    """A 1:32 splitter as five halvings, with the light left and the loss after each."""
    stages = round(math.log2(SPLIT))
    pitch, mid, reach = 27.0, 48.0, 32.0
    x = [14 + pitch * k for k in range(stages + 1)]
    ys = [[mid + reach * ((2 * i + 1) / 2**k - 1) for i in range(2**k)] for k in range(stages + 1)]
    out: list = [label(x[0], 3, "Outputs", 2.9, MUTED), label(x[0], 88, "Light left", 2.9, MUTED),
                 label(x[0], 96, "Loss, if perfect", 2.9, MUTED)]  # fmt: skip
    for k in range(stages):
        for i, y0 in enumerate(ys[k]):
            for y1 in ys[k + 1][2 * i : 2 * i + 2]:
                out.append(link(x[k], y0, x[k + 1], y1, HUB, max(0.25, 2.4 / 2**k)))
    for k in range(stages + 1):
        n = 2**k
        out += [label(x[k], 8, f"{n}", 3.6),
                label(x[k], 92, f"{100 / n:.4g} %", 3.2) if k else label(x[k], 92, "100 %", 3.2),
                label(x[k], 100, f"{10 * math.log10(n):.1f} dB", 3.2)]  # fmt: skip
    real = pon_splitter(SPLIT)
    out.append(label(x[-1] + 5, mid - 3, "one output", 2.8, MUTED, "start"))
    out.append(label(x[-1] + 5, mid + 1.5, "for a home", 2.8, MUTED, "start"))
    out.append(label(90, 110, f"A real 1:{SPLIT} splitter loses more than the perfect 15.1 dB: "
                     f"ITU-T G.671 allows up to {real.il_db(1577)[1]:.1f} dB.", 3.0))  # fmt: skip
    return sheet(f"A 1:{SPLIT} splitter halves the light five times", 113, out)


def sharing() -> Drawing:
    """How the homes of one splitter share a fiber: all hear downstream, each waits its turn up."""
    hues = (PALETTE[0], PALETTE[1], PALETTE[2])
    names = ("Home A", "Home B", "Home C")
    order = (0, 1, 0, 2, 1, 0)
    out: list = []
    for part, (y0, head, note) in enumerate((
        (0.0, "Downstream, 1577 nm: every home receives everything and keeps its own",
         "Each block is encrypted for one home."),
        (62.0, "Upstream, 1270 nm: each home sends only in the time the OLT gives it",
         "The OLT allows for each home's distance, so that the bursts arrive one after another."),
    )):  # fmt: skip
        y = y0 + 28
        out += [label(0, y0 + 4, head, 3.4, INK, "start"),
                box(0, y - 9, 18, 18, OFFICE, OFFICE), label(9, y, "OLT", 3.2, "#ffffff"),
                link(18, y, 84, y, INK, 0.4), splitter(84, y),
                label(0, y0 + 52, note, 2.9, MUTED, "start")]  # fmt: skip
        for i, k in enumerate(order):
            out.append(box(24 + 9 * i, y - 4.5, 7.5, 3.5, hues[k], hues[k], 0.1, 0.3))
        ends = (24, 78) if part == 0 else (78, 24)
        out.append(Line(ends[0], y + 5, ends[1], y + 5, stroke=INK, width=0.4, arrow="end",
                        layer="labels"))  # fmt: skip
        for h, name in enumerate(names):
            yh = y + 14 * (h - 1)
            out += [link(92, y + 3 * (h - 1), 100, yh, INK, 0.4), link(100, yh, 160, yh, INK, 0.4),
                    box(160, yh - 4.5, 20, 9, hues[h], hues[h]),
                    label(170, yh, name, 3.0, "#ffffff")]  # fmt: skip
            for i, k in enumerate(order):
                if k == h:
                    out.append(box(104 + 9 * i, yh - 4.5, 7.5, 3.5, hues[k], hues[k], 0.1, 0.3))
                elif part == 0:
                    out.append(box(104 + 9 * i, yh - 4.5, 7.5, 3.5, OPEN, hues[k], 0.3, 0.3))
    return sheet("How homes share one fiber", 118, out)


def drawings() -> dict[str, Drawing]:
    return {
        "network-levels.svg": network_levels(),
        "light-path.svg": light_path(),
        "splitter-stages.svg": splitter_stages(),
        "sharing.svg": sharing(),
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
