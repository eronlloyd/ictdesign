# Pathways as systems

A drawing shows where a pathway goes. It doesn't say whether a cable can be pulled through it, how full it is, or what
else changes when you move it. This part treats a route as a **system** you can ask, and change, in a few lines of code.

![A main ladder with two branches over three cabinets, and three conduits beside it in red where a pull has too many bends, each labeled](images/index-hero.svg)

## Why it matters

In most design software a route is many separate parts: straights, elbows, tees, hangers. Each part knows its own length or
angle. The questions a telecom designer has to answer are about the whole route:

| You want to know | Ask | Page |
| --- | --- | --- |
| What belongs to this route? | `systems.create(..., connected_to="Main")` | [Build](build.md) |
| How many degrees does it turn through? | `total_bend_deg()`, `bends()` | [Analyze](analyze.md) |
| Which pulls are over the limit, and which way is easier? | `pulls()`, `pull_tensions(cables)` | [Analyze](analyze.md) |
| How full is each tray with these cables? | `route_cables(...)` | [Analyze](analyze.md) |
| What is wrong with it? | `route(hall, "Backbone").review()` | [Analyze](analyze.md) |
| Can this stretch go under the duct? | `between(start, end).elevate(z_mm)` | [Change](change.md) |
| Which of these fifty positions works? | the same, in a loop | [Change](change.md) |
| Which parts are over a limit, on the drawing? | a rule: `pull_bends_deg > 180` | [Style and label](style.md) |

Revit draws pathways well, colors parts by a filter on their parameters, and finds clashes between them. What we could not find in
it is the total of the bends between two pull points: designers use an add-in for that, or add it up by hand. Pulling tension is
usually worked out in a separate program. Here both are part of the model, and the file you keep is a short program that someone
else can read, run and change.

You don't have to choose. The result is written to [IFC](../../../../howto/pathway-assemblies.md), so it can sit in the project's model
beside everyone else's work.

## The example

All four pages use one dense room, the north end of a data hall: a main ladder with two branches, three cabinets, three
2 in conduits side by side, and a supply duct across the lot.

1. [Build it](build.md): pathways, arrays, systems, names and direction.
2. [Analyze it](analyze.md): bends, pulls, tension, fill, and a review.
3. [Change it](change.md): move one stretch, try many positions, and check again.
4. [Style and label it](style.md): let the drawing show the answers.

---

Sources: [`pathways.systems`](../../../../reference/pathways/systems.md). The example is made up. Its limits are defaults
and still to be validated: check them against the code and the standard your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
