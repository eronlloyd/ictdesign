# Common obstacles, worked through

Every route meets something. This page lists what it meets most often, and works the main ones through three times: in
**tray**, in **conduit** and in **J-hooks**. Each drawing puts a ladder tray, a conduit and a line of hooks side by
side, all facing the same obstacle.

## The list

| Obstacle | Tray | Conduit | J-hooks |
| --- | --- | --- | --- |
| [A closed ceiling between two drop ceilings](#a-closed-ceiling-between-two-drop-ceilings) | Change to conduits, then back | Run straight through | Change to conduits, then back |
| [A duct or a large pipe](#a-duct-across-the-route) | Over or under, on 45° bends | Over or under, 180° of bends | Step the hooks up and down |
| [A beam](#a-deep-beam) | Under, or through a hole the structural engineer allows | The same | Under, hung from the beam |
| [A column](#a-column) | Around, or move the line | Around, 180° of bends | Around |
| [A fire-rated wall](#a-rated-wall) | A listed opening, or stop and use sleeves | Through, sealed twice | Stop, and use sleeves |
| A wall with no rating | An opening, sealed for sound | Through | A bushed sleeve |
| [A floor](#a-floor) | A riser through a listed opening | A riser through a sleeve | Change to a conduit or a tray |
| [Equipment that needs access](#equipment-that-needs-access) | Around its clear space | Around, or over it | Around |
| [A lower ceiling](#a-lower-ceiling) | Come down before it | Come down before it | Lower the next hook |
| [A building expansion joint](#an-expansion-joint-in-the-building) | An expansion splice, with jumpers | An expansion fitting | Slack between two hooks |
| Another tray or a pipe rack | Cross at another level | Over or under | Over or under |
| [An exit stair or an elevator shaft](#exit-stairs-and-elevator-shafts) | Around, always | Around, unless it serves the stair | Around, always |
| Sprinkler pipes and heads | Never hang from them, and keep the heads clear | The same | The same |
| Lights, motors and power | Keep the distance on the power drawing | Steel conduit helps | Keep the distance |
| A ceiling with no room above it | A lower, wider tray | Several small conduits | Two lines of smaller hooks |
| An open ceiling on show | A straight, painted tray | A neat array | Rarely the right answer |

A [fiber raceway](raceway/index.md) meets them as a tray does, with one more limit: it turns only on
[the elbows that are made](raceway/turns.md). It stops at a rated wall, and cords go on in a firestop device.

Three rules hold for all of them:

1. **Find them before the route is drawn.** [Planning the route](tray/planning.md) lists the drawings to collect.
2. **Hang from the structure.** Never from a duct, a pipe, a sprinkler line or the wires of a ceiling.
3. **Let one pull or one lift reach from each end to the next.** An obstacle is where cables get stuck.

## Set up the three

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.components import product
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.moves import go_around, go_over, go_under
>>> from ictdesign.pathways.review import route
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # The same route three times: a tray, a conduit and a line of hooks, side by side
>>> def three(length_mm=9000, z=2700):
...     ways = []
...     kinds = (
...         ("Tray", "generic:ladder-12x4"),
...         ("Conduit", "conduit:emt-53"),
...         ("Hooks", "generic:jhook-4"),
...     )
...     for n, (name, kind) in enumerate(kinds):
...         y = 1000 + 1300 * n
...         points = ((400, y), (length_mm - 400, y))
...         ways.append(Pathway(name, points, product(kind).outer_mm, z, product=kind))
...     return ways
>>> # A room with whatever obstacles you give it
>>> def room(*obstacles, length_mm=9000, ceiling_mm=3900):
...     floor = Floor(
...         "Room", rect(0, 0, length_mm, 4600), ceiling_mm=ceiling_mm, keepouts=list(obstacles)
...     )
...     return Layout(floor)
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=25, elevation_deg=30):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> # Check each kind of pathway on its own, and return what is wrong
>>> def review(layout):
...     kinds = {}
...     for way in layout.pathways:
...         kinds.setdefault(product(way.product).carrier, []).append(way.name)
...     return [i.problem.message for names in kinds.values() for i in route(layout, names).review()]
```

## A closed ceiling between two drop ceilings

A corridor has a drop ceiling. So does the room at the other end. Between them is a lobby with a ceiling of gypsum board.
Nobody will ever lift a tile there, so nothing in it may need a hand: no splice to tighten, no cable to lay, no box to open.

- **Tray** stops just before the closed ceiling. Conduits carry its cables across, and it starts again after. Give them
  every cable the tray may hold one day, since no conduit can be added later.
- **Conduit** runs straight through. Put a pull box at each end, above the drop ceilings, and none between them. Where the
  crossing is too long for one pull, ask for an access door and a box behind it.
- **J-hooks** stop too. Open cable can't be inspected or replaced there, so it crosses in conduit.

Here the tray has 200 cables and the hooks have 60. [Transitions](transitions.md) works out the sizes:

```pycon
>>> from ictdesign.pathways.transitions import through_conduits
>>> # No one can reach above this ceiling, so cables cross it in conduit
>>> closed = Keepout("Closed ceiling", rect(3500, 0, 3000, 4600), "ceiling", 2540, 2565)
>>> tray, conduit, hooks = three(10000)
>>> lobby = room(closed, length_mm=10000)
>>> for way, count, size in ((tray, 200, "emt-103"), (hooks, 60, "emt-78")):
...     crossing = through_conduits(way, closed.outline, [CableLine.of("cat6a", count)], size)
...     print(f"{way.name}: {count} cables in {len(crossing.conduits)} of {size}")
...     lobby.pathways += crossing.pathways
Tray: 200 cables in 3 of emt-103
Hooks: 60 cables in 2 of emt-78
>>> # A conduit needs no change to cross it
>>> lobby.pathways.append(conduit)
>>> # An empty list means no findings
>>> review(lobby)
[]
>>> view = look(lobby)
```

<!-- output: view as closed-ceiling.svg -->
![A ladder and a line of J-hooks change to conduits over a closed ceiling and back again, beside a conduit that runs straight through](images/closed-ceiling.svg)

**Watch for:** the conduits' ends. They come out over the drop ceiling where a person can reach them, no more than 6 in from
the tray or the last hook, with bushings, and bonded to the tray.

## A duct across the route

Go over it if there is room above, since that keeps head room and leaves the duct free to be worked on:

```pycon
>>> # The duct's underside is at 2,600 mm and its top at 2,950 mm
>>> duct = Keepout("Duct", rect(4000, 0, 600, 4600), "duct", 2600, 2950)
>>> crossed = room(duct)
>>> # Each pathway comes back in parts: before, over and after the duct
>>> for way in three():
...     crossed.pathways += go_over(way, duct, climb_deg=45)
>>> review(crossed)
[]
>>> view = look(crossed)
```

<!-- output: view as duct.svg -->
![A ladder, a conduit and a line of J-hooks each going over a duct](images/duct.svg)

- **Tray** climbs on two vertical bends and comes down on two. Cables ride up against the rungs at the top, so tie them.
- **Conduit** spends four 45° elbows: 180°, the whole of one pull. Put a box on one side or the other.
- **J-hooks** need no fitting. The next hook hangs higher, and the bundle climbs to it.

The size of a conduit matters here. A 4 in elbow for telecom turns on a 48 in radius, so it has to climb far higher than a
2 in one to get over the same duct:

```pycon
>>> # A larger conduit needs a longer bend, so it has to rise higher
>>> for kind in ("conduit:emt-53", "conduit:emt-103"):
...     pipe = Pathway("C", ((400, 2300), (8600, 2300)), product(kind).outer_mm, 2700, product=kind)
...     print(kind, "rises", round(go_over(pipe, duct)[1].elevation_mm - 2700), "mm")
conduit:emt-53 rises 350 mm
conduit:emt-103 rises 713 mm
```

Where the ceiling is tight, cross with more conduits of a smaller size.

## A deep beam

A beam reaches the slab, so there is no over. Go under it, if the head room below allows:

```pycon
>>> # A beam up to the ceiling leaves only the way under it
>>> beam = Keepout("Beam", rect(4200, 0, 300, 4600), "beam", 2700, 3900)
>>> under = room(beam)
>>> for way in three():
...     under.pathways += go_under(way, beam)
>>> review(under)
[]
>>> view = look(under, elevation_deg=-25)
```

<!-- output: view as beam.svg -->
![A ladder, a conduit and a line of J-hooks each dipping under a deep beam, seen from underneath](images/beam.svg)

`go_under` refuses to come lower than 7 ft (2134 mm) over a floor where people walk. If the whole ceiling is this low, start
the route under the beams and keep it level. A dip at every beam is work for nothing.

**Never cut or drill a beam** because the route would be easier. Some have openings made for services. Any other hole is
the structural engineer's decision, and in a post-tensioned slab or beam it can be dangerous.

## A column

```pycon
>>> columns = [
...     Keepout(f"Column {n + 1}", rect(4200, 800 + 1300 * n, 400, 400), "column", 0, 3900)
...     for n in range(3)
... ]
>>> hall = room(*columns)
>>> # Pair each pathway with the column in its way
>>> for way, column in zip(three(), columns):
...     hall.pathways.append(go_around(way, column))
>>> review(hall)
[]
>>> plan = pathway_plan(hall)
```

<!-- output: plan as columns.svg -->
![Plan of a ladder, a conduit and a line of J-hooks each stepping around a column](images/columns.svg)

Four turns get around a column in all three. They cost a conduit its whole 180° again, and a tray four fittings. So before
drawing them, try moving the whole line over by the width of the column. That costs nothing.

## A rated wall

The wall is there to hold back fire. What goes through it is a [listed system](tray/penetrations.md), and each pathway has
its own:

```pycon
>>> from ictdesign.pathways.drops import Sleeve
>>> from ictdesign.pathways.firestop import RatedBarrier, penetrations
>>> rated = room()
>>> # A wall with a 2-hour fire rating, across all three pathways
>>> rated.barriers.append(RatedBarrier("Corridor wall", ((4500, 0), (4500, 4600)), 2))
>>> rated.pathways += three()
>>> # One rated opening in the wall for each pathway
>>> rated.pathway_items += [
...     Sleeve("S-1", 4500, 1000, kind="slot", width_mm=450, depth_mm=250, rated=True),
...     Sleeve("S-2", 4500, 2300, diameter_mm=78, rated=True),
...     Sleeve("S-3", 4500, 3600, diameter_mm=103, rated=True),
... ]
>>> review(rated)
[]
>>> for hole in penetrations(rated):
...     print(hole.sleeve, hole.via, "is", hole.penetrant, "and needs a system in", hole.category)
S-1 Tray is cable-tray and needs a system in W-L-4xxx
S-2 Conduit is metallic-conduit and needs a system in W-L-1xxx
S-3 Hooks is cables and needs a system in W-L-3xxx
>>> plan = pathway_plan(rated)
```

<!-- output: plan as wall.svg -->
![Plan of a two hour wall with a slot for the tray and sleeves for the conduit and for the cables from the hooks](images/wall.svg)

- **Tray** goes through a slot larger than itself, or better for telecom, stops on each side of a row of sleeves.
- **Conduit** goes through whole. Seal around it, and inside it around the cables.
- **J-hooks** never carry on through. The last hook is close to the wall, and the cables pass in a sleeve with a bushing on
  each end.

A wall with no rating still needs a neat hole. A wall built to stop sound needs the hole sealed.

## A floor

A tray and a conduit climb. A hook can't: it holds a bundle from below, and a cable that hangs past it is held by nothing.
So the hooks hand over to a conduit or a riser tray:

```pycon
>>> # The slab above, with one opening for all three risers
>>> slab = Keepout(
...     "Slab", rect(0, 0, 9000, 4600), "slab", 3900, 4100, openings=(rect(4000, 600, 800, 3400),)
... )
>>> shaft = Keepout("Shaft wall", rect(4900, 0, 150, 4600), "wall", 0, 6500)
>>> # Join a run on each level at x = 4,500 mm, where the riser goes up
>>> def floors():
...     both = room(slab, shaft)
...     for low in three():
...         y = low.points[0][1]
...         pipe = low.name == "Hooks"
...         kind = "conduit:emt-78" if pipe else low.product
...         # Hooks can't climb, so they hand over to a conduit before the riser
...         if pipe:
...             both.pathways.append(replace(low, points=((400, y), (3000, y))))
...         start = 3100 if pipe else 400
...         one = replace(low, product=kind, width_mm=product(kind).outer_mm)
...         both.pathways += [
...             replace(one, name=f"{low.name} up", points=((start, y), (4500, y))),
...             replace(
...                 one, name=f"{low.name} above", points=((4500, y), (8600, y)), elevation_mm=6800
...             ),
...         ]
...     return both
>>> from dataclasses import replace
>>> up = floors()
>>> review(up)
[]
>>> model = ifc_model(up, detail="fine", share=True)
>>> model.spaces = []
>>> # Leave the slab out of the picture, so the risers show
>>> model.elements = [part for part in model.elements if part.name != "Slab"]
>>> view = model_view(model, azimuth_deg=335, elevation_deg=20, labels=False)
```

<!-- output: view as floors.svg -->
![A ladder, a conduit, and hooks that change to a conduit, all rising beside a wall to the floor above, with the slab hidden](images/floors.svg)

Ask the review what it thinks of hooks that go straight up, and it says why not:

```pycon
>>> # What goes wrong when hooks try to climb
>>> climb = room(ceiling_mm=7800)
>>> climb.pathways += [
...     Pathway("H-1", ((400, 1000), (4500, 1000)), 101.6, 2700, product="generic:jhook-4"),
...     Pathway("H-2", ((4500, 1000), (8600, 1000)), 101.6, 6700, product="generic:jhook-4"),
... ]
>>> review(climb)
['H-1 to H-2 goes straight up 4000 mm: a hook holds cable from below, not cable that hangs past it. Take the cables up in a conduit or a tray.']
```

## Equipment that needs access

An air valve box, a fan or a damper looks like something to go over. But a person has to open its door, take out its
filter or reset its link. Draw that space as part of the obstacle, and go around both:

```pycon
>>> # The valve, and the space in front of it that has to stay clear
>>> box = Keepout("Air valve", rect(4000, 1900, 900, 500), "equipment", 2600, 2950)
>>> access = Keepout("Access", rect(4000, 2400, 900, 760), "clearance", 0, 3900)
>>> plant = room(box, access, ceiling_mm=3900)
>>> # Send the conduit round the two as if they were one
>>> both = Keepout("Air valve and access", rect(4000, 1900, 900, 1260), "clearance", 0, 3900)
>>> tray, conduit, hooks = three()
>>> plant.pathways += [tray, go_around(conduit, both), hooks]
>>> review(plant)
[]
>>> plan = pathway_plan(plant)
```

<!-- output: plan as access.svg -->
![Plan of a conduit that goes around an air valve and the space in front of it, between a tray and a line of hooks](images/access.svg)

The same goes for the tray itself. Keep 12 in (300 mm) clear above it to lay cables, and a way to reach one side.

## A lower ceiling

Where the structure or the ceiling steps down, the route comes down *before* the step, on the side where there is room to
work, and stays down:

```pycon
>>> # The structure drops, so the pathways drop from 3,200 to 2,500 mm before it
>>> low = Keepout("Low structure", rect(5200, 0, 3800, 4600), "beam", 2850, 3900)
>>> stepped = room(low)
>>> for way in three(z=3200):
...     # Two parts that meet at x = 4,000 mm become one run with a riser
...     (x0, y), (x1, _) = way.points
...     stepped.pathways += [
...         replace(way, points=((x0, y), (4000, y))),
...         replace(way, name=f"{way.name} low", points=((4000, y), (x1, y)), elevation_mm=2500),
...     ]
>>> review(stepped)
[]
>>> view = look(stepped, elevation_deg=-25)
```

<!-- output: view as lower-ceiling.svg -->
![A ladder, a conduit and a line of J-hooks coming down before a low structure and running on below it, seen from underneath](images/lower-ceiling.svg)

## An expansion joint in the building

A long building is built in parts that move. Everything that crosses the joint between them has to move too, often by an
inch or more, and in more than one direction:

- **Tray:** an expansion splice at the joint, set open for the day's temperature, with a bonding jumper on each side rail. Or
  stop the tray on each side, and let the cables cross in a loose loop. See [splicing](tray/splicing.md).
- **Conduit:** an expansion and deflection fitting, with its own jumper. An ordinary coupling breaks.
- **J-hooks:** a hook on each side of the joint, on its own part of the building, and slack between them.

Never fix one support to both sides. Ask the structural engineer how far the joint moves.

## Exit stairs and elevator shafts

Some places aren't on offer. An exit stair is built to stay free of smoke, so almost nothing may pass through its walls but
what serves the stair itself. An elevator's shaft is only for the elevator. Take the route around both:

```pycon
>>> # Go round a stair on the level, in two square turns
>>> stair = Keepout("Exit stair", rect(3500, 0, 2400, 3200), "wall", 0, 3900)
>>> core = Layout(Floor("Core", rect(0, 0, 9000, 7000), ceiling_mm=3900, keepouts=[stair]))
>>> for name, kind, x, y0, y1 in (
...     ("Conduit", "conduit:emt-53", 2800, 1700, 3800),
...     ("Tray", "generic:ladder-12x4", 2000, 2500, 4600),
... ):
...     points = ((400, y0), (x, y0), (x, y1), (8600, y1))
...     core.pathways.append(Pathway(name, points, product(kind).outer_mm, 2700, product=kind))
>>> review(core)
[]
>>> plan = pathway_plan(core)
```

<!-- output: plan as stair.svg -->
![Plan of a tray and a conduit that go around an exit stair](images/stair.svg)

## Sprinklers, lights and power

- **Sprinklers.** Nothing hangs from their pipes. A wide tray can also shade the floor from a head above it, so show the
  route to the fire protection engineer early.
- **Lights and access tiles.** Tiles have to lift out, and lights are changed from below. Leave the space over both.
- **Power.** Cross it at a right angle. Where the two run side by side, keep the distance your standard and the maker of
  the cable ask for. Steel conduit and a [solid tray](tray/solid.md) with a cover can shorten it.

## When there are too many

Count the bends and the fittings. If a route needs an obstacle solved every few meters, the route is wrong, not the
obstacles. Try the other side of the corridor, a lower level, or another kind of pathway for part of the way.
[Transitions](transitions.md) shows how to change over.

---

Sources: University of Colorado Boulder, [D7010 IT pathways](https://www.colorado.edu/facilities-standards/media/52)
(conduits over hard ceilings, and how close they end to a tray); ANSI/TIA-569 (supports, bends and length of a pull);
NFPA 70, 300.11 (supports), 300.21 (firestop) and 300.22 (air spaces); NFPA 13 (sprinklers); International Building Code,
sections 1023 (exit stairs) and 713 (shafts); ASME A17.1 (elevator shafts);
[`pathways.moves`](../../../reference/pathways/moves.md) and
[`pathways.transitions`](../../../reference/pathways/transitions.md).

The figures and clauses cited here are still to be validated: check them against the documents and the code your project
follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
