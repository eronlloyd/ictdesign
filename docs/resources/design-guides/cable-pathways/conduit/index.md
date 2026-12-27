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
[`calculate`](../../../../reference/pathways/conduit.md) gives the fill, and the smallest size that passes:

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
[Size pathways for horizontal cables](../../../../howto/horizontal-pathways.md) has the drops to outlets.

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

Conduits that turn together look best, and take least room, with elbows of growing radius about one center. The next
section draws them that way.

## An array of conduits

A bank of conduits is one conduit, copied. Draw the first one, then say how many columns stand beside it and how many
rows above it. [`pathways.arrays`](https://www.ictdesign.dev/reference/pathways/arrays/) gives every copy the same turns, as
Revit's *Parallel Conduits* tool does:

```pycon
>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.pathways.detail import pathway_plan
>>> route = ((400, 600), (4200, 600), (6000, 2400), (6000, 5600))
>>> first = conduit("C", route, "emt-103", z=2600)
>>> bank = Layout(Floor("Corridor", rect(0, 0, 7200, 6000), ceiling_mm=3500))
>>> bank.pathways += conduit_array(first, columns=4, rows=2, spacing_mm=160, row_spacing_mm=200)
>>> print([w.name for w in bank.pathways])
['C-A1', 'C-A2', 'C-A3', 'C-A4', 'C-B1', 'C-B2', 'C-B3', 'C-B4']
>>> model = ifc_model(bank, detail="fine", share=True)
>>> model.spaces = []
>>> array = model_view(model, azimuth_deg=215, elevation_deg=30, labels=False)
```

<!-- output: array as array.svg -->
![Two rows of four conduits that turn 45 degrees twice about shared centers, on trapezes with a strut for each row](images/array.svg)

The bends are concentric unless you say otherwise: the innermost conduit turns at the radius of its elbow, and each one
outside it at that radius plus its distance. The gaps stay even, and every conduit starts and ends its turn on the same line:

```pycon
>>> plan = pathway_plan(bank, share=True)
```

<!-- output: plan as array-plan.svg -->
![Plan of the array, with the radius of each bend and a trapeze straight across all the conduits](images/array-plan.svg)

`bends="same"` turns them all at one radius, for elbows from stock. Their turns then start at different places, so their
supports don't line up. The array needs more than twice the trapezes, and some rods meet the conduit beside them:

```pycon
>>> from ictdesign.pathways.components import check_supports
>>> from ictdesign.pathways.trapezes import trapezes
>>> stock = Layout(bank.floor)
>>> stock.pathways += conduit_array(
...     first, columns=4, rows=2, spacing_mm=160, row_spacing_mm=200, bends="same"
... )
>>> for name, one in (("concentric", bank), ("same", stock)):
...     clashes = [p for p in check_supports(one, share=True) if p.kind == "support-clash"]
...     print(f"{name}: {len(trapezes(one, share=True))} trapezes, {len(clashes)} clashes")
concentric: 5 trapezes, 0 clashes
same: 11 trapezes, 12 clashes
```

### One trapeze, a strut for each row

The rows don't need trapezes of their own. Each row rests on its own strut, and all the struts hang from one pair of rods:

```pycon
>>> straight = Layout(Floor("Corridor", rect(0, 0, 3000, 3000), ceiling_mm=3500))
>>> run = conduit("C", ((200, 600), (2800, 600)), "emt-103", z=2600)
>>> straight.pathways += conduit_array(run, columns=4, rows=2, spacing_mm=160, row_spacing_mm=200)
>>> model = ifc_model(straight, detail="fine", share=True)
>>> model.spaces = []
>>> section = model_view(model, azimuth_deg=90, elevation_deg=0, labels=False)
```

<!-- output: section as array-section.svg -->
![Section through the array: two struts on one pair of rods, each under a row of four conduits](images/array-section.svg)

The rods and what holds them carry every row, so they set how many rows one trapeze can take. Fill each conduit with 90
Cat 6A cables and check it:

```pycon
>>> from ictdesign.pathways.trapezes import check_trapezes
>>> kg_per_m = CableLine.of("cat6a", 90).weight_total_kg_per_m
>>> for rows in (1, 2, 3, 4):
...     tall = Layout(Floor("Corridor", rect(0, 0, 7200, 6000), ceiling_mm=4500))
...     tall.pathways += conduit_array(first, columns=4, rows=rows, spacing_mm=160, row_spacing_mm=200)
...     found = check_trapezes(tall, share=True, kg_per_m={w.name: kg_per_m for w in tall.pathways})
...     strut = max(c.used_pct for _, r in found for c in r.checks if c.kind != "rod-load")
...     rod = max(c.used_pct for _, r in found for c in r.checks if c.kind == "rod-load")
...     clamp = max(a.load_kg / a.rated_kg for _, r in found for a in r.anchors)
...     print(f"rows {rows}: strut {strut:.0f}%, rods {rod:.0f}%, beam clamps {clamp:.0%}")
rows 1: strut 26%, rods 17%, beam clamps 38%
rows 2: strut 26%, rods 34%, beam clamps 74%
rows 3: strut 26%, rods 50%, beam clamps 111%
rows 4: strut 26%, rods 67%, beam clamps 148%
```

The strut never changes, since each one carries a single row. The beam clamps give out first, at the third row. Hang
the trapezes closer together, use heavier rods and clamps, or split the bank in two.

A bank in the ground or in concrete has no trapezes: spacers hold its rows apart.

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

[`moves`](../../../../reference/pathways/moves.md) works on a conduit too. Going around a column costs four bends, so use 45s:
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
[`pathways.trapezes`](../../../../reference/pathways/trapezes.md) checks with the weight of them all.
[Hold up conduit](../../../../howto/conduit-supports.md) has the clamps, and the loads by size.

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
  [penetrations and firestop](../tray/penetrations.md).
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
[`data/conduit_dimensions.toml`](../../../../reference/data/conduit_dimensions.md),
[`data/conduit_fittings.toml`](../../../../reference/data/conduit_fittings.md) and
[`data/conduit_supports.toml`](../../../../reference/data/conduit_supports.md), with the source of each figure.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
