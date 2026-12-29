"""Reference sheets for data center and GPU cluster fabrics.

They draw on ``network.clos`` (leaf-spine fabrics and their oversubscription) and
``network.rail`` (rail-optimized fabrics sized as NVIDIA's DGX SuperPOD reference
architectures size theirs, ``data/superpods.toml``, and the fiber they light):

* ``leaf_spine_fabrics``: a two-tier Clos drawn, the sizing rules, and leaf port splits.
* ``rail_optimized_fabrics``: one scalable unit drawn rail by rail, and each generation's.
* ``fiber_per_gpu``: the cables, transceivers and strands each generation lights per GPU.
"""

from ..draw import Drawing, Line, Rect, Text
from ..draw.chart import Axis, BarChart, Series
from ..draw.drawing import INK, MUTED
from ..draw.graph import topology
from ..draw.sheets import Column, Table
from ..network.clos import fabric_report, leaf_spine
from ..network.rail import fabric_counts, superpod, superpods
from .blocks import GAP_MM, chart, column, compose, drawing, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

FONT_MM = 3.6
#: Leaf port splits compared: (spines, leaves, uplinks to each spine, uplink Gb/s,
#: downlinks, downlink Gb/s).
SPLITS = ((4, 16, 1, 400, 48, 100), (8, 32, 1, 400, 32, 100), (2, 32, 2, 400, 32, 100),
          (4, 32, 4, 100, 48, 25), (16, 64, 2, 800, 32, 800))  # fmt: skip
#: The generations compared, in order, and the SUs each is counted at.
GENERATIONS = ("dgx-b200", "dgx-b300-xdr", "dgx-gb200", "dgx-gb300", "dgx-vera-rubin-nvl72",
               "dgx-rubin-nvl8", "amd-helios")  # fmt: skip
SUS = 4
_RAIL_COLORS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2",
               "#ec4647")  # fmt: skip


def _short(name: str) -> str:
    return name.removeprefix("DGX SuperPOD with ")


# --- leaf-spine ---------------------------------------------------------------------------------


def split_rows() -> list[tuple[str, ...]]:
    """Each leaf port split: the fabric, its capacity down and up per leaf, its
    oversubscription, and the equal-cost paths between two leaves.

    >>> split_rows()[0]
    ('4 × 16', '48 × 100G', '4 × 400G', '4,800', '1,600', '3:1', '4')
    """
    out: list[tuple[str, ...]] = []
    for sp, lv, up, upg, dn, dng in SPLITS:
        r = fabric_report(leaf_spine(spines=sp, leaves=lv, uplink_gbps=upg, downlinks=dn,
                                     downlink_gbps=dng, uplinks=up))  # fmt: skip
        ratio = r.oversubscription
        out.append(
            (
                f"{sp} × {lv}",
                f"{dn} × {dng:g}G",
                f"{sp * up} × {upg:g}G",
                f"{r.downlink_gbps:,.0f}",
                f"{r.uplink_gbps:,.0f}",
                f"{ratio:.3g}:1",
                f"{r.ecmp_paths}",
            )
        )
    return out


def _leaf_spine_drawing() -> Drawing:
    """The fabric drawn, the splits and the sizing rules."""
    g = leaf_spine(spines=4, leaves=6, uplink_gbps=400, downlinks=48, downlink_gbps=100)
    d = topology(g, title="Leaf-spine fabric: 4 spines, 6 leaves", legend=False)  # fmt: skip
    t = Table("Leaf port splits", [Column("Spines × leaves", 30), Column("Down, per leaf", 30),
                                   Column("Up, per leaf", 26), Column("Down Gb/s", 22, "end"),
                                   Column("Up Gb/s", 22, "end"), Column("Over-sub.", 24, "end"),
                                   Column("Paths", 14, "end")],
              split_rows(), size=FONT_MM)  # fmt: skip
    rules = paragraph(
        "Every leaf links to every spine, so any two leaves are two hops apart over as many "
        "equal-cost paths as there are spine links. Oversubscription is a leaf's capacity "
        "down over its capacity up: 1:1 is non-blocking, 3:1 is common for general compute. "
        "A spine's ports cap the leaves (one port per leaf per uplink), and a leaf's uplinks "
        "cap the spines. To grow past one spine's ports, add a tier.",
        t.width, FONT_MM, heading="Sizing rules")  # fmt: skip
    links = paragraph("Each line is one 400G link from a leaf to a spine.", d.view[2] * 0.9,
                      FONT_MM)  # fmt: skip
    return compose([[column([drawing(d, 0.9), links], GAP_MM),
                     column([table(t), rules], GAP_MM)]], "Leaf-spine fabrics")  # fmt: skip


