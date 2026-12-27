# Designing with conduit

A conduit is a closed path. It protects cable, contains it, and takes it where nothing else may go: down a wall, outside,
through a busy plant room, or under a floor. The price is that nobody can lay a cable in it. Every cable is pulled, so a
conduit is designed for the pull.

This guide takes one run from the choice of type to a review of the whole route. Every drawing and number comes from code
you can run.

## When conduit is the right answer

| Use conduit | Use a tray or hooks instead |
| --- | --- |
| Inside walls and down to an outlet box | Above an accessible ceiling |
| Where cable needs protection from damage, water or people | In a telecommunications room |
| Between rooms and floors as a sleeve | Where cables are added every month |
| Outside and underground | Where many cables go to many places |
| Where the code or the owner asks for it | |

## Which type

| Type | Weight and strength | Usual place |
| --- | --- | --- |
| EMT | Thin steel wall, light, joined with set screws or compression fittings | Indoors, most telecom conduit |
| RMC | Thick threaded steel, heaviest | Outdoors, exposed to damage |
| IMC | Threaded steel, lighter than RMC | As RMC |
| PVC 40, PVC 80 | Plastic, glued, no rust, moves with heat | Underground, wet and corrosive places |
| ENT | Corrugated plastic, bends by hand | In walls and slabs, short runs |
| FMC | Spiral metal, bends by hand | The last length to equipment that moves |

Flexible types are harder to pull through. Many owners allow them on telecom only for short lengths.

## What size

A conduit with three or more cables may be 40 % full. Two cables are the awkward case: they may fill only 31 %.
[`calculate`](../../../reference/pathways/conduit.md) gives the fill, and the smallest size that passes:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.conduit import calculate
>>> for count in (4, 12, 40):
...     found = calculate("emt", 27, [CableLine.of("cat6a", count)])
...     print(count, "Cat 6A in 1 in EMT:", round(found.fill_pct), "%, smallest size", found.min_size)
4 Cat 6A in 1 in EMT: 33 %, smallest size 27
12 Cat 6A in 1 in EMT: 98 %, smallest size 53
40 Cat 6A in 1 in EMT: 327 %, smallest size 78
```

Sizes are metric designators: 27 is 1 in, 53 is 2 in and 103 is 4 in. The fill limit is the most the code allows, not a
target. A long run with two bends is hard to pull at 40 %, and the next cable means pulling the old ones out.
[Size pathways for horizontal cables](../../../howto/horizontal-pathways.md) has the drops to outlets.

## Bends decide the pull

Two rules shape every telecom conduit:

- **No more than 100 ft (30 m)** and **no more than 180 degrees of bends** between pull points.
- **Wide elbows.** The inside radius is at least 6 times the inside diameter up to 2 in, and 10 times above that.

Most elbows on a shelf are made for power and are tighter than the second rule. The library picks the smallest listed
elbow that is wide enough:

```pycon
>>> from ictdesign.pathways.components import product
>>> from ictdesign.pathways.conduit_parts import elbow
>>> for size in (27, 53, 103):
...     telecom, power = (elbow(product(f"conduit:emt-{size}"), kind) for kind in ("telecom", "power"))
...     print(
...         f"{size}: {telecom.radius_mm / 25.4:.0f} in for telecom, {power.radius_mm / 25.4:.1f} in for power"
...     )
27: 12 in for telecom, 5.8 in for power
53: 15 in for telecom, 9.5 in for power
103: 48 in for telecom, 16.0 in for power
```

Leave room for them. A 4 in elbow with a 48 in radius takes more than 4 ft of both walls at a corner.

Here are two 2 in and two 4 in conduits that turn a corner side by side, on their telecom elbows:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> def conduit(name, points, kind="emt-53", z=2800):
...     od_mm = product(f"conduit:{kind}").outer_mm
...     return Pathway(name, points, od_mm, z, product=f"conduit:{kind}")
>>> corridor = Layout(Floor("Corridor", rect(0, 0, 6000, 4500), ceiling_mm=3300))
>>> for n, size in enumerate((53, 53, 103, 103)):
...     off = 160 * n
...     points = ((400, 1000 + off), (4600 - off, 1000 + off), (4600 - off, 4200))
...     corridor.pathways.append(conduit(f"C-{n + 1}", points, f"emt-{size}"))
>>> model = ifc_model(corridor, detail="fine", share=True)
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=25, elevation_deg=35, labels=False)
```

<!-- output: view as rack.svg -->
![Four conduits side by side that turn a corner together on shared trapezes](images/rack.svg)

Conduits that turn together look best, and take least room, with elbows of growing radius about one center. That takes
bends made to order. Stock elbows all have one radius, so leave more room between the conduits at the corner.

## Pull boxes

Where a run is too long or turns too often, a pull box starts a new pull. Three rules:

1. **Put it in a straight part.** A box is not a bend. Cables go in one end and out of the other.
2. **Make it long enough.** For a straight pull the usual rule is 8 times the conduit's trade size.
3. **Put it where a person can reach it**, with a ladder and both hands.

