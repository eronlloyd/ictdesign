"""The small synthetic telecom room the IFC tests write, read back and validate: three
cabinets under a runway with a tee, a power conduit, a column, panels, switches, a fiber
enclosure and a server, and copper cords and a fiber trunk between them. buildingSMART's
validation rules and IFC Lite pass the files it gives (#354)."""

import importlib.util

import pytest

from ictdesign.cabling.connections import Plant
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
from ictdesign.spaces.rackbuild import parse
from ictdesign.spaces.racks import Device, DeviceType, PortTemplate, Role

HAS_IFC = importlib.util.find_spec("ifcopenshell") is not None
needs_ifc = pytest.mark.skipif(not HAS_IFC, reason="needs ifcopenshell")


def room() -> tuple[Layout, Plant]:
    """A telecom room: three cabinets under a runway with a tee, a power conduit, a column,
    panels, switches and a fiber enclosure, and copper cords and a fiber trunk between them."""
    lay = Layout(Floor("TR 1.01", rect(0, 0, 6000, 4500), ceiling_mm=3200, code="1TR",
                       keepouts=[Keepout("Column C3", rect(5500, 0, 500, 500), "column")]),
                 name="Telecom room")  # fmt: skip
    tr = Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4500))
    lay.spaces.append(tr)
    sw = DeviceType("Switch, 48-port, 1U", 1, depth_mm=450, role=Role("network", "Network"),
                    slug="switch-48-ports", front_ports=(PortTemplate("8p8c", 48),))  # fmt: skip
    a = parse("rack A01, generic-cabinet-42u-600x1070\nU42 PP-A01-1, patch-panel-24-1u\n"
              "U41 CM-A01-1, cable-manager-1u\nU40 PP-A01-2, patch-panel-24-1u")  # fmt: skip
    b = parse("rack A02, generic-cabinet-42u-600x1070\nU41 CM-A02-1, cable-manager-1u")
    b.devices += [Device(sw, 42, name="SW-A02-1"), Device(sw, 40, name="SW-A02-2")]
    c = parse("rack A03, generic-cabinet-42u-600x1070\nU42 FE-A03-1, fiber-enclosure-1u\n"
              "U20 SRV-A03-1, server-2u")  # fmt: skip
    lay.row([a, b, c], (1500, 1500), facing="south", space=tr)
    lay.pathways += [
        Pathway("Runway A", ((800, 2035), (5200, 2035)), product="generic:runway-12",
                elevation_mm=2450),
        Pathway("Runway B", ((3000, 2035), (3000, 4200)), product="generic:runway-12",
                elevation_mm=2450),
        Pathway("Feed", ((200, 300), (200, 4200)), product="conduit:emt-27", elevation_mm=2900,
                service="power"),
    ]  # fmt: skip
    plant = Plant.from_racks([p.rack for p in lay.racks])
    for i in range(1, 7):
        plant.connect([("PP-A01-1", "front", str(i))], [("SW-A02-1", "front", str(i))],
                      type="cat6a", label=f"PC-{i:02d}")  # fmt: skip
    plant.connect([("PP-A01-2", "front", "1")], [("PP-A01-1", "front", "24")], type="cat6a",
                  label="PC-LOCAL")  # fmt: skip
    plant.connect([("FE-A03-1", "rear", "MPO 1")], [("PP-A01-2", "rear", "1")], type="mmf-om4",
                  label="TRUNK-1")  # fmt: skip
    return lay, plant
