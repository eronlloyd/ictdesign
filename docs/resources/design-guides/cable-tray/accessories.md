# Covers, liners, panels and dividers

An accessory turns one tray into another. A solid bottom makes a ladder nearly a solid tray, and a cover makes a solid
tray a closed one. The code then treats it as what it has become.

## What the library fits

Name them in a pathway's `fitted`, and they follow the tray through its bends and climbs, in the drawing, the model and
the bill of materials:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(
...         model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False
...     )
>>> from ictdesign.pathways.components import accessories
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> for slug, row in accessories().items():
...     print(f"{slug}: {row['label']}, on {', '.join(row['carriers'])}")
cover: Cover, solid, on ladder, ventilated, solid, basket, channel
cover-ventilated: Cover, ventilated, on ladder, ventilated, solid, basket, channel
solid-bottom: Solid bottom, on ladder, ventilated, basket
side-panels: Solid side panels, on ladder, basket
divider: Divider, on ladder, ventilated, solid, basket, channel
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
...     room.pathways.append(
...         Pathway(f"T-{n + 1}", points, 304.8, 2600, product=product, fitted=fitted)
...     )
>>> view = look(room, 25, 40)
```

<!-- output: view as accessories.svg -->
![Five trays with a solid cover, a ventilated cover, a solid bottom, a bottom with side panels, and a divider](images/accessories.svg)

And they are counted:

```pycon
>>> from ictdesign.pathways.assemblies import bom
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
| Ventilated cover | Falling objects where heat must leave | Lets water through |
| Solid bottom or liner | Small cables that sag or are marked by wires | The lower fill limit of a solid tray |
| Side panels | Shielding, or keeping small cables in | Cables can no longer leave over the side unseen |
| Divider | Power beside telecom, or two systems in one tray | Width, and it must run through every fitting |

Two of those are missed often. With a **solid bottom**, a ladder or basket is judged as a solid tray, so the NEC limit for
data and control cables goes from 50 % to 40 %. That is this guide's reading of 392.22(A), so confirm it with your
authority. And a **cover** on power cables lowers what they may carry once it runs more than 6 ft (1.8 m) without
openings: see 392.80.

## What to put on the drawing yourself

These are ordinary parts that the library doesn't draw or count yet:

| Part | Job |
| --- | --- |
| Hold-down clamps and guides | Fix the tray at one support and let it slide at the others |
| Blind ends | Close the end of a tray |
| Bonding jumpers and ground clamps | Carry fault current across a joint: see [splicing and bonding](splicing.md) |
| Expansion and hinged splices | Take up movement, or a small change of angle |
| Box connectors and conduit clamps | Leave the tray in conduit |
| Cover clamps | Hold covers down, more of them outdoors |
| Cable cleats, straps and rollers | Hold cables, and pull them |
| Labels and warning signs | Name the tray, and say it is no walkway |

## Finish

Trays are usually **aluminum** or **black**: aluminum for ladder and solid, black powder coat for basket and runway in
a data center. The library starts from that, and `finish` changes it. A painted joint doesn't conduct until the paint
is off it.

---

Sources: Eaton, *B-Line series Cable Tray Systems* (CA302006EN); NFPA 70, 392.22(A) and 392.80;
[`data/tray_accessories.toml`](../../../reference/data/tray_accessories.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
