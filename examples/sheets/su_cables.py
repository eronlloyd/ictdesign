"""The cable assemblies one scalable unit (SU) of each NVIDIA DGX SuperPOD reference architecture
takes, by fabric, as a set of A3 sheets: an overview, a sheet for each architecture, the cord part
numbers by length, the counts against NVIDIA's own totals, and the documents they come from.

    python examples/sheets/su_cables.py [out_dir]

Writes ``nvidia-su-cables.pdf`` and an SVG of each sheet. Every count, part and open question is
read from ``network.su_cables``, and every cord is drawn by ``cabling.assemblies`` from the
assembly line printed under it, so the sheets change with the data. What NVIDIA's documents don't
say is marked on its own row.
"""

import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ictdesign.cabling.assemblies import assembly_bend, assembly_drawing
from ictdesign.cabling.build import parse
from ictdesign.draw import Dim, Drawing, Line, Rect, Text, svg_file
from ictdesign.draw.pdf import pdf_pages
from ictdesign.draw.sheets import fold
from ictdesign.draw.text import wrap
from ictdesign.draw.transform import Transform
from ictdesign.network.su_cables import (
    Architecture,
    SuCount,
    SuPart,
    architectures,
    cord_lengths,
    open_questions,
    published_totals,
    su_counts,
    su_fabrics,
    su_part_types,
)
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice

TITLE = "NVIDIA DGX SuperPOD cable assemblies by fabric"
W_MM, H_MM, EDGE_MM = 420.0, 297.0, 12.0
INK, MUTED, RULE, FLAG, GOOD, LINE = (
    "#1a1a19", "#5f6b7a", "#d5d9de", "#a8541a", "#1a7f45", "#1c5cab",
)  # fmt: skip
COLOR = {"compute": "#1c5cab", "storage": "#7b4fa3", "in-band": "#157a5c",
         "front end": "#157a5c", "out-of-band": "#96600a"}  # fmt: skip
FABRIC = {"compute": "Compute fabric", "storage": "Storage fabric",
          "in-band": "In-band management", "front end": "Front end: storage and in-band",
          "out-of-band": "Out-of-band management"}  # fmt: skip
SWITCH = {"compute": "compute", "storage": "storage", "in-band": "in-band", "front end": "Ethernet"}
MEDIA = {"mmf": "Multimode", "smf": "Single-mode", "copper": "Copper"}
STATUS = {"published": GOOD, "calculated": INK}  # any other status is flagged
PART_STATUS = {"listed": "", "equivalent": "Equivalent part", "inferred": "Part inferred"}
CORDS = ("mpo12-mmf-cord", "mpo12-mmf-splitter", "mpo12-smf-cord")  # the ones numbered by length
COLS = (16.0, 92.0, 150.0, 202.0, 256.0, 312.0, 364.0, 386.0)
HEADS = ("Cable", "", "Connects", "Optic at the first end", "Optic at the second end",
         "NVIDIA cord", "For one SU", "Count status")  # fmt: skip
DRAWN_MM, DETAIL = 70.0, 0.27  # a cord's drawing: its width, and the scale at most


