# Ladder

Two rails and rungs between them. Ladder is the default: the Cable Tray Institute puts it at about three in four
installations. It carries the most, spans the farthest, costs the least for its strength, and lets heat, dust
and water through.

```python
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

# One short length of 18 in ladder, 2.6 m up
room = Layout(Floor("Ladder", rect(0, 0, 2800, 1200), ceiling_mm=3200))
room.pathways.append(
    Pathway("T-1", ((200, 600), (2600, 600)), product="generic:ladder-18x4", elevation_mm=2600)
)
# A 3D view, without the room itself or labels
model = ifc_model(room, detail="fine")
model.spaces = []
d = model_view(model, azimuth_deg=30, elevation_deg=35, labels=False)
```

<!-- output: d as ladder.svg -->
![A length of ladder tray, 18 in wide, on a hung strut, with rungs a foot apart](images/ladder.svg)

## Use it for

- **Backbones and equipment rooms**, where hundreds of cables run together and more come every year.
- **Data halls**, over the racks, with waterfalls to each cabinet.
- **Power cables**, which need the air. Large, stiff ones span the rungs without sagging.
- **Long spans**, where the structure to hang from is far apart.
- **Risers**, where cables are tied to the rungs.

## Choose the rung spacing by the smallest cable

Rungs far apart cost less and suit stiff cables. Small, flexible cables droop between them, and the pressure
sits where they cross each rung.

| Cables | Rungs |
| --- | --- |
| Small data and control cables | 6 in (152 mm), or a ventilated or solid bottom |
| Mixed, and medium power cables | 9 in (229 mm) |
| Large power cables | 12 in (305 mm), up to 18 in (457 mm) for the largest |

At 6 in the ladder is close to a ventilated trough. Beside power cables from 1/0 to 4/0 AWG laid singly, the
NEC limits rungs to 9 in.

## Watch for

- **Fiber.** Bare fiber cables should not cross open rungs under a load of copper. Give them a duct, a divided
  lane with a flat bottom, or a tray of their own.
- **Turns.** A made fitting has a radius, commonly 12, 24 or 36 in. Take one no smaller than the bend radius
  of the largest cable.
- **What is under it.** Everything dropped in a ladder falls through it. Over an occupied space or open
  equipment, use a trough.

---

Sources: Cable Tray Institute, Technical Bulletin 4,
[*Cable Tray Type Selection*](https://www.cablejoints.co.uk/upload/Cable_Tray_Type_Selection.pdf); Eaton, *B-Line
series Cable Tray Systems* (CA302006EN), pp. C-20, C-23 and C-25. The advice on fiber is this guide's own.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
