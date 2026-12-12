"""Equipment drawn for live pages: a four-port module whose ports change state, three rack
units patched with cords, and a fiber tester with a screen.

    python examples/live/equipment.py [folder]   # the drawings, their animations, port-states.css

Generic, original artwork: no vendor's faceplate. The library draws each state and writes it
as data; a web app decides which state each port is in (see the how-to guide "Draw equipment
for a live page").
"""

from dataclasses import replace
from pathlib import Path

from ictdesign.draw import (
    Anchor,
    Circle,
    Component,
    Drawing,
    Group,
    Meta,
    Rect,
    Slot,
    Style,
    Text,
    Use,
    translate,
)
from ictdesign.draw.states import state_css

# The looks of a port's parts, and of each state they can be in.
STYLES = {
    "face": Style(fill="#d9d7cf", stroke="#52514e", width=0.4),
    "cage": Style(fill="#3a3936", stroke="#0b0b0b", width=0.3),
    "cage:empty": Style(fill="#f4f3ef"),
    "module": Style(fill="#b8b6ae", stroke="#52514e", width=0.3),
    "module:empty": Style(visible=False),
    "led": Style(fill="#7a7872", stroke="#52514e", width=0.2),
    "led:up": Style(fill="#2e9e44"),
    "led:activity": Style(fill="#2e9e44", animation="blink"),
    "led:fault": Style(fill="#e8a33d", animation="blink-fast"),
    "label": Style(color="#0b0b0b"),
}

# One port: an SFP cage with a module in it and a link light above. The cage is a slot that
# takes SFP modules, and the module's LC duplex receptacle an anchor a cord plugs into.
PORT = Component("sfp-port", (
    Rect(0, 4, 14, 10, rx=0.6, style="cage"),
    Rect(1.5, 5.5, 11, 7, rx=0.4, style="module"),
    Circle(7, 1.5, 1.1, style="led"),
    Slot("cage", 0, 4, 14, 10, accepts=("sfp", "sfp+", "sfp28")),
    Anchor("lc", 7, 12.5, 270, connector="lc-upc", gender="female"),
), title="SFP port")  # fmt: skip

STATES = {  # port: (state, in words)
    1: ("up", "Link up"),
    2: ("activity", "Link up, traffic"),
    3: ("fault", "Fault"),
    4: ("empty", "No module"),
}


def drawing(states: dict[int, tuple[str, str]] | None = None) -> Drawing:
    """The module with its ports in ``states`` (port number: state and its words)."""
    states = STATES if states is None else states
    d = Drawing(title="Four-port module, ports in their states", styles=dict(STYLES))
    ports = []
    for n in range(1, 5):
        state, label = states.get(n, ("", ""))
        meta = Meta.of(f"port-{n}", "port", state=state, state_label=label)
        ports.append(Use(PORT, translate(8 + 20 * (n - 1), 6), title=f"Port {n}", meta=meta))
        ports.append(Text(15 + 20 * (n - 1), 24, label or f"Port {n}", 2.2, style="label"))
    d.add(Rect(0, 0, 90, 28, rx=1, style="face"), Group(tuple(ports), title="Ports"))
    return d.fit(2)


RACK_STYLES = {
    "panel": Style(fill="#d9d7cf", stroke="#52514e", width=0.5),
    "switch": Style(fill="#3a3936", stroke="#0b0b0b", width=0.5),
    "manager": Style(fill="#2b2a27", stroke="#0b0b0b", width=0.5),
    "finger": Style(fill="#52514e", stroke="#0b0b0b", width=0.3),
    "lc": Style(fill="#1f5fd1", stroke="#0b0b0b", width=0.3),
    "lc-dark": Style(fill="#77766e", stroke="#0b0b0b", width=0.3),
    "cord": Style(stroke="#e8c33d", width=2.0),
    "cord-bad": Style(stroke="#d1402f", width=2.0),
    "label": Style(color="#0b0b0b"),
}
U_MM = 44.45
WIDTH_MM = 482.6


