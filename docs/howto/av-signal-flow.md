# Check an A/V system's signal flow and label its cables

[`av.signal`](../reference/av/signal.md) holds an A/V system as devices with ports and the
links between them. It checks each link's signals, direction and transport, and it writes the
label for each end of every cable. The transports and their longest runs are rows of
[`av_transport.toml`](../reference/data/av_transport.md). Every value is pending validation
(#411), so use the maker's figure for the parts you specify.

## Devices, ports and links

Each port carries one signal (`hdmi`, `hdbaset`, `line-audio`, `ethernet` and so on) and runs
`in`, `out` or `io`. A conference room sends a laptop's HDMI through a table transmitter over
HDBaseT to a switcher, which feeds the display and sends audio to the DSP:

```pycon
>>> from ictdesign.av.signal import Device, Link, Port, SignalGraph, check
>>> laptop = Device("LT-1", "source", (Port("HDMI", "hdmi", "out"),))
>>> tx = Device(
...     "TX-1", "transmitter", (Port("HDMI IN", "hdmi", "in"), Port("HDBT OUT", "hdbaset", "out"))
... )
>>> sw = Device(
...     "SW-1",
...     "switcher",
...     (
...         Port("HDBT IN 1", "hdbaset", "in"),
...         Port("HDMI OUT 1", "hdmi", "out"),
...         Port("AUDIO OUT", "line-audio", "out"),
...     ),
... )
>>> display = Device("DISP-1", "display", (Port("HDMI 1", "hdmi", "in"),))
>>> dsp = Device("DSP-1", "dsp", (Port("IN 1", "line-audio", "in"),))
>>> g = SignalGraph(
...     (laptop, tx, sw, display, dsp),
...     (
...         Link("LT-1", "HDMI", "TX-1", "HDMI IN", "hdmi-passive", 2),
...         Link("TX-1", "HDBT OUT", "SW-1", "HDBT IN 1", "hdbaset", 35),
...         Link("SW-1", "HDMI OUT 1", "DISP-1", "HDMI 1", "hdmi-passive", 12),
...         Link("SW-1", "AUDIO OUT", "DSP-1", "IN 1", "line-audio", 1),
...     ),
... )
>>> for p in check(g):
...     print(p)
error (too-long): C-003 SW-1 HDMI OUT 1 to DISP-1 HDMI 1: 12 m of HDMI cable, passive, past the 5 m it plans on. Use a longer-reach transport, such as HDMI active optical cable.

```

The rack is 12 m from the display, past what a passive HDMI cable plans on. An active optical
cable reaches, and then the laptop's picture gets to the display and its audio to the DSP:

```pycon
>>> from ictdesign.av.signal import reaches
>>> g = g.relink(2, transport="hdmi-aoc")
>>> check(g)
[]
>>> reaches(g, "LT-1")
['TX-1', 'SW-1', 'DISP-1', 'DSP-1']

```

`check` also finds a link between ports of different signals, a link that runs into an output,
a transport for another signal, an input fed twice and a device nothing connects to.

## Cable labels

Each cable gets one number, marked at both ends with the near device and port first and then
the far one, after the practice ANSI/AVIXA F501.01 describes. A link with no `name` is numbered
in order:

```pycon
>>> from ictdesign.av.signal import labels
>>> for c in labels(g):
...     print(f"{c.source_end:36} {c.destination_end}")
C-001 LT-1 HDMI > TX-1 HDMI IN       C-001 TX-1 HDMI IN < LT-1 HDMI
C-002 TX-1 HDBT OUT > SW-1 HDBT IN 1 C-002 SW-1 HDBT IN 1 < TX-1 HDBT OUT
C-003 SW-1 HDMI OUT 1 > DISP-1 HDMI 1 C-003 DISP-1 HDMI 1 < SW-1 HDMI OUT 1
C-004 SW-1 AUDIO OUT > DSP-1 IN 1    C-004 DSP-1 IN 1 < SW-1 AUDIO OUT

```

## Learn more

- [`av.signal`](../reference/av/signal.md) in the API reference, and the transports in
  [`av_transport.toml`](../reference/data/av_transport.md).
- The reference sheet
  [*A/V signal transports and their reach*](../resources/index.md#av-signal-transports-and-their-reach),
  every transport's longest run on one page.
- The [A/V topic page](../topics/av.md) for the rest of the package.
