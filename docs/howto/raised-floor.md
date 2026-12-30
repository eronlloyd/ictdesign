---
index: 134
group: "Spaces and data halls"
summary: "frame a raised floor from its tile grid and check it: the pedestals, stringers and cut panels it takes, what the cabinets put on each panel and pedestal, whether a heavy rack may roll in, and which tiles need a stronger panel."
---

# Frame a raised floor and check its loads

Many colocation halls still stand on a raised floor, and the racks that go into them get heavier.
This recipe frames the floor of a small cage with
[`spaces.raised_floor`](../reference/spaces/raised_floor.md), puts a row of heavy cabinets on it and
finds where the floor is too weak. The panels' ratings are in
[`raised_floors.toml`](../reference/data/raised_floors.md), each with its maker's document.

The ratings were read from those documents and wait for a second check. The floor's maker and the
structural engineer decide what a floor may carry. Use the results to know what to ask them.

## Frame the floor

The cage is 24 ft by 18 ft 6 in with a building column in it. The floor has 2 ft panels, 24 in over
the slab. The walls don't fall on the tile lines, so the last row is cut:

```pycon
>>> from ictdesign.spaces.floor import Grid, rect
>>> from ictdesign.spaces.raised_floor import RaisedFloor, framing_plan
>>> # One foot in millimeters
>>> FT = 304.8
>>> # A cage with a column in it
>>> cage = rect(0, 0, 24 * FT, 18.5 * FT)
>>> column = (15.5 * FT, 11.5 * FT, 16.5 * FT, 12.5 * FT)
>>> floor = RaisedFloor(cage, Grid(pitch_mm=2 * FT), height_mm=2 * FT, columns=(column,))
>>> # How many tiles, and how many are cut
>>> len(floor.tiles), sum(t.cut for t in floor.tiles)
(120, 16)
>>> # What to order
>>> for part, count in floor.parts():
...     print(count, part)
120 Steel panel filled with concrete, 1,250 lb
142 Pedestal, 609.6 mm floor
125 Stringer, 1219.2 mm
```

`height_mm` is from the slab to the top of the panels. A grid may start at any real tile's corner:
give that corner as the `Grid`'s `origin_mm`, and the tiles are cut at the other walls too. A
column that stands on a tile corner, as this one does, takes that corner's pedestal away.

## Put the cabinets on it

Seven cabinets stand in a row, 600 mm wide and 1,200 mm deep. Five of them weigh 1,470 kg, about
what a full rack-scale GPU system does, and two hold the network and weigh 700 kg:

```pycon
>>> from ictdesign.spaces.raised_floor import FloorLoad, check_loads
>>> # Seven cabinets, five of them heavy
>>> row = [
...     FloorLoad(f"A{n + 1}", (4 * FT + n * 600, 4 * FT, 4 * FT + (n + 1) * 600, 4 * FT + 1200), kg)
...     for n, kg in enumerate([1470] * 5 + [700] * 2)
... ]
>>> # Will the floor hold them?
>>> result = check_loads(floor, row)
>>> result.ok
True
>>> # Yes, but ten tiles need a closer look
>>> len(result.problems)
10
>>> # What one of them says
>>> print(result.problems[0].message)
AC03: the feet of A1 may add up to 8.01 kN (1,800 lb); the panel is rated for 5.56 kN (1,250 lb) on one spot. Ask its maker, or lay a stronger one.
>>> d = framing_plan(floor, row, title="Cage floor, 1,250 lb panels")
```

