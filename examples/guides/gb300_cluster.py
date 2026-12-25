"""The figures of the design guide *Designing a GB300 NVL72 cluster* that explain an idea rather
than draw a design: how a rack-scale cluster is nested, the networks a compute tray joins, which
racks share a leaf, and the two loops of its liquid cooling.

    python examples/guides/gb300_cluster.py [out_dir]

Writes ``cluster-levels.svg``, ``tray-networks.svg``, ``rails.svg`` and ``cooling-loops.svg``,
each with its credit, notice and license in the file's metadata. The counts come from
``network.rail`` and ``data/superpods.toml``; the guide's other images are drawn by its own code
blocks (``scripts/docs_outputs.py``).
"""

import sys
from pathlib import Path

from ictdesign.draw import MUTED, Drawing, Line, Rect, Text, standard_layers, svg_file
from ictdesign.draw.chart import PALETTE
from ictdesign.network.rail import fabric_counts, superpod, superpods
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice

SLUG = "dgx-gb300"
ROW = superpods()[SLUG]
RAILS, GPUS = ROW["rails"], ROW["gpus_per_node"]
TRAYS = ROW["nodes_per_rack"]
RACKS = ROW["nodes_per_su"] // TRAYS
SUS = 16  # the most NVIDIA tabulates
WIDTH_MM = 180.0
INK, PAPER, COMPUTE, NETWORK, OPEN = "#1f2933", "#f4f3ef", "#6250d6", "#1baf7a", "#ffffff"
ETHERNET, OOB, NVLINK = "#0b6e4f", "#6b7280", "#b86e00"
COLD, WARM = "#2a78d6", "#c92a2a"


def box(x, y, w, h, fill=PAPER, stroke=INK, width=0.35, rx=1.0) -> Rect:
    return Rect(x, y, w, h, fill=fill, stroke=stroke, width=width, rx=rx, layer="equipment")


def label(x, y, text, size=3.2, color=INK, anchor="middle") -> Text:
    return Text(x, y, text, size, color=color, anchor=anchor, layer="labels")


def link(x1, y1, x2, y2, color="#b9b7b0", width=0.3, arrow=None) -> Line:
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


