---
index: 50
group: "Cabling and fiber"
summary: "a cable's least radius installed and while pulling, drawn to scale beside a credit card, and a gauge printed at full size to check a bend in the field."
---

# See and check a cable's bend radius

Most of us know the rule of thumb: a cable rests at no less than about ten times its diameter
and is pulled at no less than twenty. Few can say what that looks like on a 7.6 mm Cat 6A
cable or a 10.5 mm outside plant fiber cable, or how to check a bend once it is made.
[`cabling.bends`](../reference/cabling/bends.md) gives the radius for a cable in both states,
draws the two bends to scale beside a credit card, and prints a gauge at full size to hold
inside a real bend.

Each code block is run as a test, so the output shown here is what you'll see.

## A cable's two radii

A bend radius is measured to the *inside* of the bend. A cable is pulled at a larger radius
than it rests at, because the pulling tension presses it into the bend. `bend_radii` takes a
rule for the cable's family and its outside diameter (a typical one when you leave it out):

```pycon
>>> from ictdesign.cabling.bends import bend_radii, bend_rules
>>> # Every kind of cable with a rule
>>> [r.slug for r in bend_rules()]
['utp-4pair', 'multipair', 'fiber-indoor-2-4', 'fiber-indoor', 'fiber-osp', 'coax-drop', 'twinax-dac', 'power-mc', 'power-tc', 'power-mv']
>>> # A fiber cable for outdoors, 10.5 mm across
>>> osp = bend_radii("fiber-osp", 10.5)
>>> print(osp.installed.describe())
Installed, no load: R 105 mm (4.13 in), 10 × OD
>>> print(osp.pulling.describe())
Pulling, under tension: R 210 mm (8.27 in), 20 × OD
```

A radius is half the loop. The loop a cable makes at its least radius is twice the radius
across on the inside, and two cable diameters more on the outside, which is what you see
when you look at a coil:

```pycon
>>> # The smallest reel or sheave that is wide enough
>>> osp.pulling.inside_diameter_mm, osp.pulling.outside_diameter_mm
(420.0, 441.0)
```

Some rules are a fixed radius, and some change with the cable's size. Where nothing is
published for pulling (coax and power), `pulling` is `None` until you give the maker's value:

```pycon
>>> # Each radius says where it comes from
>>> bend_radii("fiber-indoor-2-4").installed.basis
'25 mm'
>>> # The rule changes with the cable's size
>>> bend_radii("power-tc", 20).installed.basis, bend_radii("power-tc", 30).installed.basis
('4 × OD', '5 × OD')
>>> bend_radii("coax-drop").pulling is None
True
```

A maker's data sheet wins over every rule: give its multiples, or describe a cable the rules
don't cover:

```pycon
>>> # Use the maker's own figure where the data sheet gives one
>>> cat6a = bend_radii("utp-4pair", 7.6, pulling_multiple=10)
>>> cat6a.installed.radius_mm, cat6a.pulling.radius_mm
(30.4, 76.0)
>>> # No rule for this cable: give both multiples yourself
>>> bend_radii(None, 12.0, installed_multiple=8, pulling_multiple=16, label="Hybrid").pulling.radius_mm
192.0
```

## Draw it to scale

`bend_drawing` draws both bends at full size in millimeters, side by side with a credit card
for scale, and dimensions what a technician measures: the radius, the loop's inside and
outside diameters and the cable's own diameter, in millimeters and inches. On each bend it
also draws the straightedge check below.

```pycon
>>> from ictdesign.cabling.bends import bend_drawing
>>> d = bend_drawing(bend_radii("utp-4pair", 7.6))
>>> d.title
'Bend radius: 4-pair twisted pair (Cat 5e, 6, 6A), OD 7.6 mm (0.30 in)'
```

<!-- output: d as bend-radius-cat6a.svg -->
![A Cat 6A cable bent at its least radius installed (30.4 mm, 4 × OD) and while pulling (60.8 mm, 8 × OD), to scale beside a credit card, each loop dimensioned](images/bend-radius-cat6a.svg)

The same drawing for outside plant fiber shows how large twenty times the diameter is: the
pulling loop is 441 mm across, five credit cards wide.

```pycon
>>> # The same drawing for the outdoor cable
>>> d = bend_drawing(osp)
```

