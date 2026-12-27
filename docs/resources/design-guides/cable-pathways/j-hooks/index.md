# Designing with J-hooks

A J-hook holds a small bundle of cable at a point. There is no tray between one hook and the next, so the cable
is its own bridge. That makes hooks quick, cheap and easy to change, and it puts more of the design in your
hands: the count on each hook, the distance between them, the turn at each corner, and what each hook hangs from.

This guide follows a run from the first question, whether to use hooks at all, to a review of the whole route. Every
drawing and number comes from code you can run.

## When a hook is the right answer

| Use J-hooks | Use a tray instead |
| --- | --- |
| Up to about 100 cables to an area, above a ceiling | A room's main route, or many cables to one place |
| Routes that wander round ducts and pipes | Straight, busy routes where cables are added often |
| Short jobs and tenant work | Heavy backbone cables |
| The last stretch from a corridor tray to the outlets | Over a row of cabinets, with drops at each one |

The two work together. A tray in the corridor and hooks into each area is the usual office layout.

## What the parts are

Here are the 1 in, 2 in and 4 in hooks, each run on its own:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> def look(layout, azimuth_deg=40, elevation_deg=20):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> def hooks(name, size_in, points, z=2700):
...     return Pathway(name, points, size_in * 25.4, z, product=f"generic:jhook-{size_in}")
>>> sizes = Layout(Floor("Sizes", rect(0, 0, 2400, 1600), ceiling_mm=3000))
>>> for n, size_in in enumerate((1, 2, 4)):
...     y = 400 + 400 * n
...     sizes.pathways.append(hooks(f"{size_in} in", size_in, ((300, y), (1500, y))))
>>> parts = look(sizes)
```

<!-- output: parts as sizes.svg -->
![Three pairs of J-hooks, 1 in, 2 in and 4 in, each on a rod](images/sizes.svg)

- The **seat** is wide and round, so that it doesn't press a line into the cables. A bare wire hook or a tie wire does.
- The **lip** keeps the bundle in. Some hooks add a clip across the top.
- The **fastener** joins the hook to the building: a beam clamp, a rod clip, a bracket or a grid clip.

## How many cables, and how heavy

A hook has two limits, and a third belongs to its fastener. All three have to hold at once:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.jhooks import check_hook, holds
>>> for size_in in (1, 2, 4):
...     print(f"{size_in} in: {holds(size_in, [CableLine.of('cat6a', 1)])} Cat 6A")
1 in: 10 Cat 6A
2 in: 25 Cat 6A
4 in: 98 Cat 6A
>>> held = check_hook(4, [CableLine.of("cat6a", 98)])
>>> print(f"{held.cable_kg:.1f} kg on a hook rated {held.hook_kg:.1f} kg")
7.1 kg on a hook rated 13.6 kg
```

Those counts are the lowest of three makers' figures, so the design holds whichever one is bought.
[Check J-hooks for count and load](../../../../howto/check-j-hooks.md) compares the makers, and covers loops, slings and
U-hooks.

Leave room. A hook that is full on the first day has no place for the next cable, and moving a bundle to a bigger hook
means a second visit to every one of them. Plan to half the count, or run a second line of hooks beside the first.

## How far apart

Open cable is held at least every 5 ft (1.5 m). The library uses 4 ft (1.2 m) by default. Three things to know:

- **The load on a hook grows with the distance.** At 5 ft each one carries a quarter more than at 4 ft.
- **Farther apart, the cable sags.** A deep sag rubs on what is below it and strains the bundle at each hook.
- **Tight is no better.** A bundle pulled flat presses hard on every hook, and lifts out of the ones at a low point.

## Turning a corner

