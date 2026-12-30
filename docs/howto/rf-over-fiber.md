---
index: 176
group: "Wireless"
summary: "an active DAS remote on campus fiber, the link's gain and noise figure, amplifiers either side, OMI and clipping, the longest fiber and why, the link in the DAS tree and block diagram, and a level diagram."
---

# Plan an RF over fiber link

This recipe plans the analog RF over fiber (RFoF) link that carries a DAS head-end's
800 MHz public safety downlink to a remote unit in a parking garage 1.5 km away on campus
fiber. It picks the transmitter, works out what the link alone does to the RF, adds the
head-end and remote amplifiers, sets how hard the carriers may drive the laser, finds how
far the fiber could go, and puts the link into the DAS tree and its block diagram. Each step
uses [`network.wireless.rfof`](../reference/network/wireless/rfof.md).

!!! warning "Planning values"

    The transmitter and receiver classes in `data/rfof.toml` are typical planning values,
    every one marked needs validation. For a design, use your equipment's data sheet values
    as classes of your own.

## The transmitter classes

```pycon
>>> from ictdesign.network.wireless.rfof import transmitters
>>> # The lasers in the library
>>> [t.slug for t in transmitters()]
['fp-1310', 'dfb-1310', 'dfb-1550', 'dfb-cwdm', 'mzm-1550']

```

Fabry-Perot lasers are cheap and noisy; DFB lasers are the usual choice; a Mach-Zehnder
modulator on a CW laser has no chirp and the lowest noise. This link uses a 1310 nm DFB.

## The link alone

The fiber is 1.5 km of G.652.D with two connectors and four splices.
[`link`](../reference/network/wireless/rfof.md) works out the optical budget to the
photodiode, then what the link does to the RF:

```pycon
>>> from ictdesign.network.wireless.rfof import link
>>> # 1.5 km of fiber with four splices
>>> k = link("dfb-1310", length_km=1.5, mhz=869.0, splices=4)
>>> # Light lost, light arriving, and the current it makes
>>> k.optical_loss_db, k.rx_optical_dbm, k.photocurrent_ma
(2.0, 1.0, 1.06)
>>> # With no amplifiers, the link loses a lot
>>> k.intrinsic_gain_db, k.intrinsic_noise_figure_db
(-27.96, 35.44)
>>> # Where the noise comes from
>>> k.noise_dbm_per_hz()
{'thermal': -173.97, 'shot': -173.7, 'rin': -168.49}

```

On its own the link loses 28 dB of RF and has a 35 dB noise figure: the laser's relative
intensity noise (RIN) is its largest noise, then the photodiode's shot noise. Each 1 dB more
of optical loss would cost 2 dB of RF gain, since the photocurrent, not the power, carries
the signal.

## Amplifiers on either side

An amplifier at the head-end sets the noise figure, as the first stage of any chain does,
and the remote's amplifier makes up the gain:

```pycon
>>> from ictdesign.network.wireless.rf import Stage
>>> # An amplifier before the laser
>>> head = Stage("Head-end amplifier", gain_db=25.0, noise_figure_db=3.0, iip3_dbm=15.0)
>>> # And one after the receiver
>>> remote = Stage("Remote amplifier", gain_db=35.0, noise_figure_db=5.0, iip3_dbm=10.0)
>>> k = link("dfb-1310", length_km=1.5, mhz=869.0, splices=4, input_stage=head, output_stage=remote)
>>> # The gain is now positive, and the noise is lower
>>> k.gain_db, k.noise_figure_db, k.iip3_dbm
(32.04, 12.39, -0.34)
>>> # The range between the noise and distortion
>>> k.sfdr_db(bandwidth_hz=25_000)
78.18

```

In a 25 kHz land mobile channel the link has 78 dB of spurious-free dynamic range: the
span from its noise floor to where third-order products rise out of it.

## How hard to drive the laser

Each carrier modulates the laser's light by its optical modulation index (OMI); the load's
RMS composite must stay under the clipping limit, 25 % by default. Four carriers at
−35 dBm into the link pass; at −25 dBm they clip:

```pycon
>>> # Four carriers at -35 dBm each
>>> m = k.modulation([-35.0] * 4)
>>> # How hard they drive the laser, and whether it clips
>>> m.per_carrier[0], m.rms_fraction, m.clips
(0.15, 0.21, False)
>>> from ictdesign.network.wireless.rfof import check
>>> # 10 dB more is too much
>>> print(check(k, carriers_dbm=[-25.0] * 4)[0].message)
The carriers drive the laser to an RMS OMI of 67%, over 25%: lower the RF input.

```

## How far the fiber can go

`max_length_km` finds the longest fiber that meets each requirement, and names the one that
binds first. With the noise figure held to 20 dB:

