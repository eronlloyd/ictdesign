---
index: 294
group: "Cabling and fiber"
summary: "a GPU cluster's switch rack split left and right into numbered bundles, with their ties, labels, install order and a drawing of the rack's front."
---

# Dress the cables of an AI switch rack

A leaf rack in a GPU cluster can hold five hundred cables or more in a few rack units. If each
one takes its own way out, nobody can reach a switch to replace it. This recipe plans the rack
before the first cable goes in: which side each cable leaves by, which bundle it is in, and
which bundle goes first. It uses [`cabling.dressing`](../reference/cabling/dressing.md) on the
cluster from [checking an installed fabric](cable-validation.md).

## Split each switch down the middle

Cables from the left half of a switch go to the left side of the rack, and the rest go to the
right. No cable crosses the front of a neighbor. On each side, the cables to one far rack make
one bundle:

```pycon
>>> from ictdesign.cabling.dressing import dress
>>> from ictdesign.network.netbox import superpod_build
>>> # Bundle the cables of one network rack
>>> build = superpod_build("dgx-b200")
>>> rack = dress(build, "SU1-NET")
>>> # How many bundles, and how many cables
>>> len(rack.bundles), sum(b.count for b in rack.bundles)
(80, 508)
>>> # How many go down each side
>>> sum(b.count for b in rack.side("left")), sum(b.count for b in rack.side("right"))
(256, 252)
```

The split takes a switch's first half of ports to be its left half. Compare that with the front
of your own switch before you print a label.

## See the rack

```pycon
>>> from ictdesign.cabling.dressing import dressing_drawing
>>> # Draw the rack with its bundles
>>> d = dressing_drawing(rack)
```

<!-- output: d as rack-dressing.svg -->
![The front of a rack of eight leaf switches at U41 to U48: thin blue bundles leave the left half of each switch for the left cable space and one thick bundle leaves each right half for the right, all turning up to the top of the rack, with bundle numbers and cable counts beside each switch and four green bundles that stay in the rack](images/rack-dressing.svg)

`feed="bottom"` draws the same rack with its cables leaving under a raised floor.

## Install in order

Bundles are numbered in the order they go in. Cables that leave the rack go before cables that
stay in it, and the lowest switch goes first. That way each new bundle lies in front of the
last one and never has to be threaded behind it:

```pycon
>>> # One bundle: its switch, its side, where it goes, its ports
>>> first = rack.bundles[0]
>>> first.switch, first.side, first.far, first.ports
('su1-r8-leaf1', 'left', 'SU1-R01', ('p1', 'p2', 'p3', 'p4'))
>>> # The bundles that stay inside the rack
>>> [b.number for b in rack.bundles if b.inside]
[77, 78, 79, 80]
```

Lay the bundle, dress it and tie it. Then plug it in, cleaning each plug and each port first.
Leave the slack at the leaf end, where there is room for it.

## Cut the ties

Each bundle knows how thick it is, how long a strap goes round it, and how many it needs for
its length:

```pycon
>>> # A large bundle: its size, its strap, and the ties in 20 m
>>> uplink = next(b for b in rack.side("right") if b.far == "SPINE")
>>> uplink.count, uplink.diameter_mm, uplink.strap_mm, uplink.ties(20)
(31, 18.9, 80, 27)
```

Use hook-and-loop straps, never zip ties. A strap that dents a jacket is too tight.

## Print the labels

Both ends of every cable, with its bundle's number. `Id` is the cable's id, the same one
[`netbox.with_ids`](../reference/netbox.md) gives it in NetBox:

```pycon
>>> from ictdesign.cabling.dressing import label_csv
>>> # A label for each end
>>> print("\n".join(label_csv(rack).splitlines()[:4]))
Id,bundle,near_end,far_end,side
cable:compute-264,1,su1-r8-leaf1:p1,node1:ib8,left
cable:compute-272,1,su1-r8-leaf1:p2,node2:ib8,left
cable:compute-280,1,su1-r8-leaf1:p3,node3:ib8,left
```

Stock a few spares of the longest cable too, so a bad one can be replaced at once:

```pycon
>>> # Ports left free
>>> rack.spares
3
```

## Check the room

```pycon
>>> from ictdesign.cabling.dressing import check
>>> # The rack is too full for its cables to turn
>>> for problem in check(rack):
...     print(problem.message)
SU1-NET has 0U clear at the top: leave about 4U for the cables to turn.
SU1-NET has 0U clear at the bottom: leave about 4U for the cables to turn.
```

The sample cluster packs its switches to the very top of the rack. In a real one, move them down
by 4U so the bundles have room to turn. `check` also says when a side's bundles would fill over
half of the space beside the rails.

## Learn more

- [Check an installed fabric against its design](cable-validation.md) once the cables are in.
- [AI interconnects](../resources/reference-sheets.md#connectors-and-pluggables), a sheet of the reach,
  power and bend of each cable type.
- NVIDIA's [Cabling Data Centers Design Guide](https://docs.nvidia.com/dgx-superpod/design-guide-cabling-data-centers/latest/),
  where the numbers for ties, slack and clear units come from. ictdesign is independent of
  NVIDIA.