def _split_table() -> DataTable:
    """The splits as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": f"split-{i}", "fabric": r[0], "down": r[1], "up": r[2], "oversubscription": r[5],
         "paths": int(r[6]), "source": "network.clos.fabric_report"}
        for i, r in enumerate(split_rows(), 1))  # fmt: skip
    return DataTable("splits", "Leaf port splits", "fabric",
                     (Field("fabric", "Spines × leaves"), Field("down", "Down, per leaf"),
                      Field("up", "Up, per leaf"), Field("oversubscription", "Oversubscription"),
                      Field("paths", "Equal-cost paths")), rows)  # fmt: skip


def leaf_spine_fabrics() -> ReferenceSheet:
    """Leaf-spine fabrics.

    >>> s = leaf_spine_fabrics()
    >>> s.slug, s.category
    ('leaf-spine-fabrics', 'Networking')
    """
    alt = ("Drawing of a leaf-spine fabric, 4 spines and 6 leaves, every leaf linked to every "
           "spine at 400G. Leaf port splits: " + "; ".join(
               f"{r[0]}, {r[1]} down and {r[2]} up, {r[5]}, {r[6]} paths" for r in split_rows())
           + ".")  # fmt: skip
    return ReferenceSheet(
        slug="leaf-spine-fabrics",
        revision=4,  # r4: IBM Plex and the new logo
        title="Leaf-spine fabrics: two tiers, every leaf to every spine",
        lede=(
            "A two-tier Clos fabric links every leaf to every spine, so servers on any two "
            "leaves are the same distance apart; how a leaf splits its ports between servers "
            "and spines sets its oversubscription."
        ),
        body=_leaf_spine_drawing(),
        alt=alt,
        notes=("Capacities are line rates; real throughput depends on hashing and traffic.",),
        sources=("network.clos (leaf_spine, fabric_report)",),
        formats=("wide", "letter", "a4"),
        data=(_split_table(),),
        category="Networking",
    )


# --- rail-optimized -----------------------------------------------------------------------------


def _su_drawing(nodes: int = 4, rails: int = 8) -> Drawing:
    """One scalable unit drawn rail by rail: a row of nodes, each with a port per GPU, every
    port on rail r to rail r's leaf, and the leaves up to the spines."""
    sz = FONT_MM * 0.9
    node_w, node_h, leaf_w, leaf_h = 56.0, 14.0, 16.0, 10.0
    gap = 8.0
    width = nodes * node_w + (nodes - 1) * gap
    out: list = []
    spine_y, leaf_y, node_y = 0.0, 34.0, 96.0
    spines = 4
    sw = (width - (spines - 1) * gap) / spines
    leaf_gap = (width - rails * leaf_w) / (rails - 1)
    leaf_x = [i * (leaf_w + leaf_gap) for i in range(rails)]
    for s in range(spines):
        x = s * (sw + gap)
        out.append(Rect(x, spine_y, sw, leaf_h, fill="#ffffff", stroke=INK, width=0.4))
        out.append(Text(x + sw / 2, spine_y + leaf_h / 2, f"Spine {s + 1}", sz, color=INK))
        for i in range(rails):
            out.append(Line(x + sw / 2, spine_y + leaf_h, leaf_x[i] + leaf_w / 2, leaf_y,
                            stroke="#c8c6c0", width=0.2))  # fmt: skip
    for i in range(rails):
        c = _RAIL_COLORS[i % len(_RAIL_COLORS)]
        out.append(Rect(leaf_x[i], leaf_y, leaf_w, leaf_h, fill=c, stroke=c))
        out.append(Text(leaf_x[i] + leaf_w / 2, leaf_y + leaf_h / 2, f"R{i + 1}", sz,
                        color="#ffffff"))  # fmt: skip
    port_w = node_w / rails
    for n in range(nodes):
        x = n * (node_w + gap)
        out.append(Rect(x, node_y, node_w, node_h, fill="#f4f3ef", stroke=INK, width=0.4))
        out.append(Text(x + node_w / 2, node_y + node_h + sz * 1.2, f"Node {n + 1}", sz,
                        color=INK))  # fmt: skip
        for i in range(rails):
            c = _RAIL_COLORS[i % len(_RAIL_COLORS)]
            px = x + i * port_w + port_w / 2
            out.append(Line(px, node_y, leaf_x[i] + leaf_w / 2, leaf_y + leaf_h, stroke=c,
                            width=0.35))  # fmt: skip
            out.append(Rect(px - 2.2, node_y + 2, 4.4, node_h - 4, fill=c, stroke=c))
    out.append(Text(0, node_y + node_h + sz * 3.2, "Each node's GPU port on rail r goes to rail "
                    "r's leaf; every leaf links to every spine.", sz * 0.9, color=MUTED,
                    anchor="start"))  # fmt: skip
    d = Drawing(view=(0, 0, width, node_y + node_h + sz * 4), units="mm", stroke=0.25, font=sz,
                title="A rail-optimized scalable unit")  # fmt: skip
    d.add(*out)
    return d


