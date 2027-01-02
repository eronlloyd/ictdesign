# Solid and ventilated trough

A trough has a sheet for a bottom. **Solid** has no openings and is chosen to protect the cables or to shield
them. **Ventilated** has slots, and is chosen to hold small cables flat without keeping their heat.

```python
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

room = Layout(Floor("Trough", rect(0, 0, 2800, 2000), ceiling_mm=3200))
# A ventilated trough and a solid one, side by side
for name, y, carrier in (("T-3", 500, "ventilated"), ("T-4", 1400, "solid")):
    room.pathways.append(
        Pathway(
            name,
            ((200, y), (2600, y)),
            width_mm=304.8,
            depth_mm=101.6,
            carrier=carrier,
            elevation_mm=2600,
        )
    )
# A 3D view, without the room itself or labels
model = ifc_model(room, detail="fine")
model.spaces = []
d = model_view(model, azimuth_deg=30, elevation_deg=35, labels=False)
```

<!-- output: d as trough.svg -->
![A ventilated trough with slots across its bottom behind a solid trough, both 12 in wide on hung struts](images/trough.svg)

## Use solid for

- **Interference.** A solid steel tray with a solid steel cover, continuous and bonded, shields what is in it.
  Use it for sensitive control and instrument cables past motors, drives and radio transmitters. An open
  tray or a loose cover doesn't do this, and aluminum does little at power frequencies.
- **Dirt, drips and sparks from above**, with a cover.
- **Occupied spaces**, where nothing may fall out.
- **Some air-handling spaces.** The NEC has allowed solid metal tray with solid metal covers in spaces used for
  environmental air (300.22(C)), where open tray needs plenum-rated cables. Confirm it in the edition your
  project follows.

## Use ventilated for

- **Small data and control cables** on a visible run, where they would droop between rungs.
- **Mixed cables** of many sizes, with rails for a long span under them.

## Watch for

- **Water.** Condensation has nowhere to go in a solid tray. If it isn't there for shielding, drill 1/4 in drain
  holes about every 3 ft (1 m). Drain holes and shielding work against each other.
- **Heat.** Power cables under a cover carry less current. So do power over Ethernet bundles.
- **Fill.** The limit for data and control cables is 40 % and not 50 %.
- **Hazardous areas.** Solid tray is not allowed in some of them.
- **Getting out.** Every drop needs a made hole with an edge guard, or goes over the side.

## Channel, solid or ventilated

A **channel** is a narrow trough of one piece, 3 to 6 in wide, for a few cables to one machine or cabinet. The library
has it both ways, as `generic:channel-4x2` and `generic:channel-4x2-ventilated`. Both fill and carry the same, by the
library's rules; the openings drain it and let heat out.

## Solid tray or conduit?

For a few shielded or protected cables, conduit is often cheaper. Solid tray wins when there are many, or when
they will change.

---

Sources: Cable Tray Institute, Technical Bulletin 4,
[*Cable Tray Type Selection*](https://www.cablejoints.co.uk/upload/Cable_Tray_Type_Selection.pdf); Eaton, *B-Line
series Cable Tray Systems* (CA302006EN), pp. C-18 and C-25; [*Cable Tray
Manual*](https://hallaweb.jlab.org/tech/Detectors/public_html/manuals/data_sheets-manuals/A-C/C/cooper-bussman/CTManual.pdf),
Cooper B-Line. The comparison with conduit is this guide's own.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
