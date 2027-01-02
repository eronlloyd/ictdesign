---
index: 194
group: "Spaces and data halls"
summary: "make a type of your own from parts, place it, and put it in one bill of materials with the trays, racks, bonding, panels and cameras of a room."
---

# Make assemblies and count them in one bill

A room is bought as one list, and the list comes from many trades: trays and their supports, racks,
the bonding, the brackets behind displays and cameras. In ictdesign each of these is an *assembly*, a
type made of parts that is placed in a design. This guide makes one of your own, then counts it with
the ones the library already has. The three records are in
[`parts.assembly`](../reference/parts/assembly.md):

| Record | What it is |
|---|---|
| `PartType` | One thing you buy or count, by the piece or by the meter. |
| `AssemblyType` | A type made of parts, or of other assemblies, each with a quantity. |
| `Occurrence` | A type placed in a design, under a key. |

## Make a type of your own

Each part has a level. An `element` is drawn and goes in the building model, an `accessory` shows in
details, and `hardware` is only counted. Here is a shelf on a wall, with what holds it:

```pycon
>>> from ictdesign.parts.assembly import AssemblyType, Line, PartType
>>> # The parts
>>> shelf = PartType("own:shelf-600", "Wall shelf, 600 mm", "shelf")
>>> bracket = PartType("own:shelf-bracket", "Shelf bracket", "bracket", level="accessory")
>>> screw = PartType("own:wood-screw", "Wood screw, No. 10", "screw", level="hardware")
>>> # The bracket comes with three screws, and the shelf takes two brackets
>>> held = AssemblyType(
...     "own:bracket-kit", "Bracket with screws", "bracket-kit", (Line(bracket), Line(screw, 3))
... )
>>> wall_shelf = AssemblyType(
...     "own:wall-shelf", "Wall shelf kit", "shelf-kit", (Line(shelf), Line(held, 2))
... )
```

## Place it and see its parts

`explode` lists an occurrence and everything under it. Each part has a key under its parent's, so a
change to one bracket can be told from a change to the other:

```pycon
>>> from ictdesign.parts.assembly import Occurrence, Placement, explode
>>> one = Occurrence("shelf:1", wall_shelf, Placement(400, 0, 1500))
>>> for o in explode(one):
...     print(o.key, o.quantity)
shelf:1 1
shelf:1/shelf:1 1
shelf:1/bracket-kit:1 1
shelf:1/bracket-kit:1/bracket:1 1
shelf:1/bracket-kit:1/screw:1 3
shelf:1/bracket-kit:2 1
shelf:1/bracket-kit:2/bracket:1 1
shelf:1/bracket-kit:2/screw:1 3
```

`bom` counts the parts at the bottom, here for two shelves:

```pycon
>>> from ictdesign.parts.assembly import bom
>>> for q, unit, slug, name, level in bom([one, Occurrence("shelf:2", wall_shelf)]):
...     print(q, unit, name)
2 each Wall shelf, 600 mm
4 each Shelf bracket
12 each Wood screw, No. 10
```

## Count the trays and the rack

The library's own types come from a design, and need no list of parts from you. This small telecom
room has a ladder rack over a two-post rack.
[`pathways.assemblies`](../reference/pathways/assemblies.md) cuts the ladder into pieces with their
supports, and [`spaces.rack_products`](../reference/spaces/rack_products.md) gives the rack with its
options:

```pycon
>>> from ictdesign.pathways.assemblies import occurrences as tray_parts
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.rack_products import rack_product
>>> room = Layout(Floor("TR 2", rect(0, 0, 3600, 3000), ceiling_mm=3000))
>>> room.pathways.append(
...     Pathway(
...         "Runway",
...         ((300, 1500), (3300, 1500)),
...         product="generic:ladder-12x4",
...         elevation_mm=2400,
...     )
... )
>>> trays = tray_parts(room)
>>> rack = Occurrence("rack:R1", rack_product("two-post-45u").assembly_type())
>>> len(trays), rack.type.name
(3, 'Two-post telecom rack, 45U, 3 in channel')
```

## Count the bonding

