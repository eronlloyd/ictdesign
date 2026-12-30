---
index: 321
group: "Outside plant"
summary: "read a Civil 3D vector PDF onto the site grid, check its duct bank against an owner's requirements, mark up the issues and changes, route the cables and write the plan back as a layer."
---

# Review a civil sheet's duct bank and overlay the fiber routing

A civil engineer issues a site utility plan from Civil 3D as a vector PDF: curbs, right-of-way,
the existing water, gas, sewer and electric, and the communications duct bank they propose.
[`underlay`](../reference/underlay.md) reads that sheet onto the site grid, turns the duct bank
into a [site model](outside-plant.md), checks it against the owner's requirements, marks up
what is wrong on the sheet, routes the planned fiber cables through it and writes the routing
plan back onto the sheet as a layer of its own.

You need the `pdf` and `markups` extras:

```console
$ pip install "ictdesign[pdf,markups]"
```

This guide works on a synthetic sheet the library draws, so every example runs as written and
the answer is known. With a real sheet, pass its path where these examples pass `s.pdf`.

## The sheet

[`synth`](../reference/underlay/synth.md) draws a made-up street corner as a Civil 3D plan
sheet shows it, at 1" = 40', each kind of linework on a layer named in the U.S. National CAD
Standard style (`C-ROAD-CURB`, `C-NGAS`, `C-COMM-DUCT`). The seed plants problems a reviewer
would find, and says which:

```pycon
>>> from ictdesign.markups.read import page_png
>>> from ictdesign.underlay import calibrate, linework, synth
>>> # A made-up civil drawing, with mistakes planted in it
>>> s = synth(5)
>>> s.planted
('spacing', 'roadway', 'cover', 'separation')
>>> sheet = page_png(s.pdf, 0, dpi=40)
```

<!-- output: sheet as civil-sheet.png -->
![A synthetic civil site utility plan, sheet C-101: Main Street and Oak Avenue, two buildings, existing utilities and a proposed duct bank through four maintenance holes](images/civil-sheet.png)

## Tie the page to the site

A PDF measures in points from the page's corner; the site grid measures in mm, x east and y
south. [`calibrate`](../reference/underlay/calibrate.md) ties one to the other. The sheet's
scale is in its text, and one point whose place on the site is known (here MH-1, as surveyed)
fixes the rest:

```pycon
>>> # Read the drawing's words, and find its scale
>>> words = linework.read_words(s.pdf)
>>> scale = calibrate.read_scale(words)
>>> scale.ratio, scale.label
(480.0, '1" = 40\'-0"')
>>> # Tie one point on the page to its place on the site
>>> mh1 = s.structures[0]
>>> cal = calibrate.from_scale(scale, s.to_page(mh1.point), mh1.point)
>>> round(cal.mm_per_pt, 2), round(cal.rotation_deg, 6) + 0.0
(169.33, 0.0)
```

With two known points, `calibrate.two_points` finds the scale and the turn as well; with more,
`calibrate.fit` fits them all and gives each point's misfit, so one picked wrong stands out. A
scanned sheet has no text to read a scale from: pick two points.

## Read the civil features and the duct bank

[`read_civil`](../reference/underlay/features.md) sorts every path into a civil feature by its
layer, with the rules of [`data/underlay.toml`](../reference/data/underlay.md), and places it on
the site grid. [`read_ductbank`](../reference/underlay/ductbank.md) makes the proposed duct
bank a [`Site`](../reference/spaces/site.md): each maintenance hole from its outline and tag,
each run from its line and its callout, the buildings, and the existing utilities named by
their labels:

```pycon
>>> from collections import Counter
>>> from ictdesign.underlay.ductbank import read_ductbank
>>> from ictdesign.underlay.features import read_civil
>>> # The utilities and roads on the drawing
>>> civil = read_civil(s.pdf, cal)
>>> sorted(Counter(f.kind for f in civil.features).items())[:6]
[('building', 2), ('centerline', 2), ('curb', 4), ('duct-bank', 5), ('electric', 1), ('gas', 1)]
>>> # The duct bank it proposes, as a site you can check
>>> reading = read_ductbank(civil)
>>> site = reading.site
>>> for w in site.pathways:
...     print(
...         w.name, w.a, "to", w.b, f"{w.length_m:.0f} m", w.ducts, "ducts", -w.elevation_mm, "mm cover"
...     )
D-1 Building A to MH-1 22 m 4 ducts 609.6 mm cover
D-2 MH-1 to MH-2 164 m 4 ducts 609.6 mm cover
D-3 MH-2 to MH-3 28 m 4 ducts 609.6 mm cover
D-4 MH-3 to MH-4 11 m 4 ducts 609.6 mm cover
D-5 MH-4 to Building B 23 m 4 ducts 609.6 mm cover
>>> [u.name for u in site.utilities]
['EX 12" W', 'EX 6" G', 'EX 10" SAN', 'EX 18" RCP', 'EX UG ELEC']
>>> reading.notes
["Sweeps aren't shown on a plan: taken as the least the TIA-758 rule allows (1041 mm for 4 in duct); specify them."]
```

