# Choosing between tray, conduit and J-hooks

Most buildings use all three. A tray follows the corridor, hooks take each area's cables from it, and conduit covers the
places where neither may go. So the question is asked again for each part of the route.

## Side by side

| | Tray | Conduit | J-hooks |
| --- | --- | --- | --- |
| Best at | Many cables, long routes, frequent change | Protection, and places nobody can reach | Few cables, many directions |
| Cables go in | Laid from the side | Pulled from an end | Laid from below |
| The next cable | Easy | Hard, and only while there is room | Easy, until the hook is full |
| Fill allowed | 50 % (40 % in solid trays) | 40 %, and 31 % with two cables | A count for each hook |
| Bends | As the cable allows | 180° in one pull | As the cable allows |
| Climbs a wall | Yes, with the cables tied | Yes | No |
| Through a rated wall | A large listed opening, or sleeves | Whole, sealed inside and out | Sleeves for the cables |
| Above a closed ceiling | No | Yes | No |
| Outdoors, underground, wet | Some kinds, some places | Yes | No |
| Is bonded | Along its whole length | At its ends and gaps | Not needed |
| Costs most in | Fittings and supports | Labor to pull, and boxes | A visit to every hook when it changes |

## Six questions, in order

1. **Can someone reach it later?** If not, conduit.
2. **Does the cable need protection** from damage, water or people? Conduit, or a covered solid tray.
3. **How many cables, in ten years?** Up to about 100 to an area, hooks. More, a tray.
4. **How often will they change?** Often means tray or hooks. Conduit punishes change.
5. **How many bends?** Many bends rule out conduit, or add a box for each two corners.
6. **What does the owner's standard say?** Some allow no hooks at all, or no tray outside a telecom room. Ask first.

## Patch cords between racks

None of the three suits a loose patch cord. It sags between a ladder's rungs, a hook pinches it, and nobody can pull it out of
a conduit. Give cords a closed plastic duct with its own exits over each rack: a [fiber raceway](raceway/index.md).

## Fiber that will keep growing

If the answer to question 4 is *often*, and the cable is fiber between rooms or buildings, ask one more: **could the pathway be
empty tubes?** [Microducts](microducts/index.md) go into the tray or the conduit once, and each new fiber cable is blown through
without opening a ceiling.

## The same cables, three ways

These carry the same Cat 6A cables, each within its own limit:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.transitions import conduits_for, hook_lines, tray_holds
>>> trays = "ladder-6x4", "ladder-12x4", "ladder-18x4", "ladder-24x4"
>>> # For each cable count, find the narrowest tray, the conduits and the hooks that hold it
>>> for count in (24, 48, 96, 200, 339, 600):
...     cables = [CableLine.of("cat6a", count)]
...     tray = next(name for name in trays if tray_holds(f"generic:{name}", "cat6a") >= count)
...     pipes = len(conduits_for(cables, "emt-53")), len(conduits_for(cables, "emt-103"))
...     print(
...         f"{count}: {tray}, or {pipes[0]} x 2 in or {pipes[1]} x 4 in EMT, or {hook_lines(cables, 4)} x 4 in hooks"
...     )
24: ladder-6x4, or 2 x 2 in or 1 x 4 in EMT, or 1 x 4 in hooks
48: ladder-6x4, or 3 x 2 in or 1 x 4 in EMT, or 1 x 4 in hooks
96: ladder-6x4, or 6 x 2 in or 2 x 4 in EMT, or 1 x 4 in hooks
200: ladder-12x4, or 12 x 2 in or 3 x 4 in EMT, or 3 x 4 in hooks
339: ladder-12x4, or 19 x 2 in or 5 x 4 in EMT, or 4 x 4 in hooks
600: ladder-24x4, or 34 x 2 in or 8 x 4 in EMT, or 7 x 4 in hooks
```

Read across a row. A full 12 in ladder needs five 4 in conduits or four lines of the largest hooks, and either of those takes more
room than the ladder did. That is why a tray's route needs a plan for the places where it can't be a tray:
[Transitions](transitions.md).

Drawn to the same scale, for the full 12 in ladder:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.pathways.components import product
>>> from ictdesign.pathways.transitions import hooks_along
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # The same 339 cables three ways: a tray, conduits and J-hooks
>>> full = [CableLine.of("cat6a", 339)]
>>> same = Layout(Floor("Same", rect(0, 0, 3400, 4600), ceiling_mm=3300))
>>> same.pathways.append(
...     Pathway("T", ((300, 500), (3100, 500)), 304.8, 2700, product="generic:ladder-12x4")
... )
>>> pipe = Pathway("C", ((300, 1300), (3100, 1300)), 114.3, 2700, product="conduit:emt-103")
>>> # One 4 in conduit, copied beside itself as often as the cables need
>>> same.pathways += conduit_array(pipe, columns=len(conduits_for(full, "emt-103")), side="right")
>>> same.pathways += [
...     way for way, held in hooks_along(Pathway("H", ((300, 3400), (3100, 3400))), full, 4)
... ]
>>> model = ifc_model(same, detail="fine", share=True)
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=65, elevation_deg=25, labels=False)
```

<!-- output: view as same-cables.svg -->
![A 12 in ladder, five 4 in conduits and four lines of J-hooks that hold the same 339 cables](images/same-cables.svg)

## Common mistakes

- **Hooks for a backbone** because the first job was small.
- **One conduit, sized for today.** The second pull damages the first one's cables.
- **A tray into every office.** Its price is in the fittings, and each room needs a dozen cables.
- **Changing too often.** Each change of kind is a gap to bond, an edge to cover and a place for cables to sag.

---

Sources: NFPA 70, Chapter 9 Table 1 and Article 392; ANSI/TIA-569; [`pathways.transitions`](../../../reference/pathways/transitions.md),
[`pathways.conduit`](../../../reference/pathways/conduit.md), [`pathways.tray`](../../../reference/pathways/tray.md) and
[`pathways.jhooks`](../../../reference/pathways/jhooks.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
