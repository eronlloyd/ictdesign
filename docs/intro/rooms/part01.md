# Telecom rooms, part 1: the sites and their rooms

This is the first part of a tutorial that designs the telecommunications spaces of two sites
from the floor up. By the end of the series each site will have an entrance room, a meet-me
room and a telecommunications room (TR), with racks, devices and cabling down to every port.
The two sites will also be joined by a data center interconnect (DCI). Along the way you'll
check each design the way a reviewer would.

The series has nine parts:

1. **The sites and their rooms** (this part): floors, rooms, how they serve each other, room
   sizes, walls and doors.
2. Walls and backboards.
3. Racks, managers and runway.
4. Devices, port by port.
5. The meet-me room.
6. Cabling the rooms.
7. Simulate the links.
8. The DCI.
9. Hand it off: NetBox, the drawing set, the bill of materials and IFC.

Each code block is a Python session you can follow along in, and each one is run as a test, so
the output shown here is what you'll see. If you haven't installed the library yet, see
[Installation](../install.md). The [quick start tutorial](../tutorial01.md) is a shorter
introduction to the library.

## What we're building

Site A is a one-story office building, 32 m by 24 m. Its telecommunications core runs along
the west wall:

- the **entrance room** (ER), where the access providers' cables come into the building and
  are handed off at their demarcation points;
- the **meet-me room** (MMR), where providers and tenants meet on their own frames and are
  joined by cross-connects;
- the **telecommunications room** (TR), which serves the offices on the floor.

Site B, across town, has the same three rooms. In part 8 the two meet-me rooms will be joined
by leased dark fiber.

## The floor and its spaces

A [`Floor`](../../reference/spaces/floor.md) is the outline of one story, in millimeters, with x
to the east and y to the south (down the page). `rect(x, y, width, depth)` gives a rectangle
from its north-west corner. The `code` names the floor in identifiers, as ANSI/TIA-606 does: the
first floor of site A is `A1`.

Each room is a [`Space`](../../reference/spaces/floor.md) of a kind. The kind sets its
abbreviation, its color on the plan and which kinds of spaces it may be cabled from. A space's
`served_by` names the space its cabling comes from:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> floor = Floor("Site A, level 1", rect(0, 0, 32000, 24000), code="A1")
>>> # Each room says which room serves it, from the entrance room out
>>> er = Space("entrance-room", "ER-A", rect(0, 0, 4000, 4000))
>>> mmr = Space("meet-me-room", "MMR-A", rect(0, 4000, 4000, 5000), served_by=er)
>>> tr = Space("telecommunications-room", "TR-A1", rect(4000, 0, 3000, 2400), served_by=er)
>>> offices = Space("work-area", "Offices", rect(7000, 0, 25000, 24000), served_by=tr)
>>> site_a = Layout(floor, [er, mmr, tr, offices])
>>> [(s.abbreviation, s.name, s.area_m2) for s in site_a.spaces]
[('ER', 'ER-A', 16.0), ('MMR', 'MMR-A', 20.0), ('TR', 'TR-A1', 7.2), ('WA', 'Offices', 600.0)]

```

A [`Layout`](../../reference/spaces/floor.md) holds a floor and everything placed on it: its
spaces now, and its racks, pathways and outlets in later parts. `check()` finds what doesn't
fit. Here it checks the hierarchy: each space must be cabled from a kind of space that may serve
it. The offices are served from a TR, the TR and the meet-me room from the entrance room, so
nothing is wrong:

```pycon
>>> # An empty list means nothing is wrong
>>> site_a.check()
[]

```

Had the offices named the meet-me room instead, `check()` would say which kinds may serve a
work area:

```pycon
>>> # Break the chain on purpose, and read what the check says
>>> offices.served_by = mmr
>>> [p.message for p in site_a.check()]
['Offices (WA) is cabled from MMR-A (MMR), but WAs are cabled from TR or TE.']
>>> # Put it back
>>> offices.served_by = tr

```

## Size the rooms

A TR has to be large enough for the floor area it serves.
[`spaces.sizing`](../../reference/spaces/sizing.md) holds each TR to the least inside dimensions
for that area, from [`room_sizing.toml`](../../reference/data/room_sizing.md), which cites
ANSI/TIA-569. An entrance room is held to its least area, and both to the least clear height.
The offices are 600 m², and the first sketch of the TR is too shallow for them:

```pycon
>>> from ictdesign.spaces.sizing import check as check_sizing
>>> from ictdesign.spaces.sizing import served_m2
>>> # The floor this room serves, and whether the room is large enough for it
>>> served_m2(site_a, tr)
600.0
>>> for p in check_sizing(site_a):
...     print(p)
error (size): TR-A1 is 3 m x 2.4 m; a TR serving 600 m² is at least 3 m x 2.8 m.

```

The core is 4 m deep, so give the TR 3 m of it. A `Space` can be changed in place, and every
space that names it as `served_by` still does:

```pycon
>>> # Make the room 600 mm deeper, and check again
>>> tr.outline = rect(4000, 0, 3000, 3000)
>>> check_sizing(site_a)
[]