What the sheet doesn't say is assumed and noted: a plan gives no sweep radii, and no depth for
the existing utilities, so each utility's rule assumes a typical depth.

## Check it against the owner's requirements

The owner's requirements are a [provisions](provisions.md) document. The library's example is
the checklist `osp-ductbank`: spacing between structures, bends, ducts, cover, street crossings,
structures out of the roadway, separation from other utilities, the checks of
[`pathways.underground`](../reference/pathways/underground.md), and whether the planned cables
route and leave a spare duct. Load the owner's own with `provisions.load`.
[`review`](../reference/underlay/review.md) checks each one, with the cables routed through
the duct bank:

```pycon
>>> from ictdesign.audit import checklist
>>> from ictdesign.underlay.review import Cable, review
>>> # Check it against an owner's rules, with the cables it has to carry
>>> owner = checklist("osp-ductbank")
>>> cables = [
...     Cable("F-1", "loose-tube-144", "Building A", "Building B"),
...     Cable("F-2", "ribbon-288", "Building A", "Building B"),
... ]
>>> rv = review(site, owner, civil=civil, cables=cables)
>>> rv.works
False
>>> # A few of the findings
>>> for f in rv.issues:
...     if f.refs[0] in ("D-1", "D-2", "MH-4") or f.outcome == "unknown":
...         print(f.outcome, "|", f.point, "|", f.message)
missed | ductbank/spacing | D-2 runs 164.2 m from MH-1 to MH-2; the owner asks <= 150 m.
missed | ductbank/cover | D-1 has 610 mm (24 in) of cover at its shallowest; the owner asks >= 914 mm.
missed | ductbank/cover | D-2 has 610 mm (24 in) of cover at its shallowest; the owner asks >= 914 mm.
missed | ductbank/roadway | MH-4 is in the roadway; the owner keeps every structure behind the curb.
missed | ductbank/separation | D-1 runs beside EX 6" G (gas) 22.0 m along, -55 mm clear; 300 mm needed.
missed | ductbank/separation | D-2 runs beside EX 6" G (gas) 144.0 m along, -55 mm clear; 300 mm needed.
unknown | ductbank/separation | D-5 crosses EX UG ELEC (electric) 8.8 m along, -167 mm clear; 75 mm needed; at the depth assumed of a line the sheet gives no depth for: pothole to verify.
>>> rv.assessment.outcome("ductbank")
'missed'
```

A finding that rests on a depth the plan doesn't show is `unknown`, not an issue: the crossing
is too close only at the depth assumed, so the field verifies it. Everything the sheet did show
is checked for certain: the gas line laid along the duct bank is a real conflict.

## Where structures may stand

Owners differ on where structures go. Many keep every hand hole and maintenance hole behind the
curb; many cities put vaults under the street, with covers rated for traffic. The checklist's
row `ductbank: placement behind-curb` says which: its slug is one of the choices of
[`underlay.placement`](../reference/underlay/placement.md), held in
[`data/underlay.toml`](../reference/data/underlay.md):

```pycon
>>> from ictdesign.underlay.placement import placements
>>> for p in placements():
...     print(p.slug, "|", p.label)
behind-curb | Every structure behind the curb, out of the roadway
vaults-in-roadway | Maintenance holes (vaults) may stand in the roadway, with traffic-rated covers; hand holes and pull boxes behind the curb
rated-in-roadway | Any below-grade structure may stand in the roadway if its cover is traffic rated
```

An owner who lets vaults stand in the street writes `ductbank: placement vaults-in-roadway` in
its own checklist instead. Here the example's row is swapped: MH-4, an H-20 maintenance hole,
may then stay where it is, and a hand hole in the street would be made a rated vault by
`revise` rather than moved:

```pycon
>>> from ictdesign import provisions
>>> # Another owner with one rule changed
>>> city = provisions.loads(
...     provisions.dumps(owner).replace("placement behind-curb", "placement vaults-in-roadway")
... )
>>> rv_city = review(site, city, civil=civil, cables=cables)
>>> [f.message for f in rv_city.findings if f.refs == ("MH-4",) and f.point == "ductbank/roadway"]
['MH-4 is in the roadway, its cover rated AASHTO H-20, as the owner allows.']
```

## Mark it up, with the changes

[`revise`](../reference/underlay/review.md) makes the changes a rule can make: a maintenance
hole part way along the run that is too long, the runs laid deeper, and the maintenance hole
taken out of the roadway. What no rule fixes, such as moving the duct bank off the gas line, is
left for the designer. `markup` writes the issues onto the sheet as clouds (red: an issue;
blue: to verify) and the changes as green text boxes, as a reviewer would in Revu:

```pycon
>>> from ictdesign.underlay.review import markup, revise
>>> # Let the library fix what it can
>>> fixed = revise(rv)
>>> for c in fixed.changes[-2:]:
...     print(c.message)
Added MH-2A part way along D-2 (164 m), so no run is longer than 150 m.
Moved MH-4 6.0 m, 2 m behind the edge of pavement.
>>> sorted({f.point for f in fixed.left})
['ductbank/separation']
>>> # Mark the findings on the drawing itself
>>> marked = markup(s.pdf, rv, cal, changes=fixed.changes)
>>> review_page = page_png(marked, 0, dpi=60)
```

