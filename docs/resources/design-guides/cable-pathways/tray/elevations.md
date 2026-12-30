# Changing elevation

A tray changes level in one of two ways: along a **slope**, between two shallow bends, or **straight up** between
two 90° bends. The slope is kinder to the cables. The 90s take the least floor.

## The words

- An **inside** vertical bend turns the tray up from level. The cables lie inside the curve.
- An **outside** vertical bend turns it down. The cables ride over the curve, and pull against its rungs.
- A rise needs one of each: inside at the bottom, outside at the top.

## Slope or straight up

`climb_deg` says how two trays in line change level. The same rise at each angle:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.components import components
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> ladder = "generic:ladder-12x4"
>>> room = Layout(Floor("Room", rect(0, 0, 7000, 7000), ceiling_mm=4600))
>>> # The same climb at four angles
>>> for n, climb_deg in enumerate((30, 45, 60, 90)):
...     y = 1000 + n * 1600
...     room.pathways += [
...         Pathway(
...             f"{climb_deg} low",
...             ((500, y), (3500, y)),
...             304.8,
...             2600,
...             product=ladder,
...             climb_deg=climb_deg,
...         ),
...         # A run that ends where another starts, higher up, climbs to it
...         Pathway(f"{climb_deg} high", ((3500, y), (6500, y)), 304.8, 3500, product=ladder),
...     ]
>>> # The tray each climb needs, and the floor length it takes
>>> for riser in components(room):
...     if riser.kind == "riser":
...         (x0, *_), (x1, *_) = riser.points
...         print(f"{riser.key}: {riser.length_mm:.0f} mm of tray, {abs(x1 - x0):.0f} mm along")
riser:30 high:v0+30 low:v1: 1609 mm of tray, 1394 mm along
riser:45 high:v0+45 low:v1: 978 mm of tray, 692 mm along
riser:60 high:v0+60 low:v1: 629 mm of tray, 314 mm along
riser:90 high:v0+90 low:v1: 189 mm of tray, 0 mm along
>>> view = look(room, 20, 25)
```

<!-- output: view as climbs.svg -->
![Four ladders climbing 900 mm: at 30, 45 and 60 degrees and straight up](images/climbs.svg)

| | 30° | 45° | 60° | 90° |
| --- | --- | --- | --- | --- |
| Length along the route | Most | | | Least |
| Cables stay put by themselves | Yes | Yes, tie them | No, tie them | No, tie every few feet |
| Laying cables in | Easy | Easy | Awkward | From a ladder, by hand |
| Use for | Pulled and heavy cables | Most offsets | Tight places | Up and over, risers |

If the two levels are too close for the angle you ask, both bends would overlap. `check_moves` calls that
`tray-short`, and the answer is a shallower angle.

## Over an obstacle

`go_over` cuts the route in three and finds the level from the obstacle's top, the clearance and the tray. With a
ceiling, it also keeps room above to lay cables in:

```pycon
>>> from ictdesign.pathways.moves import MoveError, check_moves, go_over, go_under
>>> from ictdesign.spaces.floor import Keepout
>>> # The duct fills the height from 2,500 to 2,900 mm
>>> duct = Keepout("Duct", rect(4000, 0, 600, 3000), "duct", 2500, 2900)
>>> tray = Pathway("T-1", ((500, 1500), (8500, 1500)), 304.8, 2600, product=ladder)
>>> # The tray comes back in three parts: before, over and after
>>> over = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3800, keepouts=[duct]))
>>> over.pathways += go_over(tray, duct, climb_deg=45, ceiling_mm=3800)
>>> [(way.name, way.elevation_mm) for way in over.pathways]
[('T-1', 2600), ('T-1 over Duct', 3000), ('T-1 after Duct', 2600)]
>>> check_moves(over)
[]
>>> view = look(over)
```

<!-- output: view as over-45.svg -->
![A ladder climbing at 45 degrees over a duct and down again](images/over-45.svg)

## Up and over with two 90s

Where the obstacle is close to a wall, or the ceiling is crowded on both sides, go straight up:

```pycon
>>> # The same duct, straight up and over
>>> tight = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=4400, keepouts=[duct]))
>>> tight.pathways += go_over(tray, duct, climb_deg=90)
>>> [(way.name, way.elevation_mm) for way in tight.pathways]
[('T-1', 2600), ('T-1 over Duct', 3312), ('T-1 after Duct', 2600)]
>>> view = look(tight)
```

<!-- output: view as over-90.svg -->
![A ladder going straight up, across the duct and straight down on 90 degree bends](images/over-90.svg)

The tray ends up higher than at 45°, because two 90° bends need their own height between them. That is the
detail most often missed: with a 12 in inside radius and a 4 in tray, two 90s can't rise less than about 28 in
(711 mm). Below that, use a slope.

```pycon
>>> # Under a low ceiling there is no room, and the library says so
>>> try:
...     go_over(tray, duct, climb_deg=90, ceiling_mm=3650)
... except MoveError as error:
...     print(error)
T-1 over Duct needs 64 mm more height under the ceiling for the tray and 300 mm of room over it.
```

## Under

Going under costs head room, so `go_under` won't go below 7 ft (2134 mm) unless told to:

```pycon
>>> # The beam reaches the ceiling, so the tray goes under it
>>> beam = Keepout("Beam", rect(4000, 0, 300, 3000), "beam", 2650, 3300)
>>> below = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3300, keepouts=[beam]))
>>> below.pathways += go_under(tray, beam)
>>> [(way.name, way.elevation_mm) for way in below.pathways]
[('T-1', 2600), ('T-1 under Beam', 2391), ('T-1 after Beam', 2600)]
>>> view = look(below)
```

<!-- output: view as under-beam.svg -->
![A ladder dipping under a beam and rising again](images/under-beam.svg)

A dip collects water and dust in a solid tray. Drain it, or go over.

## Watch for

- **Which way the cables pull.** On an outside bend they press down on the rungs, so use a solid or closely spaced
  bottom there for small cables.
- **Supports at both ends of the change**, within 2 ft (0.6 m) of each fitting.
- **Hinged splices** can make a small change of level without fittings. They bend at a point and not along a
  curve, so check the cables' radius, and bond across each one.

---

Sources: ABB Thomas & Betts, [metal cable tray technical
information](https://tnb.ca.abb.com/en/pdf-catalogues/cable-tray-systems/tnb-cable-tray/Technical_information.pdf),
p. A24 for supports at fittings; [`pathways.moves`](../../../../reference/pathways/moves.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
