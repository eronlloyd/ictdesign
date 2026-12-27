# Transitions: from one kind to another

A route changes from tray to conduit and back because something in its way asks for it. The cables don't change. So a
transition is worked out from the cables: how many there are, and what holds the same number on the other side.

## Five rules

1. **Size for the full tray**, not for the first day's cables. Nobody can add a conduit above a closed ceiling later.
2. **Leave a small gap.** One owner's standard asks for conduits to end no more than 6 in (152 mm) from the tray or the last
   hook. Cables hang in anything longer.
3. **Cover every edge.** Each conduit has a bushing, or its cut end strips the jackets.
4. **Bond across.** The tray is one conductor up to its end. Each metal conduit gets a jumper to it, at both ends.
5. **Support both sides.** The tray and the conduits each have a trapeze close to the gap. Neither holds the other up.

## Tray across a closed ceiling

A 12 in ladder runs above a corridor's drop ceiling, and meets a lobby with a closed one, 4 m across. First, what the tray
holds when it is full:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.transitions import conduits_for, tray_holds
>>> tray_holds("generic:ladder-12x4", "cat6a")
339
```

Then the conduits that hold the same, in each size:

```pycon
>>> full = [CableLine.of("cat6a", 339)]
>>> for size, name in ((53, "2 in"), (78, "3 in"), (103, "4 in")):
...     held = conduits_for(full, f"emt-{size}")
...     print(
...         f"{len(held)} of {name}, up to {max(line.count for one in held for line in one)} cables in each"
...     )
19 of 2 in, up to 18 cables in each
7 of 3 in, up to 49 cables in each
5 of 4 in, up to 68 cables in each
```

Nineteen conduits is a wall of pipe. Five of 4 in fit beside each other over the ladder's own line, or in two rows of three
with one to spare. `through_conduits` cuts the tray, lays them, and starts it again:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.transitions import through_conduits
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> def look(layout, azimuth_deg=25, elevation_deg=30):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> lobby = Keepout("Lobby ceiling", rect(4000, 0, 4000, 3000), "ceiling", 2500, 2525)
>>> tray = Pathway("T-1", ((500, 1500), (11500, 1500)), 304.8, 2700, product="generic:ladder-12x4")
>>> crossing = through_conduits(tray, lobby.outline, full, "emt-103", rows=2)
>>> for name, held in crossing.cables.items():
...     print(name, sum(line.count for line in held))
T-1 conduit-A1 68
T-1 conduit-A2 68
T-1 conduit-A3 68
T-1 conduit-B1 68
T-1 conduit-B2 67
>>> crossing.spare
['T-1 conduit-B3']
>>> level = Layout(Floor("Level 1", rect(0, 0, 12000, 3000), ceiling_mm=3900, keepouts=[lobby]))
>>> level.pathways += crossing.pathways
>>> view = look(level)
```

<!-- output: view as tray-conduits.svg -->
![A ladder that ends at six conduits in two rows, which cross over a closed ceiling to the ladder on the other side](images/tray-conduits.svg)

```pycon
>>> plan = pathway_plan(level, share=True)
```

<!-- output: plan as tray-conduits-plan.svg -->
![The same crossing in plan](images/tray-conduits-plan.svg)

Review each part with what it carries:

```pycon
>>> from ictdesign.pathways.review import Carried, route
>>> pipes = [way.name for way in crossing.conduits]
>>> route(level, pipes).review(Carried(cables=crossing.cables))
[]
>>> route(level, ["T-1", "T-1 after"]).review()
[]
```

### What to look at

