# Supports and working room

## Supports

Put supports no farther apart than the tray's rating, and no farther apart than one length of tray. Beyond that:

- **One splice between supports, near a quarter of the span.** Never in the middle, and never over a support.
- **Close to turns.** Support both sides of every fitting, within 2 ft (0.6 m) for a basket, with one under the
  middle of a wide sweep.
- **Rods clear of the cables.** The library runs each strut 5 in (127 mm) past the tray on both sides, so cables
  can be laid in and the rods never touch them.
- **Close to every change**: fittings, risers, expansion splices and free ends.
- **Load for the full tray.** Hanging rods, anchors and the structure all carry its rated load.
  [Hang trays on trapezes](../../../../howto/pathway-assemblies.md) checks each one, and
  [weight limits](strength.md) works out how far apart they may be.

## When there is no room for a trapeze

A trapeze takes two rods and closes both sides of the tray. Two others leave a side open:

- **A wall arm**, for a tray that runs along a wall.
- **A center hanger**, one rod through the middle of the tray with a short strut under it. Cable can be laid in from both sides.

What an arm holds depends on its length, so on the width of the tray:

```pycon
>>> from ictdesign.pathways.tray_supports import choose, spacing_m
>>> # The bracket that suits each width of tray
>>> for width_mm in (300, 600, 900):
...     print(width_mm, "mm:", choose("wall", width_mm, load_kg=200).name)
300 mm: Wall arm, single strut
600 mm: Wall arm, double strut
900 mm: Wall arm, double strut
>>> # How far apart each support may stand, for 75 kg/m
>>> for slug in ("wall-arm-heavy", "wall-arm-braced", "center-hanger"):
...     print(slug, round(spacing_m(slug, 600, kg_per_m=75), 1), "m")
wall-arm-heavy 4.0 m
wall-arm-braced 9.7 m
center-hanger 3.7 m
```

The second list is how far apart each may be under a 600 mm tray of 75 kg/m. The tray's own span is often shorter, and the
shorter one wins. Both kinds in one room:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.tray_supports import check
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # One tray on wall brackets, and one hung from its center
>>> room = Layout(Floor("TR", rect(0, 0, 5000, 3600), ceiling_mm=3300))
>>> room.floor.keepouts.append(Keepout("Wall", rect(0, -150, 5000, 150), "wall", 1900, 3300))
>>> for name, y, width_mm, size, held_by in (
...     ("T-1", 230, 304.8, "12x4", "wall-arm-braced"),
...     ("T-2", 1800, 609.6, "24x4", "center-hanger"),
... ):
...     line = ((400, y), (4600, y))
...     room.pathways.append(
...         Pathway(name, line, width_mm, 2500, product=f"generic:ladder-{size}", held_by=held_by)
...     )
>>> check(room)
[]
>>> model = ifc_model(room, detail="fine")
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=35, elevation_deg=20, labels=False)
```

<!-- output: view as wall-arm-center-hanger.svg -->
![A wide ladder on center hangers, one rod through its middle at each, and a narrow one on braced wall arms](images/wall-arm-center-hanger.svg)

**Watch for:** a center hanger loaded on one side only. Its maker allows at most 60 % of the load on either side of the rod, so
lay the cables evenly. [Hold trays from a wall or one rod](../../../../howto/tray-supports.md) has the parts and the checks.

What the rods hang from is the next question: [what holds it all up](../ceilings.md).

## Room to work

Leave about 12 in (300 mm) above a tray and one side free. Tray stacked two high needs that room between the
tiers.

## Power beside telecom

Keep them in trays of their own. Where they share one, put a solid **divider** between them along its whole
length. Which goes above, and which goes over the front of a row, is the design's choice. The library starts
with power below telecom and at the rear of the cabinets, and takes any other place you give it:
see [bring power, coolant and data to every cabinet](../../../../howto/services-over-a-row.md).

---

Sources: Eaton, *B-Line series Cable Tray Systems* (CA302006EN), pp. C-12, C-13, C-22 and H-13; Legrand, *Cablofil*
installation guide; [*Cable Tray
Manual*](https://hallaweb.jlab.org/tech/Detectors/public_html/manuals/data_sheets-manuals/A-C/C/cooper-bussman/CTManual.pdf),
Cooper B-Line; [`data/support_rules.toml`](../../../../reference/data/support_rules.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