The room's busbar and bonds are rows of its layout
([bond the telecom room](horizontal-cabling.md#bond-the-telecom-room)).
[`spaces.bonding_parts`](../reference/spaces/bonding_parts.md) adds what they take: a two-hole lug on
the busbar for each bond, and at the far end a lug, a clamp or a tap:

```pycon
>>> from ictdesign.spaces import bonding_parts
>>> from ictdesign.spaces.bonding import Bond, Busbar
>>> room.bonding += [
...     Busbar("SBB-2", 300, 100),
...     Bond("TBB-2", "tbb", "SBB-2", "TBB-1", size="1/0 AWG", rise_m=3),
...     Bond("RBC-1", "rbc", "SBB-2", "R1", points=((300, 1400), (1800, 1400)), rise_m=2),
...     Bond("RW-1", "pathway", "SBB-2", "Runway", rise_m=2.2),
... ]
>>> for q, unit, slug, name, level in bonding_parts.bom(room):
...     print(q, unit, name)
1 each Secondary bonding busbar, 600 x 50.8 x 6.35 mm copper
3 m Bonding conductor, 1/0 AWG copper
8.4 m Bonding conductor, 6 AWG copper
2 each Wall bracket for a bonding busbar
2 each Standoff insulator for a bonding busbar
4 each Two-hole compression lug
1 each Irreversible compression tap
1 each Bonding clamp for a tray, runway or conduit
4 each Anchor for a busbar's wall bracket
8 each Bolt, nut and washers for a bonding lug
```

A bond with no size counts as the smallest it may be. `check` finds a busbar that has no room for all
its lugs, and a bond whose length or size is still missing. A short busbar fills up fast:

```pycon
>>> from dataclasses import replace
>>> bar = room.bonding[0]
>>> room.bonding[0] = replace(bar, length_mm=100)
>>> for p in bonding_parts.check(room):
...     print(p)
error (full): SBB-2 takes 3 lugs and has room for 2: use a longer busbar.
>>> room.bonding[0] = bar
```

## Count what holds the devices

[`supports.device_mounts`](../reference/supports/device_mounts.md) has the boxes, brackets and screws
behind audiovisual and security devices. `mounted` puts one device on its usual mount, or on the one
you name:

```pycon
>>> from ictdesign.supports.device_mounts import mounted
>>> devices = [
...     mounted("reader:D-201", "reader", Placement(3500, 0, 1070)),
...     mounted("camera:C-201", "camera", Placement(100, 100, 2700), how="camera-corner"),
... ]
>>> for o in devices:
...     print(o.type.name, "with", sum(line.quantity for line in o.type.lines) - 1, "parts")
Reader: one-gang box in a wall with 5 parts
Camera: camera on an outside corner with 7 parts
```

`room_mounts` does this for all the panels, displays and loudspeakers of an
[audiovisual room](av-room-drawings.md), and `camera_mounts` for the cameras of a
[coverage plan](camera-coverage.md). `check_display` says when a display is heavier than the holes in
its back are made for:

```pycon
>>> from ictdesign.supports.device_mounts import check_display
>>> for p in check_display("D-1", diagonal_in=27, weight_kg=30):
...     print(p)
error (weight): D-1 weighs 30 kg; its usual holes (200 x 100 mm) are made for 22.7 kg: use its maker's own bracket.
```

## One schedule for the room

Every list above has the same shape, so they add up. `bom_drawing` draws the sum as a schedule for a
sheet, and `bom_table(...).csv()` writes it for a spreadsheet:

```pycon
>>> from ictdesign.parts.assembly import bom_drawing
>>> everything = [rack, *trays, *bonding_parts.occurrences(room), *devices, one]
>>> d = bom_drawing(
...     everything,
...     title="TR 2 bill of materials",
...     notes=["Typical counts: confirm them against the products bought."],
... )
```

<!-- output: d as assemblies-bom.svg -->
![The bill of materials of TR 2 as a schedule: the rack, tray, busbar, conductors, camera, reader and shelf, then the accessories and the hardware, each under a heading](images/assemblies-bom.svg)

The library's counts are generic and marked "needs validation" in their data files,
[`tray_assemblies.toml`](../reference/data/tray_assemblies.md),
[`assemblies_racks.toml`](../reference/data/assemblies_racks.md),
[`assemblies_bonding.toml`](../reference/data/assemblies_bonding.md) and
[`assemblies_mounts.toml`](../reference/data/assemblies_mounts.md). They say nothing of what a wall or
a ceiling can carry: that stays with the structural engineer.

## See also

- [Count what a room's trays are made of](pathway-assemblies.md), and order it in whole packs
- [Specify a rack as a product](rack-products.md)
- [Design a building's telecom bonding](bonding.md)
