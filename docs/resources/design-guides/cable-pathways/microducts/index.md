# Designing with microducts for blown fiber

A microduct is a smooth tube, a few millimeters across. It is installed empty. When someone needs fiber, a small cable is
blown through it with compressed air, from one end to the other, with no splice on the way. So the pathway is built once, and
the fiber is bought when it is wanted.

Microducts are a pathway inside a pathway. Several are sold in one jacket, a **tube cable**, and a tube cable still needs a
tray, a conduit or a trench to lie in. That is the difference from the other parts of this guide: you design two routes, the
tube's through the building, and the fiber's through the tubes.

This part of [Designing cable pathways](../index.md) follows the same steps as the others, and ends on the same route.

![Tube cables with one to 24 microducts, cut across at one scale](images/tube-cables.svg)

## When microducts are the right answer

| Use microducts | Use ordinary fiber cable instead |
| --- | --- |
| The walls are open now, and will be closed for decades | Every outlet can be reached later |
| Fiber will be added or changed for years | The count is known and won't change |
| Work above the ceiling is hard to get permission for later | The route is short and easy to reach |
| One long path from building to building, with no splice at the entrance | Every end is a preterminated trunk |
| Several owners or networks need fiber kept apart | One network, one owner |

In a data center they suit the paths between buildings, from the entrance rooms to the meet-me rooms, and between halls. Over
a row of cabinets, where cords change daily, use a tray or a fiber raceway.

## What to decide, in order

1. **Where do the paths begin and end?** Each one is a pair of places.
2. **How many paths, in ten years?** Every one is a tube.
3. **Which cable goes in?** Its diameter picks the tube.
4. **Which spaces does the tube cross?** They pick the jacket.
5. **What carries the tube cable?** Its bend radius picks the tray's or the conduit's turns.

## Words

| Word | Meaning |
| --- | --- |
| **Microduct** | One tube, named by its outside and inside diameters in mm: 8.5/6 |
| **Tube cable**, or bundle | Several microducts in one jacket. A 7-way has seven |
| **Micro cable** | A thin, stiff, slippery fiber cable made for blowing |
| **Jetting**, or blowing | Pushing a cable in at one end while fast air carries it along |
| **Coupler** | Joins two microducts end to end, airtight and smooth inside |
| **Gas block** | A coupler that also seals the space around the cable |

## Contents

1. [Every tube and fitting](parts.md), drawn.
2. [Size, fill and distance](sizing.md): the cable in the tube, and the tube in the tray.
3. [Turns, joints, walls and floors](paths.md).
4. [A full route](full-route.md): the same building as the other parts, with fiber from outside to the floor above.
5. [A sample project](apartments.md): a path to every home of an apartment building, put in while the walls are open.

---

Sources: Dura-Line, *Enterprise* brochure (7.2023); [`data/duraline.toml`](../../../../reference/data/duraline.md), with the document for each figure.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