def generation_rows() -> list[tuple[str, ...]]:
    """Each generation's SU and fabric at one and four SUs.

    >>> generation_rows()[0]
    ('B200', '32', '8 × 400G', '2', '8 / 4', '32 / 16', '1')
    """
    out: list[tuple[str, ...]] = []
    for slug in GENERATIONS:
        row = superpods()[slug]
        one, four = fabric_counts(superpod(slug, 1)), fabric_counts(superpod(slug, SUS))

        def sw(c) -> str:
            return f"{c.leaves} / {c.spines}" + (f" / {c.cores}" if c.cores else "")

        out.append((_short(row["name"]).removeprefix("DGX "), f"{row['nodes_per_su']}",
                    f"{row['rails']} × {row['gbps']:g}G", f"{row['tiers']}", sw(one), sw(four),
                    f"{row['planes']}"))  # fmt: skip
    return out


def _rail_drawing() -> Drawing:
    """The SU drawing, the generations and how to read them."""
    t = Table("Generations (switches: leaves / spines / cores)",
              [Column("Generation", 48), Column("Nodes per SU", 24, "end"),
               Column("Rails", 22), Column("Tiers", 12, "end"), Column("1 SU", 24, "end"),
               Column(f"{SUS} SUs", 30, "end"), Column("Planes", 20, "end")],
              generation_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "A rail-optimized fabric gives each GPU in a node its own port, its rail, and sends "
        "every node's rail r to the same leaf, so GPUs of the same rank across an SU are one "
        "hop apart. Leaves are non-blocking, half their ports down and half up. A twin-plane "
        "fabric repeats the whole fabric once per plane. Three tiers give each rail of each SU "
        "its own spine-leaf group, joined through core groups.",
        t.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[drawing(_su_drawing()), column([table(t), how], GAP_MM)]],
                   "Rail-optimized fabrics")  # fmt: skip


