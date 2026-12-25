"""The figures of the design guide *Designing an NVIDIA H100 cluster* that explain an idea
rather than draw a design: how a cluster is nested, the four networks a node joins, one hop
against three, and what a scalable unit holds.

    python examples/guides/h100_cluster.py [out_dir]

Writes ``cluster-levels.svg``, ``cluster-networks.svg``, ``rails.svg`` and
``scalable-unit.svg``, each with its credit, notice and license in the file's metadata. Every
count on them comes from ``network.rail`` and ``data/superpods.toml``; the guide's other images
are drawn by its own code blocks (``scripts/docs_outputs.py``).
"""

import sys
from pathlib import Path

from ictdesign.draw import MUTED, Drawing, Line, Rect, Text, standard_layers, svg_file
from ictdesign.draw.chart import PALETTE
from ictdesign.network.rail import fabric_counts, superpod, superpods
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice

SLUG = "dgx-h100"
ROW = superpods()[SLUG]
RAILS, GPUS = ROW["rails"], ROW["gpus_per_node"]
PER_SU, PER_RACK = ROW["nodes_per_su"], ROW["nodes_per_rack"]
WIDTH_MM = 180.0
INK, PAPER, COMPUTE, NETWORK, OPEN = "#1f2933", "#f4f3ef", "#6250d6", "#1baf7a", "#ffffff"
STORAGE, IN_BAND, OOB = "#b86e00", "#0f8a5f", "#6b7280"


def box(x, y, w, h, fill=PAPER, stroke=INK, width=0.35, rx=1.0, dash=None) -> Rect:
    return Rect(x, y, w, h, fill=fill, stroke=stroke, width=width, rx=rx, dash=dash,
                layer="equipment")  # fmt: skip


def label(x, y, text, size=3.2, color=INK, anchor="middle") -> Text:
    return Text(x, y, text, size, color=color, anchor=anchor, layer="labels")