def cluster_levels() -> Drawing:
    """How a cluster is nested: a compute tray, a rack, a scalable unit and the whole cluster."""
    one, all_ = fabric_counts(superpod(SLUG, 1)), fabric_counts(superpod(SLUG, SUS))
    w, gap, top, h = 39.0, 8.0, 14.0, 50.0
    heads = ("Compute tray", "Rack: GB300 NVL72", "Scalable unit (SU)", f"Cluster of {SUS} SUs")
    lines = ((f"{GPUS} GPUs, 2 CPUs", "one rack unit high"),
             (f"{TRAYS} trays, {TRAYS * GPUS} GPUs", "joined by NVLink"),
             (f"{RACKS} racks, {one.nodes * GPUS} GPUs", f"joined by {one.leaves} leaves"),
             (f"{SUS * RACKS} racks, {all_.nodes * GPUS:,} GPUs",
              f"SUs joined by {all_.spines} spines"))  # fmt: skip
    out: list = []
    for i, (head, below) in enumerate(zip(heads, lines, strict=True)):
        x = i * (w + gap)
        out += [label(x + w / 2, 5, head, 3.6), box(x, top, w, h)]
        out += [label(x + w / 2, top + h + 6 + 4.6 * k, t, 3.1, INK if k == 0 else MUTED)
                for k, t in enumerate(below)]  # fmt: skip
        if i:
            out.append(Line(x - gap + 1, top + h / 2, x - 1, top + h / 2, stroke=INK, width=0.4,
                            arrow="end", layer="labels"))  # fmt: skip
    for g in range(GPUS):  # the tray, seen from above
        out.append(box(4.5 + 8 * g, top + h / 2 - 6, 6, 12, COMPUTE, COMPUTE))
    x, pitch = w + gap + 10, (h - 6) / (TRAYS + 9)
    for u in range(TRAYS + 9):  # the rack: trays with the NVLink switches between them
        nvlink = 10 <= u < 19
        hue = NVLINK if nvlink else COMPUTE
        out.append(box(x, top + 3 + u * pitch, 19, pitch - 0.35, hue, hue, 0.1, 0.2))
    x = 2 * (w + gap)
    for r in range(RACKS):
        out.append(box(x + 4.5 + 8 * (r % 4), top + 7 + 20 * (r // 4), 6, 16, COMPUTE, COMPUTE))
    x = 3 * (w + gap)
    for su in range(SUS):
        x0, y0 = x + 2.7 + 8.8 * (su % 4), top + 3.6 + 11.2 * (su // 4)
        for r in range(RACKS):
            out.append(box(x0 + 1.85 * (r % 4), y0 + 4.8 * (r // 4), 1.4, 4, COMPUTE, COMPUTE,
                           0.1, 0.1))  # fmt: skip
    foot = top + h + 18
    out += [box(0, foot - 1.5, 5, 3, COMPUTE, COMPUTE), label(7, foot, "GPUs", 2.9, MUTED, "start"),
            box(24, foot - 1.5, 5, 3, NVLINK, NVLINK),
            label(31, foot, "NVLink switch trays, in the middle of the rack", 2.9, MUTED,
                  "start")]  # fmt: skip
    return sheet("How a rack-scale cluster is nested", foot + 4, out)


def tray_networks() -> Drawing:
    """The networks one compute tray joins, the ports it gives each and what is at the far end."""
    nets = (
        ("NVLink", 0, "at the rear, 72 GPUs", NVLINK, "The other GPUs of the rack",
         "Copper built into the rack"),
        ("Compute fabric", RAILS, f"{RAILS} × 800 Gb/s InfiniBand", COMPUTE,
         "GPUs in other racks", "Results, exchanged at every step"),
        ("Ethernet fabric", 2, "2 × 400 Gb/s Ethernet", ETHERNET, "Storage, servers, users",
         "Data, checkpoints, logins, jobs"),
        ("Out-of-band", 2, "2 × 1 Gb/s Ethernet", OOB, "BMCs of the tray and BlueField-3",
         "Power, consoles and sensors"),
    )  # fmt: skip
    pitch, h = 19.0, 13.0
    total = pitch * len(nets) - (pitch - h)
    out = [box(0, 0, 34, total), label(17, 7, "Compute tray", 3.8),
           label(17, 13, "18 in a rack", 3.0, MUTED)]  # fmt: skip
    for g in range(GPUS):
        out.append(box(4 + 14 * (g % 2), 20 + 11 * (g // 2), 12, 8, COMPUTE, COMPUTE))
        out.append(label(10 + 14 * (g % 2), 24 + 11 * (g // 2), f"GPU {g + 1}", 2.6, "#ffffff"))
    out += [box(4, 44, 26, 7, OPEN), label(17, 47.5, "2 Grace CPUs", 2.8),
            box(4, 54, 26, 7, OPEN), label(17, 57.5, "BlueField-3, BMC", 2.8)]  # fmt: skip
    for i, (name, n, ports, color, far, carries) in enumerate(nets):
        y = pitch * i
        if n:
            out += [link(34, y + h / 2 + (k - (n - 1) / 2) * 1.6, 80,
                         y + h / 2 + (k - (n - 1) / 2) * 1.6, color, 0.5)
                    for k in range(n)]  # fmt: skip
        else:
            out.append(link(34, y + h / 2, 80, y + h / 2, color, 3.0))
        out += [Rect(38.5, y, 37, h, fill="#ffffff", stroke="#ffffff", layer="labels"),
                label(57, y + h / 2, ports, 2.7, color),
                box(80, y, 34, h, color, color), label(97, y + h / 2, name, 3.1, "#ffffff"),
                link(114, y + h / 2, 122, y + h / 2, color, 0.8),
                label(124, y + 4, far, 3.1, anchor="start"),
                label(124, y + 9.2, carries, 2.6, MUTED, "start")]  # fmt: skip
    return sheet("The networks of a compute tray", total, out)


def rails() -> Drawing:
    """Which racks share a leaf: the first leaf of each rail serves racks 1 to 4."""
    su = superpod(SLUG, 1)
    c = fabric_counts(su)
    per_rail = ROW["leaves_per_rail"]
    out: list = []
    half = (WIDTH_MM - 12) / per_rail
    leaf_y, rack_y, spine_y, bh = 28.0, 66.0, 0.0, 9.0
    leaf_x = {(g, r): g * (half + 12) + half * (r + 0.5) / RAILS
              for g in range(per_rail) for r in range(RAILS)}  # fmt: skip
    per_leaf = RACKS // per_rail
    rack_x = [(k // per_leaf) * (half + 12) + half * (k % per_leaf + 0.5) / per_leaf
              for k in range(RACKS)]  # fmt: skip
    spine_x = [WIDTH_MM * (s + 0.5) / c.spines for s in range(c.spines)]
    out += [link(s, spine_y + bh, x, leaf_y) for s in spine_x for x in leaf_x.values()]
    for k, x in enumerate(rack_x):
        out += [link(leaf_x[k // per_leaf, r], leaf_y + bh, x + (r - 1.5) * 3.4, rack_y,
                     PALETTE[r], 0.7) for r in range(RAILS)]  # fmt: skip
    for s, x in enumerate(spine_x):
        out += [box(x - 13, spine_y, 26, bh, OPEN), label(x, spine_y + bh / 2, f"Spine {s + 1}")]
    on = ("#ffffff", INK, INK, INK)  # text that reads on each rail's color
    for (g, r), x in leaf_x.items():
        out += [box(x - 9, leaf_y, 18, bh, PALETTE[r], PALETTE[r]),
                label(x, leaf_y + bh / 2 - 1.9, f"Rail {r + 1}", 2.8, on[r]),
                label(x, leaf_y + bh / 2 + 1.9, f"leaf {g + 1}", 2.8, on[r])]  # fmt: skip
    for k, x in enumerate(rack_x):
        out += [box(x - 8.5, rack_y, 17, 24), label(x, rack_y + 8, f"Rack {k + 1}", 3.2),
                label(x, rack_y + 14, f"{TRAYS} trays", 2.7, MUTED),
                label(x, rack_y + 19, f"{TRAYS * GPUS} GPUs", 2.7, MUTED)]  # fmt: skip
    y = rack_y + 32
    out += [label(0, y, f"Each colored line is {TRAYS} cords, one from every tray of the rack.",
                  3.1, anchor="start"),
            label(0, y + 6, f"Each gray line is {c.spine_links // c.leaves // c.spines} cords, "
                  "from one leaf to one spine.", 3.1, MUTED, "start")]  # fmt: skip
    return sheet("Which racks share a leaf", y + 9, out)


def cooling_loops() -> Drawing:
    """The two loops of liquid cooling: the building's water, and the racks' own."""
    out: list = []
    top, h = 16.0, 44.0
    cold_y, warm_y = top + 32.0, top + 10.0
    parts = ((0, 30, "Heat rejection", "dry coolers, towers", "or chillers, outdoors"),
             (66, 34, "Cooling unit (CDU)", "", ""),
             (142, 38, "NVL72 rack", "", ""))  # fmt: skip
    for x, w, head, one, two in parts:
        out += [box(x, top, w, h), label(x + w / 2, top - 4, head, 3.5)]
        out += [label(x + w / 2, top + h / 2 - 2.3, one, 2.7, MUTED),
                label(x + w / 2, top + h / 2 + 2.3, two, 2.7, MUTED)]  # fmt: skip
    for x0, x1 in ((30, 66), (100, 142)):  # out cold, back warm
        out += [link(x0, cold_y, x1, cold_y, COLD, 1.1, "end"),
                link(x1, warm_y, x0, warm_y, WARM, 1.1, "end")]  # fmt: skip
    # the CDU: a heat exchanger and pumps
    out += [box(79, top + 6, 8, 30, OPEN), label(83, top + 40, "heat exchanger", 2.5, MUTED)]
    out += [
        link(66, cold_y, 79, cold_y, COLD, 1.1),
        link(79, warm_y, 66, warm_y, WARM, 1.1),
        link(87, cold_y, 100, cold_y, COLD, 1.1),
        link(100, warm_y, 87, warm_y, WARM, 1.1),
    ]
    out += [link(79, top + 6 + 30 * k / 5, 87, top + 6 + 30 * (k + 1) / 5, MUTED, 0.3)
            for k in range(5)]  # fmt: skip
    out += [box(90.5, cold_y - 3, 6, 6, OPEN, INK, 0.35, 3.0), label(93.5, cold_y, "P", 2.8)]
    # the rack: a manifold on each side of its trays' cold plates
    out += [
        link(142, cold_y, 147, cold_y, COLD, 1.1),
        link(147, top + 5, 147, top + h - 5, COLD, 1.6),
        link(175, top + 5, 175, top + h - 5, WARM, 1.6),
        link(175, top + 5, 175, top + 2.5, WARM, 1.1),
        link(175, top + 2.5, 144.5, top + 2.5, WARM, 1.1),
        link(144.5, top + 2.5, 144.5, warm_y, WARM, 1.1),
        link(144.5, warm_y, 142, warm_y, WARM, 1.1),
    ]
    for k in range(4):
        y = top + 9 + 8.5 * k
        out += [link(147, y, 154, y, COLD, 0.7), link(168, y, 175, y, WARM, 0.7),
                box(154, y - 2.6, 14, 5.2, COMPUTE, COMPUTE, 0.3, 0.5),
                label(161, y, "cold plate", 2.1, "#ffffff")]  # fmt: skip
    for x, name, note in ((48, "Facility water", "the building's"),
                          (121, "Technology cooling loop", "filtered and treated")):  # fmt: skip
        out += [label(x, top + 19, name, 3.0), label(x, top + 23.5, note, 2.6, MUTED)]
    y = top + h + 8
    out += [
        link(0, y, 9, y, COLD, 1.1, "end"),
        label(12, y, "Cool supply", 3.0, INK, "start"),
        link(40, y, 49, y, WARM, 1.1, "end"),
        label(52, y, "Warm return", 3.0, INK, "start"),
        label(82, y, "P: pumps. The two loops exchange heat and never mix.", 3.0, INK, "start"),
    ]
    return sheet("The two loops of liquid cooling", y + 4, out)


def drawings() -> dict[str, Drawing]:
    return {
        "cluster-levels.svg": cluster_levels(),
        "tray-networks.svg": tray_networks(),
        "rails.svg": rails(),
        "cooling-loops.svg": cooling_loops(),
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