<!-- output: d as raised-floor-1250.svg -->
![The cage's floor framing in plan: panels on pedestals and stringers, a cut row at the bottom, a column over one tile corner, and a row of seven cabinets with the ten tiles under the five heavy ones in amber](images/raised-floor-1250.svg)

No single foot is over the panel's design load, so nothing is an error. But each heavy cabinet has
two feet on one tile, and together they are over it. Makers rate a panel for a load on one spot and
don't say what it carries on two, so this is a warning and a question for the maker.

A cabinet rarely stands evenly, so any one of its feet is taken to carry up to a third of it, and the
others the rest. When you know its center of gravity in the plan, give it as `center` and the feet
share the weight as it says:

```pycon
>>> box = (0, 0, 600, 1200)
>>> loads = [FloorLoad("A1", box, 1470), FloorLoad("A1", box, 1470, center=(300, 600))]
>>> [round(load.foot_kn, 2) for load in loads]
[4.8, 3.6]
```

Without the real cabinet's drawing, a cabinet stands on four feet, 75 mm in from its sides. Give
`feet` when you know where they are.

## Look at the pedestals and the slab

Each foot goes on to the four pedestals around it, with their share of the panels:

```pycon
>>> # The most on one pedestal, and what it can hold
>>> result.heaviest.load_kn, round(floor.under.pedestal_kn, 1)
(8.31, 26.7)
```

The pedestals have plenty left. `result.pedestals` has the most that each one may carry, for the
structural engineer to check the slab with. They don't all have it at once, so together they come to
more than the cabinets weigh.

## Roll them in

A cabinet stands on four feet but may roll on two: when the floor isn't quite level, one wheel can
carry half of it. A panel also takes less from a wheel than from a foot:

```pycon
>>> from ictdesign.spaces.raised_floor import check_move, panels_for
>>> # Rolling a heavy cabinet over it
>>> for problem in check_move(floor, "GPU cabinet", 1470):
...     print(problem.message)
GPU cabinet: one wheel may carry 7.21 kN (1,620 lb), over the 4.45 kN (1,000 lb) a panel takes for 10 passes.
>>> # A light one is fine
>>> check_move(floor, "Network cabinet", 700)
[]
```

So the way in decides, not the place the cabinet ends up in. Ask which panels do take it:

```pycon
>>> # Panels strong enough for it
>>> for p in panels_for(point_kn=8.01, rolling_kn=7.21):
...     print(p.slug, "-", p.label)
concrete-2500 - Steel panel filled with concrete, 2,500 lb
composite-2500 - Reinforced concrete panel in a steel pan, 2,500 lb
concrete-3000 - Steel panel filled with concrete, 3,000 lb
```

No panel here rated for 2,000 lb takes that wheel, although no foot of the standing cabinet puts
more than two thirds as much on the floor.

`passes` counts how often a wheel crosses the same panel. Over 10, the lower rating for 10,000
passes holds. The other ways to get a heavy cabinet in are plates over the panels, or the maker's
advice on extra pedestals.

## Change only the tiles that need it

A retrofit seldom changes the whole floor. Lay stronger panels under the heavy cabinets, and
airflow panels in front of them:

```pycon
>>> # Stronger panels under the feet, and grates in the aisle
>>> strong = {t: "concrete-2500" for t in (p.refs[0] for p in result.problems)}
>>> grates = {f"A{c}05": "grate-1000" for c in "CDEFG"}
>>> mixed = RaisedFloor(cage, floor.grid, 2 * FT, changed={**strong, **grates}, columns=(column,))
>>> for part, count in mixed.parts()[:3]:
...     print(count, part)
105 Steel panel filled with concrete, 1,250 lb
10 Steel panel filled with concrete, 2,500 lb
5 Aluminum grate, 56% open, 1,000 lb
>>> # An empty result: nothing left to ask
>>> check_loads(mixed, row).problems
()
>>> d = framing_plan(mixed, row, title="Stronger panels under the GPU cabinets")
```

<!-- output: d as raised-floor-mixed.svg -->
![The same floor with nothing amber: stronger panels in green under the five heavy cabinets and five blue airflow panels in front of them](images/raised-floor-mixed.svg)

Panels of two makers, or of two thicknesses, don't always fit the same pedestals. Take the stronger
panel from the maker of the floor that is there, and ask whether it needs heavier stringers: the
3,000 lb panel does. The cabinets still have to cross the 1,250 lb
panels on their way in, so that way needs stronger panels or plates too.
[Bring racks in over a raised floor](raised-floor-access.md) finds which ones.

## Use the ratings in a layout

A [`Layout`](../reference/spaces/floor.md) with a raised floor gives its outline, grid, columns and
perforated tiles to `RaisedFloor.of`. The other way round, `structure` gives the panel's ratings to
the layout, where `Layout.check` and the [equipment routes](equipment-routes.md) read them:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout
>>> # The same floor in a room plan
>>> layout = Layout(Floor("Cage", cage, structure=floor.structure(), grids=(floor.grid,)))
>>> layout.floor.structure.concentrated_kn, layout.floor.structure.rolling_kn
(5.56, 4.448)
>>> # Its height comes back from the plan
>>> RaisedFloor.of(layout).height_mm
609.6
```

Where the maker gives no uniform load, `structure` keeps the layout's own default of 7.2 kN/m².

## Learn more

- [Cool a room through a raised floor](raised-floor-airflow.md): airflow panels for each cold aisle.
- [Run trays under a raised floor](underfloor-pathways.md): trays clear of the pedestals, crossings and
  cable cutouts.
- [Move equipment through a hall](equipment-routes.md): the way a cabinet takes from the door.
- [Lay out a data hall](floor-plan.md): floors, tile grids and rows of racks.
- [Carry a pod's pathways on a floor-supported racking](pod-racking.md): its posts need a way
  through a raised floor to the slab.
- [Put a hall plan on a raised floor](raised-floor-hall.md): a planned hall's cabinets, way in and racking
  posts, checked tile by tile.
- [Fit a cage onto an existing raised floor](raised-floor-retrofit.md): all of these checks on one job, with an
  IFC model of the floor.
