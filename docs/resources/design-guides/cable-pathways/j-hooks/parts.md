# Every hook and open support

A hook run has two parts: the hook, and what fixes it to the building. This page draws the first. [Supports and
fasteners](supports.md) has the second.

## J-hooks

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A line of J-hooks by size: 1, 2 or 4 in
>>> def hooks(name, size_in, points, z=2700):
...     return Pathway(name, points, size_in * 25.4, z, product=f"generic:jhook-{size_in}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=40, elevation_deg=20):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> # One short line of each support, side by side
>>> def shelf(slugs, step_mm=500):
...     layout = Layout(Floor("Shelf", rect(0, 0, 1600, 600 + step_mm * len(slugs)), ceiling_mm=2950))
...     for n, slug in enumerate(slugs):
...         y = 400 + step_mm * n
...         layout.pathways.append(
...             Pathway(slug, ((300, y), (1300, y)), 100, 2700, product=f"generic:{slug}")
...         )
...     return layout
>>> view = look(shelf(["jhook-3-4", "jhook-1", "jhook-1-5-16", "jhook-2", "jhook-3", "jhook-4"], 300))
```

<!-- output: view as hooks.svg -->
![Six pairs of J-hooks, from three quarters of an inch to 4 in](images/hooks.svg)

- The **seat** is wide and round, so that it doesn't press a line into the cables. A bare wire hook or a tie wire does.
- The **lip** keeps the bundle in. Some hooks add a clip across the top.
- The **back** has the holes for the fastener, and on some hooks room for a second hook behind it.

## Wider supports

```pycon
>>> view = look(shelf(["double-jhook-7", "u-hook-8", "u-hook-12", "sling-6x4"], 600))
```

<!-- output: view as wide.svg -->
![A double J-hook, two U-hooks and a cable sling, each shown twice along its run](images/wide.svg)

## Loops and rings

```pycon
>>> view = look(shelf(["loop-2", "loop-2-1-2", "loop-5", "bridle-ring-1-1-4", "bridle-ring-2"], 400))
```

<!-- output: view as loops.svg -->
![Three cable loops and two bridle rings](images/loops.svg)

The library draws loops, slings and rings with a hook's shape for now. Their size, their count and their distance are their
own.

## What each one is for

```pycon
>>> from ictdesign.pathways.jhooks import open_supports
>>> # Every open support the library has data for
>>> for one in open_supports().values():
...     print(one.name)
U-hook, 8 in
U-hook, 12 in
Double J-hook, 7-1/4 in
Adjustable cable sling, 6 x 4 in
Adjustable cable sling on a floor pedestal, 6 x 4 in
Cable loop, 2 in
Cable loop, 2-1/2 in
Cable loop, 5 in
Bridle ring, 1-1/4 in
Bridle ring, 2 in
```

| Support | Use it for | Watch for |
| --- | --- | --- |
| **J-hook**, 3/4 to 1-5/16 in | A few cables to one area, or fire alarm and access control | Full on the first day |
| **J-hook**, 2 to 4 in | The usual office run | The count for the cable you use |
| **Double J-hook** | Two bundles back to back on one rod | Load on one fastener |
| **U-hook** | A wide, shallow bundle, close to a tray's place | Nothing between hooks: it still sags |
| **Sling** | A larger bundle, opened to lay cables in | Weight |
| **Loop** | Quick runs, closed around the bundle | Tightness: a loop is not a tie |
| **Bridle ring** | A few cables, light work | A thin wire that presses into the jacket |

## Parts beside the hook

- **Fasteners:** beam clamps, flange and purlin clips, rod clips, angle brackets, strut and grid clips.
- **Trees and brackets:** up to four hooks on one fastener, [checked together](branches.md#several-systems-on-one-line).
- **Hook-and-loop ties:** to hold a bundle together between hooks, loose enough to turn by hand.
- **Labels:** on the bundle at each end and at each wall.

---

Sources: Makers' catalogs, cited in [`data/jhooks.toml`](../../../../reference/data/jhooks.md) with the page for each figure.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
