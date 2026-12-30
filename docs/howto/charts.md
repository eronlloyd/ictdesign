---
index: 320
group: "Drawings and sheets"
summary: "bar charts (grouped, stacked or across the page) and line charts, layered like every other drawing and placed on a sheet beside it."
---

# Chart a design's numbers

Some numbers read best as a chart: the fiber each generation of a GPU fabric takes, the
switches in each tier, how a quantity grows as a design is scaled. This recipe draws bar and
line charts with [`draw.chart`](../reference/draw/chart.md), which builds them from the same
shapes as every other drawing, so they write to SVG, PDF, PNG and DXF with their layers and
sit beside a plan or a schematic on one sheet. The whole script is
[`examples/charts/charts.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/charts/charts.py),
and its numbers come from [planning the fiber for a GPU cluster fabric](ai-fabric.md).

![Lit fibers per GPU for nine DGX SuperPOD generations at four scalable units, as bars across the page, the provisional generations paler](images/fiber-per-gpu-chart.svg)

## A bar chart

A chart takes its categories, one or more `Series` of values, and an `Axis` for the values,
whose title carries the unit. It chooses round ticks for the range unless you give them:

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> # One series, one bar for each area
>>> racks = BarChart(
...     ["MDA", "HDA", "EDA"],
...     [Series("Racks", [4, 12, 96])],
...     title="Racks by area",
...     value_axis=Axis("Racks"),
... )
>>> d = racks.drawing()
>>> d.view
(-4.0, -4.0, 168.0, 98.0)
```

<!-- output: d as racks-by-area.svg -->
![The racks by area bar chart drawn from the code: 4 racks in the MDA, 12 in the HDA and 96 in the EDA](images/racks-by-area.svg)

`drawing()` gives a drawing of exactly `width_mm` by `height_mm` (160 by 90 mm unless you set
them) with a margin around it; write it with `svg_file`, `pdf_file` or `png_file` as any
other. Text is `font_mm` high, 2.5 mm by default.

`across=True` lays the bars across the page, which suits long category names, as in the chart
above. A series' `colors` set a fill for each bar, here a paler blue for the generations with
no published table to check them against, and its `labels` replace the value written at each
bar's end when `value_labels` is on.

## Grouped and stacked bars

Two or more series are grouped side by side, each taking the next hue of the palette, with a
legend above the plot. `stacked=True` piles them into one bar, and `value_labels` then writes
each stack's total:

```pycon
>>> # Several series, stacked in one bar
>>> tiers = BarChart(
...     ["B200", "GB200 NVL72"],
...     [Series("Leaves", [32, 128]), Series("Spines", [16, 96]), Series("Cores", [0, 36])],
...     value_axis=Axis("Switches"),
...     stacked=True,
...     value_labels=True,
... )
>>> tiers.totals()
(48, 260)
```

![The leaf, spine and core switches of each DGX SuperPOD generation at four scalable units, stacked, with each stack's total above it](images/switches-by-tier.svg)

The palette's eight hues are ordered so that neighbors stay apart for color-blind readers. A
chart refuses a ninth series rather than repeat a color: fold the smallest into "Other", or
draw several charts.

## A line chart

A `LineChart` takes x values, numbers on a linear axis or labels spaced evenly, and a series
of values for each line; None leaves a gap. `end_labels` names each line at its last point
instead of in a legend. This one is a parameter sweep, the lit fiber of each NVL72 generation
from one to sixteen scalable units:

```pycon
>>> from ictdesign.draw.chart import LineChart
>>> # A line for each series, named at its end
>>> sweep = LineChart(
...     [1, 2, 4, 8, 16],
...     [Series("GB200 NVL72", [13.8, 27.6, 55.3, 110.6, 221.2])],
...     x_axis=Axis("Scalable units"),
...     y_axis=Axis("Lit fibers (thousands)", lo=0),
...     end_labels=True,
... )
>>> sweep.labeled
False
```

![Lit fibers, in thousands, against scalable units for the GB200, GB300 and Vera Rubin NVL72 fabrics, each line named at its end](images/fiber-by-sus.svg)

Two measures on different scales, such as fibers and bandwidth per GPU, are two charts, not
one chart with two value axes.

## Layers and placement

Each part of a chart is on a layer, so a PDF viewer or Inkscape can hide it: gridlines on
`grid` and their labels on `grid/labels`, each series on its own sublayer of `data`, named
after it, the title and legend on `labels` and notes on `notes`:

```pycon
>>> # Charts keep their parts on layers
>>> list(tiers.layers())
['grid', 'data', 'data/leaves', 'data/spines', 'data/cores', 'labels', 'notes']
```

To put a chart on a sheet of your own, next to a plan or a schematic, place it with
`group(x, y)` and add its layers to the drawing's:

```pycon
>>> from ictdesign.draw import Drawing
>>> # Two charts side by side on one drawing
>>> sheet = Drawing(title="Option B", layers=racks.layers())
>>> sheet = sheet.add(racks.group(0, 0), tiers.group(170, 0))
>>> round(sheet.bounds()[2])
330
```

<!-- output: sheet as option-b.svg -->
![The option B sheet drawn from the code: the racks by area chart beside a stacked chart of leaf, spine and core switches for B200 and GB200 NVL72](images/option-b.svg)

Every bar and point carries hover text and a `Meta` (kind `"bar"` or `"point"`, with its
series, category and value), so `to_svg(interactive=True)` makes it selectable on a web page.

Amounts that flow from step to step, such as power from the utility to the racks, read better as a
[Sankey diagram](flows.md).