- **The trapezes over the closed ceiling.** Two rows of full conduits weigh more than the tray did, and nobody will see them again.
  [Check the rods and the clamps](conduit/supports.md#one-trapeze-a-strut-for-each-row).
- **The spare.** Put a pull string in it, and plug it.
- **The pull.** This one is straight and under 5 m. If the lobby were 40 m across, or had two corners in it, it would need a box and an
  access door in the middle of the ceiling.
- **The ends.** They stand over the drop ceilings, where a tile lifts out.

### If the route turns above the ceiling

The conduits follow the tray's line and turn together:

```pycon
>>> bent = Pathway(
...     "T-2", ((500, 1500), (6500, 1500), (6500, 7500)), 304.8, 2700, product="generic:ladder-12x4"
... )
>>> corner = Keepout("Lobby ceiling", rect(3200, 0, 5000, 4800), "ceiling", 2500, 2525)
>>> turned = through_conduits(bent, corner.outline, [CableLine.of("cat6a", 200)], "emt-78", spare=1)
>>> floor = Layout(Floor("Level 1", rect(0, 0, 8200, 8000), ceiling_mm=3900, keepouts=[corner]))
>>> floor.pathways += turned.pathways
>>> route(floor, [way.name for way in turned.conduits]).review(Carried(cables=turned.cables))
[]
>>> view = look(floor, 25, 40)
```

<!-- output: view as turned.svg -->
![A ladder that changes to five conduits, which turn a corner together above a closed ceiling, and back to a ladder](images/turned.svg)

## Tray through a rated wall

The same idea, only shorter: the tray stops, a row of sleeves goes through, and the tray starts again. The sleeves are the
conduits above with the length of the wall, and each is sealed. [Penetrations](tray/penetrations.md) says when to do that
and when to take the tray through whole.

## Tray to J-hooks

At the end of a corridor the tray stops, and its cables go on in hooks. Count the lines of hooks as you counted conduits:

```pycon
>>> from ictdesign.pathways.transitions import hook_lines, hooks_along
>>> area = [CableLine.of("cat6a", 150)]
>>> hook_lines(area, 4)
2
>>> office = Layout(Floor("Office", rect(0, 0, 9000, 3000), ceiling_mm=3300))
>>> office.pathways.append(
...     Pathway("T-3", ((400, 1500), (4000, 1500)), 304.8, 2700, product="generic:ladder-12x4")
... )
>>> onward = Pathway("H", ((4150, 1500), (8600, 1500)), 101.6, 2700)
>>> lines = hooks_along(onward, area, 4)
>>> office.pathways += [way for way, held in lines]
>>> view = look(office)
```

<!-- output: view as tray-hooks.svg -->
![A ladder that ends where two lines of J-hooks begin](images/tray-hooks.svg)

Put the first hook within the same 6 in or so of the tray's end, at the height of its bottom, so that the bundles go straight on. A
drop-out plate on the end of the tray keeps the last rung from pressing into them. For a branch in the middle of a tray, use
[a waterfall](tray/waterfalls.md) and start the hooks below it.

## J-hooks to conduit

Hooks change to conduit at a closed ceiling, a riser or a wall. The same function does it:

```pycon
>>> hooks = Pathway("H-1", ((500, 1500), (11500, 1500)), 101.6, 2700, product="generic:jhook-4")
>>> over = through_conduits(hooks, lobby.outline, [CableLine.of("cat6a", 60)], "emt-78")
>>> hall = Layout(Floor("Level 1", rect(0, 0, 12000, 3000), ceiling_mm=3900, keepouts=[lobby]))
>>> hall.pathways += over.pathways
>>> view = look(hall)
```

<!-- output: view as hooks-conduits.svg -->
![A line of J-hooks that changes to two conduits over a closed ceiling and back to hooks](images/hooks-conduits.svg)

Sixty cables that one hook held take two 3 in conduits. The bundle divides at the last hook, so put that hook close, and tie the
two parts before they part. For a riser, see [J-hooks up a wall](j-hooks/elevations.md#up-a-wall).

## Conduit to an outlet, and back to a tray

Small conduits rise from the outlets to the tray or to the hooks. Each one ends over the tray's side, or beside a hook, with a
bushing, and turns toward the way the cables go. They are sized in
[Size pathways for horizontal cables](../../../howto/horizontal-pathways.md).

## Check each change

| | Tray to conduit | Tray to J-hooks | J-hooks to conduit |
| --- | --- | --- | --- |
| Count from | The full tray | The cables that go on | The full hook |
| Gap | 6 in at most | One short step | 6 in at most |
| Edge | Bushings | A drop-out plate | Bushings |
| Bond | Jumper to each conduit | None | The conduit, at one end or both |
| Supports | Both sides | The tray's end | The last hook, and the conduit |
| Reach | Both ends | Along the hooks | Both ends |

---

Sources: University of Colorado Boulder, [D7010 IT pathways](https://www.colorado.edu/facilities-standards/media/52),
D7010.312 (ends within 6 in and bonded, bushings, access doors for boxes over hard ceilings); NFPA 70, Chapter 9 Table 1 and
Article 392; ANSI/TIA-569; [`pathways.transitions`](../../../reference/pathways/transitions.md) and
[`pathways.arrays`](../../../reference/pathways/arrays.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
