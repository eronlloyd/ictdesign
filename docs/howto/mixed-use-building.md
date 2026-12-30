---
index: 403
group: "Spaces and data halls"
summary: "every floor of an architect's IFC model read at once, with what each room is for and whose it is: floor plans colored by use or tenant, an area schedule, each room served from a telecom room within reach, a first set of outlets for each room, a connection for each tenant, the riser and a drawing set."
---

# Read a mixed-use building floor by floor

A commercial or mixed-use building is mostly rooms that cabling standards don't name: offices,
shops, a restaurant, apartments, and the corridors between them. Before you place an outlet you need
to know what each room is for and whose it is. This recipe reads a whole building from the
architect's IFC file and answers both.

It uses a made-up building, [mixed-use-building.ifc](../blog/files/mixed-use-building.ifc), with
parking below ground, shops on the street, a floor of offices and two floors of apartments. Download
it to follow along, or start with a file of your own.

## Read every floor

`building_from_ifc` ([`ifc.site`](../reference/ifc/site.md)) gives one layout for each story that has
rooms, from the lowest up. Level 1 is the ground floor, and the roof is left out:

```pycon
>>> from ictdesign.ifc import building_from_ifc
>>> # Read every floor of the building
>>> building = building_from_ifc("mixed-use-building.ifc")
>>> for level in building:
...     print(level.floor.level, level.floor.name, len(level.spaces))
0 Basement 12
1 Level 1 15
2 Level 2 20
3 Level 3 34
4 Level 4 34
```

Each room has a `use`, guessed from its names, and a `tenant`, taken from the zone (`IfcZone`) the
architect put it in. [`spaces.uses`](../reference/spaces/uses.md) holds the uses and the words that
name them:

```pycon
>>> from ictdesign.spaces.uses import use_of
>>> # What each room is, and who rents it
>>> ground = building[1]
>>> for room in ground.spaces[1:6]:
...     print(f"{room.name}: {use_of(room).name}, {room.tenant or 'no tenant'}")
101: Lobby or reception, no tenant
102: Shop, Fern & Finch
103: Restaurant or café, Corner Table
104: Shop, Bay Books
105: Room in an apartment, Corner Table
```

## Correct a guess

Room 105 is called *Kitchen*, which most often is a room in an apartment. Here it belongs to the
restaurant. Say so by the room's number or name when you read the file. `unknown` lists the rooms
whose names said nothing:

```pycon
>>> from ictdesign.spaces.uses import unknown
>>> # Correct one room's use
>>> building = building_from_ifc("mixed-use-building.ifc", uses={"105": "restaurant"})
>>> ground = building[1]
>>> next(use_of(s).name for s in ground.spaces if s.name == "105")
'Restaurant or café'
>>> # An empty list: every room has a use
>>> unknown(building)
[]
```

## Draw a floor by use or tenant