Here is one run with three bends, and the same run with a box after the first:

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.drops import PullBox
>>> from ictdesign.pathways.review import Carried, mark, route
>>> floor = Layout(Floor("Level 1", rect(0, 0, 16000, 7000), ceiling_mm=3300))
>>> floor.pathways.append(
...     conduit("C-1", ((500, 1000), (9000, 1000), (9000, 3500), (14500, 3500), (14500, 6500)))
... )
>>> before = route(floor, "C-1").review()
>>> for issue in before:
...     print(issue.problem)
error (pull): Conduit C-1 runs 19.5 m with 270° of bends from C-1 start to C-1 end; put a pull box in so each section is at most 30 m and 180°.
>>> plan = mark(pathway_plan(floor), before)
```

<!-- output: plan as three-bends.svg -->
![A conduit in plan with three bends, marked as too many for one pull](images/three-bends.svg)

```pycon
>>> floor.pathway_items.append(PullBox("PB-1", 11500, 3500, "C-1"))
>>> route(floor, "C-1").review()
[]
```

A conduit body, such as an LB, looks like a neat way to turn. Its cover comes off, but the cables inside turn through a
few inches. Many owners forbid them on telecom, and the library warns.

## Getting past what is in the way

[`moves`](../../../reference/pathways/moves.md) works on a conduit too. Going around a column costs four bends, so use 45s:
four of them come to 180 degrees, which is the whole allowance for one pull.

```pycon
>>> from ictdesign.pathways.moves import go_around
>>> column = Keepout("Column B-2", rect(5700, 1700, 600, 600), "column", 0, None)
>>> room = Layout(Floor("Room", rect(0, 0, 12000, 4000), ceiling_mm=3300, keepouts=[column]))
>>> room.pathways.append(go_around(conduit("C-2", ((500, 2000), (11500, 2000))), column))
>>> route(room, "C-2").review()
[]
>>> around = pathway_plan(room)
```

<!-- output: around as around.svg -->
![A conduit that steps aside round a column on four 45 degree elbows](images/around.svg)

Often it is better to move the whole run over by the width of the column than to spend a pull's bends on it.

## What holds it up

The code sets the greatest distance between supports. The clamp or hanger has a load rating of its own, and a large
conduit full of cable can pass it even at the right distance:

```pycon
>>> from ictdesign.pathways.conduit_supports import check_support, supports_for
>>> full = [CableLine.of("cat6a", 90)]
>>> for slug in supports_for("conduit:rmc-103"):
...     held = check_support("conduit:rmc-103", slug, full)
...     print(f"{slug}: {held.load_kg:.0f} of {held.rated_kg:.0f} kg {[p.kind for p in held.problems]}")
strut-clamp: 62 of 181 kg []
cushion-clamp: 62 of 159 kg []
break-apart-clamp: 62 of 91 kg []
hanger: 62 of 104 kg []
stainless-hanger: 62 of 181 kg []
```

Conduits that run side by side share a trapeze, which
[`pathways.trapezes`](../../../reference/pathways/trapezes.md) checks with the weight of them all.
[Hold up conduit](../../../howto/conduit-supports.md) has the clamps, and the loads by size.

## Let it move

PVC grows about five times as much as steel. Indoors it is often ignored; on a roof or a parking structure it pulls joints
apart. An expansion fitting takes up the movement, set open by an amount that depends on the day's temperature:

```pycon
>>> from ictdesign.pathways.conduit_supports import expansion
>>> run = expansion("conduit:pvc40-103", 30, low_c=-10, high_c=40)
>>> print(
...     f"{run.change_mm:.0f} mm in 30 m, {run.fittings} fitting, open {run.opening_mm(install_c=20):.0f} mm at 20 °C"
... )
91 mm in 30 m, 1 fitting, open 36 mm at 20 °C
```

## Ends, walls and floors

- **Every end has a bushing.** A cut edge strips cable jackets.
- **Conduit through a rated wall is firestopped twice**: around the outside, and inside around the cables. See
  [penetrations and firestop](../cable-tray/penetrations.md).
- **Seal the end** where a conduit comes in from outside, against water, gas and animals.
- **Metal conduit is bonded** at both ends. It is no substitute for the telecom bonding conductor.
- **Leave a pull string** in every empty conduit, and label both ends.

## Review the whole route

`route` wraps a run of conduit, runs every check on it, and marks each issue where it is. This one is overfull, goes
through a duct, and is of PVC in a place that warms up:

```pycon
>>> duct = Keepout("Duct", rect(7000, 0, 700, 2600), "duct", 2600, 3000)
>>> bad = Layout(Floor("Plant room", rect(0, 0, 18000, 5000), ceiling_mm=3300, keepouts=[duct]))
>>> bad.pathways.append(conduit("C-9", ((500, 1500), (16000, 1500), (16000, 4500)), "pvc40-53"))
>>> carried = Carried(cables={"C-9": [CableLine.of("cat6a", 30)]}, low_c=5, high_c=40)
>>> found = route(bad, "C-9").review(carried)
>>> for issue in found:
...     print(issue.number, issue.problem)
1 error (conduit-obstructed): C-9 runs through Duct (duct): go around, over or under it.
2 error (conduit-fill): C-9 is 64 % full, over the 40 % limit for 30 cables: use PVC40 78.
3 warning (expansion): C-9, straight run 1: 15.5 m of PVC changes by 33 mm from 5 to 40 °C: put in 1 expansion fitting.
4 warning (expansion): C-9, straight run 2: 3 m of PVC changes by 6 mm from 5 to 40 °C: put in 1 expansion fitting.
>>> marked = mark(pathway_plan(bad), found)
```

<!-- output: marked as review.svg -->
![A conduit in plan with its issues marked where they are](images/review.svg)

---

Sources: NFPA 70, Chapter 9 Table 1 and Articles 314, 344, 352 and 358; ANSI/TIA-569 (length, bends and bend radius);
[`data/conduit_dimensions.toml`](../../../reference/data/conduit_dimensions.md),
[`data/conduit_fittings.toml`](../../../reference/data/conduit_fittings.md) and
[`data/conduit_supports.toml`](../../../reference/data/conduit_supports.md), with the source of each figure.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
