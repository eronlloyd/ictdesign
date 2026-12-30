---
index: 170
group: "Wireless"
summary: "power in dBm, EIRP through coax and an antenna, free-space and wall loss from common building elements, the received level against the noise floor, charted over distance and predicted over a floor."
---

# Work an indoor RF link budget

This recipe follows a Wi-Fi signal at 2.4 GHz from an access point's radio to a laptop in the
next room: the power in dBm, what the antenna radiates, what the path and a wall take out,
what arrives, and how far it stands above the noise. Then it charts the received level over
distance and predicts it over a whole floor. Each step uses one module of
[`network.wireless`](../reference/network/wireless.md); the same steps serve a public safety
DAS at 800 MHz ([Design a public safety DAS on one floor](public-safety-das.md)).

!!! note "A whole floor of access points"

    This recipe treats one radio as a source feeding one antenna, the way a DAS tree is written.
    To count, channel and power a floor's access points, see
    [Count, channel and power a floor's Wi-Fi access points](wifi-floor.md).

The [RF basics](../resources/reference-sheets.md#rf-basics-decibels-eirp-path-loss-and-the-noise-floor)
and [Wi-Fi bands and wall loss](../resources/reference-sheets.md#wi-fi-bands-and-wall-loss-24-5-and-6-ghz)
reference sheets put the numbers below on one page each.

## Decibels and power

[`network.wireless.rf`](../reference/network/wireless/rf.md) converts between dBm and
milliwatts. Every 3 dB doubles the power, and every 10 dB multiplies it by ten:

```pycon
>>> from ictdesign.network.wireless import rf
>>> # Change between dBm and milliwatts
>>> rf.dbm_to_mw(20), round(rf.dbm_to_mw(23), 1), rf.mw_to_dbm(1000)
(100.0, 199.5, 30.0)

```

So a link budget adds and subtracts in dB: power in dBm, gains in dBi, losses in dB.

## What the antenna radiates

The radio puts out 17 dBm on 2.4 GHz channel 7 (2442 MHz). A 3 m jumper of 1/2 in coax from
[`network.wireless.passives`](../reference/network/wireless/passives.md) feeds a generic
ceiling omni from [`network.wireless.antennas`](../reference/network/wireless/antennas.md).
The effective isotropic radiated power (EIRP) is the radio's power, plus the antenna's gain,
less the feed's loss:

```pycon
>>> from ictdesign.network.wireless.antennas import antenna
>>> from ictdesign.network.wireless.passives import coax
>>> # The middle of Wi-Fi channel 7
>>> mhz = 2442
>>> # What 3 m of coax takes away
>>> feed_db = coax("1/2 in").insertion_loss_db(mhz, 3.0)
>>> omni = antenna("ceiling-omni")
>>> # The strength it sends out: power, minus the coax, plus the antenna
>>> eirp = rf.eirp_dbm(tx_power_dbm=17, antenna_gain_dbi=omni.gain_dbi, loss_db=feed_db)
>>> feed_db, omni.gain_dbi, eirp
(0.35, 3.0, 19.65)

```

## Across the room, and through a wall

[`network.wireless.propagation`](../reference/network/wireless/propagation.md) gives the path
loss. In free space it grows 6 dB each time the distance doubles. Indoors, walls add their
own: [`network.wireless.materials`](../reference/network/wireless/materials.md) has common
building elements at typical thicknesses, each a material of ITU-R P.2040 with its slab loss.
A stud wall is two boards, so it is drawn as two walls, one for each face:

```pycon
>>> from ictdesign.network.wireless.materials import crossed, element
>>> # One layer of gypsum board
>>> board = element("gypsum-board-5-8")
>>> board.name, board.loss_db(mhz)
('5/8 in gypsum board (one layer)', 1.3)
>>> # A stud wall is two layers
>>> walls = [
...     board.wall((6000, 0), (6000, 12_000), name="Office wall, west face"),
...     board.wall((6092, 0), (6092, 12_000), name="Office wall, east face"),
... ]
>>> # Where the access point and the laptop are
>>> ap, laptop = (2000, 6000), (14_000, 6000)
>>> # The walls between them, and the angle at each
>>> [(w.name, angle) for w, angle in crossed(walls, ap, laptop)]
[('Office wall, west face', 0.0), ('Office wall, east face', 0.0)]

```

Plan coordinates are in millimeters, x to the east and y to the south, as
[`spaces.floor`](../reference/spaces/floor.md) draws them. The path crosses both faces
square on. The multi-wall model adds each wall's loss at the angle it is crossed to the
free-space loss:

```pycon
>>> from ictdesign.network.wireless.propagation import free_space_db, multi_wall_db
>>> # The loss through open air alone
>>> distance_m = 12.0
>>> free_space_db(distance_m, mhz)
61.79
>>> # Add the walls
>>> path_db = multi_wall_db(
...     distance_m, mhz, walls_db=[w.loss_db_at(mhz, a) for w, a in crossed(walls, ap, laptop)]
... )
>>> path_db
64.39

```

## What arrives, and is it enough

The laptop's antenna is taken as 0 dBi. What arrives is the EIRP less the path, and the
receiver's noise floor is kTB over the channel's bandwidth plus its noise figure. Their
difference is the signal-to-noise ratio:

```pycon
>>> # What arrives at the laptop
>>> received_dbm = round(eirp - path_db, 2)
>>> # The noise it has to be heard over
>>> noise_dbm = rf.noise_floor_dbm(bandwidth_hz=20e6, noise_figure_db=7)
>>> received_dbm, noise_dbm, rf.sinr_db(signal_dbm=received_dbm, noise_dbm=noise_dbm)
(-44.74, -93.96, 49.22)

```

A design target such as −67 dBm, common for voice over Wi-Fi but set by each network's own
requirements, leaves this laptop 22 dB of margin. Co-channel access points add interference:
pass their levels as `interference_dbm` and the same call gives the SINR.

## The received level over distance

A [line chart](charts.md) shows how fast the margin goes. The same radio is read along a line
in free space, through the stud wall, and through an 8 in concrete wall instead:

```pycon
>>> from ictdesign.draw.chart import Axis, LineChart, Series
>>> # A concrete wall, to compare
>>> concrete = element("concrete-8")
>>> stud_db = 2 * board.loss_db(mhz)
>>> distances = (2, 4, 6, 8, 10, 12, 15, 20, 25, 30)
>>> # The signal at a distance, through these walls
>>> def level(d, walls_db=()):
...     return round(eirp - multi_wall_db(d, mhz, walls_db=walls_db), 1)
>>> # Plot the signal against distance
>>> chart = LineChart(
...     distances,
...     (
...         Series("Open office", tuple(level(d) for d in distances)),
...         Series("Through a stud wall", tuple(level(d, (stud_db,)) for d in distances)),
...         Series(
...             "Through 8 in concrete",
...             tuple(level(d, (concrete.loss_db(mhz),)) for d in distances),
...         ),
...         Series("Design target", (-67.0,) * len(distances), dash=True, color="#a8551a"),
...     ),
...     x_axis=Axis("Distance from the access point (m)", lo=0),
...     y_axis=Axis("Received level (dBm)"),
...     title="Received level at 2442 MHz",
... )
>>> # At 30 m: open office, stud wall, concrete
>>> level(30), level(30, (stud_db,)), level(30, (concrete.loss_db(mhz),))
(-50.1, -52.7, -65.1)

```

<!-- output: chart as rf-link-budget-distance.svg -->
![Received level at 2442 MHz from 2 to 30 m: the open office falls from about −27 to −50 dBm, the stud wall 2.6 dB lower, and the 8 in concrete wall 15 dB lower, reaching −65.1 dBm at 30 m, just above the dashed −67 dBm target](images/rf-link-budget-distance.svg)

The concrete wall costs 15 dB, as much as two and a half doublings of distance. That is why
access points go on the same side of a concrete core as the people they serve.

## Over a whole floor

[`network.wireless.coverage`](../reference/network/wireless/coverage.md) predicts the level in
every cell of a floor, and [`network.wireless.heatmap`](../reference/network/wireless/heatmap.md)
draws it. The radio is written as a one-line tree, its 17 dBm feeding the 3 m jumper and the
omni, and placed in an office beside a concrete core:

```pycon
>>> from ictdesign.network.wireless.coverage import coverage
>>> from ictdesign.network.wireless.das import parse
>>> from ictdesign.network.wireless.heatmap import heat_map
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> # The floor's outline
>>> floor = ((0, 0), (30_000, 0), (30_000, 16_000), (0, 16_000))
>>> # Add a concrete core to the stud wall
>>> plan_walls = [
...     *walls,
...     concrete.wall((16_000, 4000), (22_000, 4000), name="Core"),
...     concrete.wall((16_000, 4000), (16_000, 12_000), name="Core"),
...     concrete.wall((22_000, 4000), (22_000, 12_000), name="Core"),
...     concrete.wall((16_000, 12_000), (22_000, 12_000), name="Core"),
... ]
>>> # The radio, its cable and its antenna, as text
>>> radio = parse("AP 17dBm/1 > coax:1/2:3 > ant:ceiling-omni:AP1")
>>> placed = Placement((PlacedAntenna("AP1", 9000, 8000),))
>>> # Work out the signal in every 1 m square
>>> cov = coverage(radio, placed, mhz=mhz, outline=floor, walls=plan_walls, cell_mm=1000)
>>> # The share of the floor at -67 dBm or better
>>> cov.model, cov.share(-67.0)
('multi-wall (ITU-R P.525 plus ITU-R P.2040 walls)', 0.69)
>>> # Show it as colors
>>> wifi = heat_map(
...     cov, floor, threshold_dbm=-67, walls=plan_walls, placement=placed, title="AP1 at 2442 MHz"
... )

```

<!-- output: wifi as rf-link-budget-floor.svg -->
![The floor's predicted level at 2442 MHz from one access point west of a concrete core: the west of the floor is above −47 dBm, inside the core it falls to −57 to −67 dBm, and the east third of the floor, behind the core, is under −67 dBm](images/rf-link-budget-floor.svg)

The core shadows the floor east of it. A second access point there, or one moved to the corridor
north of the core, closes the gap; place it and run `coverage()` again.

## Learn more

- [`network.wireless`](../reference/network/wireless.md): the package
- [Design a public safety DAS on one floor](public-safety-das.md): the same steps for a
  booster, coax, splitters and several antennas, graded against the fire code
- [RF basics](../resources/reference-sheets.md#rf-basics-decibels-eirp-path-loss-and-the-noise-floor),
  [Wi-Fi bands and wall loss](../resources/reference-sheets.md#wi-fi-bands-and-wall-loss-24-5-and-6-ghz),
  [DAS passives](../resources/reference-sheets.md#das-passives-coax-splitters-and-couplers) and
  [ERCES at a glance](../resources/reference-sheets.md#erces-at-a-glance-public-safety-bands-and-what-the-codes-ask):
  the reference sheets
