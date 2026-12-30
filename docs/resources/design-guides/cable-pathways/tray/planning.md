# Reading the space and planning the route

A tray is the largest thing telecom puts above a ceiling, and it is usually the last to be drawn. The route is won
or lost before the first bend, by finding out what is already there and what the cables need.

## Collect these first

| Ask | Because it decides |
| --- | --- |
| Where the cables start, end and leave on the way | The route, and where it branches |
| How many cables, how thick and how heavy, now and at the end | Width, depth and strength |
| The tightest bend any of them allows | The radius of every turn |
| Underside of structure, and of the finished ceiling | How many tiers fit, and how long the rods are |
| Ducts, sprinkler mains, beams, lights, and who moves for whom | Where the tray goes round, over or under |
| Which walls and floors are fire rated | Where it needs an opening and a listed system |
| What the structure lets you hang from, and how much | Trapezes, wall brackets or posts on the floor |
| Power trays, motors, transformers, wet areas | Separation, and which kind of tray |

## Put the obstacles in before the tray

A tray drawn through empty space always fits. In the library an obstacle is a `Keepout` with a height range, so a
duct blocks only the levels it occupies. Draw the straight line first, then ask what it hits:

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.review import mark, route
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A room with a duct at the tray's height, and a column in its line
>>> room = Layout(
...     Floor(
...         "Level 1",
...         rect(0, 0, 14000, 6000),
...         ceiling_mm=3800,
...         keepouts=[
...             Keepout("Supply duct", rect(4000, 0, 700, 6000), "duct", 2550, 3000),
...             Keepout("Column B2", rect(9000, 1800, 500, 500), "column", 0, 3800),
...         ],
...     )
... )
>>> # Draw the tray straight through first
>>> room.pathways.append(
...     Pathway(
...         "T-1",
...         ((500, 2000), (13500, 2000)),
...         product="generic:ladder-12x4",
...         width_mm=304.8,
...         elevation_mm=2700,
...     )
... )
>>> # Then let the review say what is in the way
>>> issues = route(room, "T-1").review()
>>> for issue in issues:
...     print(issue.number, issue.problem.message)
1 T-1 runs through Supply duct (duct): go around, over or under it.
2 T-1 runs through Column B2 (column): go around, over or under it.
>>> # Draw the plan, with each finding marked on it
>>> plan = mark(pathway_plan(room), issues)
```

<!-- output: plan as planning.svg -->
![A tray drawn straight through a duct and a column, each clash outlined and numbered](images/planning.svg)

[`pathways.review`](../../../../reference/pathways/review.md) wraps the whole route: it runs every check the library has
for tray, and gives each issue a place on the drawing. The next three chapters are the ways out of these two.

## Choose the level

Work from the most demanding thing down:

1. **Structure**, less the length of rod you need to get a nut on.
2. **Working room above the tray.** The usual advice is 12 in (300 mm), so that a hand can lay a cable in.
3. **The tray**, its cables and its cover.
4. **What passes below**: lights, sprinkler heads and their spray, door heads, cabinet tops.

Keep one level for as long as you can. Every change costs two fittings, four supports and some of the cable's
allowance for bends.

## Rules of a good route

- **Follow the building.** Run beside corridors and column lines. Others expect to find it there, and so do the
  people who maintain it.
- **Turn seldom, and turn wide.** Two 45° bends pull more easily than one 90°.
- **Leave one side open.** A tray against a wall can only be reached from the other.
- **Keep the big tray straight** and let the small ones do the turning.
- **Give up a little length for a simple crossing.** Avoid a crossing altogether if two routes can swap sides.
- **Stop where you can't seal.** At a rated wall it is often easier to stop the tray and pass sleeves through.

## Is it worth the obstacle?

| Move | Use it when | Costs |
| --- | --- | --- |
| [Around](turns.md) | There is clear floor to one side | Four bends, width beside the obstacle |
| [Under](elevations.md) | The obstacle is high and head room allows | Four vertical bends, height below |
| [Over](elevations.md) | There is room above for tray and hands | Four vertical bends, height above |
| Move the obstacle | A small pipe or conduit is in the way of a large tray | A conversation, early |

---

Sources: the 12 in working room is common practice, as in Eaton, *B-Line series Cable Tray Systems* (CA302006EN).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
