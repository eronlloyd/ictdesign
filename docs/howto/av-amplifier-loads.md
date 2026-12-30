---
index: 394
group: "A/V"
summary: "taps on 25, 70.7 and 100 V lines, low-impedance zones, headroom, line loss and the zone schedule."
---

# Load a constant-voltage amplifier

[`av.loads`](../reference/av/loads.md) works out what each zone of loudspeakers puts on its
amplifier channel. That is the taps on a 25, 70.7 or 100 V line, or the impedance of
loudspeakers wired straight to a low-impedance channel. It also works out what the zone's
cable loses, checks the zones against their amplifiers, and sets them out on a zone schedule.
The lines and design rules are rows of
[`av_amplifiers.toml`](../reference/data/av_amplifiers.md), and cable resistance comes from
[`power.conductors`](../reference/power/conductors.md). Every value is pending validation
(#411).

## Zones on an amplifier

A four-channel amplifier rated 120 W a channel drives three zones. The lobby has sixteen
ceiling loudspeakers tapped at 4 W, the hall fourteen at 8 W on a long run of 18 AWG, and the
stage three 8 ohm loudspeakers wired in parallel to a low-impedance channel:

```pycon
>>> from ictdesign.av.loads import Amplifier, Load, Zone, check
>>> # One amplifier with four channels of 120 W
>>> amp = Amplifier("AMP-1", power_w=120, channels=4, min_impedance_ohm=4)
>>> # 16 speakers tapped at 4 W on a 70 V line
>>> lobby = Zone(
...     "Z1 Lobby",
...     [Load(f"L{k}", tap_w=4) for k in range(1, 17)],
...     amplifier="AMP-1",
...     channel=1,
...     cable="16 AWG Cu",
...     length_m=80,
... )
>>> hall = Zone(
...     "Z2 Hall",
...     [Load(f"H{k}", tap_w=8) for k in range(1, 15)],
...     amplifier="AMP-1",
...     channel=2,
...     cable="18 AWG Cu",
...     length_m=120,
... )
>>> # Low-impedance speakers wire straight to the channel, with no taps
>>> stage = Zone(
...     "Z3 Stage",
...     [Load(f"M{k}", impedance_ohm=8) for k in range(1, 4)],
...     line="low-z",
...     amplifier="AMP-1",
...     channel=3,
...     cable="14 AWG Cu",
...     length_m=20,
... )
>>> # What is wrong, zone by zone
>>> for p in check([lobby, hall, stage], [amp]):
...     print(p)
warning (amp-headroom): Z2 Hall: 112 W of taps is 93% of AMP-1 channel 2's 120 W, over the 80% that leaves headroom.
warning (line-loss): Z2 Hall: its cable loses 0.93 dB over 120 m, over the 0.5 dB the design allows. Use a larger conductor.
error (low-z-load): Z3 Stage: 3 loudspeakers in parallel are 2.7 ohm, under the 4 ohm AMP-1 channel 3 drives.
warning (line-loss): Z3 Stage: its cable loses 1.02 dB over 20 m, over the 0.5 dB the design allows. Use a larger conductor.

```

The lobby is fine. Its 64 W of taps leave headroom on the channel, and 80 m of 16 AWG loses
little. The hall's taps add up to 93 % of the channel, and its thin cable loses nearly 1 dB.
Three 8 ohm loudspeakers in parallel come to 2.7 ohm, under what the channel drives.

## Fix them

Tapping the hall at 4 W and pulling 14 AWG fixes both of its warnings. Taking one loudspeaker
off the stage zone brings it to 4 ohm, and 12 AWG keeps its short run under 0.5 dB:

```pycon
>>> # Lower taps and thicker cable for the hall
>>> hall = Zone(
...     "Z2 Hall",
...     [Load(f"H{k}", tap_w=4) for k in range(1, 15)],
...     amplifier="AMP-1",
...     channel=2,
...     cable="14 AWG Cu",
...     length_m=120,
... )
>>> # One speaker fewer on the stage
>>> stage = Zone(
...     "Z3 Stage",
...     [Load("M1", impedance_ohm=8), Load("M2", impedance_ohm=8)],
...     line="low-z",
...     amplifier="AMP-1",
...     channel=3,
...     cable="12 AWG Cu",
...     length_m=20,
... )
>>> # An empty list: every zone works
>>> check([lobby, hall, stage], [amp])
[]

```

A low-impedance zone loses far more in its cable than a constant-voltage one of the same
length, because a few ohms of loudspeaker sit beside the cable's own resistance. That is why
long runs go on a 70.7 or 100 V line.

## The zone schedule

`zone_schedule` gives the zones as a [`draw.sheets.Table`](../reference/draw/sheets.md):

```pycon
>>> from ictdesign.av.loads import zone_schedule
>>> from ictdesign.draw import Drawing
>>> # The same zones as a table on a sheet
>>> table = zone_schedule([lobby, hall, stage], [amp])
>>> d = Drawing(title="Zone schedule").add(*table.draw(0, 0)).fit(4)

```

<!-- output: d as av-zone-schedule.svg -->
![A loudspeaker zone schedule: Z1 Lobby on AMP-1 channel 1, a 70.7 V line, 16 loudspeakers, 64 W of a 120 W channel (53 %), 16 AWG Cu over 80 m losing 0.23 dB; Z2 Hall on channel 2, 14 loudspeakers, 56 W (47 %), 14 AWG over 120 m losing 0.19 dB; Z3 Stage on channel 3, low impedance, 2 loudspeakers at 4 ohm, 12 AWG over 20 m losing 0.44 dB](images/av-zone-schedule.svg)

Cable sizes and the circuit class of a loudspeaker line follow NFPA 70 (NEC) Article 640 and
the amplifier's listing. The reference sheet
[*70 V and 100 V speaker lines*](../resources/reference-sheets.md#70-v-and-100-v-speaker-lines) tabulates
tap impedances, the longest run on each cable and channel loading, and the
[A/V topic guide](../topics/av.md) shows where loads fit with the rest of the room.