def _generation_table() -> DataTable:
    """The generations as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": slug, "generation": r[0], "nodes_per_su": int(r[1]), "rails": r[2],
         "tiers": int(r[3]), "switches_1_su": r[4], f"switches_{SUS}_sus": r[5],
         "source": superpods()[slug]["source"]}
        for slug, r in zip(GENERATIONS, generation_rows(), strict=True))  # fmt: skip
    return DataTable("generations", "Rail-optimized generations", "generation",
                     (Field("generation", "Generation"), Field("nodes_per_su", "Nodes per SU"),
                      Field("rails", "Rails"), Field("tiers", "Tiers"),
                      Field("switches_1_su", "Switches, 1 SU"),
                      Field(f"switches_{SUS}_sus", f"Switches, {SUS} SUs")), rows)  # fmt: skip


def rail_optimized_fabrics() -> ReferenceSheet:
    """Rail-optimized fabrics.

    >>> s = rail_optimized_fabrics()
    >>> s.slug, s.category
    ('rail-optimized-fabrics', 'Networking')
    """
    alt = (
        "Drawing of a rail-optimized scalable unit: four nodes, each with eight GPU ports, "
        "every port on a rail to that rail's leaf, the leaves to four spines. Generations: "
        + "; ".join(
            f"{r[0]}, {r[1]} nodes per SU, {r[2]}, {r[3]} tiers, switches {r[4]} "
            f"at 1 SU and {r[5]} at {SUS}"
            for r in generation_rows()
        )
        + "."
    )
    return ReferenceSheet(
        slug="rail-optimized-fabrics",
        title="Rail-optimized fabrics: GPU clusters, rail by rail",
        lede=(
            "GPU cluster fabrics are built in scalable units: every node has a port per GPU, "
            "and each port goes to its rail's leaf, so like GPUs across the unit are one hop "
            "apart. How each generation's units and switches add up."
        ),
        body=_rail_drawing(),
        alt=alt,
        notes=(
            "Counts from network.rail, sized as the reference architectures size theirs; "
            "rows marked provisional in data/superpods.toml need validation.",
        ),
        sources=tuple(
            dict.fromkeys(superpods()[s]["source"].split(":")[0] for s in GENERATIONS)
        ),  # fmt: skip
        verify=("provisional generations (AMD Helios) against published architectures",),
        formats=("wide", "letter", "a4"),
        data=(_generation_table(),),
        category="Networking",
        revision=3,  # r3: IBM Plex and the new logo
    )


# --- fiber per GPU ------------------------------------------------------------------------------


def fiber_rows() -> list[tuple[str, ...]]:
    """Each generation at four SUs: GPUs, cables, transceivers, strands, and per GPU.

    >>> fiber_rows()[0]
    ('B200', '1,016', '2,044', '2,044', '24,528', '2.0', '24.1')
    """
    out: list[tuple[str, ...]] = []
    for slug in GENERATIONS:
        row = superpods()[slug]
        c = fabric_counts(superpod(slug, SUS))
        gpus = c.nodes * row["gpus_per_node"]
        cables = c.node_links + c.spine_links + c.core_links
        out.append((_short(row["name"]).removeprefix("DGX "), f"{gpus:,}", f"{cables:,}",
                    f"{c.modules:,}", f"{c.strands:,}", f"{cables / gpus:.1f}",
                    f"{c.strands / gpus:.1f}"))  # fmt: skip
    return out


def _fiber_chart() -> BarChart:
    """Strands per GPU by generation."""
    rows = fiber_rows()
    return BarChart(tuple(r[0] for r in rows), (Series("Strands per GPU",
                                                       tuple(float(r[6]) for r in rows)),),
                    value_axis=Axis("Fiber strands per GPU", lo=0, format="{:g}"),
                    title=f"Fiber strands per GPU, {SUS} SUs, compute fabric",
                    width_mm=170.0, height_mm=110.0, font_mm=FONT_MM,
                    across=True)  # fmt: skip


def _fiber_drawing() -> Drawing:
    """The chart, the table and how to read them."""
    t = Table(f"Compute fabric at {SUS} SUs",
              [Column("Generation", 46), Column("GPUs", 18, "end"), Column("Cables", 22, "end"),
               Column("Transceivers", 32, "end"), Column("Strands", 22, "end"),
               Column("Cables / GPU", 24, "end"), Column("Strands / GPU", 26, "end")],
              fiber_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Each GPU's rail is one cable to its leaf, and a non-blocking leaf sends as many up as "
        "it takes down, so a two-tier fabric lights about two cables per GPU; a third tier "
        "adds a third. Strands follow the optic: an MPO-12 port carries 12 strands whatever it "
        "lights. Twin planes and wider rails double the count again.",
        t.width, FONT_MM, heading="How to read it")  # fmt: skip
    return compose([[chart(_fiber_chart()), column([table(t), how], GAP_MM)]],
                   "Fiber per GPU")  # fmt: skip


def _fiber_table() -> DataTable:
    """The fiber counts as data."""
    rows: tuple[DataRow, ...] = tuple(
        {"id": slug, "generation": r[0], "gpus": int(r[1].replace(",", "")),
         "cables": int(r[2].replace(",", "")), "strands": int(r[4].replace(",", "")),
         "strands_per_gpu": float(r[6]), "source": superpods()[slug]["source"]}
        for slug, r in zip(GENERATIONS, fiber_rows(), strict=True))  # fmt: skip
    return DataTable("fiber", f"Compute fabric fiber at {SUS} SUs", "generation",
                     (Field("generation", "Generation"), Field("gpus", "GPUs"),
                      Field("cables", "Cables"), Field("strands", "Strands"),
                      Field("strands_per_gpu", "Strands per GPU")), rows)  # fmt: skip


def fiber_per_gpu() -> ReferenceSheet:
    """Fiber per GPU.

    >>> s = fiber_per_gpu()
    >>> s.slug, s.category
    ('fiber-per-gpu', 'Networking')
    """
    alt = (f"Bar chart and table of the compute fabric's fiber at {SUS} SUs: " + "; ".join(
        f"{r[0]}, {r[1]} GPUs, {r[2]} cables, {r[4]} strands, {r[6]} strands per GPU"
        for r in fiber_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="fiber-per-gpu",
        title="Fiber per GPU: what each GPU cluster generation lights",
        lede=(
            "How many cables, transceivers and fiber strands a GPU cluster's compute fabric "
            f"takes for each GPU, generation by generation, counted at {SUS} scalable units "
            "from the reference architectures."
        ),
        body=_fiber_drawing(),
        alt=alt,
        notes=(
            "The compute (east-west) fabric only; storage, in-band and out-of-band "
            "management add their own. Strands are whole connectors' fibers.",
        ),
        sources=tuple(
            dict.fromkeys(superpods()[s]["source"].split(":")[0] for s in GENERATIONS)
        ),  # fmt: skip
        verify=("XDR optics' fiber use (#189) and provisional generations",),
        formats=("wide", "letter", "a4"),
        data=(_fiber_table(),),
        category="Networking",
        revision=3,  # r3: IBM Plex and the new logo
    )
