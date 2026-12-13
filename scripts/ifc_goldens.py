"""Write the IFC golden files the tests compare the writer with (#354, step 7).

Each golden is a small pathway layout written in one schema: a cable runway with a tee and
its trapeze supports, a run on J-hooks, a power conduit, a column, and two cords through the
runway between two-port panels in two cabinets, so every pathway element and its
``ICT_PathwayFill`` is in the file. The comparison leaves out the versions in the header (the
library's and IfcOpenShell's), so a release does not change them; any other change to a file
is reviewed like code.

    python scripts/ifc_goldens.py           # write tests/data/ifc/*.ifc
    python scripts/ifc_goldens.py --check   # exit 1 if a golden differs from the writer
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "tests" / "data" / "ifc"
ISSUED = "2026-12-13"
SCHEMAS = {"pathways-ifc4x3.ifc": "IFC4X3_ADD2", "pathways-ifc4.ifc": "IFC4"}
_VERSIONS = re.compile(r"(ictdesign\.dev|IfcOpenShell) v?[0-9][^',)]*")


def layout():
    """The golden layout and its plant."""
    from ictdesign.cabling.connections import Plant
    from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
    from ictdesign.spaces.racks import Device, DeviceType, PortTemplate, Rack, rack_type

    lay = Layout(Floor("TR 2.01", rect(0, 0, 5000, 4000), ceiling_mm=3000, code="2TR",
                       elevation_mm=3500.0, level=2,
                       keepouts=[Keepout("Column C1", rect(4600, 0, 400, 400), "column")]),
                 name="Golden pathways")  # fmt: skip
    panel = DeviceType("Patch panel, 2-port", 1, depth_mm=100, slug="panel-2",
                       front_ports=(PortTemplate("8p8c", 2),))  # fmt: skip
    cab = rack_type("generic-cabinet-42u-600x1070")
    lay.row([Rack(cab, [Device(panel, 42, name=f"PP-R{i}")], name=f"R{i}") for i in (1, 2)],
            (1200, 1200), facing="south")  # fmt: skip
    lay.pathways += [
        Pathway("Runway", ((600, 1735), (3600, 1735)), product="generic:runway-12",
                elevation_mm=2400),
        Pathway("Branch", ((2400, 1735), (2400, 3600)), product="generic:runway-12",
                elevation_mm=2400),
        Pathway("Hooks", ((600, 3400), (3000, 3400)), carrier="jhook", width_mm=100,
                depth_mm=100, elevation_mm=2600),
        Pathway("Feed", ((300, 200), (300, 3600)), product="conduit:emt-27",
                elevation_mm=2700, service="power"),
    ]  # fmt: skip
    plant = Plant.from_racks([p.rack for p in lay.racks])
    for i in (1, 2):
        plant.connect([("PP-R1", "front", str(i))], [("PP-R2", "front", str(i))],
                      type="cat6a", label=f"PC-{i}")  # fmt: skip
    return lay, plant


def text(schema: str) -> str:
    """The golden layout as IFC text in ``schema``."""
    from ictdesign.ifc.write import to_ifc

    return to_ifc(*layout(), issued=ISSUED, schema=schema).to_string()


def masked(ifc: str) -> str:
    """The text with the versions in its header left out."""
    head, sep, data = ifc.partition("DATA;")
    return _VERSIONS.sub(r"\1 <version>", head) + sep + data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if a golden is out of date")
    args = ap.parse_args(argv)
    stale = 0
    for name, schema in SCHEMAS.items():
        path = FOLDER / name
        now = text(schema)
        if args.check:
            old = path.read_text(encoding="utf-8") if path.exists() else ""
            if masked(old) != masked(now):
                print(f"{path.relative_to(ROOT)}: out of date")
                stale += 1
        else:
            FOLDER.mkdir(parents=True, exist_ok=True)
            path.write_text(now, encoding="utf-8", newline="\n")
            print(f"{path.relative_to(ROOT)}: written")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
