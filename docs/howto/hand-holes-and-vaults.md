---
index: 313
group: "Outside plant"
summary: "the typical hand holes, pull boxes and maintenance holes (precast vaults), their covers and ratings, each drawn to scale in plan and section, dimensioned in inches and millimeters, and set side by side as a gallery."
---

# Pick a hand hole or vault size

A duct route stops at a hand hole or a maintenance hole wherever a cable is pulled, spliced or
coiled. Which one depends on what it must hold, a closure and its slack or only a pull, and on
what drives over it. This recipe lists the typical sizes the library carries, draws one to
scale in plan and in section with
[`pathways.structure_details`](../reference/pathways/structure_details.md), and sets them all
side by side as a gallery. The same gallery is the
[hand holes and vaults reference sheet](../resources/reference-sheets.md#outside-plant).

The sizes are generic rows of [`osp_structures.toml`](../reference/data/osp_structures.md),
typical of makers' catalogs and not products, and their cover ratings are ANSI/SCTE 77 tiers
and AASHTO H-20 as makers' catalogs reproduce them: all need validation
([#670](https://github.com/eronlloyd/ictdesign/issues/670)). Use the project's own products
and the road owner's rating. To place them on a site, see
[Plan a campus's outside plant](outside-plant.md).

## The typical sizes

[`detail_types`](../reference/pathways/structure_details.md) gives the below-grade types,
smallest first, each with its inside size, its cover and what it is typically used for:

```pycon
>>> from ictdesign.pathways.structure_details import cover_text, detail_types
>>> from ictdesign.units import mm_to_in
>>> # Every type, its inside size and its cover
>>> for t in detail_types():
...     size = " × ".join(
...         f"{mm_to_in(v):.0f}" for v in (t.inside_width_mm, t.inside_length_mm, t.inside_depth_mm)
...     )
...     print(f"{t.slug:22} {size:>14} in  {cover_text(t)}")
pull-box-12x12x12-t8     12 × 12 × 12 in  Cover 12 × 12 in (305 × 305 mm), one piece
handhole-11x18x12-t8     11 × 18 × 12 in  Cover 18 × 11 in (457 × 279 mm), one piece
handhole-13x24x18-t8     13 × 24 × 18 in  Cover 24 × 13 in (610 × 330 mm), one piece
handhole-17x30x24-t15    17 × 30 × 24 in  Cover 30 × 17 in (762 × 432 mm), one piece
handhole-24x36x24-t15    24 × 36 × 24 in  Cover 36 × 24 in (914 × 610 mm), one piece
handhole-30x48x36-t22    30 × 48 × 36 in  Cover 48 × 30 in (1219 × 762 mm), 2 pieces
mh-3x5x4-h20             36 × 60 × 48 in  Cover 60 × 36 in (1524 × 914 mm), 2 pieces
mh-4x6x7-h20             48 × 72 × 84 in  Frame and cover 30 in (762 mm) round, on 12 in (305 mm) of grade rings
mh-6x10x7-h20           72 × 120 × 84 in  Frame and cover 36 in (914 mm) round, on 12 in (305 mm) of grade rings
mh-6x12x7-h20           72 × 144 × 84 in  Frame and cover 36 in (914 mm) round, on 12 in (305 mm) of grade rings
```

A hand hole or pull box is worked from grade; a maintenance hole, the precast vault a splicer
climbs into, has a floor, a roof as thick as its walls and, on the larger ones, a round frame
and cover on grade rings.

## The cover rating and the setting

Each cover's rating meets the settings up to the heaviest one it suits:
[`heaviest_setting`](../reference/pathways/structure_details.md) finds it, and
[`check`](../reference/pathways/structures.md) flags a structure placed somewhere heavier.

```pycon
>>> from ictdesign.pathways.structure_details import heaviest_setting, rating_text
>>> from ictdesign.pathways.structures import structure_type
>>> # Where each rating may go
>>> heaviest_setting("tier-15").label
'Driveway or parking lot, occasional deliberate vehicle'
>>> rating_text(structure_type("handhole-30x48x36-t22"))
'SCTE 77 Tier 22, 22,500 lbf: up to off roadway, deliberate heavy vehicles'
```

## One size, to scale

[`detail`](../reference/pathways/structure_details.md) draws a type in plan, with its cover,
and in section along its length: grade, the cover, the walls, the gravel under an open bottom
or the floor of a maintenance hole, a duct through each end wall and the soil round it. Its
inside length, width and depth are dimensioned in inches and millimeters:

```pycon
>>> from ictdesign.pathways.structure_details import detail
>>> # Draw one at 1:20
>>> d = detail("handhole-17x30x24-t15", scale_ratio=20)
>>> d.title
'Hand hole 17 × 30 × 24 in, Tier 15: plan and section, 1:20'
```

<!-- output: d as hand-hole-17x30-detail.svg -->
![The 17 by 30 by 24 inch Tier 15 hand hole at 1:20: its plan with the one-piece cover, L 30 in (762 mm) and W 17 in (432 mm); its section with grade, the cover, the walls on a gravel base, a duct through each end wall and D 24 in (610 mm); then its cover, its Tier 15 rating up to a driveway or parking lot, and its use as the common FTTx splice point](images/hand-hole-17x30-detail.svg)

A maintenance hole is dimensioned from grade to its bottom too, the depth to dig:

```pycon
>>> # A maintenance hole is larger, so 1:50
>>> d = detail("mh-4x6x7-h20", scale_ratio=50)
```

<!-- output: d as maintenance-hole-4x6-detail.svg -->
![The 4 by 6 by 7 foot H-20 maintenance hole at 1:50: its plan with the 30 inch round frame and cover on the roof; its section with the grade rings, roof, walls, floor and two ducts through each end wall, D 84 in (2134 mm) inside and 108 in (2743 mm) from grade to the bottom](images/maintenance-hole-4x6-detail.svg)

## A gallery of sizes

[`gallery`](../reference/pathways/structure_details.md) sets several details in a grid at one
scale, with a graphic scale in meters and in feet that stays true when the page is printed
smaller:

```pycon
>>> from ictdesign.pathways.structure_details import gallery
>>> # All the small ones on one sheet
>>> g = gallery(
...     detail_types(["pull-box", "handhole"]),
...     scale_ratio=25,
...     columns=3,
...     title="Hand holes and pull boxes",
... )
>>> g.title
'Hand holes and pull boxes, 1:25'
```

<!-- output: g as hand-hole-gallery.svg -->
![Six hand holes and pull boxes at 1:25, from the 12 by 12 by 12 inch Tier 8 pull box to the 30 by 48 by 36 inch Tier 22 hand hole with its two-piece cover, each in plan and section with its inside size in inches and millimeters, its cover, its rating and its typical use, and graphic scales in meters and feet](images/hand-hole-gallery.svg)

```pycon
>>> # All the precast vaults on another
>>> g = gallery(
...     detail_types(["maintenance-hole"]),
...     scale_ratio=50,
...     columns=2,
...     title="Maintenance holes (precast vaults)",
... )
```

<!-- output: g as maintenance-hole-gallery.svg -->
![Four maintenance holes at 1:50: 3 by 5 by 4 feet with a two-piece lid, and 4 by 6, 6 by 10 and 6 by 12 by 7 feet with round frames and covers on grade rings, each in plan and section, dimensioned, with its H-20 rating and typical use](images/maintenance-hole-gallery.svg)
