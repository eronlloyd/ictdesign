---
index: 319
group: "Outside plant"
summary: "duct banks on a vault's walls at their true size and depth, a knockout proposed for each, checked against the ducts, racks and cables turning in, drawn on the butterfly and on a wall for the precaster, and listed."
---

# Place knockouts in a vault wall

Duct banks come into a maintenance hole or hand hole through its walls. A precast vault has
windows cast into its walls for them: a *knockout* is a thinned panel that the crew breaks out
where a duct bank comes in, and a *window* is cast open. Where a window goes decides more than
where the ducts come in. The racks and closure brackets must stay clear of it, and the cables
coming in through it must turn along the walls without crossing the climb under the cover or
the space where a splicer works.

[`pathways.penetrations`](../reference/pathways/penetrations.md) places the duct banks on the
walls at their true size and depth, proposes a knockout for each, and checks the windows of a
structure against its ducts, racks and cables. This is phase V1 of the
[outside plant hardware plan](https://github.com/eronlloyd/ictdesign/issues/730), and it
follows [Rack a vault wall](vault-hardware.md).

The distances it checks come from the rule row of
[`vault_hardware.toml`](../reference/data/vault_hardware.md): windows about 6 in from a corner,
the ceiling, the floor and each other, sized about 3 in round the ducts, and about 30 in of
working space in front of the racked wall. They are generic and marked for validation. Use the
precaster's drawings and the owner's standards your project names.

## The ducts on the walls

Here a maintenance hole sits between two buildings, with a third to the south. Two banks of
four ducts come in from the east and the west, and two ducts from the south. Three cables are
placed through it:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways import penetrations as pn
>>> from ictdesign.pathways.structures import Structure, Window
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.routing.site import placement
>>> from ictdesign.spaces.entrance import EntranceConduit
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> # A building with one conduit coming in
>>> def building(name, x, y, width, depth, conduit):
...     floor = Layout(Floor("Level 1", rect(0, 0, width, depth)))
...     floor.entrance.append(EntranceConduit("EC-1", conduit))
...     return SiteBuilding(name, rect(x, y, width, depth), origin_mm=(x, y), layouts=[floor])
>>> # A site with three buildings
>>> site = Site("East campus", boundary=rect(-10000, -60000, 300000, 220000))
>>> site.buildings += [
...     building("HQ", 0, -10000, 30000, 20000, ((30000, 0), (27000, 0))),
...     building("Shop", 230000, -5000, 15000, 10000, ((0, 0), (3000, 0))),
...     building("POP", 120000, 100000, 20000, 15000, ((10000, 0), (10000, 3000))),
... ]
>>> # The manhole where they meet
>>> site.structures.append(Structure("MH-1", 130000, 0, "mh-4x6x7-h20", "roadway"))
>>> # The ducts
>>> site.pathways += [
...     DuctRoute(
...         "D-1", ((30000, 0), (130000, 0)), a="HQ", b="MH-1", ducts=4, rows=2, elevation_mm=-1100
...     ),
...     DuctRoute(
...         "D-2", ((130000, 0), (230000, 0)), a="MH-1", b="Shop", ducts=4, rows=2, elevation_mm=-1100
...     ),
...     DuctRoute(
...         "D-3", ((130000, 0), (130000, 100000)), a="MH-1", b="POP", ducts=2, elevation_mm=-900
...     ),
... ]
>>> # The cables
>>> for name, cable, to in [
...     ("F-1", "ribbon-864", "Shop"),
...     ("F-2", "loose-tube-144", "Shop"),
...     ("C-1", "filled-copper-100-24awg", "POP"),
... ]:
...     site.cables.append(placement(site, name, cable, "HQ", to))
>>> # Where each duct bank goes through the wall
>>> for p in pn.penetrations(site, "MH-1"):
...     print(p.route, p.wall, p.u_mm, p.z_mm, p.width_mm, p.height_mm, p.cables)
D-1 west 609.6 795.2 304.8 304.8 ('C-1', 'F-1', 'F-2')
D-2 east 609.6 795.2 304.8 304.8 ('F-1', 'F-2')
D-3 south 914.4 500.0 304.8 114.3 ('C-1',)
```

Each penetration is one route through one wall. `u_mm` is the center of its ducts along the
wall from its left end, seen from inside, and `z_mm` is their center below the ceiling. This
maintenance hole's ceiling is 457 mm below grade, under its neck of grade rings and its roof,
so ducts laid 1100 mm down come in with their top 643 mm below the ceiling. The width and
height are the ducts' outside size, at their true spacing.

## Propose knockouts

`knockouts` sizes a knockout round each penetration, with the rule's margin, each side
rounded up to 25 mm. Give them to the structure as its `windows`, and `check` finds nothing
wrong with their size or place:

```pycon
>>> # Choose the openings to have cast in
>>> ko = pn.knockouts(site, "MH-1")
>>> # Their sizes and places
>>> for w in ko:
...     print(w.label, w.wall, w.u_mm, w.z_mm, w.route)
KO-1 knockout 475 × 475 mm west 609.6 795.2 D-1
KO-2 knockout 475 × 475 mm east 609.6 795.2 D-2
KO-3 knockout 475 × 275 mm south 914.4 500.0 D-3
>>> # Put them in the manhole
>>> mh = site.structures[0]
>>> site.structures[0] = replace(mh, windows=ko)
>>> # One thing to watch
>>> for p in pn.check(site, "MH-1"):
...     print(p.kind, p.severity, p.message)
entry warning The cables of D-3 turn in off MH-1's south wall through the entry under the cover: keep them clear of the climb, or move the window.
```

The warning is about the cables, not the knockout. C-1, a 100 pair copper cable, needs 250 mm
to bend off the wall. Coming in at the middle of the south wall, it sweeps through the space
under the round cover, where people climb down. Lay D-3's two ducts one above the other and
move its knockout toward the corner:

```pycon
>>> # Lay the two south ducts one above the other
>>> site.pathways[2] = replace(site.pathways[2], rows=2)
>>> # An opening for them
>>> moved = Window("KO-3", "south", 450, 560, 275, 475, route="D-3")
>>> site.structures[0] = replace(mh, windows=(*ko[:2], moved))
>>> # The ducts miss the opening
>>> for p in pn.check(site, "MH-1"):
...     print(p.kind, p.message)
outside D-3 comes through MH-1's south wall 443 to 748 mm below the ceiling, outside KO-3 knockout 275 × 475 mm (322 to 798 mm): enlarge or move the window, or core the wall.
```

A window that names its route centers the route on it, so D-3 now comes in at 450 mm. But the
knockout is placed too high for ducts at that depth: they need 3 in of margin under them, and
there are 50 mm. Put the knockout at the ducts' depth instead:

```pycon
>>> # Move it up a little
>>> moved = replace(moved, z_mm=595)
>>> site.structures[0] = replace(mh, windows=(*ko[:2], moved))
>>> # An empty list: it fits now
>>> pn.check(site, "MH-1")
[]
```

`check` also finds windows less than the edge distance from a corner, the ceiling, the floor
or each other, a window that names a route coming in through another wall, a route that comes
in through no window where the structure has some (to be cored), a cast-open window that no
route uses (to be closed), cables that have no room across the structure to bend off a wall,
and cables that turn in through the working space in front of the racked wall.

## The butterfly

[`site_plan.butterfly`](../reference/spaces/site_plan.md) unfolds the walls about the floor and
draws each window with the ducts that come in through it. Knockouts are dashed. Where the
ducts are drawn larger than true size to hold their names, the window is drawn larger round
them too:

```pycon
>>> from ictdesign.spaces.site_plan import butterfly
>>> # Draw all four walls, folded flat
>>> d = butterfly(site, "MH-1")
```

<!-- output: d as vault-penetrations-butterfly.svg -->
![MH-1's butterfly: the floor in the middle with the north, south, east and west walls unfolded round it, the four ducts of D-1 inside knockout KO-1 on the west wall, those of D-2 inside KO-2 on the east wall, the two ducts of D-3 one above the other inside KO-3 near the south wall's left end, each knockout dashed and labeled with its route, and the cables in each duct listed beside the south wall](images/vault-penetrations-butterfly.svg)

## Draw a wall for the precaster

`wall_drawing` draws one wall to scale, seen from inside, with its windows and the ducts that
come in through them. Each window is dimensioned from the wall's left end and from the ceiling,
with its size, for the precaster who casts it and the crew who breaks it out:

```pycon
>>> # Draw the south wall alone
>>> d = pn.wall_drawing(site, "MH-1", "south")
```

<!-- output: d as vault-penetrations-wall.svg -->
![MH-1's south wall in elevation, seen from inside, to scale: knockout KO-3, 275 by 475 mm, dashed, 312 mm from the wall's left end and 358 mm below the ceiling, with D-3's two ducts one above the other inside it, and the wall's 1829 mm length and 2134 mm depth](images/vault-penetrations-wall.svg)

`schedule` lists every penetration with its window, ducts, position, opening and cables, then
any window no route uses:

```pycon
>>> # The openings as a table
>>> for row in pn.schedule(site, "MH-1"):
...     print(row)
('MH-1', 'west', 'KO-1', 'D-1', '4 × 103 mm, 2 rows', '610', '795', '475 × 475', 'C-1, F-1, F-2')
('MH-1', 'east', 'KO-2', 'D-2', '4 × 103 mm, 2 rows', '610', '795', '475 × 475', 'F-1, F-2')
('MH-1', 'south', 'KO-3', 'D-3', '2 × 103 mm, 2 rows', '450', '595', '275 × 475', 'C-1')
```

## Keep the racks clear

[`vault_hardware.rack_wall`](../reference/pathways/vault_hardware.md) racks the longest wall
that no duct comes in through and that has no window. Where only a wall with a window is free,
the racking carries the window, and `vault_hardware.check` finds a rack or a closure bracket
less than the closure clearance from it. Here a spare knockout is cast in the north wall,
behind the middle rack:

```pycon
>>> from ictdesign.pathways import vault_hardware as vh
>>> # A spare opening on the north wall
>>> spare = Window("KO-4", "north", 914, 700, 300, 300)
>>> site.structures[0] = replace(site.structures[0], windows=(*site.structures[0].windows, spare))
>>> # Choose the racks again
>>> r = vh.rack_wall(site, "MH-1")
>>> # What it chose
>>> print(*vh.describe(r).split("; "), sep="\n")
MH-1 north wall, mh-4x6x7-h20: 3 × 48 in rack at 609.4 mm
4 in arm at slot 2: F-1 ribbon-864, F-2 loose-tube-144
4 in arm at slot 5: C-1 filled-copper-100-24awg
window KO-4 knockout 300 × 300 mm at 914 mm, 700 mm down
>>> # One rack is too close to the opening
>>> for p in vh.check(r):
...     print(p.kind, p.message)
window Rack 2 at 914 mm on MH-1's north wall is less than 152 mm from KO-4 knockout 300 × 300 mm: move the racks or rack another wall.
```

A narrower spare knockout between the first two racks clears them both, and the racking
drawing shows it in the wall:

```pycon
>>> # Move the opening and make it narrower
>>> spare = Window("KO-4", "north", 610, 700, 200, 300)
>>> site.structures[0] = replace(site.structures[0], windows=(*site.structures[0].windows[:3], spare))
>>> # Choose again
>>> r = vh.rack_wall(site, "MH-1")
>>> # An empty list: it fits now
>>> vh.check(r)
[]
>>> # Draw it
>>> d = vh.racking_drawing(r)
```

<!-- output: d as vault-penetrations-racking.svg -->
![MH-1's north wall racked, in elevation: three 48 in racks 609 mm apart with two levels of 4 in arms carrying F-1 and F-2, then C-1, and the spare knockout KO-4, dashed, between the first two racks below the arms; beside it a section through a rack](images/vault-penetrations-racking.svg)

## Number and seal the ducts

Each duct is named by its wall's letter and its number on that wall, counted from the left, seen
from inside, and down each route's rows. An innerduct adds its number after a dot (`W1.2`).
The butterfly labels the ducts this way. `duct_ends` lists every duct and innerduct end with the
cables through it and the seal that closes it against water and gas. An empty duct takes a
plug, one cable a cable seal, and several cables a multi-cable transit seal. A duct with
innerducts is sealed round them, and each innerduct on its own:

```pycon
>>> # Every duct end, and how it is sealed
>>> for e in pn.duct_ends(site, "MH-1"):
...     print(e.id, e.route, e.position, e.cables, e.seal)
E1 D-2 A1 ('F-1', 'F-2') multi-cable-seal
E2 D-2 A2 () duct-plug
E3 D-2 B1 () duct-plug
E4 D-2 B2 () duct-plug
S1 D-3 A1 ('C-1',) cable-seal
S2 D-3 B1 () duct-plug
W1 D-1 A1 ('F-1', 'F-2', 'C-1') multi-cable-seal
W2 D-1 A2 () duct-plug
W3 D-1 B1 () duct-plug
W4 D-1 B2 () duct-plug
```

The seals come from the `[[seal]]` rows of
[`vault_hardware.toml`](../reference/data/vault_hardware.md). Where a duct end is finished
differently, give the structure a [`DuctSeal`](../reference/pathways/structures.md) for it: a
different seal, `none` for an end left open, or how far the duct stands out from the wall.
`check` finds an open end, a seal that does not suit its end, and an end standing out more than
the rule's 2 in:

```pycon
>>> from ictdesign.pathways.structures import DuctSeal
>>> # Seal some of them the wrong way
>>> site.structures[0] = replace(
...     site.structures[0],
...     seals=(DuctSeal("W1", "cable-seal"), DuctSeal("S2", "none"), DuctSeal("E2", projection_mm=75)),
... )
>>> # Each one is named
>>> for p in pn.check(site, "MH-1"):
...     print(p.kind, p.message)
projection E2 stands 75 mm out from MH-1's east wall; the rule allows 51 mm: cut it back.
unsealed S2 (D-3 B1) in MH-1's south wall is left open: seal it against water and gas.
seal W1 (D-1 A1) carries 3 cables; a cable seal takes 1.
>>> # One row of the seal list
>>> pn.seal_schedule(site, "MH-1")[1]
('MH-1', 'E2', 'D-2', 'A2', '102', '', 'duct plug', '75')
```

The site's [bill of materials](../reference/spaces/site_bom.md) counts the seals of every
structure. `seal_details` draws the typical ends in section through the wall, each
dimensioned:

```pycon
>>> # Draw how each seal is made
>>> d = pn.seal_details()
```

<!-- output: d as vault-penetrations-seals.svg -->
![Four sections through a 152 mm wall at a 114 mm duct, outside to the left and inside to the right: an empty duct closed by a duct plug at the wall's inside face, a duct round one cable closed by a cable seal, a duct round three cables closed by a multi-cable transit seal, and a duct with three innerducts, sealed round them at the face, the innerducts standing out at most 51 mm, one sealed round its cable and two plugged](images/vault-penetrations-seals.svg)