def link(x1, y1, x2, y2, color="#b9b7b0", width=0.3, dash=None) -> Line:
    return Line(x1, y1, x2, y2, stroke=color, width=width, dash=dash, layer="cabling")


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
    """How a cluster is nested: a GPU, a node, a scalable unit and the whole cluster."""
    one, four = fabric_counts(superpod(SLUG, 1)), fabric_counts(superpod(SLUG, 4))
    w, gap, top, h = 39.0, 8.0, 14.0, 40.0
    heads = ("GPU", "Node: DGX H100", "Scalable unit (SU)", "Cluster of four SUs")
    joined = (("one H100", "80 GB of memory"),
              (f"{GPUS} GPUs", "joined by NVLink"),
              (f"{one.nodes} nodes, {one.nodes * GPUS} GPUs", f"joined by {one.leaves} leaves"),
              (f"{four.nodes} nodes, {four.nodes * GPUS:,} GPUs",
               f"SUs joined by {four.spines} spines"))  # fmt: skip
    out: list = []
    for i, (head, lines) in enumerate(zip(heads, joined, strict=True)):
        x = i * (w + gap)
        out += [label(x + w / 2, 5, head, 3.6), box(x, top, w, h)]
        out += [label(x + w / 2, top + h + 6 + 4.6 * k, t, 3.1, INK if k == 0 else MUTED)
                for k, t in enumerate(lines)]  # fmt: skip
        if i:  # what is in this box is one of the last one, repeated
            out.append(Line(x - gap + 1, top + h / 2, x - 1, top + h / 2, stroke=INK, width=0.4,
                            arrow="end", layer="labels"))  # fmt: skip
    out.append(box(w / 2 - 7, top + h / 2 - 7, 14, 14, COMPUTE, COMPUTE))
    x = w + gap
    for g in range(GPUS):
        out.append(box(x + 4.5 + 8 * (g % 4), top + 9 + 13 * (g // 4), 6, 9, COMPUTE, COMPUTE))
    for su in range(5):  # one SU, then four
        if su == 0:
            x0, y0, cw, ch, sx, sy = 2 * (w + gap) + 3.5, top + 5, 6.4, 2.4, 8.5, 3.9
        else:
            x0 = 3 * (w + gap) + 2.5 + 18 * ((su - 1) % 2)
            y0, cw, ch, sx, sy = top + 3 + 18.5 * ((su - 1) // 2), 3.2, 1.1, 4, 1.95
        ufm = su in (0, 4)  # the manager takes one place of the last SU
        for n in range(PER_SU):
            last = ufm and n == PER_SU - 1
            out.append(box(x0 + sx * (n % 4), y0 + sy * (n // 4), cw, ch,
                           OPEN if last else COMPUTE, COMPUTE, 0.2, 0.2))  # fmt: skip
    return sheet("How a GPU cluster is nested", top + h + 13, out)


def cluster_networks() -> Drawing:
    """The four networks a DGX H100 joins, the ports it gives each and what is at the far end."""
    nets = (
        ("Compute fabric", f"{RAILS} × 400 Gb/s InfiniBand", PALETTE[0], "Every other GPU",
         "Gradients and activations, all the time"),
        ("Storage fabric", "2 × 400 Gb/s InfiniBand", STORAGE, "Shared file system",
         "Training data in, checkpoints out"),
        ("In-band network", "2 × 100 Gb/s Ethernet", IN_BAND, "Management servers, users",
         "Logins, job scheduling, provisioning"),
        ("Out-of-band network", "1 × 1 Gb/s Ethernet", OOB, "BMCs, switches, rack PDUs",
         "Power, consoles and sensors"),
    )  # fmt: skip
    pitch, h = 19.0, 13.0
    total = pitch * len(nets) - (pitch - h)
    out = [box(0, 0, 34, total), label(17, 7, "DGX H100", 3.8), label(17, 13, "one node", 3.0,
                                                                     MUTED)]  # fmt: skip
    for g in range(GPUS):
        out.append(box(4 + 7 * (g % 4), 20 + 11 * (g // 4), 5, 8, COMPUTE, COMPUTE))
    out += [label(17, 45, f"{GPUS} GPUs", 3.0), box(4, 50, 26, 7, OPEN),
            label(17, 53.5, "CPUs, NICs, BMC", 2.8)]  # fmt: skip
    for i, (name, ports, color, far, carries) in enumerate(nets):
        y = pitch * i
        n = int(ports.split()[0])
        for k in range(n):
            yk = y + h / 2 + (k - (n - 1) / 2) * 1.3
            out.append(link(34, yk, 80, yk, color, 0.45))
        out += [Rect(39.5, y, 35, h, fill="#ffffff", stroke="#ffffff", layer="labels"),
                label(57, y + h / 2, ports, 2.7, color),
                box(80, y, 36, h, color, color), label(98, y + h / 2, name, 3.1, "#ffffff"),
                link(116, y + h / 2, 126, y + h / 2, color, 0.8),
                label(128, y + 4, far, 3.3, anchor="start"),
                label(128, y + 9.2, carries, 2.6, MUTED, "start")]  # fmt: skip
    return sheet("The four networks of a GPU cluster", total, out)


def rails() -> Drawing:
    """One hop on a rail against three between rails."""
    out: list = []
    node_w, port_w = 72.0, 9.0
    spine_y, leaf_y, node_y = 8.0, 34.0, 72.0
    left, right = 6.0, WIDTH_MM - node_w - 6.0
    leaf_x = [12 + i * (WIDTH_MM - 24) / (RAILS - 1) for i in range(RAILS)]
    port = lambda x, r: x + port_w * (r + 0.5)  # noqa: E731 (a name for one expression)
    spine_x = WIDTH_MM / 2
    for x in (left, right):  # every link, faint
        out += [link(port(x, r), node_y, leaf_x[r], leaf_y + 8) for r in range(RAILS)]
    out += [link(spine_x, spine_y + 8, x, leaf_y) for x in leaf_x]
    same, across = PALETTE[0], PALETTE[1]
    out += [link(port(left, 1), node_y, leaf_x[1], leaf_y + 8, same, 0.9),
            link(leaf_x[1], leaf_y + 8, port(right, 1), node_y, same, 0.9),
            link(port(left, 5), node_y, leaf_x[5], leaf_y + 8, across, 0.9),
            link(leaf_x[5], leaf_y, spine_x, spine_y + 8, across, 0.9),
            link(spine_x, spine_y + 8, leaf_x[7], leaf_y, across, 0.9),
            link(leaf_x[7], leaf_y + 8, port(right, 7), node_y, across, 0.9)]  # fmt: skip
    out += [box(spine_x - 16, spine_y, 32, 8, OPEN), label(spine_x, spine_y + 4, "Spines")]
    for r, x in enumerate(leaf_x):
        hue = same if r == 1 else across if r in (5, 7) else NETWORK
        out += [box(x - 8, leaf_y, 16, 8, hue, hue), label(x, leaf_y + 4, f"Leaf {r + 1}", 3.0,
                                                            "#ffffff")]  # fmt: skip
    for x, name in ((left, "Node 1"), (right, "Node 2")):
        out += [box(x, node_y, node_w, 10), label(x + node_w / 2, node_y + 15, name, 3.4)]
        for r in range(RAILS):
            hue = same if r == 1 else COMPUTE
            if (x, r) in ((left, 5), (right, 7)):
                hue = across
            out += [box(port(x, r) - 3.6, node_y + 1.5, 7.2, 7, hue, hue),
                    label(port(x, r), node_y + 5, str(r + 1), 3.0, "#ffffff")]  # fmt: skip
    y = node_y + 24
    out += [link(6, y, 14, y, same, 0.9),
            label(17, y, "Same rail, GPU 2 to GPU 2: one switch, its leaf.", 3.1, INK, "start"),
            link(6, y + 6, 14, y + 6, across, 0.9),
            label(17, y + 6, "Across rails, GPU 6 to GPU 8: three switches, leaf, spine, leaf.",
                  3.1, INK, "start")]  # fmt: skip
    return sheet("A rail-optimized fabric: one switch or three", y + 9, out)


def scalable_unit() -> Drawing:
    """What one scalable unit holds: its racks of nodes, its leaves and the spines above."""
    c = fabric_counts(superpod(SLUG, 1))
    racks = PER_SU // PER_RACK
    out: list = []
    left = 36.0  # the column that says what each row of boxes is
    pitch = (WIDTH_MM - left + 3) / racks
    rack_w, rack_y, node_h = pitch - 3, 58.0, 6.2
    leaf_w, leaf_y, box_h = pitch - 3, 26.0, 8.0
    mid = [left + k * pitch + rack_w / 2 for k in range(racks)]
    spine_x = [left + (WIDTH_MM - left) * (s + 0.5) / c.spines for s in range(c.spines)]
    out += [link(s, box_h, x, leaf_y) for s in spine_x for x in mid]
    out += [link(x, leaf_y + box_h, k, rack_y) for x in mid for k in mid]
    for i, x in enumerate(spine_x):
        out += [box(x - 13, 0, 26, box_h, OPEN), label(x, box_h / 2, f"Spine {i + 1}", 3.0)]
    for i, x in enumerate(mid):
        out += [box(x - leaf_w / 2, leaf_y, leaf_w, box_h, NETWORK, NETWORK),
                label(x, leaf_y + box_h / 2, f"Leaf {i + 1}", 3.0, "#ffffff")]  # fmt: skip
    rack_h = PER_RACK * (node_h + 1.2) + 1.4
    for k, x in enumerate(mid):
        out += [box(x - rack_w / 2, rack_y, rack_w, rack_h),
                label(x, rack_y + rack_h + 4, f"Rack {k + 1}", 3.0)]  # fmt: skip
        for p in range(PER_RACK):
            node = PER_RACK * k + p + 1
            free = node > c.nodes  # the place whose leaf ports the fabric manager uses
            y = rack_y + 1.3 + p * (node_h + 1.2)
            out += [box(x - rack_w / 2 + 1.2, y, rack_w - 2.4, node_h, OPEN if free else COMPUTE,
                        COMPUTE, 0.3, 0.4, True if free else None),
                    label(x, y + node_h / 2, "UFM" if free else f"DGX {node}", 2.8,
                          COMPUTE if free else "#ffffff")]  # fmt: skip
    rows = (
        (box_h / 2, f"{c.spines} spines", ("join the leaves with", f"{c.spine_links} links")),
        (leaf_y + box_h / 2, f"{c.leaves} leaves",
         ("one per rail:", f"{PER_SU} ports down, {PER_SU} up")),
        (rack_y + rack_h / 2, f"{c.nodes} nodes",
         (f"{racks} racks of {PER_RACK},", f"{c.nodes * GPUS} GPUs,", "a link to every leaf")),
    )  # fmt: skip
    for y, head, lines in rows:
        out.append(label(0, y - 2.1 * len(lines), head, 3.6, anchor="start"))
        out += [label(0, y - 2.1 * len(lines) + 4.8 + 4.0 * k, t, 2.6, MUTED, "start")
                for k, t in enumerate(lines)]  # fmt: skip
    foot = rack_y + rack_h + 12
    note = (f"The fabric manager's (UFM) links use one node's leaf ports, so an SU with it holds "
            f"{c.nodes} nodes, not {PER_SU}.")  # fmt: skip
    out.append(label(0, foot, note, 2.9, MUTED, "start"))
    return sheet("One DGX H100 scalable unit", foot + 3, out)


def drawings() -> dict[str, Drawing]:
    return {
        "cluster-levels.svg": cluster_levels(),
        "cluster-networks.svg": cluster_networks(),
        "rails.svg": rails(),
        "scalable-unit.svg": scalable_unit(),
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
