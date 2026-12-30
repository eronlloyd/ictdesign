# Joints and penetrations

## Joints

Every joint between two pieces takes a junction kit, which clamps both and needs no drilling. Count one for each arm of
a fitting and one between each two sections. Then:

- **Cut square and smooth the edge.** A sawn edge inside the duct cuts cords.
- **Bond nothing.** The raceway is plastic. Metal hangers and racking are still bonded as they would be.
- **Leave a way to open it.** An expandable section closes the last gap in a run, so that a piece can come out
  later.

The parts list counts the kits, and the order gives them by maker and size:

```pycon
>>> from ictdesign.pathways.raceway_parts import order_list
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A 6 x 4 run with one corner, a cover and a flared end
>>> room = Layout(Floor("Room", rect(0, 0, 9000, 4000), ceiling_mm=3300))
>>> room.pathways.append(
...     Pathway(
...         "FR-1",
...         ((500, 1000), (6500, 1000), (6500, 3500)),
...         152.4,
...         2500,
...         product="generic:raceway-6x4",
...         fitted=("cover", "trumpet-flare"),
...     )
... )
>>> # One maker's parts list, with its expandable section for the last length
>>> for line in order_list(room, "fiberguide", expandable=True):
...     print(line.quantity, line.number or "(no number)", line.name)
1 FGS-MH9E-B Horizontal bend 90°
1 FGS-SH9E-B Cover, solid, horizontal bend 90°
5 FGS-MSNC-B/G Cover, solid
2 FGS-MVAR-B Expandable section
6 FGS-MFAW-B Raceway junction kit
5 FGS-MSHS-B Straight section
2 FGS-MTRM-B Trumpet flare
8 (no number) Raceway support bracket
```

## Through a wall

Stop the raceway at a rated wall and take the cords through a **sleeve or a listed firestop device**, with a trumpet flare
on each end. A plastic duct burns away and leaves its hole open, so it goes through a rated wall only with a system tested
for that duct. Cords come and go, so choose a device that can be opened and closed again. The parts on
[cable tray penetrations](../tray/penetrations.md) and [cable sleeves](../../../../howto/cable-sleeves.md) apply as they
stand.

Between floors, keep the cords in a riser with elbows at both ends and support them on the way: a long vertical run
hangs its whole weight on the top elbow.

## Common mistakes

| Mistake | What happens | Instead |
| --- | --- | --- |
| A 90° turn in a size that has none | The part cannot be ordered | Two 45° elbows |
| A small branch straight off a wide run | No such tee | The smallest tee made, and an adapter |
| Sized for day one | Full by the second change | A quarter full with every rack in use |
| One exit for a frame's cords | Cords bunch and bend at the lip | A wider exit, or two |
| An open sawn end | Cut cords | A flare or an end cap |
| Cords and trunks together | Trunks crush cords | A tray for the trunks |
| Supports at tray spacing | The duct sags and its joints open | 5 ft (1.5 m) |
| No place for the extra cord | It fills the run, or hangs at the rack | A slack section, and cords of the right length |
| Out of reach above the trays | Nobody closes the cover | Hang it lowest |
| Two makers' parts mixed | The joints do not fit | One maker, or its adapter to the other |

---

Sources: CommScope, *FiberGuide System Overview* (CA-310902.1-AE), for the junction kits. The advice on walls, risers and
mistakes is ours.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. FiberGuide is a trademark of CommScope, and FiberRunner of Panduit.
