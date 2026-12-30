# The key components

This page goes from the desk back to the equipment room, and says what each part does. The counts are
for the floor this guide designs.

## At the desk and in the ceiling

An **outlet** is a faceplate with one or more jacks. This guide uses three kinds: a furniture outlet at
each desk, a floor box under each meeting table, and a ceiling outlet for each wireless access point.
Each has two jacks, so a desk has one to use and one to spare.

The **horizontal cable** is Category 6A: four twisted pairs that carry 10 Gb/s over the whole 100 m, and
power as well. Category 6 is thinner and cheaper, but reaches 10 Gb/s only over short runs.

## Above the ceiling

**Cable tray** carries the thick bundles out of the room. Where the bundles thin out, **J-hooks** take
over: simple hooks about 1.2 m apart. Where the cables pass through a fire-rated wall, they go through a
**sleeve** whose gaps are filled with **firestop**, so that the wall still holds back a fire.

## In the rack

| Part | What it does | On this floor |
| --- | --- | --- |
| Rack | Holds everything, 19 in wide and 42 units high | 2, the second for growth |
| Patch panel | Ends the horizontal cables, one port per cable | 4 of 48 ports |
| Access switch | Joins the outlets to the network, and powers devices | 3 of 48 ports |
| Fiber enclosure | Ends the backbone fibers | 1 |
| UPS | Carries the switches through a power cut | 1, 3 kVA |
| Patch cord | Joins a panel port to a switch port | 88 on day one |

The panel is the part that lets everything else change. The cable behind it is never moved. To put a
device on another network, you move a cord or change the setting of a switch port.

## In the room

- **The busbar**, a copper bar on the wall. The racks, the trays and the panelboard are bonded to it, and
  it is bonded to the building's ground. It keeps every metal part at the same voltage.
- **The runway**, a ladder over the racks that carries cables from the walls.
- **The riser sleeves**, through which the backbone passes to the floors above and below.

## In the equipment room

The backbone ends here, on a fiber panel beside two **distribution switches**. Every access switch in the
building has a link to both, so either one can fail or be upgraded while people work. The floors meet each
other and the internet here.

## What the switch sends besides data

A phone, an access point or a camera has no other plug. The switch detects what is connected and gives it
the power its class asks for:

```pycon
>>> from ictdesign.copper.poe import power_class
>>> # The power class of each device, by its number
>>> for name, number in (("Desk phone", 2), ("Camera", 3), ("Access point", 6)):
...     c = power_class(number)
...     print(f"{name:13} class {c.number}: {c.pse_w:4} W at the switch, {c.pd_w:5} W at the device")
Desk phone    class 2:  6.7 W at the switch,  6.49 W at the device
Camera        class 3: 14.0 W at the switch,  13.0 W at the device
Access point  class 6: 60.0 W at the switch,  51.0 W at the device
```

The difference is lost in the cable as heat. That is one reason to keep bundles small, which [the pathways
page](pathways.md) checks.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
