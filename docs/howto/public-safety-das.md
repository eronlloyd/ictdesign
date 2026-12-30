---
index: 150
group: "Wireless"
summary: "a DAS tree balanced and drawn as a block diagram, antennas and walls on the plan, predicted coverage graded against the fire code's ERCES profile, and a coverage heat map."
---

# Design a public safety DAS on one floor

This recipe designs an emergency responder communication enhancement system (ERCES, formerly
called an emergency responder radio coverage system, ERRCS) for one floor of an office
building. It starts with the band, then writes the DAS as a tree, balances it and draws its
block diagram. Then it places the antennas on the plan with the walls, predicts coverage,
grades the floor the way the fire code does and draws the heat map. When a stairwell comes up
short, it adds an antenna there and checks again. Each step uses one module of
[`network.wireless`](../reference/network/wireless.md).

!!! warning "Code values need validation"

    The ERCES profiles in [`data/erces.toml`](../reference/data/erces.md) cite their code
    sections but have not been checked against the adopted code yet. Before you rely on a
    value, read it in the edition your authority having jurisdiction (AHJ) has adopted, with
    its amendments, and override what differs.

## The band

[`network.wireless.bands`](../reference/network/wireless/bands.md) gives the 800 MHz public
safety band. A DAS is checked at the top of its downlink, where coax loses the most:

```pycon
>>> from ictdesign.network.wireless.bands import band
>>> # The radio band, and its frequencies down and up
>>> ps800 = band("ps-800")
>>> ps800.name, ps800.downlink_mhz, ps800.uplink_mhz
('800 MHz public safety and SMR', (851.0, 869.0), (806.0, 824.0))
>>> down_mhz, up_mhz = ps800.downlink_mhz[1], ps800.uplink_mhz[1]

```

## The tree, balanced

[`network.wireless.das`](../reference/network/wireless/das.md) reads a tree from one line, the
way a riser diagram reads. Here a booster (BDA) with four carriers at 6 dBm composite feeds a
6 dB coupler for antenna A1, then a splitter for A2 and A3. `balance()` chooses the coupler
values that even out what each antenna radiates, and `check()` reviews the result:

```pycon
>>> from ictdesign.network.wireless.das import balance, check, parse
>>> # The amplifier, the cables and three antennas, as text
>>> tree = parse(
...     "BDA 6dBm/4 > coax:1/2:20 > tap:6(coax:1/2:15 > ant:ceiling-omni:A1 | "
...     "coax:1/2:25 > split:2(coax:1/2:20 > ant:ceiling-omni:A2 | "
...     "coax:1/2:30 > ant:ceiling-omni:A3))"
... )
>>> # Choose the taps so each antenna gets much the same
>>> b = balance(tree, mhz=down_mhz)
>>> # The tap it changed, and how far apart the antennas are
>>> b.changed, b.spread_db
({'2': 7}, 0.84)
>>> b.worst_spread_db, b.rss_spread_db
(1.46, 1.46)
>>> # An empty list: no problems
>>> check(b.tree, downlink_mhz=down_mhz, uplink_mhz=up_mhz)
[]

```

The balanced tree uses a 7 dB coupler. Within the coupler's tolerance, the spread could reach
1.46 dB, both in the worst case and as a root sum of squares (with one coupler on each path,
the two agree).

## The block diagram

[`schematic.rf.block_diagram`](../reference/schematic/rf.md) draws the tree from its levels:
the composite power at each block's input, each coax run with its loss, and each antenna with
the EIRP it radiates per channel. Problems that `check()` finds are numbered in red.

```pycon
>>> from ictdesign.schematic.rf import block_diagram
>>> # Draw it as a block diagram
>>> diagram = block_diagram(b.tree, mhz=down_mhz, uplink_mhz=up_mhz)
>>> diagram.title
'BDA: DAS block diagram at 869 MHz'

```

<!-- output: diagram as public-safety-das-block.svg -->
![The balanced DAS as a block diagram: the BDA at 6 dBm with four carriers, a 1/2 in coax run, a 7 dB coupler whose tap feeds antenna A1, and a 2-way splitter feeding A2 and A3, each block with its input level and each antenna with its EIRP per channel](images/public-safety-das-block.svg)

## Antennas and walls on the plan

[`network.wireless.placement`](../reference/network/wireless/placement.md) puts each antenna on
the plan, in millimeters with x to the east and y to the south, the way
[`spaces.floor`](../reference/spaces/floor.md) does. A `Wall` from
[`network.wireless.materials`](../reference/network/wireless/materials.md) takes a measured loss
where ITU-R P.2040 has no values: its concrete, brick and plasterboard start at 1 GHz, above
this band. The losses below are made up for the example; on a real job, take them from a
survey. The stairwell in the southeast corner sits behind a building core and is a critical
area:

```pycon
>>> from ictdesign.network.wireless.materials import Wall
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> # The floor, the stair and the walls
>>> floor = ((0, 0), (48_000, 0), (48_000, 30_000), (0, 30_000))
>>> stair = ((40_000, 22_000), (48_000, 22_000), (48_000, 30_000), (40_000, 30_000))
>>> walls = [  # made-up measured losses at 869 MHz, for this example
...     Wall((40_000, 22_000), (48_000, 22_000), loss_db=20, name="Stair wall"),
...     Wall((40_000, 22_000), (40_000, 30_000), loss_db=20, name="Stair wall"),
...     Wall((34_000, 18_000), (48_000, 18_000), loss_db=10, name="Core wall"),
...     Wall((34_000, 18_000), (34_000, 30_000), loss_db=10, name="Core wall"),
...     Wall((0, 15_000), (32_000, 15_000), loss_db=6, name="Corridor wall"),
... ]
>>> # Where each antenna hangs
>>> placed = Placement(
...     (
...         PlacedAntenna("A1", 10_000, 8_000),
...         PlacedAntenna("A2", 34_000, 8_000),
...         PlacedAntenna("A3", 20_000, 23_000),
...     )
... )
>>> placed.check(b.tree)
[]

```

## Coverage, graded

[`network.wireless.coverage`](../reference/network/wireless/coverage.md) predicts the downlink in
1 m cells. With walls drawn, the model is multi-wall (free space plus each wall's loss), and
every cell carries the spread a fade margin uses.
[`network.wireless.erces`](../reference/network/wireless/erces.md) then grades the floor against
the IFC 2021 profile: the share of the floor and of its critical areas at or above −95 dBm, and
the 20-area acceptance grid read from the prediction:

```pycon
>>> from ictdesign.network.wireless.coverage import coverage
>>> from ictdesign.network.wireless.erces import acceptance_grid, grade, profile, shares
>>> # The signal over the whole floor
>>> cov = coverage(
...     b.tree, placed, mhz=down_mhz, outline=floor, walls=walls, critical=[stair], cell_mm=1000
... )
>>> cov.model
'multi-wall (ITU-R P.525 plus ITU-R P.2040 walls)'
>>> ifc = profile("ifc-2021")
>>> # Enough on the floor, but not in the stair
>>> shares(cov, ifc)
Shares(general=0.96, critical=0.17, general_ok=True, critical_ok=False)
>>> # Grade it by the grid the code asks for
>>> grid = acceptance_grid(floor, ifc)
>>> r = grade(grid, cov, ifc)
>>> # It passes, but square 20 fails
>>> r.passed, r.failures, r.basis
(True, (20,), 'predicted')

```

The floor as a whole passes, and the grid fails only one area, which IFC 2021 allows. But only
17% of the stairwell reaches −95 dBm against the 99% the code asks of critical areas.

A prediction is not the acceptance test. The AHJ accepts the system on measured readings; a
predicted pass shows only that the design has margin, so grade the measurements with the same
`grade()` once they are taken.

## The heat map

[`network.wireless.heatmap`](../reference/network/wireless/heatmap.md) draws the prediction in
bands from the threshold up, with the walls, antennas and critical area, and the legend in an
open corner (here, beside the plan, since the floor fills its corners):

```pycon
>>> from ictdesign.network.wireless.heatmap import heat_map
>>> # Show the signal as colors
>>> before = heat_map(
...     cov,
...     floor,
...     threshold_dbm=ifc.downlink_dbm,
...     walls=walls,
...     placement=placed,
...     critical=[stair],
...     title="Floor 3, as designed",
... )

```

<!-- output: before as public-safety-das-before.svg -->
![The floor's predicted downlink in bands: most of the floor is −65 dBm or more, and the stairwell in the southeast corner is mostly under −95 dBm, drawn in orange](images/public-safety-das-before.svg)

To lay the same bands over a data hall's plan, pass `heat_layer(cov, outline, ...)` to
`spaces.floor.floor_plan(layout, coverage=...)`.

## An antenna in the stairwell

A stairwell antenna fed from a 10 dB coupler at A3's branch fixes it. The stairwell needs the
same threshold as the floor, at the higher critical-area share, but its antenna covers a small
enclosed space at short range, so it reaches that threshold with less EIRP, and running it lower
keeps it from leaking onto the floor. So it takes an offset of −6 dB: balance and the spread
check aim it 6 dB under the others instead of level with them.

```pycon
>>> # Add an antenna by the stair
>>> fixed = parse(
...     "BDA 6dBm/4 > coax:1/2:20 > tap:6(coax:1/2:15 > ant:ceiling-omni:A1 | "
...     "coax:1/2:25 > split:2(coax:1/2:20 > ant:ceiling-omni:A2 | "
...     "coax:1/2:30 > tap:10(coax:1/2:15 > ant:ceiling-omni:S1:-6 | ant:ceiling-omni:A3)))"
... )
>>> # Balance the taps again
>>> b2 = balance(fixed, mhz=down_mhz)
>>> b2.changed, b2.spread_db
({'2': 7, '2.2.2.2.2': 6}, 2.02)
>>> check(b2.tree, downlink_mhz=down_mhz, uplink_mhz=up_mhz)
[]
>>> placed2 = Placement((*placed.antennas, PlacedAntenna("S1", 44_000, 26_000)))
>>> cov2 = coverage(
...     b2.tree, placed2, mhz=down_mhz, outline=floor, walls=walls, critical=[stair], cell_mm=1000
... )
>>> # Now the stair is covered too
>>> shares(cov2, ifc)
Shares(general=1.0, critical=1.0, general_ok=True, critical_ok=True)
>>> # The same map, after
>>> after = heat_map(
...     cov2,
...     floor,
...     threshold_dbm=ifc.downlink_dbm,
...     walls=walls,
...     placement=placed2,
...     critical=[stair],
...     title="Floor 3, with S1",
... )

```

<!-- output: after as public-safety-das-after.svg -->
![The same floor with antenna S1 in the stairwell: every cell, the stairwell included, is at −85 dBm or more, and the space between the core and stair walls is weakest](images/public-safety-das-after.svg)

## The uplink

Downlink signal strength is half the grade. A portable radio also has to reach the BDA over the
uplink, and what it needs there is a carrier-to-noise ratio (C/N) that depends on the radio
system's modulation: TIA TSB-88 relates C/N to delivered audio quality (DAQ). The library seeds
no C/N, because it belongs to the radio system. Ask the system's owner or the AHJ for the C/N
that gives DAQ 3.0, set it on the profile, and grade the uplink with a portable's power and
the channel bandwidth:

```pycon
>>> # The way back: from a radio to the amplifier
>>> cov_up = coverage(
...     b2.tree,
...     placed2,
...     mhz=down_mhz,
...     outline=floor,
...     walls=walls,
...     critical=[stair],
...     cell_mm=1000,
...     portable_dbm=ifc.portable_eirp_dbm,
...     uplink_mhz=up_mhz,
... )
>>> # Ask for a cleaner signal than the code does
>>> owner = ifc.override(uplink_cn_db=17)  # a made-up value for this example, not a P25 figure
>>> grade(grid, cov_up, owner, uplink_bandwidth_hz=12_500).passed
True

```

DAQ itself is graded only from measurements: pass measured readings to `grade()` as
`{area: (dBm, DAQ)}` after the acceptance test.

## Intermodulation into the uplink

Carriers on the downlink mix in passive parts, connectors and antennas (passive
intermodulation, PIM). A third-order product that lands in an uplink band raises the BDA's
noise floor there. One band rarely does this to itself: this floor's 800 MHz carriers make
products well outside 806 to 824 MHz. PIM bites where a DAS combines bands. A head-end that
carries LTE band 13 at 751 MHz and 700 MHz public safety at 771 MHz makes 2 × 771 − 751 = 791
MHz, inside FirstNet's band 14 uplink. `das.intermod` finds such products, power-sums them at
the BDA and grades them 6 dB under its noise floor. Here a 40 dBm head-end feeds a short run
with connectors rated −150 dBc:

```pycon
>>> from ictdesign.network.wireless.das import intermod
>>> # Two carriers that could mix into the uplink
>>> head_end = parse("HE 40dBm/2 > coax:1/2:5 > split:2(ant:ceiling-omni:A1 | ant:ceiling-omni:A2)")
>>> found = intermod(
...     head_end,
...     carriers_mhz=[(751, 0.025), (771, 0.025)],
...     uplink_mhz=[band("band-14").uplink_mhz],
...     bandwidth_hz=12_500,
...     bda_noise_figure_db=5,
...     connector_pim_dbc=-150,
... )
>>> # They do, at 791 MHz
>>> [(p.kind, p.refs[-1]) for p in found]
[('im3', '791 MHz')]

```

The message names the largest source, here the connectors at the head-end. Cleaner
connectors, a lower composite or a separate path for one band clears it.

## Learn more

- [`network.wireless`](../reference/network/wireless.md): the package
- [`schematic.rf`](../reference/schematic/rf.md) and
  [`network.wireless.heatmap`](../reference/network/wireless/heatmap.md): the drawings
- [Lay out a data hall](floor-plan.md): the floor plan the heat map lays over
- [Plan an RF over fiber link](rf-over-fiber.md): an active DAS remote fed over fiber
