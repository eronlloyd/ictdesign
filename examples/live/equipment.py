"""Equipment drawn for live pages: a generic four-port module whose ports change state.

    python examples/live/equipment.py [folder]   # writes port-states.svg and .css there

Generic, original artwork: no vendor's faceplate. The library draws each state and writes it
as data; a web app decides which state each port is in (see the how-to guide "Draw equipment
for a live page").
"""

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


def drawings() -> dict[str, Drawing]:
    return {"port-states.svg": drawing()}


if __name__ == "__main__":
    import sys

    from ictdesign.draw import svg_file, to_svg

    here = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    here.mkdir(parents=True, exist_ok=True)
    d = drawing()
    (here / "port-states.svg").write_bytes(svg_file(d))
    (here / "port-states.css").write_text(state_css(d) + "\n")
    print(len(to_svg(d, classes=True)), "bytes of SVG; port-states.css for the page")