def lc_port(style: str, direction: float) -> Component:
    """A duplex LC adapter seen from the front, with its anchor where the plug goes in."""
    return Component(f"lc-{style}-{direction:g}", (
        Rect(0, 0, 13, 10, rx=0.8, style=style),
        Anchor("lc", 6.5, 10 if direction == 270 else 0, direction, "lc-upc", "female"),
    ))  # fmt: skip


PATCHES = (  # panel port, switch port, catalog part number
    ("pp1-1", "sw1-10", "2LCU-2LCU-OS2-0.5M-B"),
    ("pp1-5", "sw1-7", "2LCU-2LCU-OS2-0.3M-B"),
    ("pp1-12", "sw1-1", "2LCU-2LCU-OS2-0.3M-B"),
)


def patched_rack(patches: tuple = PATCHES) -> tuple[Drawing, list]:
    """Three units of a rack from the front: a patch panel, a switch and a horizontal cable
    manager, with OS2 cords from the catalog dropped into the manager, run along it and up
    into the switch. Of the ``patches`` drawn by default, the last cord is too short for its
    route. Returns the drawing and the cords."""
    from ictdesign.cabling.catalog import from_part_number
    from ictdesign.draw.anchors import find
    from ictdesign.draw.cords import cord
    from ictdesign.optical.media import fiber

    d = Drawing(title="Patch panel, switch and cable manager, patched", styles=dict(RACK_STYLES))
    panel_port, switch_port = lc_port("lc", 270), lc_port("lc-dark", 270)
    panel = [Use(panel_port, translate(40 + 30 * i, 17), meta=Meta.of(f"pp1-{i + 1}", "port"))
             for i in range(12)]  # fmt: skip
    switch = [Use(switch_port, translate(55 + 30 * i, U_MM + 17),
                  meta=Meta.of(f"sw1-{i + 1}", "port")) for i in range(12)]  # fmt: skip
    fingers = [Rect(25 + 37 * i, 2 * U_MM + 6, 6, 32, rx=1, style="finger") for i in range(12)]
    d.add(
        Rect(0, 0, WIDTH_MM, U_MM, style="panel"), *panel,
        Rect(0, U_MM, WIDTH_MM, U_MM, style="switch"), *switch,
        Rect(0, 2 * U_MM, WIDTH_MM, U_MM, style="manager"), *fingers,
    )  # fmt: skip
    bend = fiber("g657a1").min_bend_radius_mm
    run_y = 2.5 * U_MM  # along the middle of the manager
    cords = []
    for a, b, pn in patches:
        pa, pb = find(d, f"{a}:lc"), find(d, f"{b}:lc")
        c = cord(pa, pb, ((pa.x, run_y), (pb.x, run_y)),
                 length_mm=from_part_number(pn).length_m * 1000, bend_radius_mm=bend,
                 title=f"{pn}: {a} to {b}")  # fmt: skip
        cords.append(c)
    for c in cords:
        d.add(replace(c.curve, style="cord" if c.passes else "cord-bad"))
    return d.fit(5), cords


INSTRUMENT_STYLES = {
    "case": Style(fill="#e8a33d", stroke="#52514e", width=0.6),
    "bezel": Style(fill="#2b2a27"),
    "key": Style(fill="#d9d7cf", stroke="#52514e", width=0.3),
    "key:pressed": Style(fill="#7a7872"),
    "key-label": Style(color="#0b0b0b"),
}


