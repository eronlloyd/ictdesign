# Turning and getting around obstacles

A turn is where cables are pulled hardest, bent tightest and stacked deepest. Its radius is chosen for the cables,
and its angle for what makers sell.

## Radius

Pick the inside radius from the largest cable you may ever lay, not from the one on today's list. Trays are
commonly made to turn at 12, 24, 36 or 48 in (305 to 1220 mm). Cables on the inside of the turn follow that
radius almost exactly.

```pycon
>>> from ictdesign.units import in_to_mm
>>> # Diameter, how many diameters it may bend round, and the cable
>>> for od_mm, times, what in (
...     (7.3, 4, "Category 6A"),
...     (20, 10, "A 20 mm fiber trunk"),
...     (45, 12, "A 45 mm power cable"),
... ):
...     need = od_mm * times
...     # The smallest fitting that is wide enough
...     made = next(r for r in (12, 24, 36, 48) if in_to_mm(r) >= need)
...     print(f"{what} needs {need:.0f} mm: {made} in")
Category 6A needs 29 mm: 12 in
A 20 mm fiber trunk needs 200 mm: 12 in
A 45 mm power cable needs 540 mm: 24 in
```

The multiples are examples. Use the ones on the cable's data sheet, for the cable under tension.

## Angle

Fittings are made at 30°, 45°, 60° and 90°. Drawing any other angle means someone will cut metal on site, or move
the tray to suit the fitting. A basket is the exception, since it is cut and bent there anyway.

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.moves import check_moves
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # Two turns, one at an odd angle and one at 45 degrees
>>> def bent(product):
...     room = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
...     ways = ((500, 1000), (4000, 1000), (7800, 3860)), ((500, 3000), (4000, 3000), (6000, 5000))
...     for name, points in zip(("T-1", "T-2"), ways):
...         room.pathways.append(Pathway(name, points, 304.8, product=product))
...     return room
>>> for problem in check_moves(bent("generic:ladder-12x4")):
...     print(problem.message)
T-1 turns 37 degrees, and bends are commonly made at 30, 45, 60 and 90: move the turn.
>>> # Basket is cut and bent on site, so any angle works
>>> check_moves(bent("generic:basket-12x4"))
[]
>>> plan = pathway_plan(bent("generic:ladder-12x4"))
```

<!-- output: plan as turns.svg -->
![Two ladders in plan: one bent at an odd angle, one at 45 degrees](images/turns.svg)

## One 90 or two 45s

| | One 90° | Two 45° |
| --- | --- | --- |
| Room it takes | A square corner | Cuts the corner, and may miss something there |
| Pull on the cables | Higher | Lower, with a straight to rest on between |
| Fittings and supports | One, and three supports | Two, and five supports |
| Use for | Laid cables, tight corners | Pulled cables, large cables, long runs |

## Around an obstacle

Four bends take the tray out, past and back to its line. The design is in the distances: the bends must *start*
early enough that the edge of the tray, not its centerline, keeps its clearance along the whole sweep.
`go_around` works those out, and picks the nearer side:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.moves import go_around
>>> from ictdesign.spaces.floor import Keepout
>>> # A column in the way, from the floor to the ceiling
>>> column = Keepout("Column B2", rect(4000, 1300, 400, 400), "column", 0, 3600)
>>> # Draw the tray straight, then let the library take it round
>>> straight = Pathway(
...     "T-1",
...     ((500, 1700), (8500, 1700)),
...     product="generic:ladder-12x4",
...     width_mm=304.8,
...     elevation_mm=2700,
... )
>>> past = go_around(straight, column, turn_deg=45)
>>> past.points
((500, 1700), (3258.2, 1700), (3610.6, 2052.4), (4789.4, 2052.4), (5141.8, 1700), (8500, 1700))
>>> room = Layout(Floor("Room", rect(0, 0, 9000, 3400), ceiling_mm=3600, keepouts=[column]))
>>> room.pathways.append(past)
>>> check_moves(room)
[]
>>> plan = pathway_plan(room)
```

<!-- output: plan as around-plan.svg -->
![A ladder in plan leaving its line at 45 degrees, passing a column and coming back](images/around-plan.svg)

```pycon
>>> view = look(room)
```

<!-- output: view as around.svg -->
![The same ladder going round the column in three dimensions, hung on trapezes](images/around.svg)

By default it leaves 200 mm (8 in) between the tray and the column. A trapeze's strut and rods stand about 5 in
(127 mm) outside the tray, and they need to miss the column too.

Turns of 30° pull more gently and take about twice the length. When the route has no room for the move, the
function says so instead of drawing something that can't be built:

```pycon
>>> from ictdesign.pathways.moves import MoveError
>>> # A run that is too short for the four bends
>>> short = Pathway("T-2", ((3400, 1700), (5000, 1700)), 304.8, product="generic:ladder-12x4")
>>> try:
...     go_around(short, column)
... except MoveError as error:
...     print(error)
T-2 is 331 mm too short to go around Column B2 at 45 degrees: turn sooner, use a tighter bend, or move the route.
```

## Watch for

- **Bends back to back.** Leave a straight between them, long enough for its splice and a support.
- **The far side.** Check the outside of the sweep against walls and rods too.
- **Cables cutting the corner.** Pulled cables ride up the inside rail and can climb out. Lay them, or use rollers.

---

Sources: fitting angles as described for NEMA BI 50015 (formerly VE 1) in makers' catalogs;
[`data/tray_fittings.toml`](../../../../reference/data/tray_fittings.md);
[`pathways.moves`](../../../../reference/pathways/moves.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