@dataclass
class Page:
    """One A3 sheet, with its heading and footer."""

    title: str
    lead: str
    number: int
    of: int
    d: Drawing = field(init=False)

    def __post_init__(self) -> None:
        self.d = Drawing(view=(0, 0, W_MM, H_MM), units="mm", title=self.title, desc=self.lead)
        self.d.add(Rect(0, 0, W_MM, H_MM, fill="#ffffff", stroke="#ffffff"))
        right = W_MM - EDGE_MM
        self.text(EDGE_MM, 10, "Cable assemblies by fabric  ·  NVIDIA reference architectures, "
                  "one SU", 3.2, MUTED)  # fmt: skip
        self.text(right, 10, f"Sheet {self.number} of {self.of}", 3.2, MUTED, "end")
        self.rule(12.5, width=0.3)
        self.text(EDGE_MM, 21, self.title, 7.2)
        self.text(EDGE_MM, 29, self.lead, 3.8, MUTED)
        self.text(EDGE_MM, H_MM - 7, f"{notice(YEAR)}  ·  An independent study, not made or "
                  "endorsed by NVIDIA. NVIDIA and DGX are its trademarks.", 2.8, MUTED)  # fmt: skip
        self.text(right, H_MM - 7, "Counts are for planning. Confirm part numbers with NVIDIA "
                  "before you order.", 2.8, MUTED, "end")  # fmt: skip

    def text(self, x, y, text, size=3.0, color=INK, anchor="start") -> None:
        if text:
            self.d.add(Text(x, y, text, size, color=color, anchor=anchor))

    def rule(self, y, x=EDGE_MM, x2=W_MM - EDGE_MM, color=RULE, width=0.15) -> None:
        self.d.add(Line(x, y, x2, y, stroke=color, width=width))

    def block(self, x, y, text, width, size=3.0, color=INK, step=None) -> float:
        """Text wrapped to ``width``, from ``y`` down; returns where the next line would go."""
        step = step or size * 1.4
        for line in wrap(text, size, width) if text else ():
            self.text(x, y, line, size, color)
            y += step
        return y

    def table(self, y, xs, heads) -> float:
        for x, head in zip(xs, heads, strict=True):
            self.text(x, y, head, 2.8, MUTED)
        self.rule(y + 2.8, color=INK, width=0.3)
        return y + 8


def upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def short(arch: Architecture) -> str:
    """An architecture's name without the product line: ``DGX H100``."""
    return arch.name.removeprefix("DGX SuperPOD with ")


def size(arch: Architecture) -> str:
    """What one SU holds."""
    return f"{arch.nodes_per_su} {arch.node}s"


def cords(slug: str) -> list[SuCount]:
    """The cords among an architecture's counts, a row of its sheet each."""
    return [c for c in su_counts(slug) if not c.item.endswith("optic")]


def optic_at(slug: str, cord: SuCount, end: str) -> SuCount | None:
    """The count of the optic at a cord's ``end`` (node, leaf, spine or core)."""
    for c in su_counts(slug):
        if c.fabric == cord.fabric and c.item == f"{end} optic":
            return c
    return None


def ends(cord: SuCount) -> tuple[str, str]:
    """The tiers a cord joins, its single plug first: a splitter starts at the leaf."""
    if " to " not in cord.item:
        return ("", "")
    a, b = cord.item.removesuffix(" cord").split(" to ")
    return (b, a) if "splitter" in cord.part else (a, b)


def place(arch: Architecture, cord: SuCount, tier: str) -> str:
    """What a cord's end plugs into, in words."""
    if tier == "node":
        node = "DGX node" if arch.node == "node" else arch.node
        return f"two ports on a {node}" if "splitter" in cord.part else node
    return "core switch" if tier == "core" else f"{SWITCH[cord.fabric]} {tier}"


def make(part: SuPart) -> list[str]:
    """A cord's connectors, fibers, diameter and least bend radius, for the lines under its name."""
    asm = parse(part.assembly)
    p = asm.profile
    fibers = ""
    if p.fibers:  # a splitter shares them between its legs
        fibers = f", multifiber, {p.fibers} active fibers"
        if asm.legs:
            fibers = f", multifiber, {len(p.lit('B'))} fibers a leg"
    media = "Optics built in" if part.connectors.startswith("QSFP") else MEDIA[part.media] + fibers
    bend = assembly_bend(asm).installed
    if asm.cable_od_mm:
        least = f"{asm.cable_od_mm:g} mm, least bend R {bend.radius_mm:.0f} mm at rest"
    else:
        least = f"Least bend {bend.basis.replace('OD', 'diameter')} at rest"
    return [part.connectors, media, least]


