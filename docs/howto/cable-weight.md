---
index: 293
group: "Pathways"
summary: "a GPU cluster fabric's cables as weight: counted from the design, laid in a tray, and followed to the load on each hanger, in fiber and in copper."
---

# Follow a fabric's cable weight to the hanger

A tray is sized by how full it is, and hung by how heavy it is. For a GPU cluster those give very
different answers, because its fiber cords are thin and light and its copper isn't. This recipe
counts the cables from the fabric, lays them in a tray and ends with the load on one hanger. It
uses [`network.topology`](../reference/network/topology.md),
[`cabling.interconnects`](../reference/cabling/interconnects.md) and
[`pathways.tray`](../reference/pathways/tray.md), and follows
[planning the fabric's fiber](ai-fabric.md).

## Count the cables

Four scalable units of DGX B200 have one busy tray: the one that brings every leaf's uplinks to
the spine rack.

```pycon
>>> from ictdesign.network.rail import superpod
>>> from ictdesign.network.topology import fiber_runs
>>> # The cables that arrive at the spine racks
>>> runs = fiber_runs(superpod("dgx-b200", 4))
>>> cables = sum(r.links for r in runs if r.a == "SPINE")
>>> cables
1024
```

## Give them a weight

NVIDIA's data center guide gives the MPO-12 cord's diameter and weight:

```pycon
>>> from ictdesign.cabling.interconnects import cord
>>> # One cord's diameter and weight, then all of them together
>>> fiber = cord("mpo12-cord")
>>> fiber.od_mm, fiber.weight_kg_per_m
(3.0, 0.009)
>>> line = fiber.line(cables)
>>> round(line.weight_total_kg_per_m, 2)
9.22
```

A thousand cords weigh about 9 kg for each meter of tray.

## Lay them in the tray

A 12 in wide, 4 in deep ladder tray of NEMA class 12B, on supports 2 m apart:

```pycon
>>> from ictdesign.pathways import tray
>>> from ictdesign.units import in_to_mm
>>> # The tray's span, load class and own weight
>>> hung = tray.LoadInput(span_m=2.0, load_class="12B", tray_weight_kg_per_m=6.0)
>>> # How full, against the target, and how much of its load
>>> t = tray.calculate("tia", "ladder", in_to_mm(12), in_to_mm(4), [line], load=hung)
>>> round(t.fill_pct, 1), t.target_pct, round(t.load_pct, 1)
(23.4, 25.0, 8.3)
```

The tray is as full as it should be on day one, and carries under a tenth of its rating. Its own
weight, 6 kg/m here, is an example: take it from the maker.

## Load the hanger

Each support carries the cables and the tray over one span:

```pycon
>>> # The weight each support carries
>>> round(t.support_load_kg, 1)
30.4
```

A trapeze shares that between two rods, about 15 kg each. Now fill the tray to the 50 % limit,
since that is what it may hold one day, and hang it for that:

```pycon
>>> # What if the tray were filled to its limit?
>>> full = fiber.line(int(cables * t.limit_pct / t.fill_pct))
>>> later = tray.calculate("tia", "ladder", in_to_mm(12), in_to_mm(4), [full], load=hung)
>>> full.count, round(later.support_load_kg, 1)
(2190, 51.4)
```

## Compare copper

Passive copper reaches 3 m at most, so it can't make this run. The same number of links shows what
it costs where it does fit, between racks side by side:

```pycon
>>> # The same links in copper are far heavier, and don't fit
>>> copper = cord("copper-dac").line(cables)
>>> round(copper.weight_total_kg_per_m, 1)
46.1
>>> c = tray.calculate("tia", "ladder", in_to_mm(12), in_to_mm(4), [copper], load=hung)
>>> round(c.fill_pct), c.passes
(231, False)
```

Copper weighs five times as much for each link, and takes ten times the room.

## What this leaves out

- The rod, its anchor and the structure above are a structural engineer's to check, with
  seismic bracing where the code asks for it.
- People lean on trays. NEMA BI 50015 (formerly VE 1) trays aren't walkways: say so on the drawing.
- Leave [12 in clear above the tray](hall-survey.md) so the next cable can be laid in, not
  pulled in.
- For the load on every hanger of a routed layout, use
  [`pathways.components.support_loads`](../reference/pathways/components.md).