```pycon
>>> # How long can the fiber be?
>>> k.max_length_km(max_noise_figure_db=20.0)
LengthLimit(length_km=15.56, reason='noise')
>>> # The same with a better laser
>>> link(
...     "mzm-1550", length_km=1.5, mhz=869.0, splices=4, input_stage=head, output_stage=remote
... ).max_length_km(max_noise_figure_db=20.0)
LengthLimit(length_km=36.91, reason='noise')

```

The DFB link could reach 15.6 km before its noise figure passes 20 dB; an externally
modulated link, with more launch power and less RIN, 36.9 km. A directly modulated laser at
1550 nm is chirped, so there dispersion sets the length as well (about 18 km of G.652 fiber
for the `dfb-1550` class).

## In the DAS tree

`as_amp` makes the whole link, amplifiers and all, the two-port of a
[DAS tree](../reference/network/wireless/das.md). The remote feeds two ceiling antennas
through a splitter:

```pycon
>>> from ictdesign.network.wireless.das import Source, Tree, check as das_check, downlink, parse
>>> # The antennas at the far end, as text
>>> garage = parse(
...     "Remote 0dBm/1 > coax:1/2:20 > split:2(coax:1/2:20 > ant:ceiling-omni:A1 | "
...     "coax:1/2:30 > ant:ceiling-omni:A2)"
... ).root
>>> # Put the fiber link in front of them, as one amplifier
>>> tree = Tree(Source("Head-end", -29.0, 4), k.as_amp(garage))
>>> print(tree)
Head-end -29dBm/4 > amp:32.04:12.39:-:-0.34 > coax:1/2:20 > split:2(coax:1/2:20 > ant:ceiling-omni:A1 | coax:1/2:30 > ant:ceiling-omni:A2)
>>> # What each antenna sends out
>>> [(a.name, a.eirp_per_channel_dbm) for a in downlink(tree, mhz=869.0).antennas]
[('A1', -5.83), ('A2', -6.49)]
>>> # An empty list: no problems
>>> das_check(tree, downlink_mhz=869.0)
[]

```

[`schematic.rf.block_diagram`](../reference/schematic/rf.md) draws the amplifier at position
`1` as the RF over fiber link it is, with its electrical to optical end, the fiber and the
optical to electrical end:

```pycon
>>> from ictdesign.schematic.rf import block_diagram
>>> # Draw it, with the fiber link marked
>>> diagram = block_diagram(tree, mhz=869.0, optical=("1",))
>>> diagram.title
'Head-end: DAS block diagram at 869 MHz'

```

<!-- output: diagram as rfof-block-diagram.svg -->
![The DAS block diagram: the head-end at −29 dBm with four carriers, an E/O converter, the fiber, the O/E end with 32.04 dB of gain and a 12.39 dB noise figure, a 1/2 in coax run to a 2-way splitter, and antennas A1 and A2 at −5.83 and −6.49 dBm EIRP per channel](images/rfof-block-diagram.svg)

## The level diagram

`level_chart` follows one carrier and the noise floor in its channel from the RF input to
the RF output, with the mean optical power across the fiber:

```pycon
>>> from ictdesign.network.wireless.rfof import level_chart
>>> # Plot the levels along the link
>>> chart = level_chart(k, carrier_dbm=-35.0, bandwidth_hz=25_000)
>>> # The signal and the noise at the end
>>> [s.values[-1] for s in chart.series[:2]]
[-2.96, -85.57]

```

<!-- output: chart as rfof-level-diagram.svg -->
![A level diagram from the RF input through the head-end amplifier, the laser and photodiode, to the remote amplifier: the carrier rises from −35 dBm to about −3 dBm, the noise floor in 25 kHz from −130 dBm to about −86 dBm, and the optical power falls from 3 dBm at the laser to 1 dBm at the photodiode](images/rfof-level-diagram.svg)

The carrier leaves the remote 82.6 dB above the noise in its channel.

## The uplink

On the uplink every remote's noise arrives at the head-end together. Six remotes combined
raise the noise floor by:

```pycon
>>> from ictdesign.network.wireless.rfof import noise_rise_db
>>> # Noise added when six remotes share one receiver
>>> noise_rise_db(6)
7.78

```

So the uplink's head-end sees a noise floor 7.8 dB higher than one remote alone gives, and a
weak portable must be that much stronger to be heard.

## Learn more

- [Design a public safety DAS on one floor](public-safety-das.md): the passive tree, coverage
  and grading this link feeds.
- [Work an indoor RF link budget](rf-link-budget.md): the decibel arithmetic used here.
- [`network.wireless.rfof`](../reference/network/wireless/rfof.md): every class and check.
