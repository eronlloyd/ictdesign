# Changing elevation, and risers

An elbow doesn't know which way is up. The same 45 that steps around a column climbs over a duct, and the same 90 that
turns a corner starts a riser. Every one of them counts toward the 180 degrees of a pull.

## Over an obstacle

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.components import product
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A conduit by its size: 53 is metric size 53, or 2 in
>>> def conduit(name, points, kind="emt-53", z=2700):
...     od_mm = product(f"conduit:{kind}").outer_mm
...     return Pathway(name, points, od_mm, z, product=f"conduit:{kind}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=30):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.moves import go_over, go_under
>>> from ictdesign.pathways.review import route
>>> # The duct fills the height from 2,500 to 2,900 mm
>>> duct = Keepout("Duct", rect(4000, 0, 600, 3000), "duct", 2500, 2900)
>>> over = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3800, keepouts=[duct]))
>>> # The conduit comes back in three parts: before, over and after
>>> over.pathways += go_over(conduit("C-1", ((500, 1500), (8500, 1500))), duct, climb_deg=45)
>>> [(way.name, round(way.elevation_mm)) for way in over.pathways]
[('C-1', 2700), ('C-1 over Duct', 3000), ('C-1 after Duct', 2700)]
>>> from ictdesign.pathways.drops import pull_runs
>>> # Length and bends of each pull, from end to end
>>> pull_runs(over)
[(('C-1', 'C-1 over Duct', 'C-1 after Duct'), [('C-1 start', 'C-1 after Duct end', 8.248, 180.0)])]
>>> view = look(over)
```

<!-- output: view as over-45.svg -->
![A conduit that climbs over a duct on 45 degree elbows and comes down again](images/over-45.svg)

`pull_runs` follows the cable through all three pathways and adds up the climb. Four 45s are 180 degrees: this is one pull,
and there is nothing left in it for a corner.

## Up and over with two 90s

It takes the least floor, and it is the wrong answer for conduit: four 90s are 360 degrees, twice what one pull may have.

```pycon
>>> # Straight up and down takes four bends of 90 degrees
>>> tight = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=4600, keepouts=[duct]))
>>> tight.pathways += go_over(conduit("C-1", ((500, 1500), (8500, 1500))), duct, climb_deg=90)
>>> for issue in route(tight, [way.name for way in tight.pathways]).review():
...     print(issue.problem)
error (pull): Conduit C-1 runs 9.519 m with 360° of bends from C-1 start to C-1 after Duct end; put a pull box in so each section is at most 30 m and 180°.
>>> view = look(tight)
```

<!-- output: view as over-90.svg -->
![A conduit that goes straight up, over a duct and straight down on four 90 degree elbows](images/over-90.svg)

If there is no room for the 45s, put a pull box on top, where a person can reach it.

## Under

```pycon
>>> # The beam reaches the ceiling, so the conduit goes under it
>>> beam = Keepout("Beam", rect(4000, 0, 300, 3000), "beam", 2650, 3300)
>>> below = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3300, keepouts=[beam]))
>>> below.pathways += go_under(conduit("C-1", ((500, 1500), (8500, 1500))), beam)
>>> [(way.name, round(way.elevation_mm)) for way in below.pathways]
[('C-1', 2700), ('C-1 under Beam', 2477), ('C-1 after Beam', 2700)]
>>> view = look(below, elevation_deg=-20)
```

<!-- output: view as under-beam.svg -->
![A conduit that dips under a beam and rises again, seen from underneath](images/under-beam.svg)

A dip outdoors, or in a cold place, fills with water. Give it a drain, or keep it level.

## Up a wall

```pycon
>>> wall = Keepout("Wall", rect(4300, 0, 150, 3000), "wall", 0, 6500)
>>> tall = Layout(Floor("Riser", rect(0, 0, 8000, 3000), ceiling_mm=7600, keepouts=[wall]))
>>> # Two runs that meet at one point on two levels make a riser
>>> tall.pathways += [
...     conduit("C-1", ((500, 1500), (4000, 1500))),
...     conduit("C-1 above", ((4000, 1500), (7500, 1500)), z=6800),
... ]
>>> for run, sections in pull_runs(tall):
...     print(run, sections)
('C-1', 'C-1 above') [('C-1 start', 'C-1 above end', 11.1, 180.0)]
>>> view = look(tall, 335, 15)
```

<!-- output: view as riser.svg -->
![A conduit that turns up a wall, strapped to it on struts, and runs on above it](images/riser.svg)

- **Support:** struts on the wall hold the riser, one near each elbow and the rest at the code's distance.
- **Weight:** in a tall riser the cable hangs from its top. The code asks for a support in the box there once the drop is
  long enough. A split grip in the top box does it.
- **Which way to pull:** down, from the reel upstairs, when there is a choice. Then gravity helps.

## Between floors

The riser goes through the slab in a sleeve, sealed around the pipe and inside it. [Ends, walls and floors](penetrations.md)
has that. Stub the conduit up a few inches above the floor, so that a spill doesn't drain into it.

## Watch for

- **The size.** Big elbows need big rises. A 4 in conduit on 48 in elbows can't step up by less than about 28 in (713 mm) on
  45s.
- **The box you will need** after every 180 degrees, in a place someone can reach.

---

Sources: NFPA 70, 300.19 (cables in a riser) and 344.26, 352.26 and 358.26 (bends); ANSI/TIA-569; [`pathways.moves`](../../../../reference/pathways/moves.md) and [`pathways.drops`](../../../../reference/pathways/drops.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