<!-- output: d as bend-radius-osp.svg -->
![An outside plant fiber cable bent at 105 mm installed and 210 mm while pulling, to scale beside a credit card](images/bend-radius-osp.svg)

## Bends on an assembly drawing

An [assembly drawing](text.md#slack-on-a-long-assembly) draws every bend at no less than the
cable's least radius at rest, to scale with its plugs: the loops of a long cable's slack coil,
a duplex cord's cords where they split, and a breakout's legs. `assembly_bend` picks the rule
from the cable type and fiber count (up to 4 fibers bend to a fixed 25 mm, more to ten times
the diameter) and the drawing notes both radii and dimensions the least one on the coil.
`bend_problems` measures every drawn bend and lists any tighter than its cable allows:

```pycon
>>> from ictdesign.cabling.assemblies import assembly_bend, assembly_drawing, bend_problems
>>> from ictdesign.cabling.build import parse
>>> # The limit for the trunk part of a fanout, then for its legs
>>> fan = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, legs 0.5 m")
>>> print(assembly_bend(fan, 3.0).installed.describe())
Installed, no load: R 30 mm (1.18 in), 10 × OD
>>> print(assembly_bend(fan, 2.0, cord=True).installed.describe())
Installed, no load: R 25 mm (0.98 in)
>>> d = assembly_drawing(fan)
>>> # An empty list: the drawing bends nothing too tightly
>>> bend_problems(d)
[]
```

<!-- output: d as bend-radius-assembly.svg -->
![An MPO-8 to eight LC breakout, 5 m: its slack drawn as one loop of 30 mm radius, dimensioned, the legs fanning out at 25 mm, and a note of the least bend radii](images/bend-radius-assembly.svg)

## Check a bend in the field

There are two quick checks, and both need only the radius.

**A gauge.** Cut an arc of the radius out of card and hold its curved edge inside the bend.
If the cable touches it at one point and curves away on both sides, the bend is at least the
radius. If it touches near both ends with a gap in the middle, or the gauge won't fit, the
bend is too tight. `bend_gauge` draws one at full size on a letter or A4 page, with two
squares to check that it printed at 100 %. A radius too large for the page is printed as the
part of its circle that fits, which checks a bend just as well:

```pycon
>>> from ictdesign.cabling.bends import bend_gauge
>>> # A template to print at full size and cut out
>>> d = bend_gauge(cat6a.installed, label="Cat 6A")
>>> d.view
(0.0, 0.0, 215.9, 279.4)
```

<!-- output: d as bend-radius-gauge.svg -->
![A full-size gauge page: a half circle of 30.4 mm radius to cut out, scale-check squares, how to use it and the straightedge gaps](images/bend-radius-gauge.svg)

`gauge_pdf(radii)` writes the gauges of both states as a PDF, a page each, to print at actual
size (it needs `ictdesign[pdf]`).

**A straightedge.** Hold a ruler across the inside of the bend so it touches the cable at
both ends. At exactly the least radius it leaves a gap in the middle of a known size, its
sagitta; a wider gap means a tighter bend. `straightedge_mm` picks a usual length for the
radius, and `sagitta_mm` gives the gap for any length:

```pycon
>>> from ictdesign.cabling.bends import sagitta_mm, straightedge_mm
>>> # Measure a bend with a ruler: the length to lay across it, and the gap in the middle
>>> edge = straightedge_mm(osp.installed.radius_mm)
>>> round(edge, 1), round(osp.installed.sagitta_mm(edge), 1)
(101.6, 13.1)
>>> # A 12 in ruler (304.8 mm) across a bend of 210 mm radius
>>> round(sagitta_mm(210, 304.8), 1)
65.5
```

So a 4 in ruler across an installed outside plant fiber bend should show no more than 13 mm
of daylight at its middle.

## Where the values come from

Each rule cites the standard or the makers' practice it follows, and every value is marked
for validation against the current editions:

```pycon
>>> print(bend_radii("utp-4pair").source)
ANSI/TIA-568.2-D, 4-pair balanced twisted-pair cable installed with no load (4 × OD); ISO/IEC 14763-2 installation practice while pulling (8 × OD) (needs validation, pending)
```

The drawings carry the source, and the credit and notice "© 2026 ictdesign.dev · CC BY 4.0"
in their footer; `metadata(radii)` gives the same for an SVG file's metadata, and the gauge
PDF records it in its document information.
