# A/V rooms in ICT designs

Conference rooms, training rooms and lecture halls are where most people meet the ICT design:
the display on the wall, the panel by the door, the floor box under the table. The
[`av`](../reference/av/index.md) package, new in 0.6, treats an audiovisual room the way the
rest of the library treats a fiber link: a set of parts with positions and ratings, checked
against cited limits, and drawn from the same model. It is a top-level package,
`ictdesign.av`, beside [`security`](security.md), and the two share one model of a room's walls
and openings ([`spaces.walls`](../reference/spaces/walls.md)).

<figure markdown>
[![A training room in plan: a display on the north wall with its viewing area fanning out past the last row, three rows of tables with two chairs each, the door swinging in, and panels, a backbox and a floor box tagged](../howto/images/av-room-plan.svg){ width="400" }](../howto/av-room-drawings.md)
<figcaption markdown>A room plan from [*Draw an A/V room's plan, seating chart, elevation and schedule*](../howto/av-room-drawings.md).</figcaption>
</figure>

## What 0.6 covers

The package covers a room from its walls and seats to its handover: rooms, seating, displays,
sightlines and devices; loudspeakers, amplifier loads, acoustics and microphones; conference
cameras, room scheduling and verification; and the signal flow, rack and network of the system
behind them, with the drawings they appear in.

| The designer works out | The library |
| --- | --- |
| Rooms with their type, walls, openings, surfaces and finishes, their occupant load by the building code, and divisible rooms with their partition states | [`av.rooms`](../reference/av/rooms.md), from [`av_rooms.toml`](../reference/data/av_rooms.md) |
| Seats laid out in theater, classroom, boardroom, U-shape or cabaret rows, the clear width between rows, wheelchair spaces, companion seats and assistive listening receivers | [`av.seating`](../reference/av/seating.md), from [`av_seating.toml`](../reference/data/av_seating.md) |
| The image size for the farthest viewer by the DISCAS methods, viewing angles, mounting height, projector throw and image contrast | [`av.display`](../reference/av/display.md), from [`av_displays.toml`](../reference/data/av_displays.md) |
| Eye heights row by row, C-values over the heads in front, the risers a rake needs, rows whose view is blocked, and the rows in section | [`av.sightlines`](../reference/av/sightlines.md) |
| Scheduling and control panels, backboxes and floor boxes, where they go and their reach heights | [`av.devices`](../reference/av/devices.md), from [`av_devices.toml`](../reference/data/av_devices.md) |
| Ceiling loudspeakers spaced for coverage at ear height, the direct level each listener hears, how evenly a layout covers the room, and the coverage plot | [`av.audio`](../reference/av/audio.md), from [`av_speakers.toml`](../reference/data/av_speakers.md) |
| Absorption from the finishes and the people, reverberation time by Sabine and Eyring in each octave band, background noise against the room type's target, a speech transmission index estimate, and the acoustic summary | [`av.acoustics`](../reference/av/acoustics.md), from [`av_acoustics.toml`](../reference/data/av_acoustics.md) |
| Loudspeaker zones on constant-voltage and low-impedance amplifier channels, headroom, line loss and the zone schedule | [`av.loads`](../reference/av/loads.md), from [`av_amplifiers.toml`](../reference/data/av_amplifiers.md) |
| Microphone pickup zones over the seats, the seats no microphone reaches, and gain before feedback | [`av.microphones`](../reference/av/microphones.md), from [`av_microphones.toml`](../reference/data/av_microphones.md) |
| The seats each conference camera frames, windows in the picture, camera tilt and zoom close-ups | [`av.conferencing`](../reference/av/conferencing.md), from [`av_cameras.toml`](../reference/data/av_cameras.md) |
| Bookable rooms and bookings, free time, iCalendar, the scheduling panel beside the door, the door card and the utilization report | [`av.scheduling`](../reference/av/scheduling.md), from [`av_scheduling.toml`](../reference/data/av_scheduling.md) |
| A room's verification checklist in the D402.02 phases: design checks decided, on-site items to record | [`av.verify`](../reference/av/verify.md), from [`av_verify.toml`](../reference/data/av_verify.md) |
| Devices with ports by signal type, links checked for signal, direction, transport and length, and cable labels for both ends | [`av.signal`](../reference/av/signal.md), from [`av_transport.toml`](../reference/data/av_transport.md) |
| The head-end rack built from a signal graph, and the cable and device schedules | [`av.equipment`](../reference/av/equipment.md), from [`av_equipment.toml`](../reference/data/av_equipment.md) |
| The PoE an A/V system draws from each network switch, its IP subnets and the system as NetBox objects | [`av.network`](../reference/av/network.md) |
| The room plan with its viewing areas, the seating chart, the display wall's elevation and the room schedule | [`av.drawings`](../reference/av/drawings.md) |

Each check returns problems in the library's one `Problem` shape
([`av.problems`](../reference/av/problems.md)): a seat beyond the display's reach, a seat
outside its viewing area, a row that looks up too steeply or can't see over the heads in
front, a panel above the reach range. The floor boxes and backboxes are where the room's
horizontal cabling ends, so the same model hands the cabling its outlets.

<figure markdown>
[![A lecture hall in section: rows of seated heads rising on a rake toward a screen, each row's line of sight to the bottom of the image drawn, with its clearance over the head in front](../howto/images/section-lecture-hall.svg)](../howto/section-views.md#sightlines-from-a-seating-plan)
<figcaption markdown>Sightlines over a rake from [*Draw a section with lines of sight*](../howto/section-views.md).</figcaption>
</figure>

## Codes, standards and validation

Occupant load, clear widths between rows and the assembly provisions follow the 2021
International Building Code (IBC 2021), with ICC A117.1-2017 beside the 2010 ADA Standards for
Accessible Design for wheelchair spaces, assistive listening and reach ranges. Image size
follows ANSI/AVIXA V202.01 (DISCAS), and viewing angles and contrast ANSI/AVIXA V201.01. They
are cited by reference: the library says which standard a value rests on, in its own words,
and never reproduces its text.

**Every value from a standard or code is a planning value, pending validation.** Some IBC
provisions are cited by chapter only until their section numbers have been checked, and the
seat layouts, eye heights and C-values are design-practice defaults that no standard sets, each
row saying so in its `source`. Confirm a finding against the edition your jurisdiction has
adopted before it goes on a drawing for permit. The project's edition is IBC 2021; other
editions are not modeled yet.

## Where to start

- [Size a room's display from its farthest seat](../howto/av-display-size.md): a conference
  room's flat panel and a lecture hall's projected image, the projector's throw and contrast.
- [Draw an A/V room's plan, seating chart, elevation and schedule](../howto/av-room-drawings.md):
  the room's drawings, with its devices on the plan and the elevation.
- [Frame a conference room's cameras](../howto/av-conference-cameras.md): the seats each
  camera frames, and the windows and mounting heights that spoil the picture.
- [Schedule a bookable A/V room](../howto/av-room-scheduling.md): bookings checked,
  iCalendar, the panel beside the door and its door card.
- [Verify an A/V room against its design](../howto/av-verification.md): the D402.02
  checklist, design checks first.
- [Check an A/V system's signal flow and label its cables](../howto/av-signal-flow.md): ports,
  links, transport lengths and cable labels.
- [Draw an A/V system's riser, rack and schedules](../howto/av-racks-and-schedules.md): the
  riser, the head-end rack elevation and the cable and device schedules from one signal graph.
- [Put an A/V system on the network](../howto/av-network.md): PoE from the A/V switch,
  addresses for the IP planner and NetBox objects.
- [Draw a section with lines of sight](../howto/section-views.md): eye heights and C-values
  over a raked floor, drawn in section.
- Five reference sheets to print:
  [*Display size from viewing distance*](../resources/reference-sheets.md#display-size-from-viewing-distance-discas-at-a-glance),
  the farthest viewer of each flat panel by DISCAS,
  [*Seating layouts and accessible seating*](../resources/reference-sheets.md#seating-layouts-and-accessible-seating),
  row clearances and the wheelchair spaces and receivers each capacity needs,
  [*Room acoustics at a glance*](../resources/reference-sheets.md#room-acoustics-at-a-glance), the
  reverberation each room type aims for, the absorption of common finishes and the STI they give,
  [*70 V and 100 V speaker lines*](../resources/reference-sheets.md#70-v-and-100-v-speaker-lines), the
  impedance of each tap, the longest run on each cable and how many taps a channel takes, and
  [*A/V signal transports and their reach*](../resources/reference-sheets.md#av-signal-transports-and-their-reach),
  the longest run of each cable and extender, and how a cable is labeled at both ends.
- The [API reference](../reference/av/index.md), module by module.

## What's next

0.7 refines the package and brings it into the 2D and 3D models and the drawing set, with the
viewing areas on the shared visibility geometry the security package uses. The plan is on the
[roadmap](../roadmap.md) and in [#411](https://github.com/eronlloyd/ictdesign/issues/411).