`spaces_by="use"` colors each room by the family its use belongs to:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> # Color the plan by use, then by tenant
>>> d = floor_plan(ground, spaces_by="use")
```

<!-- output: d as mixed-use-ground.svg -->
![Level 1 in plan, colored by use: two shops, a restaurant and its kitchen, the lobby, an amenity room, back-of-house rooms and the core](images/mixed-use-ground.svg)

`spaces_by="tenant"` gives each tenant a color and leaves the shared rooms white. On an apartment
floor every dwelling stands out:

```pycon
>>> d = floor_plan(building[3], spaces_by="tenant")
```

<!-- output: d as mixed-use-apartments.svg -->
![Level 3 in plan, colored by tenant: ten apartments along a corridor, with the stairs, elevator, telecom room and electrical closet in white](images/mixed-use-apartments.svg)

## Add up the areas

`areas` adds the rooms up by use, by group of uses or by tenant. The areas are net, to the inside of
the walls:

```pycon
>>> from ictdesign.spaces.uses import areas
>>> # How much floor each tenant has
>>> for a in areas(building[2], by="tenant"):
...     print(f"{a.name}: {a.rooms} rooms, {a.area_m2} m²")
Harbor Advisors: 6 rooms, 301.4 m²
Northline Studio: 6 rooms, 598.6 m²
No tenant: 8 rooms, 205.1 m²
```

`schedule_csv` gives the same rows for a spreadsheet, and `schedule_table` a table for a sheet:

```pycon
>>> from ictdesign.spaces.uses import schedule_csv
>>> # The same as a table, by kind of room
>>> print(schedule_csv(ground, by="group"), end="")
Floor,Group,Rooms,Area (m²)
Level 1,Telecom and IT,1,11.4
Level 1,Building services,1,13.3
Level 1,Retail and food,4,558.1
Level 1,Shared,2,156.6
Level 1,Circulation,4,144.6
Level 1,Support,3,226.8
Total,,15,1110.8
```

## Serve each room from a telecom room

The model doesn't say which telecom room serves what. `serve`
([`cabling.serving`](../reference/cabling/serving.md)) gives each work area the one with the
shortest way to it, and measures the longest cable the room could need:

```pycon
>>> from ictdesign.cabling.serving import plan, serve
>>> # Which telecom room serves each room, and how far it is
>>> offices = building[2]
>>> for run in serve(offices)[:3]:
...     print(run.room, run.source, run.length_m, run.ok)
201 2T1 50.8 True
202 2T1 29.9 True
203 2T1 28.4 True
>>> d = plan(offices)
```

<!-- output: d as mixed-use-served.svg -->
![Level 2 in plan with a line from the telecom room to the farthest corner of each office, conference room and workroom, and its length: the longest is 50.8 m](images/mixed-use-served.svg)

The length is an estimate: square to the building, around the stairs and elevators, to the room's
farthest corner, with the height to the ceiling at both ends and slack. It crosses walls, so a cable
that keeps to the corridor can run longer. [`spaces.sizing`](../reference/spaces/sizing.md) then
checks the room the architect drew against the area it serves:

```pycon
>>> from ictdesign.cabling.serving import check as reach
>>> from ictdesign.spaces.sizing import check
>>> # An empty list: no room is too far away
>>> _ = serve(ground)
>>> reach(building)
[]
>>> # Is each telecom room large enough?
>>> for level in building[1:3]:
...     for problem in check(level):
...         print(problem.message)
1T1 is 4.65 m x 2.45 m; a TR serving 558.1 m² is at least 3 m x 2.8 m.
2T1 is 4.65 m x 2.45 m; a TR serving 741.4 m² is at least 3 m x 2.8 m.
```

Every room is within reach, and each telecom room stands over the one below. Both closets are too
narrow, which is worth raising while the walls can still move.

## Find where a second telecom room goes

On a longer floor one telecom room may not reach. `suggest` ranks the storage, service and other
back rooms that could become a second one:

```pycon
>>> from ictdesign.cabling.serving import suggest
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> # A long floor with its telecom room at one end
>>> long = Layout(
...     Floor("Level 5", rect(0, 0, 100000, 14000)),
...     [
...         Space("telecommunications-room", "5T1", rect(0, 11000, 4000, 3000), use="telecom-room"),
...         Space("work-area", "501", rect(0, 0, 50000, 9000), use="open-office"),
...         Space("work-area", "502", rect(50000, 0, 50000, 9000), use="open-office"),
...         Space("other", "500", rect(0, 9000, 100000, 2000), use="corridor"),
...         Space("other", "Store", rect(60000, 11000, 4000, 3000), use="storage"),
...     ],
... )
>>> # One room is too far away
>>> _ = serve(long)
>>> [p.message for p in reach(long)]
['502 is up to 119.8 m from 5T1; a permanent link is at most 90 m.']
>>> # Where a second telecom room would help
>>> [(s.room, s.brings, s.longest_m) for s in suggest(long)]
[('Store', ('502',), 59.8)]
>>> d = plan(long)
```

<!-- output: d as mixed-use-reach.svg -->
![A 100 m floor with one telecom room at its west end: the run to the west office is in green and the run on to the east office, past 90 m, in red](images/mixed-use-reach.svg)

## Start each room with outlets for its use

Nobody has drawn a desk yet, but a first count of ports and cable can't wait for one. `propose`
([`cabling.room_outlets`](../reference/cabling/room_outlets.md)) gives each room outlets, access
points and cameras by what it is for, for you to accept or move:

```pycon
>>> from collections import Counter
>>> from ictdesign.cabling.room_outlets import propose
>>> # Place outlets by the kind of room
>>> new = propose(offices)
>>> # How many of each
>>> for use, number in Counter(o.use for o in new).items():
...     print(use, number)
data 70
wireless 14
av 4
security 1
>>> # What one room gets
>>> [o.tag for o in new if o.space == "202"]
['202-1', '202-2', '202-D1', '202-AP1']
>>> offices.outlets += new
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> d = floor_plan(offices, spaces_by="use")
```

<!-- output: d as mixed-use-outlets.svg -->
![Level 2 colored by use, with floor boxes in rows in the two open offices and the meeting rooms, outlets on the walls of the private offices, and access points on the ceilings](images/mixed-use-outlets.svg)

The numbers come from [`room_outlets.toml`](../reference/data/room_outlets.md): an open office, for
one, gets a floor box for each 10 m² and an access point for each 100 m². They are starting values
of ours, not a wireless coverage design or a security review, so change them for the project. Then
`check` lists the rooms that have fewer than your rules ask for:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.cabling.room_outlets import check as short
>>> from ictdesign.cabling.room_outlets import rules
>>> # Every room has enough
>>> short(offices)
[]
>>> # Ask for more access points, and some fall short
>>> mine = [replace(r, each_m2=50) if r.symbol == "access-point" else r for r in rules()]
>>> for problem in short(offices, rules=mine)[:2]:
...     print(problem.message)
201 (open office) has 3 access points; its rule asks for 6.
202 (meeting room) has 1 access point; its rule asks for 2.
```

