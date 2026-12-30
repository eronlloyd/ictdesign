---
index: 162
group: "Pathways"
summary: "the clamps, hangers and clips that hold a conduit by the load each is rated for, every conduit of a layout checked, and the expansion fittings a long PVC run needs."
---

# Hold up conduit

A conduit's supports have two limits. The code sets how far apart they may be, and each maker sets the load
its clamp, hanger or clip may carry. A full 4 in conduit weighs far more than a small clip can hold, even
when the spacing is right. [`pathways.conduit_supports`](../reference/pathways/conduit_supports.md) checks
both.

## Check one support

Here is a 2 in rigid conduit with nine Cat 6A cables, on clips that hold it to a raised floor's pedestals.
With no spacing given, the supports are as far apart as the code allows:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.conduit_supports import check_support
>>> # Is this clip strong enough, at the usual spacing?
>>> cables = [CableLine.of("cat6a", 9)]
>>> held = check_support("conduit:rmc-53", "pedestal-clip", cables)
>>> print(held.load_kg, "of", held.rated_kg, "kg, supports", held.spacing_m, "m apart")
17.23 of 11.34 kg, supports 3.0 m apart
>>> for problem in held.problems:
...     print(problem.kind)
support-load
```

Closer supports carry less each. So does a lighter conduit:

```pycon
>>> # Closer together, it is; and lighter conduit weighs less
>>> check_support("conduit:rmc-53", "pedestal-clip", cables, spacing_m=1.8).problems
()
>>> check_support("conduit:emt-53", "pedestal-clip", cables).load_kg
8.21
```

## Find a support that fits

`supports_for` lists what the library has for a conduit, and `support` gives the rating:

```pycon
>>> from ictdesign.pathways.conduit_supports import support, supports_for
>>> # Every support made for this conduit, by its load
>>> for slug in supports_for("conduit:emt-103"):
...     print(f"{slug:<18}{support(slug, 'conduit:emt-103').load_kg:>7} kg")
strut-clamp        181.44 kg
cushion-clamp      158.76 kg
break-apart-clamp   90.72 kg
hanger             104.33 kg
stainless-hanger   181.44 kg
```

Some ratings are the load at which a clip fails, not one to design to, and some clips need a wire of their
own. The check says so:

```pycon
>>> # A clip in the wrong use says so
>>> for slug in ("push-clip", "rod-clip"):
...     for problem in check_support("conduit:emt-21", slug).problems:
...         print(problem)
warning (support-ultimate): Conduit: the push-in conduit clip's rating is the load at which it fails: ask its maker for a load to design to.
warning (support-wire): Conduit: the conduit clip on a threaded rod or wire needs a wire or rod of its own, not one that holds up a ceiling.
```

## Check every conduit in a layout

`check_conduits` takes a layout and the cables in each conduit, and reports the most loaded support of each.
It uses the supports where they are laid out:

```pycon
>>> from ictdesign.pathways.conduit_supports import check_conduits
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # Two runs of 30 m, one steel and one PVC
>>> office = Layout(Floor("Level 2", rect(0, 0, 32000, 6000), ceiling_mm=3500))
>>> for name, y, kind in (("Riser feed", 1000, "emt-103"), ("Yard feed", 1600, "pvc40-103")):
...     office.pathways.append(
...         Pathway(name, ((1000, y), (31000, y)), product=f"conduit:{kind}", elevation_mm=2900)
...     )
>>> load = {name: [CableLine.of("cat6a", 90)] for name in ("Riser feed", "Yard feed")}
>>> # Check both runs at once
>>> for held in check_conduits(office, load, support="hanger"):
...     print(held.name, held.spacing_m, "m,", held.load_kg, "of", held.rated_kg, "kg")
Riser feed 2.909 m, 36.31 of 104.33 kg
Yard feed 2.078 m, 19.87 of 104.33 kg
```

The strut, rods and beam clamps that hold the clamps up are checked by
[`pathways.trapezes`](../reference/pathways/trapezes.md), which counts the conduit's own weight too. The
guide [Check J-hooks for count and load](check-j-hooks.md) covers cables with no conduit.

## Let PVC move

PVC grows and shrinks with temperature. Between two fixed ends, a straight run that would change by 1/4 in or
more needs expansion fittings. `opening_mm` tells the installer how far open to set each one for the
temperature on the day:

```pycon
>>> from ictdesign.pathways.conduit_supports import expansion
>>> # PVC grows with heat: 30 m of it between -10 and 40 °C
>>> run = expansion("conduit:pvc40-103", 30, low_c=-10, high_c=40)
>>> run.change_mm, run.fittings, run.opening_mm(install_c=20)
(91.3, 1, 36.5)
```

`check_expansion` looks at each straight run of a layout, between its turns, ends and pull boxes:

```pycon
>>> from ictdesign.pathways.conduit_supports import check_expansion
>>> # The PVC run needs an expansion fitting
>>> for problem in check_expansion(office, low_c=-10, high_c=40):
...     print(problem)
warning (expansion): Yard feed, straight run 1: 30 m of PVC changes by 91.3 mm from -10 to 40 °C: put in 1 expansion fitting.
```

## Choose a conduit type

Products are named by type and metric designator, such as `conduit:imc-53`. The types are EMT (`emt`), rigid
(`rmc`), intermediate (`imc`), PVC (`pvc40`, `pvc80`), and two that bend by hand: ENT (`ent`) and flexible
metal conduit (`fmc`). Rigid and PVC go up to 6 in (155). The flexible ones have no elbows and come in coils,
so a bill of materials counts their bends and end connectors, and no couplings between lengths.

A conduit body such as an LB turns cables too tightly, and some owners don't allow one on a telecom conduit.
`PullBox` takes a `body`, and [`pathways.drops`](../reference/pathways/drops.md) warns about it:

```pycon
>>> from ictdesign.pathways.drops import PullBox, check
>>> # A conduit body is too small a place to pull these cables
>>> office.pathway_items.append(PullBox("LB-1", 15000, 1000, "Riser feed", body="LB"))
>>> for problem in check(office):
...     print(problem)
warning (conduit-body): LB-1 on Riser feed is a conduit body (LB): cables turn too tightly in it, so use a sweep and a pull box.
```

The figures are in [`data/conduit_supports.toml`](../reference/data/conduit_supports.md),
[`data/conduit_dimensions.toml`](../reference/data/conduit_dimensions.md) and
[`data/conduit_fittings.toml`](../reference/data/conduit_fittings.md), each with its source. They need
validation against the product you buy and the code in force.