<!-- output: review_page as civil-review.png -->
![The civil sheet with the review's markups: red clouds over the long run, the gas conflict and the maintenance hole in the roadway, a blue cloud over the electric crossing to verify, a red note that every run lacks cover, and green change notes](images/civil-review.png)

The markups read back with [`read_markups`](markups.md), so the review joins the rest of the
set's punch list.

## Route the cables and overlay the plan

Reviewed again, the revised duct bank misses only what was left for the designer, and the
cables route through it end to end:

```pycon
>>> # Check the fixed route again
>>> after = review(fixed.site, owner, civil=civil, cables=cables)
>>> sorted({f.point for f in after.findings if f.outcome == "missed"})
['ductbank/separation']
>>> [f.message for f in after.findings if f.point == "ductbank/routed"][0]
'F-1 routes through D-1, D-2, D-2A, D-3, D-4, D-5.'
```

[`overlay_pdf`](../reference/underlay/overlay.md) draws the fiber routing plan in the sheet's
own frame and writes it onto the civil page: the sheet untouched underneath, the cables, the
structures (the revised ones called out) and a title block of the overlay on top, in optional
content layers (`ICT-OVERLAY`, `ICT-OVERLAY-CABLES`, `ICT-OVERLAY-STRUCTURES`) that the viewer's
layer panel lists beside the civil ones and can switch off. `separate=True` gives the overlay
alone on a page of the same size, for a viewer's overlay or compare tools:

```pycon
>>> from ictdesign.underlay.overlay import overlay_pdf
>>> # Draw the new route over the drawing, on layers of its own
>>> plan = overlay_pdf(s.pdf, after, cal, changes=fixed.changes)
>>> sorted({p.layer for p in linework.read_linework(plan) if p.layer.startswith("ICT")})
['ICT-OVERLAY', 'ICT-OVERLAY-CABLES', 'ICT-OVERLAY-STRUCTURES']
>>> overlay_page = page_png(plan, 0, dpi=60)
```

<!-- output: overlay_page as civil-overlay.png -->
![The civil sheet with the fiber routing overlay: two cables side by side along the duct bank from Building A to Building B, the added and moved maintenance holes circled, and the overlay's title block with its notice](images/civil-overlay.png)

## Lay out a duct bank along the curb

Where the civil set shows no duct bank yet, [`follow`](../reference/underlay/follow.md) lays
one out along a civil line: the curb by default, `offset_mm` behind it on the side away from
the roadway, from the point on the curb nearest `start` to the one nearest `end`. The curb and
its curb return are joined into one line first. A maintenance hole stands at each end, at the
middle of each turn of `turn_deg` or more (a curb return's flattened arc counts as one turn),
and part way along any stretch longer than `spacing_m`. Here it runs along the south side of
Main Street and round the corner down Oak Avenue:

```pycon
>>> from ictdesign.underlay.follow import follow
>>> # Follow the road from one point to another, 1.5 m off it
>>> f = follow(
...     civil,
...     (20_000, 106_000),
...     (194_000, 160_000),
...     offset_mm=1500,
...     spacing_m=150,
...     prefix="MH-S",
...     name="S",
... )
>>> f.side, f.turns, round(f.length_m, 1)
('right', [(170.884, 90.0)], 221.8)
>>> for w in f.site.pathways:
...     print(w.name, w.a, "to", w.b, f"{w.length_m:.1f} m")
S-1 MH-S-1 to MH-S-2 85.4 m
S-2 MH-S-2 to MH-S-3 85.4 m
S-3 MH-S-3 to MH-S-4 50.9 m
>>> for p in f.problems:
...     print(p.severity, "|", p.message)
warning | S-2 crosses sewer utility EX 18" RCP 24.6 m from its start, 200 mm clear; it needs 300 mm, at the depth the sheet's rules assume: pothole to verify.
```

`side="road"` lays the duct bank under the street instead, `offset_mm` out from the curb, and
`placement` says where its maintenance holes may stand, as the owner's row does. A structure
type that may not stand in the roadway is swapped for the smallest rated one the placement
allows, and said so in the notes:

```pycon
>>> # The same route, now under the street
>>> g = follow(
...     civil,
...     (20_000, 106_000),
...     (194_000, 160_000),
...     side="road",
...     offset_mm=3000,
...     structure="handhole-30x48x36-t22",
...     placement="vaults-in-roadway",
...     prefix="MH-R",
...     name="R",
... )
>>> sorted({x.type for x in g.site.structures}), g.notes[-1]
(['mh-3x5x4-h20'], 'MH-R-1, MH-R-2, MH-R-3, MH-R-4 in the roadway: made types rated AASHTO H-20, as placement vaults-in-roadway allows.')
>>> sorted({p.kind for p in g.problems})
['separation']
```

Each run is checked to stay inside the right-of-way (no right-of-way line between it and the
roadway) and each structure out of the roadway; the existing utilities are checked by
[`pathways.locates`](../reference/pathways/locates.md). Laid 8 m back, past the right-of-way,
or on the roadway side, it says so. The layout is a `Site` like the one read from the duct bank,
so the owner's review and the overlay take it as they are. Runs no cable has been routed
through yet are drawn dashed, on a layer of their own (`ICT-OVERLAY-DUCTS`):

```pycon
>>> # Check the new route against the same rules
>>> rv_follow = review(f.site, owner, civil=civil)
>>> sorted({x.outcome for x in rv_follow.findings})
['met', 'unknown']
>>> laid = overlay_pdf(s.pdf, rv_follow, cal, title="Duct bank layout")
>>> follow_page = page_png(laid, 0, dpi=60)
```

Nothing is missed; what stays unknown is the sewer crossing (a depth assumed) and the spare
ducts, which wait on cables to route.

<!-- output: follow_page as civil-follow.png -->
![The civil sheet with a new duct bank laid out dashed behind the south curb of Main Street and round the corner down Oak Avenue, its four maintenance holes circled and tagged](images/civil-follow.png)

## A scanned sheet

A scan has no linework or text to read: it can carry the overlay, calibrated by two points
picked by hand, but nothing on it can be checked:

```pycon
>>> from ictdesign.underlay.synth import raster
>>> # A scan has no lines to read, but can still be drawn on
>>> scan = raster(s, dpi=50)
>>> read_civil(scan, cal).notes
['The page has no linework: a scanned sheet, an underlay only.']
>>> len(overlay_pdf(scan, after, cal)) > len(scan)
True
```

## What it can't do yet

This is a first prototype ([#743](https://github.com/eronlloyd/ictdesign/issues/743)). It reads
layers by name, so a sheet plotted without layers needs rules of its own by color
(`features.Rules.load`). Text a CAD program wrote as linework (SHX fonts) is not text in the
PDF, so callouts and tags on such a sheet can't be read. Depths come from a profile sheet,
which it doesn't read yet; until then every crossing depends on the depth assumed. It doesn't
place a civil page under one of our own sheets, and `follow` lays out one line at a time:
it doesn't search for a route between buildings across several curbs.