def side(part: SuPart, width_mm: float | None = None) -> Drawing:
    """A cord from the side, without its dimensions, faces or text."""
    d = assembly_drawing(parse(part.assembly), width_mm=width_mm)
    floor = min(min(i.y1, i.y2) for i in d.items if isinstance(i, Dim)) + 4
    kept = []
    for item in d.items:
        if isinstance(item, Dim | Text) or (getattr(item, "style", "") or "").startswith("radius"):
            continue
        alone = Drawing(items=[item], styles=d.styles)
        alone.fit()
        if alone.view[1] + alone.view[3] / 2 < floor:
            kept.append(item)
    d.items = kept
    d.fit()
    return d


def draw_cord(page: Page, part: SuPart, x: float, y: float, height: float) -> None:
    """A cord ``DRAWN_MM`` wide, centered on ``y``, its plugs, bends and coil at one scale."""
    own = side(part)
    s = min(DRAWN_MM / own.view[2], height / own.view[3], DETAIL)
    margin = assembly_drawing(parse(part.assembly)).view[2] - own.view[2]
    d = side(part, DRAWN_MM / s + margin)
    s = min(s, DRAWN_MM / d.view[2])
    vx, vy, vw, vh = d.view
    at = Transform(s, 0, 0, s, x + (DRAWN_MM - vw * s) / 2 - vx * s, y - vh * s / 2 - vy * s)
    page.d.add(*fold(d, at, page.d.styles))


def draw_row(page: Page, arch: Architecture, cord: SuCount, y: float, height: float) -> None:
    """One cord: its drawing, what it joins, the optic at each end, its part and its count."""
    parts = su_part_types()
    part = parts.get(cord.part)
    t = y + height / 2 - 7
    if part is None:
        page.text(COLS[0] + DRAWN_MM / 2, y + height / 2, "No drawing: cable not specified", 2.8,
                  MUTED, "middle")  # fmt: skip
        page.text(COLS[1], t, "Type not given", 3.3, FLAG)
    else:
        draw_cord(page, part, COLS[0], y + height / 2 - 1, height - 5)
        yy = page.block(COLS[1], t, part.name.split(",")[0], 57, 3.3)
        for line in make(part):
            page.text(COLS[1], yy, line, 2.7, MUTED)
            yy += 3.9
        page.text(COLS[1], y + height - 4, part.assembly, 2.6, LINE)
    a, b = ends(cord)
    if a:
        page.text(COLS[2], t, upper(place(arch, cord, a)), 3.2)
        page.block(COLS[2], t + 4.6, f"to {place(arch, cord, b)}", 52, 3.2)
    else:
        page.text(COLS[2], t, "Every management port", 3.2)
        page.text(COLS[2], t + 4.6, "to out-of-band switch", 3.2)
    for x, tier in zip(COLS[3:5], (a, b), strict=True):
        found = optic_at(arch.slug, cord, tier) if tier else None
        optic = parts.get(found.part) if found else None
        if optic and found:
            yy = page.block(x, t, optic.name.split(" (")[0], 53)
            page.text(x, yy, optic.part_number, 2.7, MUTED)
            page.text(x, yy + 3.9, PART_STATUS[found.part_status], 2.7, FLAG)
        elif not tier:
            page.text(x, t, "RJ45 port, no optic", 3, MUTED)
        elif part and part.connectors.startswith("QSFP"):
            page.text(x, t, "Built into the cable", 3, MUTED)
        else:
            page.text(x, t, "Not given by NVIDIA", 3, FLAG)
    if part is None:
        page.text(COLS[5], t, "Not given by NVIDIA", 3, FLAG)
    else:
        number = part.part_number or (
            f"{part.model}-Nxxx, by length" if part.model else "Any maker"
        )
        page.text(COLS[5], t, number, 3)
        page.text(COLS[5], t + 4.2, PART_STATUS[cord.part_status], 2.7, FLAG)
    page.block(COLS[5], t + 9, f"Basis: {cord.basis}.", W_MM - EDGE_MM - COLS[5], 2.6, MUTED, 3.7)
    if cord.quantity is None:
        page.text(COLS[6], t, "Not given", 3, FLAG)
    else:
        page.text(COLS[6], t, f"{cord.quantity:,}", 4.6)
        page.text(COLS[7], t, upper(cord.status), 2.8, STATUS.get(cord.status, FLAG))


