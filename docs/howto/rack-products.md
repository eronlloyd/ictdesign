---
index: 114
group: "Spaces and data halls"
summary: "a two-post telecom rack and an Open Rack V3 as products: the frame, its accessories, one bill of materials, and checks of load, cross brace and units."
---

# Specify a rack as a product

A rack is a product before it holds any equipment: a frame, the parts it comes with, and the
accessories chosen for the room. [`spaces.rack_products`](../reference/spaces/rack_products.md)
defines that product once, so it can be counted, checked and drawn. This guide specifies the
classic two-post telecom rack, then an [Open Rack V3](https://www.opencompute.org/documents/open-rack-base-specification-version-3-rev1-1-030524-pdf/)
(ORv3) frame from the Open Compute Project (OCP) on the same model.

It is the first step of phase 5 of the
[assembly framework plan](https://github.com/eronlloyd/ictdesign/issues/519). The sizes, parts
and counts are rows in [`assemblies_racks.toml`](../reference/data/assemblies_racks.md), each
with its source.

## The two-post rack

Pick a frame and say how many of each accessory it gets:

```pycon
>>> from ictdesign.spaces.rack_products import rack_product
>>> # A two-post rack with the parts you choose
>>> two_post = rack_product(
...     "two-post-45u",
...     {
...         "vertical-manager": 2,
...         "horizontal-manager": 2,
...         "runway-kit": 1,
...         "busbar": 1,
...         "bonding-jumper": 1,
...         "anchor-kit": 1,
...     },
... )
>>> # What to order
>>> for quantity, unit, slug, name, level in two_post.bom():
...     print(f"{quantity:>3} {name}")
  2 Rack upright, 3 in channel, tapped rails
  2 Rack top angle
  2 Rack base angle
  2 Vertical cable manager, rack height
  2 Horizontal cable manager, 2U
  1 Runway-to-rack mounting kit
  1 Rack grounding busbar
  1 Rack bonding jumper kit, two-hole lug
  1 Floor anchor kit, four anchors
 12 Rack assembly bolt, nut and lock washer
 24 Equipment mounting screw, 12-24
```

`bom(racks=4)` counts the parts of four of them. The counts are typical of makers' data sheets
and need checking against the product you buy.

`product_views` draws the front, with every unit numbered from the bottom, and the right side
(`product_elevation` and `product_side` draw one of them):

```pycon
>>> from ictdesign.spaces.rack_products import product_views
>>> d = product_views(two_post)
```

<!-- output: d as rack-product-two-post.svg -->
![Front of a 45U two-post rack with a vertical cable manager on each side, and its right side with one channel upright on a 381 mm deep base](images/rack-product-two-post.svg)

`rack_type()` gives the rack to [`spaces.racks`](../reference/spaces/racks.md), to mount devices
in or place on a floor:

```pycon
>>> # The same rack, ready to fill with equipment
>>> rack = two_post.rack_type()
>>> rack.u_height, rack.outer_height_mm, rack.max_weight_kg
(45, 2134.0, 453.0)
```

### Stand a maker's cable managers beside it

The accessory above is a cable manager of no particular make.
[`spaces.cable_managers`](../reference/spaces/cable_managers.md) has makers' products, with the
sizes from their data sheets
([`vertical_managers.toml`](../reference/data/vertical_managers.md)). `fit_managers` stands one on
each side of a rack, and every view then shows it at its size:

```pycon
>>> from ictdesign.spaces.cable_managers import fit_managers, manager_products
>>> from ictdesign.spaces.rack_views import rack_views
>>> from ictdesign.spaces.racks import Device, Rack, device_type
>>> # Which ones are at least 250 mm wide?
>>> [slug for slug, m in manager_products().items() if m.width_mm >= 250]
['panduit-pr2vd10', 'panduit-pr2vd12', 'panduit-pr2vfd10']
>>> # A double-sided one on each side, a channel at the front and one at the rear
>>> managed = fit_managers(rack, "panduit-pr2vd10")
>>> [m.name for m in managed.managers]
['front left manager', 'rear left manager', 'front right manager', 'rear right manager']
>>> # Mount a panel and draw the rack from every side
>>> d = rack_views(Rack(managed, [Device(device_type("patch-panel-24-1u"), 40)], name="R1"))
```

<!-- output: d as rack-product-managers.svg -->
![Plan, sides, front and rear of a 45U two-post rack with a 254 mm wide cable manager standing on each side of it, a finger at every rack unit and a door on both faces](images/rack-product-managers.svg)

Place racks of this type on a floor and
[the managers fill up](tray-routing.md#on-into-the-cabinets) with the cables you route to them.
Where a maker publishes the usable area of a channel, the fill is of that.

## Open Rack V3

An Open Rack frame has two sets of holes: one for the 48 mm OpenU (OU), and one for the 44.45 mm
rack unit (RU) of a 19 in rack:

```pycon
>>> from ictdesign.spaces.rack_products import rack_frame
>>> # A frame that takes two sizes of unit
>>> frame = rack_frame("orv3")
>>> for pitch in frame.pitches:
...     print(pitch.unit, pitch.unit_mm, pitch.count, pitch.height_mm)
OU 48.0 44 2112.0
RU 44.45 47 2089.15
```

The two do not swap one for one. A power shelf 46.2 mm high takes one OU, but two RU:

```pycon
>>> # How many units a 46.2 mm shelf takes in each
>>> frame.pitch("OU").units_for(46.2), frame.pitch("RU").units_for(46.2)
(1, 2)
```

Its accessories come from section 12 of Meta's ORv3 frame specification:

```pycon
>>> # An Open Rack with its doors, panels and busbar
>>> orv3 = rack_product(
...     "orv3",
...     {
...         "side-panel": 2,
...         "cable-tray": 1,
...         "busbar": 1,
...         "it-bracket": 12,
...         "power-shelf-bracket": 2,
...         "rear-door": 1,
...     },
... )
```

## Check it against the equipment

The frame's 1,400 kg rating includes its accessories, and over 800 kg it needs a cross brace.
Give `check` the equipment's weight and units, and the weight of each accessory you know:

```pycon
>>> from ictdesign.spaces.rack_products import check
>>> # Its load, and the weight of what is bolted to it
>>> weights_kg = {"side-panel": 15, "busbar": 25, "rear-door": 160}
>>> for problem in check(orv3, gear_kg=1100, units=38, weights_kg=weights_kg):
...     print(problem)
error (brace): Open Rack V3 frame, 44 OU carries 1315 kg: over 800 kg it needs a cross brace, at OU 18 to 27.
error (weight): Rear door, split, or rear door heat exchanger: 160 kg is over the 150 kg the frame takes.
warning (weight): No weight given for cable-tray, it-bracket, power-shelf-bracket: the load leaves them out.
```

The accessory weights here are examples: neither specification gives them, so take them from
the maker. A lighter door and a cross brace, which takes one OU, clear both errors:

```pycon
>>> # Add the brace, use a lighter door, and it passes
>>> braced = rack_product("orv3", {**orv3.options, "cross-brace": 1})
>>> weights_kg = {
...     "side-panel": 15,
...     "cable-tray": 4,
...     "busbar": 25,
...     "it-bracket": 2,
...     "power-shelf-bracket": 2,
...     "rear-door": 120,
...     "cross-brace": 6,
... }
>>> check(braced, gear_kg=1100, units=38, weights_kg=weights_kg)
[]
>>> d = product_views(braced)
```

<!-- output: d as rack-product-orv3.svg -->
![Front of an Open Rack V3 frame with 44 OU, its busbar at the center and a cross brace at OU 23, and its right side, 1068 mm deep](images/rack-product-orv3.svg)

## What comes next

- [`spaces.racks`](../reference/spaces/racks.md) still counts every rack in 44.45 mm units, so
  `rack_type()` refuses the ORv3 frame until
  [48 mm units](https://github.com/eronlloyd/ictdesign/issues/935) are in.
- [Build a rack from its parts](fitted-racks.md) puts equipment in the frame.
- The OCP documents the library works from are listed in
  [`ocp_documents.toml`](../reference/data/ocp_documents.md).

See also [Count what a room's trays are made of](pathway-assemblies.md), which uses the same
assembly model, and [`power.ocp`](../reference/power/ocp.md) for the ORv3 busbar and power shelf.
