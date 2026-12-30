# Every part of a conduit run

Conduit has fewer parts than tray, and they come in the size of the pipe. This page draws the ones the library places, and
says what each is for.

## Bends and lengths

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.components import product
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A conduit by its size: 53 is metric size 53, or 2 in
>>> def conduit(name, points, kind="emt-53", z=2700):
...     od_mm = product(f"conduit:{kind}").outer_mm
...     return Pathway(name, points, od_mm, z, product=f"conduit:{kind}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=30):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> # One of each part, set out on a shelf
>>> shelf = Layout(Floor("Parts", rect(0, 0, 10000, 9000), ceiling_mm=4300))
>>> shelf.pathways += [
...     conduit("Straight", ((400, 700), (4400, 700))),
...     conduit("45", ((6000, 700), (7600, 700), (9000, 2100))),
...     conduit("90", ((400, 2200), (2400, 2200), (2400, 4200))),
...     conduit("Up 45", ((4400, 3600), (6600, 3600))),
...     conduit("Up 45 high", ((6600, 3600), (9400, 3600)), z=3300),
...     conduit("Up 90", ((4400, 6400), (6600, 6400))),
...     conduit("Up 90 high", ((6600, 6400), (9400, 6400)), z=3700),
... ]
>>> from dataclasses import replace
>>> # Climb at 45 degrees; without this a riser goes straight up
>>> shelf.pathways[3] = replace(shelf.pathways[3], climb_deg=45)
>>> view = look(shelf, 20, 40)
```

<!-- output: view as bends.svg -->
![A straight conduit with its coupling, 45 and 90 degree elbows in plan, and two conduits that climb, at 45 degrees and straight up](images/bends.svg)

| Part | What it is for |
| --- | --- |
| **Straight length** | 10 ft (3 m) as sold |
| **Coupling** | Joins two lengths, or a length and an elbow. Set screw indoors, compression where it is damp |
| **Elbow**, 90, 45 or 30 degrees | Turns in any plane: the same elbow goes around a corner or up a wall |
| **Field bend** | Any angle, made with a bender, in the smaller sizes. It needs the same radius as an elbow |

## Boxes and ends

```pycon
>>> from ictdesign.pathways.drops import PullBox
>>> # A box on a straight run, and one where a branch leaves
>>> boxes = Layout(Floor("Boxes", rect(0, 0, 7000, 4000), ceiling_mm=3600))
>>> boxes.pathways += [
...     conduit("C-1", ((400, 1200), (6600, 1200))),
...     conduit("C-2", ((4600, 1200), (4600, 3600))),
... ]
>>> # A pull box has a name, a place (x, y) and the conduit it is in
>>> boxes.pathway_items += [PullBox("PB-1", 2000, 1200, "C-1"), PullBox("PB-2", 4600, 1200, "C-1")]
>>> view = look(boxes)
```

<!-- output: view as boxes.svg -->
![A conduit through a pull box, and a second box where another conduit leaves](images/boxes.svg)

| Part | What it is for |
| --- | --- |
| **Pull box** | Ends one pull and starts the next. Also where conduits [branch](branches.md) |
| **Box connector** | Fixes the conduit to the box |
| **Bushing** | Covers the cut edge at every end, so it can't strip a cable |
| **Conduit body** (LB, C, T) | A small fitting with a cover. Made for wire: too tight for most telecom cable |
| **Expansion fitting** | Lets a long run [move with heat](supports.md#let-it-move) |
| **Bonding bushing or clamp** | Joins the pipe to the bonding conductor |
| **Seal or duct plug** | Keeps out water, gas and animals |

## What holds it

```pycon
>>> from ictdesign.pathways.arrays import conduit_array
>>> held = Layout(Floor("Held", rect(0, 0, 3000, 2400), ceiling_mm=3500))
>>> # Two rows of four, copied from one conduit
>>> held.pathways += conduit_array(conduit("C", ((300, 700), (2700, 700))), columns=4, rows=2)
>>> view = look(held, 65, 15)
```

<!-- output: view as held.svg -->
![Eight conduits in two rows, each row clamped to its own strut on one pair of rods](images/held.svg)

| Part | What it is for |
| --- | --- |
| **Strut clamp** | Two halves with a bolt, that grip the pipe in the channel. The usual way |
| **Cushioned clamp** | The same with a liner, where pipes shake or metals differ |
| **Hanger** | One pipe on one rod |
| **Strap** | One pipe against a wall or a slab |
| **Trapeze** | [One pair of rods, a strut for each row](supports.md) |

[`supports_for`](../../../../reference/pathways/conduit_supports.md) lists the clamps on file for a size, with their ratings.

## Count what is on the shelf

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # Pick the conduit parts and boxes out of the bill of materials
>>> for quantity, unit, part, name, level in bom(boxes):
...     if "conduit:" in part or "box" in part:
...         print(f"{quantity:g} {unit} {name}")
4 each Straight section, conduit:emt-53
2 each Pull box, 16 x 16 in
7 each Conduit strut clamp, conduit:emt-53
8 each EMT box connector, conduit:emt-53
8 each Insulating conduit bushing, conduit:emt-53
```

---

Sources: [`data/conduit_fittings.toml`](../../../../reference/data/conduit_fittings.md) and [`data/conduit_supports.toml`](../../../../reference/data/conduit_supports.md), with the source of each figure.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