def architecture_page(arch: Architecture, number: int, of: int) -> Page:
    """One architecture's sheet: every cord one SU takes, by fabric."""
    page = Page(arch.name, f"One SU is {size(arch)}. Every cable type it needs, by fabric, with "
                "the optic at each end. Each cord is drawn 30 m long, its slack coiled at its "
                "least bend radius.", number, of)  # fmt: skip
    for x, head in zip(COLS, HEADS, strict=True):
        page.text(x, 36, head, 2.8, MUTED)
    rows, y = cords(arch.slug), 39.0
    fabrics = su_fabrics(arch.slug)
    height = min(31.0, (203 - 9.5 * len(fabrics)) / len(rows))
    for fabric, network in fabrics.items():
        page.d.add(Rect(EDGE_MM, y, W_MM - 2 * EDGE_MM, 7.2, fill=COLOR[fabric],
                        stroke=COLOR[fabric]))  # fmt: skip
        page.text(16, y + 3.6, f"{FABRIC[fabric]}  ·  {network}", 4, "#ffffff")
        y += 9.5
        for cord in (c for c in rows if c.fabric == fabric):
            draw_row(page, arch, cord, y, height)
            y += height
            page.rule(y - 1.6, 16)
    total: Counter[str] = Counter()
    for c in su_counts(arch.slug):
        if c.item.endswith("optic") and c.part:
            total[su_part_types()[c.part].part_number] += c.quantity or 0
    y = max(y + 5, 247.0)
    text = "Optics for one SU" + ("" if arch.names_parts else ", parts inferred") + ": "
    page.text(EDGE_MM, y, text + "  ·  ".join(f"{q:,} × {n}" for n, q in total.items()), 3.1)
    y += 5.4
    for question in open_questions(arch.slug):
        y = page.block(EDGE_MM, y, f"Open question: {question}.", W_MM - 2 * EDGE_MM, 3, FLAG)
    return page


def overview(number: int, of: int) -> Page:
    """What each fabric of each architecture runs on, and its cords."""
    n = len(architectures())
    page = Page(f"Cables by fabric in {n} DGX SuperPOD reference architectures",
                f"What each fabric runs on, and the cables one SU needs. Sheets 2 to {n + 1} show "
                f"the assemblies, {n + 2} the cord lengths, {n + 3} the checks, {n + 4} the "
                "documents.", number, of)  # fmt: skip
    at = {"compute": (98, 94), "storage": (196, 92), "in-band": (292, 70), "front end": (196, 166),
          "out-of-band": (366, 42)}  # fmt: skip
    for fabric in ("compute", "storage", "in-band", "out-of-band"):
        x, w = at[fabric]
        page.d.add(Rect(x, 36, w, 8, fill=COLOR[fabric], stroke=COLOR[fabric]))
        page.text(x + 3, 40, FABRIC[fabric].replace(" management", ""), 3.8, "#ffffff")
    y = 47.0
    for i, arch in enumerate(architectures().values(), number + 1):
        name, _, network = short(arch).partition(", ")
        page.text(EDGE_MM, y + 3.5, name, 4)
        lines = [network, f"One SU: {size(arch)}. Sheet {i}"]
        for k, line in enumerate(filter(None, lines)):
            page.text(EDGE_MM, y + 8.6 + 4.2 * k, line, 2.8, MUTED)
        if not arch.names_parts:
            page.text(EDGE_MM, y + 12.8, "NVIDIA names no cables: parts inferred", 2.8, FLAG)
        for fabric, network in su_fabrics(arch.slug).items():
            x, w = at[fabric]
            page.d.add(Rect(x, y, w, 19.5, fill="#f3f5f8", stroke="#f3f5f8"),
                       Rect(x, y, 1.4, 19.5, fill=COLOR[fabric], stroke=COLOR[fabric]))  # fmt: skip
            both = "Front end, storage and in-band together: " if fabric == "front end" else ""
            page.text(x + 4, y + 4, both + network, 2.9)
            total: Counter[str] = Counter()
            for c in cords(arch.slug):
                if c.fabric == fabric:
                    part = su_part_types().get(c.part)
                    total[part.name.split(",")[0] if part else "cable, type not given"] += (
                        c.quantity or 0
                    )
            for k, (what, q) in enumerate(total.items()):
                text = f"{q:,} × {what}" if q else f"{what}, no count"
                page.text(x + 4, y + 9.6 + 4.4 * k, text, 2.9, INK if q else FLAG)
        y += 22
    foot = (
        "Every MPO-12 cord is multifiber, with 8 active fibers; a splitter gives 4 to each leg. No "
        "fabric here calls for simplex or duplex fiber cords.",
        "SU: scalable unit, the block an architecture repeats. Counts leave out storage arrays, "
        "control plane nodes, uplinks shared by several SUs, trunks, panels, spares and slack.",
        "Published: in NVIDIA's document. Calculated: follows from its counts. Inferred: from a "
        "sister document or the port's type. Assumed: to be confirmed.",
        "A part in question says so on its own row: inferred, or equivalent to an older or "
        "unspecified part that NVIDIA lists.",
    )
    for k, line in enumerate(foot):
        page.text(EDGE_MM, y + 3 + 5 * k, line, 3, MUTED)
    return page


