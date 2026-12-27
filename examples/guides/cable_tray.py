"""The figures that explain an idea in the cable tray guide: the four trays side by side.

    python examples/guides/cable_tray.py [folder]

Everything else in the guide is drawn by the code on its pages.
"""

import sys
from pathlib import Path

from ictdesign.draw import Drawing, Text, svg_file
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view, projection
from ictdesign.refsheets.layout import CREDIT, LICENSE_URL, YEAR, notice
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

VIEW = {"azimuth_deg": 30.0, "elevation_deg": 35.0}
TRAYS = (("ladder", "Ladder"), ("basket", "Basket"), ("ventilated", "Ventilated trough"),
         ("solid", "Solid"))  # fmt: skip


def four_trays() -> Drawing:
    """A length of each tray, 12 in wide and 4 in deep, with its name."""
    room = Layout(Floor("Trays", rect(0, 0, 2600, 4200), ceiling_mm=3200))
    for n, (carrier, _) in enumerate(TRAYS):
        y = 500 + 750 * n
        ends = (300, y), (2100, y)
        room.pathways.append(Pathway(carrier, ends, width_mm=304.8, depth_mm=101.6,
                                     carrier=carrier, elevation_mm=2600))  # fmt: skip
    model = ifc_model(room, detail="fine")
    model.spaces = []
    model.elements = [e for e in model.elements if e.style != "support"]
    d = model_view(model, labels=False, title="Four trays", **VIEW)
    place = projection(VIEW["azimuth_deg"], VIEW["elevation_deg"])
    for n, (_, name) in enumerate(TRAYS):
        x, y, _ = place((2180.0, -(500.0 + 750 * n), 2640.0))
        d.add(Text(x, y, name, 90, anchor="start"))
    return d.fit(60)


def drawings() -> dict[str, Drawing]:
    """Every figure, by its file's name."""
    return {"four-trays.svg": four_trays()}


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