Copy the file to keep a project's own rules, and read it with `read_rules`. In a room whose
furniture is in the model, give its [work areas](../reference/cabling/work_areas.md) too: its data
outlets then follow the desks, and the rules add the rest.

## Connect each tenant

The building's cabling ends where a tenant's begins. `connect`
([`cabling.tenants`](../reference/cabling/tenants.md)) gives each shop, office suite and apartment
a demarcation point on a wall and a drop from the nearest telecom room, around the other tenants'
rooms:

```pycon
>>> from ictdesign.cabling.tenants import connect, feeds
>>> # How each tenant is connected
>>> for c in connect(ground):
...     print(c.tenant, c.room, c.drop.name, c.length_m)
Bay Books 104 Fiber to a suite 23.2
Corner Table 105 Fiber to a suite 20.1
Fern & Finch 102 Fiber to a suite 28.7
>>> from ictdesign.cabling.tenants import plan as tenants_plan
>>> # The floor of homes
>>> homes = building[3]
>>> d = tenants_plan(homes)
```

<!-- output: d as mixed-use-tenants.svg -->
![Level 3 colored by apartment, with a demarcation point on a wall of each of the ten apartments and the way to it from the telecom room, along the corridor](images/mixed-use-tenants.svg)

`feeds` adds the drops up. The ten apartments of a floor share one passive splitter, so a single
strand goes on from the telecom room. With a home run from each, 20 would:

```pycon
>>> # Strands with a splitter, then with a fiber for each home
>>> [(f.source, f.strands, f.splitters, f.onward) for f in feeds(connect(homes))]
[('3T1', 20, 1, 1)]
>>> [f.onward for f in feeds(connect(homes, dwelling="dwelling-home-run"))]
[20]
```

The drops are starting values of ours in [`tenant_drops.toml`](../reference/data/tenant_drops.md), to
agree with the owner and the access providers. A shop gets four strands, two of them spare. Where
you want the point in another room, name it: `connect(ground, rooms={"Corner Table": "103"})`.

## Run the riser

Everything that goes on from the telecom rooms goes to the equipment room in the basement. `propose`
([`cabling.risers`](../reference/cabling/risers.md)) adds up the strands each room needs, for its
tenants and for the switches its outlets take, and picks a fiber cable with a quarter of it spare:

```pycon
>>> from ictdesign.cabling.risers import place, propose, schedule_csv
>>> # Size the riser from what each floor needs
>>> riser = propose(building)
>>> riser.main
'B04'
>>> print(schedule_csv(riser), end="")
Floor,Room,Tenant strands,Ports,Switches,Own strands,Working,Cable strands
Basement,B05,12,0,0,4,16,24
Basement,BT1,0,0,0,4,4,12
Level 1,1T1,6,0,0,4,10,24
Level 2,2T1,4,2,1,4,8,12
Level 3,3T1,1,0,0,4,5,12
Level 4,4T1,1,0,0,4,5,12
```

