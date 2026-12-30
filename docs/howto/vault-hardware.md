---
index: 318
group: "Outside plant"
summary: "cable racks, arms, saddles, anchors and closure brackets on a maintenance hole's wall, racked for the cables through it, checked, drawn in elevation and section, and counted for a site."
---

# Rack a vault wall

Cables in a maintenance hole or vault don't lie on the floor. They run along a wall on rack
arms, and the arms hang on cable racks anchored to the concrete. Splice closures hang on wall
brackets. [`pathways.vault_hardware`](../reference/pathways/vault_hardware.md) has those parts,
drawn to scale. It racks a wall for the cables that pass through a structure, checks the
racking, draws it in elevation and section, and counts it for a site. This is phase 4 of the
[outside plant hardware plan](https://github.com/eronlloyd/ictdesign/issues/730), and it
follows [Build pole attachments](pole-hardware.md).

The parts come from [`vault_hardware.toml`](../reference/data/vault_hardware.md). Their sizes
and ratings are generic and typical of makers' catalogs, and every row has a source and is
marked for validation. Use the products and the owner's standards your project names.

## The parts

Racks come in stock lengths, with an arm slot every 1-1/2 in. Arms come in stock reaches, each
rated for the load at its tip. `parts_drawing` draws each rack and arm from the side, with the
saddle, the wedge anchor and the closure bracket:

```pycon
>>> from ictdesign.pathways import vault_hardware as vh
>>> # Rack sizes: length, slots and anchors
>>> [(r.length_in, r.slots, r.anchors) for r in vh.racks()]
[(18.0, 12, 2), (24.0, 16, 2), (36.0, 24, 3), (48.0, 32, 3), (60.0, 40, 4)]
>>> # Arm sizes, and the load each is rated for
>>> [(a.length_in, a.rated_lbf) for a in vh.arms()]
[(4.0, 300.0), (6.0, 300.0), (8.0, 250.0), (10.0, 250.0), (12.0, 200.0), (14.0, 200.0)]
>>> # Draw them
>>> d = vh.parts_drawing()
```

<!-- output: d as vault-hardware-parts.svg -->
![The vault racking hardware drawn from the side to scale: the 18, 24, 36, 48 and 60 in cable racks with their arm slots and anchor holes, the 4 to 14 in rack arms with their ratings, the cable saddle, the wedge anchor and the splice closure wall bracket](images/vault-hardware-parts.svg)

## A wall as a line of text

A racking is one wall: the structure, the wall (as the structure faces unturned, seen from
inside), the structure's type and its racks. Then come the arm levels and the closures, split by
semicolons. Every rack carries an arm at every level, so a cable runs from rack to rack along the
wall. A cable is its name and its [outside plant cable](../reference/cabling/osp.md) type, or its
name and its diameter:

```pycon
>>> # One wall of a manhole, as text
>>> r = vh.parse(
...     "MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 610 mm; "
...     "8 in arm at slot 2: F-1 loose-tube-144, F-2 loose-tube-144; 6 in arm at slot 6: C-1 25 mm"
... )
>>> # Where its racks go
>>> r.positions_mm
(304.4, 914.4, 1524.4)
>>> # What to order
>>> for n, p in r.items():
...     print(n, p.label)
3 cable rack, 36 in
9 wedge anchor, 1/2 in × 3-3/4 in, with nut and washer
3 rack arm, 8 in
3 rack arm, 6 in
9 cable saddle
>>> # Written as text and read back, it is the same
>>> vh.parse(vh.describe(r)) == r
True
```

The racks are centered on the wall, here 304 mm in from each corner. Each rack takes three
anchors, and each cable takes a saddle on every arm it lies on.

## Check a racking

`check` takes the racking against the rule row of the data: racks at most 36 in apart, arms
at least 3 in apart, and 6 in clear round a closure. It also finds racks that run off the
wall or too close to the floor, arms too short for the cables side by side on them, and arms
loaded past their rating:

```pycon
>>> # A wall with mistakes in it
>>> r = vh.parse(
...     "MH-1 north wall, mh-4x6x7-h20: 2 × 60 in rack at 1219 mm; "
...     "4 in arm at slot 2: C-1 filled-copper-100-24awg, C-2 filled-copper-100-24awg, "
...     "C-3 filled-copper-100-24awg; 4 in arm at slot 3: F-1 loose-tube-144"
... )
>>> # Each one says what to change
>>> for p in vh.check(r):
...     print(p.kind, p.message)
spacing Racks 1219 mm apart on MH-1's north wall; the rule allows 914 mm. Use 3 racks.
depth A 60 in rack 305 mm below the ceiling leaves less than 305 mm to MH-1's floor: use a 48 in rack.
reach The 4 in arms at slot 2 reach 102 mm, and C-1, C-2, C-3 need 126 mm: use 6 in arms.
gap Arms at slots 2 and 3 are 38 mm apart; they need 76 mm.
```

`diagnose` points at each word of a line it can't read:

```pycon
>>> # It helps with typing mistakes too
>>> for e in vh.diagnose("MH-1 northe wall, mh-4x6x7-h20: 3 × 30 in rack at 610 mm"):
...     print(e)
A wall is one of north, south, east, west. Did you mean north?
  MH-1 northe wall, mh-4x6x7-h20: 3 × 30 in rack at 610 mm
       ^^^^^^
No 30 in cable rack: stock racks are 18, 24, 36, 48, 60 in.
  MH-1 northe wall, mh-4x6x7-h20: 3 × 30 in rack at 610 mm
                                      ^^
```

## Rack a site's maintenance hole

`rack_wall` racks a wall of a [`Site`](../reference/spaces/site.md)'s structure for the cables
placed through it. Here a maintenance hole sits between two buildings, with four cables placed
through it and an in-line closure set in it:

```pycon
>>> from ictdesign.cabling.osp import Closure
>>> from ictdesign.pathways.structures import Structure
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
>>> # A site with two buildings
>>> site = Site("East campus", boundary=rect(-10000, -60000, 300000, 120000))
>>> site.buildings += [
...     building("HQ", 0, -10000, 30000, 20000, ((30000, 0), (27000, 0))),
...     building("Shop", 230000, -5000, 15000, 10000, ((0, 0), (3000, 0))),
... ]
>>> # A manhole between them
>>> site.structures.append(Structure("MH-1", 130000, 0, "mh-4x6x7-h20", "roadway"))
>>> # Ducts from each building to the manhole
>>> site.pathways += [
...     DuctRoute("D-1", ((30000, 0), (130000, 0)), a="HQ", b="MH-1", ducts=4, rows=2),
...     DuctRoute("D-2", ((130000, 0), (230000, 0)), a="MH-1", b="Shop", ducts=4, rows=2),
... ]
>>> # The cables
>>> for name, cable in [
...     ("F-1", "ribbon-864"),
...     ("F-2", "loose-tube-144"),
...     ("F-3", "loose-tube-144"),
...     ("C-1", "filled-copper-100-24awg"),
... ]:
...     site.cables.append(placement(site, name, cable, "HQ", "Shop"))
>>> # One splice closure in the manhole
>>> site.closures.append(Closure("SC-1", "MH-1", "inline-closure-96"))
>>> # Let the library choose the racks
>>> r = vh.rack_wall(site, "MH-1")
>>> # What it chose
>>> print(*vh.describe(r).split("; "), sep="\n")
MH-1 north wall, mh-4x6x7-h20: 3 × 48 in rack at 609.4 mm
4 in arm at slot 2: F-1 ribbon-864, F-2 loose-tube-144
4 in arm at slot 5: F-3 loose-tube-144, C-1 filled-copper-100-24awg
closure SC-1 inline-closure-96 at 914.4 mm, 1776.6 mm down
>>> # An empty list: no problems
>>> vh.check(r)
[]
```

The ducts come in through the east and west walls, so the cables run along the north wall, the
longest one that has no ducts. A 60 in rack would leave less than 305 mm to the floor, so the
racks are 48 in. Three racks keep them under 36 in apart. The cables go two to an arm, and
each pair is on the shortest arm that reaches them. The closure is 600 mm long, too long to fit
between racks 609 mm apart with 6 in clear each side, so it hangs under the racks.

## Draw the wall

`racking_drawing` draws the wall in elevation, seen from inside, beside a section through a
rack. Each part is numbered, with the parts list beside it. The dimensions give the racks'
spacing, the wall's length and depth, the rack and its arm levels, and each arm's reach:

```pycon
>>> # Draw the wall
>>> d = vh.racking_drawing(r)
```

<!-- output: d as vault-hardware-racking.svg -->
![MH-1's north wall racked, in elevation: three 48 in racks 609 mm apart, two levels of 4 in arms carrying F-1 and F-2, then F-3 and C-1, along the wall, and the in-line closure SC-1 on its two brackets under the racks, with the spacing, depth and level dimensions; beside it a section through a rack, with each arm's cables on their saddles and the arm's reach, and the closure standing off the wall on its bracket](images/vault-hardware-racking.svg)

## Count it for a site

`rackings(site)` racks every maintenance hole that a placed cable passes through. Hand holes
get no racks. The site's [bill of materials](../reference/spaces/site_bom.md) counts the
racking hardware with the structures, and the seals that close each duct end
([Place knockouts in a vault wall](vault-penetrations.md) shows how they are picked). Closures
are counted once, with the site's closures:

```pycon
>>> from ictdesign.spaces import site_bom
>>> # The hardware for the whole site
>>> for row in site_bom.bom(site):
...     if row[4] == "hardware" and "bond" not in row[2]:
...         print(row[0], row[3])
3 cable rack, 48 in
13 wedge anchor, 1/2 in × 3-3/4 in, with nut and washer
6 rack arm, 4 in
12 cable saddle
2 multi-cable transit seal
6 duct plug
```

`bom` gives the same count for any list of rackings, without a site.
