"""The figures and the drawing behind the design guide *Designing an animation*: the parts of an
animation on a line of time, and the equipment room with a new link that every page starts from.

    python examples/guides/animation.py [out_dir]

Writes ``anatomy.svg``, with its credit, notice and license in the file's metadata, and
``new-link.json``, the drawing that the page *The drawing it ends on* makes step by step and offers
to download, and ``link-racks.ict``, the design that the pages on the workbench start from. The
guide's other images are drawn by its own code blocks (``scripts/docs_outputs.py``), but for the
pictures of the workbench (``wb-*.png``), which were taken from it on 2027-01-02.
"""

import sys
from dataclasses import replace
from pathlib import Path

from ictdesign import package
from ictdesign.design import from_text
from ictdesign.draw import MUTED, Circle, Drawing, Line, Meta, Rect, Style, Text, svg_file
from ictdesign.draw.store import Revision, dumps
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, notice
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
from ictdesign.spaces.floor_plan import floor_plan
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.routes import route

RACKS = """\
cross-connect New link
rack A2, generic-wall-cabinet-12u
U11 SW-A2, switch-48-1u
U8 FP-A2, fiber-enclosure-1u
rack B2, generic-wall-cabinet-12u
U11 SW-B2, switch-48-1u
U8 FP-B2, fiber-enclosure-1u
SW-A2 uplink1 to FP-A2 1-2, lc-lc-duplex-om4-2m
FP-A2 11-12 to FP-B2 11-12, 2 × LC/UPC → 2 × LC/UPC, OM4, 10 m
FP-B2 1-2 to SW-B2 uplink1, lc-lc-duplex-om4-2m
"""  # as on the page "The Animation page"
YEAR = "2027"  # when the guide was written
INK, PAPER = "#1f2933", "#f4f3ef"
PART, CALLOUT, WORDS = "#1b64be", "#c2410c", "#4a5b6d"


def scene() -> Drawing:
    """The equipment room with its new link, as the guide's page on the drawing makes it."""
    door = Keepout("Door", rect(600, 5900, 900, 100), "door", hinge="west", opens="north")
    room = Layout(Floor("Equipment room", rect(0, 0, 9600, 6000), keepouts=[door]))
    cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
    for row, x_mm, y_mm in (("A", 1200, 1200), ("B", 6600, 3600)):
        for n in range(3):
            room.place(cabinet, x_mm + 600 * n, y_mm, facility_id=f"{row}{n + 1}")
    tray = ((600, 1480), (7750, 1480), (7750, 5400))
    room.pathways.append(Pathway("Tray", tray, 300, 2700))
    plan = floor_plan(room, routes=[route(room, room.racks[1], room.racks[4])])
    extra = ("notes", "spaces/dimensions")
    kept = [item for item in plan.items if plan.layer_of(item) not in extra]
    cable_id = Meta("cable", "cable")
    kept = [replace(i, meta=cable_id) if getattr(i, "style", "") == "route-0" else i for i in kept]
    names = [
        Text(r.x_mm + 300, r.y_mm + 725, r.facility_id, 230, color="#ffffff", layer="notes",
             meta=Meta(f"name:{r.facility_id}"))
        for r in room.racks
    ]  # fmt: skip
    lights = [
        Circle(r.x_mm + 300, r.y_mm + 950, 75, style="led", layer="notes",
               meta=Meta(f"light:{r.facility_id}"))
        for r in (room.racks[1], room.racks[4])
    ]  # fmt: skip
    looks = {
        "led": Style(fill="#c9c7bf", stroke="#ffffff", width=24),
        "led:up": Style(fill="#35c759"),
    }
    view = (-300, -300, 10200, 6660)
    words = Text(9600, 6270, notice(YEAR), 150, color="#52514e", anchor="end", layer="notes")
    return replace(
        plan,
        title="A new link, from A2 to B2",
        view=view,
        styles=plan.styles | looks,
        items=[Rect(*view, fill="#ffffff"), *kept, *names, *lights, words],
    )


def anatomy() -> Drawing:
    """An animation's steps as bars on a line of time, with a moment marked across them."""
    left, top, per_s, row = 34.0, 16.0, 12.0, 9.0
    end_s, hold_s = 9.0, 2.0
    bars = (  # what, when, for how long, its words, its color
        ("Tray", 0.0, end_s + hold_s, "there all the time", "#aebccb"),
        ("Arrow", 1.0, 2.5, "point_at", CALLOUT),
        ("Cable", 3.5, 2.5, "draw_in", PART),
        ("Lights", 6.0, 1.5, "set_state", PART),
        ("Caption", 6.0, 3.0, "caption", WORDS),
    )
    foot = top + row * len(bars)

    def x(t_s: float) -> float:
        return left + per_s * t_s

    d = Drawing(view=(0, 0, 180, 86), title="The parts of an animation")
    d.add(Rect(*d.view, fill="#ffffff"))
    d.add(Rect(x(end_s), top - 2, per_s * hold_s, foot - top + 4, fill=PAPER, stroke="none"))
    for n, (name, start_s, for_s, words, color) in enumerate(bars):
        y = top + n * row
        middle_s = 2.25 if name == "Tray" else start_s + for_s / 2
        inside = "#ffffff" if color != "#aebccb" else INK
        d.add(Text(left - 3, y + 3.2, name, 3.4, color=INK, anchor="end"),
              Rect(x(start_s), y, per_s * for_s, 6.4, rx=1, fill=color, stroke="none"),
              Text(x(middle_s), y + 3.2, words, 3, color=inside))  # fmt: skip
    d.add(Line(left, foot + 2, x(end_s + hold_s), foot + 2, stroke=INK, width=0.4))
    for t_s in range(int(end_s + hold_s) + 1):
        d.add(Line(x(t_s), foot + 2, x(t_s), foot + 3.5, stroke=INK, width=0.4),
              Text(x(t_s), foot + 6.5, f"{t_s} s", 2.8, color=MUTED))  # fmt: skip
    moment_s = 5.5
    d.add(Line(x(moment_s), top - 4, x(moment_s), foot + 2, stroke=CALLOUT, width=0.5, dash="2 1"),
          Text(x(moment_s), top - 6, "A moment: the cable is partly drawn", 3, color=CALLOUT),
          Text(x(end_s + hold_s / 2), top - 6, "The hold", 3, color=INK),
          Text(x(2.25), foot + 15, "A step: some parts, a start and a length", 3, color=INK),
          Line(x(1), foot + 11, x(3.5), foot + 11, stroke=INK, width=0.4, arrow="both"),
          Text(2, 84, notice(YEAR), 2.4, color=MUTED, anchor="start"))  # fmt: skip
    return d


def files() -> dict[str, bytes]:
    """The guide's explanatory figure as an SVG file, with its metadata."""
    d = anatomy()
    return {"anatomy.svg": svg_file(d, metadata={
        "title": d.title, "creator": CREDIT, "publisher": CREDIT, "date": YEAR,
        "rights": notice(YEAR), "license": LICENSE_URL,
    })}  # fmt: skip


def downloads() -> dict[str, bytes]:
    """The drawing that the guide's pages start from, as a stored revision, and the design that its
    pages on the workbench open there. (``link-racks-animated.ict`` was saved by the workbench.)"""
    revision = Revision("A", issued="2027-01-02", note="A new link, from A2 to B2")
    return {
        "new-link.json": (dumps(scene(), revision, indent=1) + "\n").encode(),
        "link-racks.ict": package.dumps(package.package("New link", from_text(RACKS))),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, data in {**files(), **downloads()}.items():
        (out / name).write_bytes(data)
        print(f"Wrote {out / name}")
