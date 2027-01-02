---
index: 195
group: "Pathways"
summary: "a conduit, a cable tray, a microtrench or a duct bank cut across, to scale, with its cables lettered and counted, in millimeters or inches."
---

# Draw a pathway in section

A fill percentage says whether the cables are allowed. A section shows what they look like in
there, and how many don't fit at all. This recipe draws one from each of the pathway calculations,
with [`pathways.fill_views`](../reference/pathways/fill_views.md),
[`pathways.microtrench_views`](../reference/pathways/microtrench_views.md) and
[`pathways.ductbank_views`](../reference/pathways/ductbank_views.md).

## A conduit and its innerduct

Calculate the fill first, then draw the result:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import conduit
>>> from ictdesign.pathways.fill_views import conduit_section
>>> # An innerduct with cables of its own, and others loose around it
>>> innerduct = conduit.Subduct(conduit.SubductSpec.preset("hdpe-1.25"), [CableLine.of("cat6", 6)])
>>> loose = [CableLine.of("cat6", 8), CableLine.of("cat6a", 10)]
>>> result = conduit.calculate("emt", 78, loose, subducts=[innerduct])
>>> # Draw it, in millimeters
>>> cut = conduit_section(result)
>>> d = cut.drawing
```

<!-- output: d as section-conduit.svg -->
![A 78 mm EMT cut across: an innerduct with six Category 6 cables in it, and ten Category 6A and eight Category 6 cables loose around it, each lettered by kind](images/section-conduit.svg)

Each kind of cable has a letter and a color, and `cut.key` lists them with their counts for the
legend beside the drawing. `cut.unplaced` is the number of cables that don't fit:

```pycon
>>> # The legend, then what is left out of the picture
>>> [(k.letter, k.line.label, k.line.count) for k in cut.key]
[('A', 'Cat 6 UTP', 14), ('B', 'Cat 6A UTP', 10)]
>>> cut.unplaced
0
```

Past 1,000 cables a picture of each is no help, so the drawing shows the fill level instead and
`cut.level` is true. Set `max_drawn` to change where that starts.

## A tray split into lanes

The cables of each lane lie on its floor, and the tray's width, its lanes and its depth are
dimensioned. `units="in"` gives the drawing and its labels in inches:

```python
from ictdesign.cabling.cables import CableLine
from ictdesign.pathways import tray
from ictdesign.pathways.fill_views import tray_section
from ictdesign.units import in_to_mm

# Cameras and doors in 4 in, and the office cabling in what is left
lanes = [
    tray.LaneInput(in_to_mm(4), [CableLine.of("cat6", 40)], "Security"),
    tray.LaneInput(None, [CableLine.of("cat6a", 60), CableLine.of("cat6", 30)], "Office"),
]
split = tray.calculate_lanes("nec", "ladder", in_to_mm(12), in_to_mm(4), lanes)

# Draw it in inches
d = tray_section(split, units="in").drawing
```

<!-- output: d as section-tray.svg -->
![A 12 by 4 inch ladder tray cut across, its cables on the floor of two lanes, 4 inches for security and 8 inches for the office, with the widths and the depth dimensioned](images/section-tray.svg)

## A microtrench

Microducts are small beside the trench they lie in, so each product is drawn again at the side,
enlarged and with its microducts numbered:

```python
from ictdesign.pathways import microtrench
from ictdesign.pathways.microducts import MicroCable, Product
from ictdesign.pathways.microtrench_views import trench_section

# A 7-way bundle with two cables blown in, at the bottom of a 38 mm cut
bundle = Product.make("fp", 7, microduct="8.5-6")
cables = (MicroCable(1, 1, 4.0, "Feeder"), MicroCable(1, 4, 4.5, "Spur"))
trench = microtrench.calculate(microtrench.TrenchInput(38, 305, (bundle,), cables=cables))

# Draw the trench and the detail
d = trench_section(trench)
```

<!-- output: d as section-microtrench.svg -->
![A microtrench 38 mm wide and 305 mm deep with a 7-way bundle at the bottom, and the bundle enlarged beside it, its microducts numbered and two cables in them](images/section-microtrench.svg)

## A duct bank

`envelope_section` draws the concrete, the bars and the conduits in the colors they are bought in.
A conduit too close to a bar is ringed in red:

```python
from ictdesign.pathways import ductbank
from ictdesign.pathways.ductbank_views import envelope_section

# Four 103 (4 in) conduits, reinforced, 762 mm (30 in) down
bars = ductbank.Rebar("perimeter", tie="10")
bank = ductbank.calculate(
    ductbank.DuctBankInput("pvc40", ((103, 103), (103, 103)), rebar=bars, depth_mm=762)
)

# Orange for communications
orange = ("Orange", "#f58220")
d = envelope_section(bank, colors={"A1": orange, "A2": orange})
```

<!-- output: d as section-duct-bank.svg -->
![Four conduits in a reinforced concrete envelope 762 mm below grade, the top two orange, with the envelope's width, height and cover dimensioned](images/section-duct-bank.svg)

Every one of them is a [`Drawing`](../reference/draw/drawing.md): write it as SVG, PDF or DXF, or
place it on a [detail sheet](detail-sheets.md).