def trace_view(range_km: float = 2.0, traced: bool = True) -> Drawing:
    """What the instrument's screen shows: a generic trace of a 1.41 km fiber on a range of
    ``range_km``, falling with distance, a step at a splice and a reflection at the far end,
    and its readings; before a test (``traced=False``), the grid and a prompt."""
    from ictdesign.draw import Polyline
    from ictdesign.draw.screens import screen_text

    d = Drawing(view=(0, 0, 160, 100), styles={
        "grid": Style(stroke="#2b4a2f", width=0.3),
        "trace": Style(stroke="#7ee08a", width=0.8),
        "reading": Style(color="#7ee08a"),
    })  # fmt: skip
    for i in range(1, 8):
        d.add(Polyline(((i * 20, 0), (i * 20, 75)), style="grid"))
    readings = [f"RANGE {range_km:g} km   PULSE 30 ns", "PRESS TEST TO MEASURE"]
    if traced:
        k = 2.0 / range_km  # the screen is 160 wide; on the 2 km range the end is at 141
        pts = [(0.0, 12.0)]
        for x in range(1, 141):
            pts.append((x * k, 14 + 0.25 * x + (4 if x > 70 else 0)))  # fiber loss, a splice
        pts += [(141 * k, 20), (143 * k, 62), (160, 70)]  # the end: a reflection, then noise
        d.add(Polyline(tuple(pts), style="trace"))
        readings[1] = "1550 nm   SPLICE 0.12 dB   END 1.41 km"
    d.add(*screen_text(readings, (4, 78, 152, 20), style="reading"))
    return d


def instrument(pressed: str = "", range_km: float = 2.0, traced: bool = True) -> Drawing:
    """A generic handheld fiber tester: a screen and four keys, one of them ``pressed``."""
    from ictdesign.draw.screens import screen

    d = Drawing(title="A generic fiber tester", styles=dict(INSTRUMENT_STYLES))
    d.add(Rect(0, 0, 120, 110, rx=8, style="case"), Rect(8, 8, 104, 70, rx=2, style="bezel"))
    screen(d, trace_view(range_km, traced), (12, 12, 96, 62), background="#0b0b0b",
           meta=Meta.of("tester-screen", "screen"), title="Screen")  # fmt: skip
    for i, key in enumerate(("Range", "Pulse", "Test", "Save")):
        state = "pressed" if key == pressed else ""
        d.add(Group((Rect(10 + 26 * i, 86, 22, 14, rx=2, style="key"),
                     Text(21 + 26 * i, 93, key, 3.2, style="key-label")),
                    meta=Meta.of(f"key-{key.lower()}", "key", state=state), title=key))  # fmt: skip
    return d.fit(2)


def animations() -> dict[str, bytes]:
    """The same drawings as animated SVG files, each a few frames that loop: ports changing
    state, cords patched one by one, and a test run on the tester. Reduced motion shows one
    still frame."""
    from ictdesign.draw import svg_frames

    port_steps = [{}, {4: ("off", "Seated, no link")}, {4: ("up", "Link up")},
                  {3: ("up", "Link up")}, {2: ("empty", "No module")}]  # fmt: skip
    states, ports = dict(STATES), []
    for step in port_steps:
        states.update(step)
        ports.append(drawing(states))

    good = PATCHES[:2]
    short = (*good, PATCHES[2])
    fixed = (*good, ("pp1-12", "sw1-1", "2LCU-2LCU-OS2-0.5M-B"))
    racks = [patched_rack(p)[0] for p in ((), good[1:], good, short, fixed)]
    tallest = max(racks, key=lambda d: d.view[3]).view  # one view for every frame
    racks = [replace(d, view=tallest) for d in racks]

    tester = [
        instrument(traced=False),
        instrument("Test"),
        instrument(),
        instrument("Range", 5.0),
        instrument(range_km=5.0),
    ]
    return {
        "port-states-live.svg": svg_frames(ports, frame_s=1.6, still=0),
        "patching-live.svg": svg_frames(racks, frame_s=[1.2, 1.4, 1.4, 2.4, 2.8]),
        "tester-live.svg": svg_frames(tester, frame_s=[1.4, 0.4, 2.2, 0.4, 2.2], still=2),
    }


def drawings() -> dict[str, Drawing]:
    return {"port-states.svg": drawing(), "patched-rack.svg": patched_rack()[0],
            "instrument.svg": instrument("Test")}  # fmt: skip


if __name__ == "__main__":
    import sys

    from ictdesign.draw import svg_file

    here = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    here.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (here / name).write_bytes(svg_file(d))
    for name, data in animations().items():
        (here / name).write_bytes(data)
    (here / "port-states.css").write_text(state_css(drawing()) + "\n")
    for c in patched_rack()[1]:
        print(c.curve.title, "-", "; ".join(p.message for p in c.problems) or "fits")