Only Level 2 has outlets so far, and a tenant's outlets go to the tenant's own switches, so few ports
count here. Where the building's switches serve the tenants too, use `propose(building,
tenant_ports=True)`. The entrance room B05 gets strands for every tenant, so a provider that comes in
there can reach them all.

`place` puts the sleeves on the floor plans, in line through the telecom rooms, and gives a backbone
that [`spaces.backbone`](../reference/spaces/backbone.md) checks for length, fill and alignment:

```pycon
>>> from ictdesign.schematic.models import from_backbone
>>> from ictdesign.spaces.backbone import backbone_report
>>> from ictdesign.spaces.backbone import plan_check
>>> # Put the riser in the building, and check it
>>> backbone = place("Mixed-use building", building, riser)
>>> backbone_report(backbone).problems, plan_check(building)
((), [])
>>> # Each floor's cable
>>> for c in backbone.cables[2:]:
...     print(c.b, c.count, c.length_m, c.pathways[0])
1T1 24 27.0 R1-1
2T1 12 30.6 R1-1
3T1 12 34.4 R1-1
4T1 12 37.5 R1-1
>>> d = from_backbone(backbone)
```

<!-- output: d as mixed-use-riser.svg -->
![The riser diagram: the equipment room, the entrance room and a telecom room in the basement, a telecom room on each floor above, and a fiber cable to each from the equipment room](images/mixed-use-riser.svg)

The switch, spare and sleeve counts are starting values of ours in
[`riser_rules.toml`](../reference/data/riser_rules.md), and so are the cables' diameters: use the
data sheet of the cable you choose.

## Put the building on sheets

`sheet_set` ([`cabling.building_sheets`](../reference/cabling/building_sheets.md)) makes the drawing
set: a plan of each floor with its outlets, demarcation points and sleeves, the riser, and the
schedules:

```pycon
>>> from ictdesign.cabling.building_sheets import sheet_set
>>> # A set of sheets for the whole building
>>> sheets = sheet_set(building, backbone, riser=riser)
>>> for sheet in sheets.sheets:
...     print(sheet.number, sheet.title)
T-101 Basement telecommunications plan
T-102 Level 1 telecommunications plan
T-103 Level 2 telecommunications plan
T-104 Level 3 telecommunications plan
T-105 Level 4 telecommunications plan
T-601 Backbone riser diagram
T-602 Telecommunications schedules
>>> # What is wrong with the set: labels that crowd each other
>>> for problem in sheets.check():
...     print(*problem.refs, problem.message)
T-103 Pairs of texts that overlap: “Column D3” and “205-2”; “211-1” and “212-2”; “Column B6” and “210-1”; and 2 more.
>>> pages = sheets.pages()
```

The [check](drawing-sets.md) finds one thing to tidy before issue: on Level 2 a few outlet tags
fall on a column's name or on the tag of the outlet next door.

<!-- output: pages[4] as mixed-use-sheet.svg -->
![Sheet T-103: the Level 2 plan with its outlets, demarcation points and riser sleeves, sheet notes, a legend and the title block](images/mixed-use-sheet.svg)

`sheets.pdf()` gives the set as one PDF, a page a sheet. Name the project, its number and the firm
with a [`Project`](drawing-sets.md), and add an area schedule with
`tables=[schedule_table(building, by="tenant")]` from `spaces.uses`.

## See what the next issue changed

The architect will send the model again. `compare`
([`spaces.reissue`](../reference/spaces/reissue.md)) lists what is different on a floor, matched by
the ids the architect's program gives each room, wall and door. Here a second reading of the same
file stands in for the next issue, with room 201 made narrower and room 202 renamed:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.spaces.floor import floor_plan
>>> from ictdesign.spaces.reissue import compare, overlay
>>> # The architect changes the floor: one room is smaller
>>> last, new = building[2], building_from_ifc("mixed-use-building.ifc")[2]
>>> i = next(i for i, room in enumerate(new.spaces) if room.name == "201")
>>> room = new.spaces[i]
>>> east = max(x for x, y in room.outline)
>>> narrower = tuple((x - 1500 if x == east else x, y) for x, y in room.outline)
>>> new.spaces[i] = replace(room, outline=narrower)
>>> new.spaces[i + 1] = replace(new.spaces[i + 1], name="202A")
>>> # What changed
>>> changes = compare(last, new)
>>> for change in changes:
...     print(change.number, change.message)
1 Room 201 is resized, from 222.1 to 206.1 m².
2 Room 202 is now named 202A.
```

`overlay` draws them on the new floor: as it was in blue, as it is in red, and each with its number in
the list:

```pycon
>>> # Mark the changes on the plan
>>> d = overlay(floor_plan(new), changes)
```

<!-- output: d as mixed-use-reissue.svg -->
![Level 2 in plan with two changes: room 201 outlined in red, its old east side dashed in blue, and room 202A, renamed, outlined in red](images/mixed-use-reissue.svg)

A model whose origin the architect moved is recognized, and only the real changes are listed. Pass the
furniture of both issues to compare that too.

## Where to go next

- [Plan one hall out of a whole building](one-hall.md) crops a floor to one room.
- [Place outlets and link them to the telecom room](horizontal-cabling.md) places the outlets and
  gives each a panel port.
- [Model a telecom room in IFC](ifc.md) writes your design to a file that lines up with the
  architect's.
