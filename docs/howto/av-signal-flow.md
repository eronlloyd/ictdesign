---
index: 395
group: "A/V"
summary: "ports by signal, links checked for direction, transport and length, and labels for both cable ends."
---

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
>>> # Each device lists its ports: a name, the signal, and in or out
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
>>> # Each link: from, to, the kind of cable and its length in meters
>>> g = SignalGraph(
...     (laptop, tx, sw, display, dsp),
...     (
...         Link("LT-1", "HDMI", "TX-1", "HDMI IN", "hdmi-passive", 2),
...         Link("TX-1", "HDBT OUT", "SW-1", "HDBT IN 1", "hdbaset", 35),
...         Link("SW-1", "HDMI OUT 1", "DISP-1", "HDMI 1", "hdmi-passive", 12),
...         Link("SW-1", "AUDIO OUT", "DSP-1", "IN 1", "line-audio", 1),
...     ),
... )
>>> # A passive HDMI cable is too short for 12 m
>>> for p in check(g):
...     print(p)
error (too-long): C-003 SW-1 HDMI OUT 1 to DISP-1 HDMI 1: 12 m of HDMI cable, passive, past the 5 m it plans on. Use a longer-reach transport, such as HDMI active optical cable.

```

The rack is 12 m from the display, past what a passive HDMI cable plans on. An active optical
cable reaches, and then the laptop's picture gets to the display and its audio to the DSP:

```pycon
>>> from ictdesign.av.signal import reaches
>>> # Use an active optical one instead
>>> g = g.relink(2, transport="hdmi-aoc")
>>> check(g)
[]
>>> # Everything the laptop's signal gets to
>>> reaches(g, "LT-1")
['TX-1', 'SW-1', 'DISP-1', 'DSP-1']

```

`check` also finds a link between ports of different signals, a link that runs into an output,
a transport for another signal, an input fed twice and a device nothing connects to.

## The signal flow diagram

[`schematic.models.from_av_signal`](../reference/schematic/models.md) draws the graph in the
A/V symbols of [`schematic.av`](../reference/schematic/av.md): sources at the left, one column
per step along each chain, every link drawn by its signal and labeled with its cable number
and length. Add the room's microphone, amplifier and loudspeaker, and leave the loudspeaker
unconnected: the diagram numbers the problem where it is and lists it below.

```pycon
>>> from ictdesign.schematic.models import from_av_signal
>>> # Add a microphone, an amplifier and a speaker
>>> mic = Device("MIC-1", "microphone", (Port("OUT", "mic-audio", "out"),))
>>> dsp = Device(
...     "DSP-1",
...     "dsp",
...     (
...         Port("IN 1", "line-audio", "in"),
...         Port("MIC 1", "mic-audio", "in"),
...         Port("OUT 1", "line-audio", "out"),
...     ),
... )
>>> amp = Device(
...     "AMP-1", "amplifier", (Port("IN 1", "line-audio", "in"), Port("OUT 1", "speaker", "out"))
... )
>>> spk = Device("SPK-1", "speaker", (Port("IN", "speaker", "in"),))
>>> room = SignalGraph(
...     (laptop, tx, sw, display, dsp, mic, amp, spk),
...     g.links
...     + (
...         Link("MIC-1", "OUT", "DSP-1", "MIC 1", "mic-audio", 18),
...         Link("DSP-1", "OUT 1", "AMP-1", "IN 1", "line-audio", 1),
...     ),
... )
>>> # One finding: the speaker has no link yet
>>> [p.kind for p in check(room)]
['unconnected']
>>> d = from_av_signal(room, title="Conference 2.104: signal flow")

```

<!-- output: d as av-signal-flow.svg -->
![The signal flow of Conference 2.104: LT-1 to TX-1 over HDMI, TX-1 to SW-1 over HDBaseT, SW-1 to DISP-1 over HDMI and to DSP-1 over line-level audio, MIC-1 to DSP-1 dashed red for microphone-level audio and DSP-1 to AMP-1; SPK-1 stands alone with a red (1) and the note that no link reaches it, and a legend lists each device type and signal](images/av-signal-flow.svg)

## Cable labels

Each cable gets one number, marked at both ends with the near device and port first and then
the far one, after the practice ANSI/AVIXA F501.01 describes. A link with no `name` is numbered
in order:

```pycon
>>> from ictdesign.av.signal import labels
>>> # A label for each end of each cable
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
- [`schematic.av`](../reference/schematic/av.md) for the A/V symbols and the signal colors.
- The reference sheet
  [*A/V signal transports and their reach*](../resources/reference-sheets.md#av-signal-transports-and-their-reach),
  every transport's longest run on one page.
- The [A/V topic page](../topics/av.md) for the rest of the package.
