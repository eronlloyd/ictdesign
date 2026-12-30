# Waterfalls, drop-outs and cable bridges

Cables are hurt where they enter and leave a tray. This chapter covers the pieces that protect them there, and the
bridge that keeps two busy flows apart.

## Waterfalls

A waterfall is a curved lip on the tray's side, its end or its bottom. It turns an edge into a radius. Use one wherever
cables leave without a fitting. Over a cabinet, the lip has to meet the cabinet's front, or the cables bend twice.

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.components import check_waterfalls, components
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> room = Layout(Floor("Row A", rect(0, 0, 4600, 3000), ceiling_mm=3300))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> # Four cabinets in a row, side by side
>>> for n in range(4):
...     _ = room.place(Rack(cabinet, name=f"A{n + 1}"), 1100 + n * 600, 1200)
>>> def tray(y):
...     return Pathway(
...         "Row A",
...         ((300, y), (4300, y)),
...         304.8,
...         2350,
...         product="generic:basket-12x4",
...         finish="aluminum",
...     )
>>> # The tray over the front of the cabinets, then over the back
>>> for y in (1500, 2018):
...     room.pathways = [tray(y)]
...     print(y, [problem.kind for problem in check_waterfalls(room)])
1500 ['waterfall-front', 'waterfall-front', 'waterfall-front', 'waterfall-front']
2018 []
>>> # One waterfall for each cabinet
>>> sum(part.kind == "waterfall" for part in components(room))
4
>>> view = look(room, 25, 14)
```

<!-- output: view as waterfalls.svg -->
![A basket over the front of four cabinets with a waterfall down into each](images/waterfalls.svg)

| Drop-out | Where | Use for |
| --- | --- | --- |
| Side | Over the rail or the wires | Cabinets under the tray's edge |
| End | The last length of tray | A run that ends over a rack or a wall |
| Bottom | Through the floor of the tray (`fitted=("bottom-drop-out",)`) | Cabinets straight below, one bundle each |
| Center | A slot in the middle | Trays hung from the center |

Choose the radius from the cable, as for a bend. A lip of 4 in (100 mm) is what the library draws.

## Cable bridges

A cable bridge is a plate over a cross, at the top of the tray's sides. One flow passes under it with the tray's full
depth, and the other goes over. It is optional. Add one where two busy flows cross, and nowhere else.
[`propose`](../../../../howto/cable-bridges.md) measures the crossing and says whether one is worth it:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.bridge_views import drawing
>>> from ictdesign.pathways.bridges import Cross, Flow, propose
>>> # A bundle of 3 mm cords
>>> def cords(count):
...     return CableLine.custom(3.0, count, label="MPO cord", min_bend_radius_mm=30)
>>> cross = Cross("Row 3", row_width_mm=610, backbone_width_mm=762, depth_mm=152.4, radius_mm=305)
>>> # Two busy flows across each other
>>> busy = [
...     Flow("Row cords", cords(2400), "west", "east"),
...     Flow("Backbone cords", cords(3600), "north", "south"),
... ]
>>> found = propose(cross, busy)
>>> print(found.reason)
Two flows cross in Row 3 and fill its middle 40.2%: from 25% a bridge is worth a look.
>>> # Do the plate and both flows fit?
>>> found.works
True
>>> # With little cable, no bridge is proposed
>>> quiet = [Flow("Row", cords(300), "west", "east"), Flow("Backbone", cords(300), "north", "south")]
>>> propose(cross, quiet) is None
True
>>> bridge = drawing(found.bridge)
```

<!-- output: bridge as bridge.svg -->
![A cable bridge over a cross in plan and in two sections, one flow under the plate and one over it](images/bridge.svg)

Three things make a bridge work:

- **Cables climb in a long S-curve** onto the plate, never over a square edge.
- **Cables that turn on top** go round spools as wide as their bend radius.
- **The flow on top has no tray sides.** Keep it low, or give the plate sides of its own.

## Watch for

- **Loose waterfalls.** They clip on, and the weight of cables pulls them off. Screw or tie them.
- **Too many cables over one lip.** The ones at the bottom are crushed against it.
- **Drop-outs at a splice or a support.** Neither leaves room for them.

---

Sources: Legrand, *Cablofil* accessory sheets CABCS0710 and CABCS0709 for bridge kits;
[`pathways.bridges`](../../../../reference/pathways/bridges.md);
[`data/tray_fittings.toml`](../../../../reference/data/tray_fittings.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
