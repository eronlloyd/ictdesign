---
index: 128
group: "Cabling and fiber"
summary: "DWDM slots, filter narrowing, OSNR and latency (advanced)."
---

# Check a wavelength across a ROADM network

This guide is for readers who know DWDM, and builds on the [tutorial](../intro/tutorial01.md).
You'll plan one 400G wavelength across a small metro ROADM network: choose its channel, build
the network, check the path against the transceiver, and draw the result. It uses
[`optical.grid`](../reference/optical/grid.md),
[`optical.filters`](../reference/optical/filters.md), `optical.interfaces` and
[`network.roadm`](../reference/network/roadm.md).

Each code block is run as a test, so the output shown here is what you'll see.

## Choose a channel

DWDM channels sit on the ITU-T G.694.1 grid, anchored at 193.1 THz. A 400ZR signal needs a
75 GHz flexible-grid slot. `slot_at()` checks that a center and width fall on the grid:

```pycon
>>> from ictdesign.optical import grid
>>> # The slot for a 75 GHz signal at 193.1 THz
>>> slot = grid.slot_at(193.1, 75)
>>> slot
Slot(n=0, m=6)
>>> # The same slot as a wavelength, and its band
>>> round(slot.center_nm, 2), grid.band(slot.center_nm)
(1552.52, 'C')
```

A slot is `n` steps of 6.25 GHz from the anchor, and `m` steps of 12.5 GHz wide. Before you
add a neighbor, check the plan for overlaps. `plan_drawing()` charts a plan across the
spectrum, over the flexible grid's steps, so you can see where each slot sits:

```pycon
>>> # Three signals side by side
>>> plan = [slot, grid.slot_at(193.175, 75), grid.slot_at(193.25, 75)]
>>> # An empty list: none overlap
>>> grid.check_plan(plan)
[]
>>> # Draw the slots
>>> chart = grid.plan_drawing(plan, names=["A–D", "A–C", "B–D"])
```

<!-- output: chart as roadm-plan.svg -->
![Three 75 GHz slots side by side from 193.0625 to 193.2875 THz, each with its center ticked, on the 6.25 GHz flexible grid with frequency above and wavelength below](images/roadm-plan.svg)

Move the second slot 25 GHz closer and the two overlap. The chart hatches the spectrum they
share:

```pycon
>>> # These two are too close
>>> crowded = [slot, grid.slot_at(193.15, 75)]
>>> grid.check_plan(crowded)
['Slots at 193.1 and 193.15 THz overlap.']
>>> # Draw the overlap
>>> chart = grid.plan_drawing(crowded)
```

<!-- output: chart as roadm-plan-overlap.svg -->
![Two 75 GHz slots at 193.1 and 193.15 THz, drawn on alternate rows, with the 25 GHz they share hatched red and the overlap reported under the chart](images/roadm-plan-overlap.svg)

## Build the network

Four route-and-select ROADMs, A to D, joined in a ring. Each has a pre-amplifier on its input
degrees and a booster on its outputs, with a 5.5 dB noise figure. Each link is G.652.D fiber
with 1.5 dB allowed for connections and splices:

```pycon
>>> from ictdesign.optical.osnr import Amplifier
>>> from ictdesign.network.roadm import Network, Link, route_and_select
>>> # The same amplifier everywhere
>>> amp = Amplifier(nf_db=5.5)
>>> net = Network()
>>> # Add four sites
>>> for name in ["A", "B", "C", "D"]:
...     net.add(route_and_select(name, passband_ghz=75, preamp=amp, booster=amp))
>>> # Join them in a ring
>>> net.link("A", "B", Link("G.652.D", 40, extra_loss_db=1.5))
>>> net.link("B", "C", Link("G.652.D", 35, extra_loss_db=1.5))
>>> net.link("C", "D", Link("G.652.D", 30, extra_loss_db=1.5))
>>> net.link("A", "D", Link("G.652.D", 150, extra_loss_db=1.5))
>>> # The way from A to D, and how many links meet at A
>>> net.route("A", "D"), net.degree("A")
(('A', 'B', 'C', 'D'), 2)
```

The shortest route by length runs through B and C (105 km) rather than over the direct
150 km link.

## Follow the wavelength

`path()` follows the channel from A's add port to D's drop port:

```pycon
>>> # Follow one signal along that way
>>> path = net.path("A", "D", wavelength_nm=slot.center_nm)
>>> # Distance, loss in the fiber, loss in the filters
>>> path.length_km, round(path.fiber_loss_db, 1), path.filter_loss_db
(105.0, 36.0, 44.0)
>>> # Delay in µs, signal over noise, and power at the end
>>> round(path.latency_us), round(path.osnr.osnr_db, 1), path.received_dbm
(514, 32.9, -10.0)
```

