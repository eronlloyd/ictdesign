# Covers, liners, panels and dividers

An accessory turns one tray into another. A solid bottom makes a ladder nearly a solid tray, and a cover makes a solid
tray a closed one. The code then treats it as what it has become.

## What the library fits

Name them in a pathway's `fitted`, and they follow the tray through its bends and climbs, in the drawing, the model and
the bill of materials:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.components import accessories
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # Every accessory, and the kinds of tray it fits
>>> for slug, row in accessories().items():
...     print(f"{slug}: {row['label']}, on {', '.join(row['carriers'])}")
cover: Cover, solid, on ladder, ventilated, solid, basket, channel, raceway
cover-ventilated: Cover, ventilated, on ladder, ventilated, solid, basket, channel
cover-flanged: Cover, solid, flanged, on ladder, ventilated, solid, channel
solid-bottom: Solid bottom, on ladder, ventilated, basket
side-panels: Solid side panels, on ladder, basket
divider: Divider, on ladder, ventilated, solid, basket, channel, raceway
blind-end: Blind end, on ladder, ventilated, solid, basket, channel, raceway
box-connector: Box connector, on ladder, ventilated, solid, basket, channel
hinged-splice: Hinged splice, on ladder, ventilated, solid
bend-segments: Vertical bend segment, on ladder, ventilated, solid
crossover-bridge: Crossover bridge, on ladder, ventilated, solid, basket
bottom-drop-out: Drop-out through the bottom, on ladder, ventilated, solid, basket
side-exit-2: Side exit, 2 in, on raceway
side-exit-4: Side exit, 4 in, on raceway
side-exit-2-low: Side exit, 2 in, low profile, on raceway
side-exit-12: Side exit, 12 in, on raceway
downspout: Downspout, on raceway
side-downspout-12: Side downspout, 12 in, on raceway
side-downspout-24: Side downspout, 24 in, on raceway
island-tee: Island tee, 12 in, on raceway
trumpet-flare: Trumpet flare, on raceway
end-elbow: Down elbow with a trumpet flare, on raceway
cut-in-tee: Cut-in tee, on raceway
>>> # Five short trays, each fitted with something else
>>> room = Layout(Floor("Room", rect(0, 0, 4000, 6200), ceiling_mm=3500))
>>> for n, (carrier, fitted) in enumerate(
...     (
...         ("solid", ("cover",)),
...         ("basket", ("cover-ventilated",)),
...         ("ladder", ("solid-bottom",)),
...         ("basket", ("solid-bottom", "side-panels")),
...         ("ladder", ("divider",)),
...     )
... ):
...     y = 700 + n * 1150
...     points = ((400, y), (2600, y), (3500, y + 520))
...     product = f"generic:{carrier}-12x4"
...     room.pathways.append(Pathway(f"T-{n + 1}", points, 304.8, 2600, product=product, fitted=fitted))
>>> view = look(room, 25, 40)
```

<!-- output: view as accessories.svg -->
![Five trays with a solid cover, a ventilated cover, a solid bottom, a bottom with side panels, and a divider](images/accessories.svg)

And they are counted:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # What was fitted is in the bill of materials too
>>> for quantity, unit, part, name, level in bom(room):
...     if any(word in name for word in ("Cover", "bottom", "panels", "Divider")):
...         print(f"{quantity:g} {unit} {name}")
2.994 m Cover, solid, generic:solid-12x4
3.076 m Cover, ventilated, generic:basket-12x4
2.994 m Solid bottom, generic:ladder-12x4
3.076 m Solid bottom, generic:basket-12x4
6.152 m Solid side panels, generic:basket-12x4
2.994 m Divider, generic:ladder-12x4
1 each Cover, solid, horizontal bend 30°, generic:solid-12x4
1 each Cover, ventilated, horizontal bend 30°, generic:basket-12x4
1 each Solid bottom, horizontal bend 30°, generic:ladder-12x4
1 each Solid bottom, horizontal bend 30°, generic:basket-12x4
2 each Solid side panels, horizontal bend 30°, generic:basket-12x4
1 each Divider, horizontal bend 30°, generic:ladder-12x4
```

## When to use each

| Accessory | Add it for | What it costs |
| --- | --- | --- |
| Solid cover | Drips, dust, falling objects, sunlight, shielding | Heat stays in; power cables may have to be derated |
| Flanged cover | The same, where its turned-down edges keep it from sliding off sideways | A little width on each side, so leave room for it |
| Ventilated cover | Falling objects where heat must leave | Lets water through |
| Solid bottom or liner | Small cables that sag or are marked by wires | The lower fill limit of a solid tray |
| Side panels | Shielding, or keeping small cables in | Cables can no longer leave over the side unseen |
| Divider | Power beside telecom, or two systems in one tray | Width, and it must run through every fitting |