def lengths_page(number: int, of: int) -> Page:
    """The part number of each MPO-12 cord at each length NVIDIA lists."""
    page = Page("MPO-12 cord part numbers by length", "Pick the next length up from the routed "
                "length plus slack. The reach of the optic at each end still applies.",
                number, of)  # fmt: skip
    for x, slug in zip((12.0, 150.0, 288.0), CORDS, strict=True):
        part, listed = su_part_types()[slug], cord_lengths(slug)
        color = "#00a99d" if part.media == "mmf" else "#d9ab00"
        page.d.add(Rect(x, 38, 120, 1.6, fill=color, stroke=color))
        page.text(x, 45, part.name.split(",")[0], 4.6)
        kind = "One 400G port to two 200G ports" if "splitter" in slug else "Straight"
        page.text(x, 51.5, f"{kind}, {MEDIA[part.media].lower()}, up to {max(listed)} m", 3, MUTED)
        for dx, head in ((0, "Length"), (28, "NVIDIA part number"), (80, "Model")):
            page.text(x + dx, 62, head, 2.8, MUTED)
        page.rule(64.5, x, x + 120, INK, 0.3)
        y = 70.0
        for length_m, pn in listed.items():
            page.text(x, y, f"{length_m} m", 3.6)
            page.text(x + 28, y, pn, 3.6)
            page.text(x + 80, y, f"{part.model}-N{length_m:03d}", 3.6)
            page.rule(y + 4.5, x, x + 120)
            y += 10
    page.text(EDGE_MM, 200, "Source: NVIDIA's ConnectX-8 validated and supported cables. All have "
              "MPO-12/APC ends.", 3.2, MUTED)  # fmt: skip
    return page