The fiber loss uses the G.652.D maximum attenuation at the channel's wavelength. The filter
loss is every WSS and mux pass on the way. The amplifiers make up both, and the OSNR adds up
the noise each one contributes.

## Check it against the transceiver

OIF 400ZR needs 26 dB of OSNR, so there's plenty of margin:

```pycon
>>> from ictdesign.optical.interfaces import interface
>>> # The optics at the end
>>> zr = interface("400zr")
>>> # What they need, and how much is to spare
>>> zr.osnr_db, round(path.osnr.osnr_db - zr.osnr_db, 1)
(26, 6.9)
```

But every WSS pass narrows the passband a little, and the path crosses six of them. A 400ZR
signal is about 60 GHz wide:

```pycon
>>> from ictdesign.optical.filters import check_passband
>>> # Is the path still wide enough for the signal?
>>> fit = check_passband(path.filters, signal_ghz=60)
>>> # No: six filters in a row leave it 4.4 GHz short
>>> fit.passes, round(fit.passband_ghz, 1), round(fit.margin_ghz, 1)
(False, 55.6, -4.4)
```

`passband_drawing()` shows why. One 75 GHz WSS passes the signal easily, but each pass
rounds the edges a little more, and six in a row leave a 55.6 GHz passband, narrower than the
signal shaded behind it:

```pycon
>>> from ictdesign.optical.filters import passband_drawing
>>> # Draw it
>>> chart = passband_drawing(path.filters, signal_ghz=60)
>>> chart.desc
'6 passes: 55.6 GHz wide at 3 dB, 4.4 GHz narrower than the 60 GHz signal.'
```

<!-- output: chart as roadm-passband-75.svg -->
![The passband of one 75 GHz WSS pass, dashed, and of all six passes on the path, in red, against a 60 GHz signal shaded behind them: the six passes are 55.6 GHz wide at 3 dB, 4.4 GHz too narrow](images/roadm-passband-75.svg)

!!! note "A planning approximation"
    The narrowing is worked out from a planning approximation of the filter shape: confirm
    with the WSS data sheet before you rely on it.

A wider slot fixes it. Rebuild the nodes with 87.5 GHz passbands and check again:

```pycon
>>> # Make every filter wider
>>> for name in ["A", "B", "C", "D"]:
...     net.add(route_and_select(name, passband_ghz=87.5, preamp=amp, booster=amp))
>>> # Follow the signal again, in a wider slot
>>> wide = net.path("A", "D", wavelength_nm=grid.slot_at(193.1, 87.5).center_nm)
>>> fit = check_passband(wide.filters, signal_ghz=60)
>>> # Now it fits
>>> fit.passes, round(fit.passband_ghz, 1)
(True, 64.9)
>>> # Draw it again
>>> chart = passband_drawing(wide.filters, signal_ghz=60)
```

<!-- output: chart as roadm-passband-87.svg -->
![The same chart for 87.5 GHz passbands: all six passes, in blue, are 64.9 GHz wide at 3 dB, 4.9 GHz wider than the 60 GHz signal](images/roadm-passband-87.svg)

## Draw it

`path_drawing()` draws the path as a span diagram over a chart of the channel's power along
it, and, below that, its OSNR after each amplifier against what the transceiver needs. It's
ready to write as SVG, PDF or DXF:

```pycon
>>> from ictdesign.network.roadm import path_drawing
>>> from ictdesign.draw import svg_file
>>> # Draw the whole path
>>> drawing = path_drawing(wide, osnr_required_db=zr.osnr_db)
>>> # Turn it into a file you can save
>>> svg = svg_file(drawing)
>>> svg.startswith(b"<?xml") or svg.startswith(b"<svg")
True
```

<!-- output: drawing as roadm-path.svg -->
![The A to D path through B and C: the four ROADMs and their amplifiers spaced by distance; under them the channel's power, falling along each span and through each node's filters and made up by each amplifier; and under that the OSNR, stepping down from 42.5 dB to 32.9 dB, above the 26 dB that 400ZR needs](images/roadm-path.svg)

Each step in the power chart is one event on the path: a filter's loss, an amplifier's gain,
or a span's loss along its length. Each amplifier adds noise, so the OSNR only falls; the
path's margin is where the line ends above the requirement.

## What's next

- Read the [`network.roadm` reference](../reference/network/roadm.md) for node and link options.
- Try other interfaces in [`optical.interfaces`](../reference/optical/interfaces.md).
- See the drawing functions in the [`optical.grid`](../reference/optical/grid.md) and
  [`optical.filters`](../reference/optical/filters.md) references.
- See how the data behind each check is cited in [reference data and citations](../topics/data.md).