```

The rows in `room_sizing.toml` say "needs validation" in their sources: check them against your
copy of the standard before you rely on them.

## Draw the floor plan

[`floor_plan`](../../reference/spaces/floor.md) draws the layout at full size: each space tinted
by kind and labeled with its area, a north arrow and a scale bar. `hierarchy=True` draws an
arrow from each space to the spaces it serves, and `sizing=True` outlines any room that is too
small:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> plan = floor_plan(site_a, hierarchy=True, sizing=True, title="Site A, level 1")

```

<!-- output: plan as rooms-site-a-spaces.svg -->

![Site A's spaces: the entrance room in the north-west corner, the meet-me room south of it, the TR east of it and the offices filling the east of the building, with arrows from the entrance room to the meet-me room and the TR, and from the TR to the offices](images/rooms-site-a-spaces.svg)

## Walls and doors

[`spaces.walls`](../../reference/spaces/walls.md) gives each room its walls, one per edge of its
outline, numbered from 1 and each knowing the side of the room it is on. A
[`WallOpening`](../../reference/spaces/walls.md) is a door or other opening in a wall, by
number, `offset_mm` from the wall's start:

```pycon
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> # A room's walls by number, side and length
>>> [(w.number, w.side, w.length_mm) for w in walls(er.outline)]
[(1, 'north', 4000.0), (2, 'east', 4000.0), (3, 'south', 4000.0), (4, 'west', 4000.0)]

```

Each room gets a 900 mm door into the corridor east of the core, which runs south from the TR.
The entrance room's door is at the south end of its east wall, below the TR. The meet-me room's
is in its east wall, and the TR's in its south wall. `plan_shapes` draws the walls with the
openings cut out, and each door leaf with its swing. `add` puts them on a fresh plan:

```pycon
>>> # One door for each room: the wall's number, then its size
>>> doors = [
...     WallOpening(2, 900, 2100, name="Door", offset_mm=3050, hinge="start", swing="out"),
...     WallOpening(2, 900, 2100, name="Door", offset_mm=2000, hinge="start", swing="out"),
...     WallOpening(3, 900, 2100, name="Door", offset_mm=1050, hinge="start", swing="out"),
... ]
>>> plan = floor_plan(site_a, hierarchy=True, sizing=True, title="Site A, level 1")
>>> # Draw each door in its room's walls, and add it to the plan
>>> for room, door in zip((er, mmr, tr), doors):
...     _ = plan.add(*plan_shapes(walls(room.outline), [door]))

```

<!-- output: plan as rooms-site-a.svg -->

![Site A's floor plan with walls and doors: the entrance room in the north-west corner, the meet-me room south of it and the TR east of it, each with a door swinging out into the corridor; arrows show the entrance room serving the meet-me room and the TR, and the TR serving the offices](images/rooms-site-a.svg)

The walls are drawn on the plan, but the layout doesn't keep them yet, so `check()`, the
NetBox export and the IFC model don't see them. Part 2 needs them on the layout to hang
backboards on.

## Site B

Site B is a smaller building, 24 m by 20 m, with the same core. Rather than repeat each step,
put them in a function that takes the site's name, its code and the building's size:

```pycon
>>> # The same rooms on a floor of any size
>>> def site(name, code, width_mm, depth_mm):
...     floor = Floor(f"Site {name}, level 1", rect(0, 0, width_mm, depth_mm), code=code)
...     er = Space("entrance-room", f"ER-{name}", rect(0, 0, 4000, 4000))
...     mmr = Space("meet-me-room", f"MMR-{name}", rect(0, 4000, 4000, 5000), served_by=er)
...     tr = Space("telecommunications-room", f"TR-{name}1", rect(4000, 0, 3000, 3000), served_by=er)
...     offices = Space("work-area", "Offices", rect(7000, 0, width_mm - 7000, depth_mm), served_by=tr)
...     return Layout(floor, [er, mmr, tr, offices])
>>> site_b = site("B", "B1", 24000, 20000)
>>> site_b.check(), check_sizing(site_b)
([], [])
>>> served_m2(site_b, site_b.spaces[2])
340.0

```

Site B's TR serves 340 m², so 3 m by 2.2 m would do. The 3 m by 3 m room leaves space to grow.
Its plan, with the same doors:

```pycon
>>> plan_b = floor_plan(site_b, hierarchy=True, sizing=True, title="Site B, level 1")
>>> er_b, mmr_b, tr_b, _ = site_b.spaces
>>> for room, door in zip((er_b, mmr_b, tr_b), doors):
...     _ = plan_b.add(*plan_shapes(walls(room.outline), [door]))

```

<!-- output: plan_b as rooms-site-b.svg -->

![Site B's floor plan: the same core of entrance room, meet-me room and TR along the west wall of a smaller building](images/rooms-site-b.svg)

## What we found

Writing this part showed what the library can't do yet. Each gap is tracked in an issue:

- A layout doesn't keep walls and doors, so they have to be drawn onto the plan by hand. They
  are needed on the layout for backboards and wall elevations in part 2 (#624).
- The entrance room and the equipment room are both abbreviated "ER". Our sites have no
  equipment room, so this part avoids the clash (#624).

## Next

In [part 2](https://github.com/eronlloyd/ictdesign/issues/627) we'll put plywood backboards,
a bonding busbar and the providers' entrance conduits on the walls, and draw the wall
elevations.