def checks_page(number: int, of: int) -> Page:
    """The counts at the size of NVIDIA's own tables, beside its figures, and what is open."""
    page = Page("Our counts against NVIDIA's own totals", "Each one-SU count, scaled to the size "
                "NVIDIA's table covers. A difference of 0 means that the sheets reproduce the "
                "published total.", number, of)  # fmt: skip
    xs = (12, 78, 152, 172, 204, 236, 266)
    y = page.table(37, xs, ("Architecture", "What", "SUs", "Our total", "NVIDIA's", "Difference",
                            "Note"))  # fmt: skip
    for slug, arch in architectures().items():
        for t in published_totals(slug):
            gap = f"{t.difference:+,}".replace("-", "−") if t.difference else "0"
            cells = (short(arch).replace("Quantum-X800 ", ""), upper(t.name), str(t.sus),
                     f"{t.counted:,}", f"{t.published:,}", gap, t.note)  # fmt: skip
            for x, cell in zip(xs, cells, strict=True):
                page.text(x, y, cell, 2.9, FLAG if t.difference else INK)
            page.rule(y + 2.9)
            y += 5.8
    y += 4
    page.text(EDGE_MM, y, "What we don't know yet. NVIDIA has confirmed none of these.", 4)
    y += 6
    asked: dict[str, list[str]] = {}
    for slug, arch in architectures().items():
        for question in open_questions(slug):
            asked.setdefault(question, []).append(short(arch).removeprefix("DGX "))
    for question, who in asked.items():
        y = page.block(EDGE_MM, y, f"•  {'; '.join(who)}: {question}.", W_MM - 2 * EDGE_MM, 2.9)
        y += 0.8
    return page


def documents_page(number: int, of: int) -> Page:
    """Each reference architecture's document, version and dates."""
    page = Page("The documents behind these sheets", "NVIDIA's reference architectures, published "
                "on docs.nvidia.com.", number, of)  # fmt: skip
    xs = (12, 150, 235, 275, 315, 365)
    y = page.table(42, xs, ("Reference architecture", "Document", "Published", "Updated", "Read",
                            "Names cables")) + 2  # fmt: skip
    for arch in architectures().values():
        doc = " ".join(filter(None, (arch.document, arch.version)))
        cells = (arch.name, doc or "No number or version given", arch.published or "Not given",
                 arch.updated or "Not given", arch.source.rpartition("read ")[2][:10],
                 "Yes" if arch.names_parts else "No")  # fmt: skip
        for x, cell in zip(xs, cells, strict=True):
            page.text(x, y, cell, 3.3, FLAG if cell.startswith(("No", "Not")) else INK)
        page.rule(y + 4.5)
        y += 11
    page.text(EDGE_MM, y + 2, "NVIDIA revises these documents in place. Check for a later version "
              "before you use a count.", 3.2, MUTED)  # fmt: skip
    return page


def pages() -> list[Drawing]:
    """Every sheet, in order."""
    archs = list(architectures().values())
    of = len(archs) + 4
    out = [overview(1, of)]
    out += [architecture_page(a, i, of) for i, a in enumerate(archs, 2)]
    out += [lengths_page(of - 2, of), checks_page(of - 1, of), documents_page(of, of)]
    return [p.d for p in out]


def pdf(drawings: list[Drawing] | None = None) -> bytes:
    """The set as one PDF. Needs ``ictdesign[pdf]``."""
    return pdf_pages(drawings or pages(), TITLE, invariant=True, author=CREDIT, outline=True,
                     subject=f"{notice(YEAR)} ({LICENSE_URL})")  # fmt: skip


def svg(d: Drawing) -> bytes:
    """A sheet as an SVG, with its credit and license in the metadata."""
    return svg_file(d, metadata={
        "title": d.title, "creator": CREDIT, "publisher": CREDIT, "date": YEAR,
        "rights": notice(YEAR), "license": LICENSE_URL,
    })  # fmt: skip


def images() -> dict[str, bytes]:
    """The two sheets that the docs show: the overview, and the DGX B200's."""
    drawings = pages()
    b200 = 1 + list(architectures()).index("dgx-b200")
    return {"nvidia-su-cables-overview.svg": svg(drawings[0]),
            "nvidia-su-cables-b200.svg": svg(drawings[b200])}  # fmt: skip


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    drawings = pages()
    for i, d in enumerate(drawings, 1):
        (out / f"nvidia-su-cables-{i:02d}.svg").write_bytes(svg(d))
    (out / "nvidia-su-cables.pdf").write_bytes(pdf(drawings))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "out"))