A tray has a bend. A hook run has only hooks, so the corner is made by the ones on each side of it. Put a hook close to
the corner on each side, and let the bundle sweep between them. Where the angle is sharp, take it in two steps:

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> corner = Layout(Floor("Corner", rect(0, 0, 8000, 5000), ceiling_mm=3300))
>>> corner.pathways += [
...     hooks("Square", 4, ((500, 1000), (3500, 1000), (3500, 4500))),
...     hooks("Two steps", 4, ((4500, 1000), (6400, 1000), (7300, 1900), (7300, 4500))),
... ]
>>> plan = pathway_plan(corner)
```

<!-- output: plan as corner.svg -->
![Two runs of J-hooks in plan: one that turns a square corner, and one that turns in two steps of 45 degrees](images/corner.svg)

The bundle's bend is the inside cable's bend. Keep it at the cable's own limit or more, and never pull a bundle round a
hook as if it were a pulley: lift it in instead.

## Getting past what is in the way

[`moves`](../../../../reference/pathways/moves.md) routes a hook run around, over or under an obstacle, as it does a tray:

```pycon
>>> from ictdesign.pathways.moves import go_around
>>> from ictdesign.spaces.floor import Keepout
>>> column = Keepout("Column C-4", rect(3700, 1700, 600, 600), "column", 0, None)
>>> room = Layout(Floor("Room", rect(0, 0, 8000, 4000), ceiling_mm=3300, keepouts=[column]))
>>> straight = hooks("H-1", 4, ((500, 2000), (7500, 2000)))
>>> room.pathways.append(go_around(straight, column))
>>> around = pathway_plan(room)
```

<!-- output: around as around.svg -->
![A run of J-hooks that steps aside round a column and returns to its line](images/around.svg)

Going up or down is easier than with a tray, because each hook hangs at its own height. Change height over several hooks
rather than at one. Keep off the ceiling grid, its wires, sprinkler pipes and ducts: hooks need a support of their own.

## What to hang it from

The clip is often weaker than the hook. Choose it for the structure you have, then check its rating:

```pycon
>>> from ictdesign.pathways.jhooks import fasteners
>>> for one in fasteners():
...     if one.maker == "nvent":
...         print(f"{one.structure}: {one.name.lower()}, {one.load_kg:.1f} kg")
beam flange: beam clamp with a set screw, 27.2 kg
beam flange: hammer-on flange clip, 27.2 kg
purlin: purlin clip, 27.2 kg
threaded rod or wire: clip for a threaded rod or wire, 6.8 kg
wall, slab or wood: angle bracket, screwed or pinned, 27.2 kg
strut: clip for strut channel, 27.2 kg
floor pedestal: clamp for a raised floor's pedestal, 6.8 kg
ceiling grid: clip for a ceiling grid's tee, 27.2 kg
```

Those are one maker's figures. A ceiling grid's own wires don't count as support: a hook on the grid needs a wire that
carries nothing else.

## Several systems on one line

A **tree** holds up to four tiers of hooks on one bracket. It keeps data, security and A/V apart on one line of supports.
Every hook has its limit, and the bracket has one for them all. Two runs that line up, one above the other, are checked as
a tree:

```pycon
>>> from ictdesign.pathways.jhooks import check_hooks
>>> office = Layout(Floor("Level 2", rect(0, 0, 5000, 4000), ceiling_mm=3300))
>>> for n, name in enumerate(("Data", "Security", "A/V")):
...     office.pathways.append(hooks(name, 4, ((500, 2000), (4000, 2000)), 2900 - 200 * n))
>>> cables = {
...     "Data": [CableLine.of("cat6a", 80)],
...     "Security": [CableLine.of("cat6", 60)],
...     "A/V": [CableLine.of("cat6a", 40)],
... }
>>> for one in check_hooks(office, cables, fastener="angle-bracket"):
...     print(one.name, one.cables, "of", one.holds, [p.kind for p in one.problems])
A/V 40 of 98 []
Data 80 of 98 []
Security 60 of 180 []
>>> tree = look(office, 35, 15)
```

<!-- output: tree as tree.svg -->
![Three tiers of J-hooks on one line of rods](images/tree.svg)

Put the largest and least often changed system at the top, and keep the tier that changes most within reach.

## Review the whole route

`route` wraps a run of hooks, runs every check on it, and marks each issue where it is. Here is a run with too many
cables that also goes through a duct:

```pycon
>>> from ictdesign.pathways.review import Carried, mark, route
>>> duct = Keepout("Duct", rect(6000, 0, 700, 2600), "duct", 2600, 3000)
>>> bad = Layout(Floor("Level 3", rect(0, 0, 12000, 4000), ceiling_mm=3300, keepouts=[duct]))
>>> bad.pathways.append(hooks("H-9", 2, ((500, 2000), (11500, 2000))))
>>> found = route(bad, "H-9").review(Carried(cables={"H-9": [CableLine.of("cat6a", 60)]}))
>>> for issue in found:
...     print(issue.number, issue.problem)
1 error (hook-obstructed): H-9 runs through Duct (duct): go around, over or under it.
2 error (hook-count): H-9: 60 cables, and the 2 in hook holds 25: use a larger hook or add a parallel run.
>>> marked = mark(pathway_plan(bad), found)
```

<!-- output: marked as review.svg -->
![A run of J-hooks in plan with its two issues marked where they are](images/review.svg)

## Before you issue it

- **Counts** are checked for the cable you specify, not Cat 5e, with room for growth.
- **Every fastener** is named, and suits the structure it is fixed to.
- **Nothing hangs** from the ceiling grid, its wires, pipes or ducts.
- **Firestop**: hooks stop at a rated wall, and the cables go through in a sleeve. See
  [penetrations and firestop](../tray/penetrations.md).
- **Air spaces**: hooks and ties above a ceiling used for return air are listed for it, as the cable is.
- **Power** has its own supports, and the distance from it is on the drawing.

---

Sources: ANSI/TIA-569 (distance between supports); Belden, [installing
J-hooks](https://www.belden.com/blog/installing-j-hooks-avoid-these-mistakes-to-maintain-network-uptime); nVent, *CADDY* catalog (F1185B-NAEN); Panduit and Eaton B-Line J-hook
catalogs; [`data/jhooks.toml`](../../../../reference/data/jhooks.md), with the page for each figure.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