Two of those are missed often. With a **solid bottom**, a ladder or basket is judged as a solid tray, so the NEC limit for
data and control cables goes from 50 % to 40 %. That is this guide's reading of 392.22(A), so confirm it with your
authority. And a **cover** on power cables lowers what they may carry once it runs more than 6 ft (1.8 m) without
openings: see 392.80.

## Parts that go in one place

Four more go where they are needed. A **blind end** closes each end that meets nothing. A **hinged splice** makes a turn
at an angle no bend is made at, from two lengths of tray and a pair of plates. A **bottom drop-out** lets cables down
through the middle of the tray over each cabinet. A **box connector** joins each end that stops against the side of a
cabinet to it, and stiffens the opening. Name them the same way:

```pycon
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Three trays with their ends dressed, one over a cabinet and one into it
>>> ends = Layout(Floor("Ends", rect(0, 0, 9000, 3600), ceiling_mm=3300))
>>> _ = ends.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A1"), 6900, 1000)
>>> def ladder(name, points, *fitted):
...     return Pathway(name, points, 304.8, 2500, product="generic:ladder-12x4", fitted=fitted)
>>> ends.pathways += [
...     ladder("Turned", ((400, 2300), (2600, 2300), (4700, 1800)), "hinged-splice", "blind-end"),
...     ladder("Over", ((5500, 1500), (8700, 1500)), "bottom-drop-out", "blind-end"),
...     Pathway(
...         "Into",
...         ((7200, 3500), (7200, 2070)),
...         304.8,
...         1500,
...         product="generic:ladder-12x4",
...         fitted=("box-connector", "blind-end"),
...     ),
... ]
>>> for quantity, unit, part, name, level in bom(ends):
...     if any(word in name for word in ("Blind", "Hinged", "Drop-out", "Box")):
...         print(f"{quantity:g} {name}")
1 Hinged splice kit (two adjustable plates)
1 Drop-out through the bottom, generic:ladder-12x4
5 Blind end, generic:ladder-12x4
1 Box connector, generic:ladder-12x4
>>> close = look(ends, 30, 40)
```

<!-- output: close as one-place.svg -->
![A ladder that turns a slight angle on hinged splices with both ends closed, one with a drop-out through its bottom over a cabinet, and one lower down that is joined to the cabinet](images/one-place.svg)

A fourth, the **crossover bridge**, goes on every level tee and cross of its tray: see [waterfalls, drop-outs and
cable bridges](waterfalls.md#cable-bridges).

**Vertical bend segments** make each climb's bends from straight pieces that turn up to 30° each, joined by adjustable
plates, in place of one made bend. Use them where the angle isn't certain until the tray is up. Name them with
`fitted=("bend-segments",)`; the bill of materials then counts the segments and the plates between them. How far a
segment turns differs by maker, so check it.

A hinged turn has no radius: its inside corner is square, so check the cables' bend there. Put a support within 24 in
(600 mm) on each side of it.

## What to put on the drawing yourself

These are ordinary parts that the library doesn't draw or count yet:

| Part | Job |
| --- | --- |
| Conduit clamps | Leave the tray in conduit |
| Cover clamps | Hold covers down, more of them outdoors |
| Cable cleats, straps and rollers | Hold cables, and pull them |
| Labels and warning signs | Name the tray, and say it is no walkway |

Hold-down clips are counted at every support. Bonding jumpers, expansion splices and the guides that let a long tray
slide are counted when you ask for them: see [splicing and
bonding](splicing.md).

## Finish

Trays are usually **aluminum** or **black**: aluminum for ladder and solid, black powder coat for basket and runway in
a data center. The library starts from that, and `finish` changes it. A painted joint doesn't conduct until the paint
is off it.

---

Sources: Eaton, *B-Line series Cable Tray Systems* (CA302006EN) and [adjustable splice plate
instructions](https://www.eaton.com.cn/content/dam/eaton/products/support-systems/cable-management/imperial-cable-tray/flexible-horizontal-adjustable-splice-plate-instructions-il302022en.pdf);
Snake Tray, [aluminum cable tray accessories](https://www.snaketray.com/product-catalog/aluminum-cable-tray/accessories/); NFPA 70, 392.22(A) and 392.80;
[`data/tray_accessories.toml`](../../../../reference/data/tray_accessories.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
