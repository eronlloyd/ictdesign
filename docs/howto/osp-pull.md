---
index: 314
group: "Outside plant"
summary: "a long duct route as a pull section, pulled both ways, where its tension builds and its sidewall pressure, and the hand hole that splits it into two pulls the cable takes."
---

# Plan a pull between maintenance holes

Fiber is pulled into duct one section at a time, from one structure to the next, and how far a
section can go depends on more than its length: on its bends, where they are, which end the
cable is fed from and how heavy the cable is. This recipe takes a long duct route from
[`pathways.underground`](../reference/pathways/underground.md), pulls a cable through it both
ways with [`pathways.pull`](../reference/pathways/pull.md), finds where the tension builds,
and splits the section at a hand hole so it pulls within the cable's rating. It builds on
[Plan a campus's outside plant](outside-plant.md), which places the route on a site.

The cables in [`osp_cables.toml`](../reference/data/osp_cables.md) are typical constructions,
not products: use the cable maker's pulling tension and bend radius.

## The route as a pull

A route is one pull section, structure to structure. `pull_run` turns it into the sections
`pathways.pull` works through: a straight for each length between bends, a bend at the route's
sweep radius for each turn, and an up or down for each change of level along its profile. This
one runs 100 m out of MH-1, turns, runs 1.2 km along a road, and turns again into MH-2:

```pycon
>>> from ictdesign.pathways.underground import DuctRoute, pull_run
>>> # A long duct with a bend near each end
>>> route = DuctRoute(
...     "D-1",
...     ((0, -100000), (0, 0), (1200000, 0), (1200000, 100000)),
...     a="MH-1",
...     b="MH-2",
...     ducts=2,
...     elevation_mm=-900,
... )
>>> route.length_m
1400.0
>>> # The straight parts and bends, in order
>>> [(s.kind, s.length_m or s.angle_deg) for s in pull_run(route).sections]
[('straight', 100.0), ('bend', 90.0), ('straight', 1200.0), ('bend', 90.0), ('straight', 100.0)]
```

## Pull it both ways

`pull_cables` pulls each group of cables through one duct of the route, fed at A and pulled out
at B, and the other way, and keeps the lower. An 864-fiber rollable ribbon cable, rated for
2700 N, doesn't make it either way:

```pycon
>>> from ictdesign.cabling.osp import osp_cable
>>> from ictdesign.pathways.underground import pull_cables
>>> # A cable, and the most it may be pulled with
>>> ribbon = osp_cable("ribbon-864")
>>> ribbon.label, ribbon.max_tension_n
('Rollable ribbon, all-dielectric, 864F', 2700.0)
>>> # Pull it through: a little too hard
>>> s = pull_cables(route, [("F-2", [ribbon.line()])])
>>> p = s.pulls[0]
>>> p.direction, round(p.tension_n), p.governing, round(p.pct), s.passes
('feed at A, pull out at B', 2809, 'pulling tension', 104, False)
```

The tension after each section shows where it builds. The straight adds friction in proportion
to its length, and each bend multiplies what comes into it (the capstan equation), so the 90°
bend at the end of the long straight takes 1555 N to 2695 N:

```pycon
>>> # How the pull grows along the way
>>> [(step.section.kind, round(step.tension_n)) for step in p.forward]
[('straight', 113), ('bend', 196), ('straight', 1555), ('bend', 2695), ('straight', 2809)]
```

The bends are also where the cable presses on the duct wall. Each bend check gives the
sidewall bearing pressure, the tension leaving the bend over its radius, to compare with the
cable maker's limit (the typical constructions carry none):

```pycon
>>> # How hard it presses on each bend
>>> [(round(b.tension_n), round(b.swbp_n_per_m)) for b in p.bend_checks()]
[(196, 215), (2695, 2948)]
```

The friction is taken with pulling lubricant (0.35). Dry, it nearly doubles:

```pycon
>>> # A worse lubricant nearly doubles it
>>> round(pull_cables(route, [("F-2", [ribbon.line()])], friction=0.5).pulls[0].tension_n)
5199
```

## Split it at a hand hole

The usual answer is an intermediate structure: a hand hole part way, where the cable is pulled
out and figure-eighted on the ground, then fed on into the next section. Put HH-2 at 600 m
along the road and the one route becomes two, each pulled on its own:

```pycon
>>> # Cut the run in two with a hand hole
>>> d1 = DuctRoute(
...     "D-1", ((0, -100000), (0, 0), (600000, 0)), a="MH-1", b="HH-2", ducts=2, elevation_mm=-900
... )
>>> d2 = DuctRoute(
...     "D-2",
...     ((600000, 0), (1200000, 0), (1200000, 100000)),
...     a="HH-2",
...     b="MH-2",
...     ducts=2,
...     elevation_mm=-900,
... )
>>> # Each half is easy
>>> for r in (d1, d2):
...     s = pull_cables(r, [("F-2", [ribbon.line()])])
...     p = s.pulls[0]
...     print(r.name, p.direction, round(p.tension_n), round(p.pct), s.passes)
D-1 feed at A, pull out at B 876 32 True
D-2 feed at B, pull out at A 876 32 True
```

Each section now feeds from the end nearer its bend, so the bend comes early in the pull,
when the tension is still low. Both sections pull at a third of the rating. Put the hand hole
on the site as a [`Structure`](../reference/pathways/structures.md), and the cable's
[`Placement`](../reference/cabling/osp.md) through D-1 and D-2 stores slack there for the
figure eight and the next splice.
