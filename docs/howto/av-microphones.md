---
index: 396
group: "A/V"
summary: "pickup zones over the seats, the seats no microphone reaches, and potential against needed acoustic gain."
---

# Place microphones and check for feedback

[`av.microphones`](../reference/av/microphones.md) works out which seats each microphone picks
up and finds the seats no microphone reaches. It also checks whether a sound reinforcement
system has the gain it needs before feedback. The microphone classes and the stability margin
are rows of [`av_microphones.toml`](../reference/data/av_microphones.md), and every value is
pending validation (#411). Use the maker's published coverage for a real design.

## Microphone zones over the seats

A ceiling array picks up a cone, and at a seated talker's mouth the cone is a circle. One
array over the middle of a 14-seat conference room misses the far end of the table:

```pycon
>>> from ictdesign.av.microphones import PlacedMic, check, mic_plan, microphone
>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> # One microphone over the middle of the table
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14)
>>> seats = arrange(room)
>>> one = [PlacedMic("CM-1", (3000, 4000), microphone("ceiling-array"))]
>>> for p in check(room, one, seats):
...     print(p)
error (mic-coverage): Conference 2.104: 3 seats (L6, R6, E1) outside every microphone zone. Add a microphone or move one closer.
>>> d = mic_plan(room, one, seats)

```

<!-- output: d as av-mics-one.svg -->
![Conference 2.104 in plan with one ceiling array CM-1 over the middle of the table: its dashed pickup circle covers seats L1 to L5 and R1 to R5 in blue, and L6, R6 and the end seat E1 are orange, outside every zone; the caption reads 3 of 13 seats outside every zone](images/av-mics-one.svg)

Two arrays, one over each half of the table, pick up every seat:

```pycon
>>> # Two microphones, one over each half
>>> array = microphone("ceiling-array")
>>> two = [PlacedMic("CM-1", (3000, 3000), array), PlacedMic("CM-2", (3000, 5500), array)]
>>> check(room, two, seats)
[]
>>> d = mic_plan(room, two, seats)

```

<!-- output: d as av-mics-two.svg -->
![The same room with two ceiling arrays, CM-1 and CM-2, their pickup circles overlapping down the table, and every seat blue](images/av-mics-two.svg)

## Gain before feedback

A system can raise a talker's voice only so far before the loudspeakers feed back into the
microphone. The potential acoustic gain (PAG) comes from four distances. They are talker to
farthest listener (D0), microphone to nearest loudspeaker (D1), talker to nearest loudspeaker
(D2) and talker to microphone (Ds). PAG must reach the gain needed (NAG) to bring the talker
to the farthest listener as if they stood at the equivalent acoustic distance (EAD), keeping a
6 dB margin. For a lectern gooseneck 0.3 m from the talker:

```pycon
>>> from ictdesign.av.microphones import check_gain, nag_db, pag_db
>>> # The gain the room allows before it howls, and the gain it needs
>>> round(pag_db(d0_m=12, d1_m=4, d2_m=4.5, ds_m=0.3), 1), round(nag_db(d0_m=12, ead_m=2), 1)
(25.0, 15.6)
>>> # An empty list: there is enough gain
>>> check_gain("Lectern", d0_m=12, d1_m=4, d2_m=4.5, ds_m=0.3, ead_m=2)
[]

```

Each doubling of the talker's distance from the microphone costs 6 dB, and each doubling of
the open microphones costs 3 dB. A lavalier at 0.6 m with four open microphones falls short:

```pycon
>>> # Four open microphones and a talker farther away: too little is left
>>> for p in check_gain("Lectern", d0_m=12, d1_m=4, d2_m=4.5, ds_m=0.6, ead_m=2, nom=4):
...     print(p)
error (feedback): Lectern: 12.98 dB of potential acoustic gain with 4 open microphones, under the 15.56 dB needed. Move the microphone closer to the talker, the loudspeakers farther from the microphone, or open fewer microphones.

```

An automatic mixer keeps the number of open microphones low, and a closer microphone or
loudspeakers aimed away from it win back the rest. The
[A/V topic guide](../topics/av.md) shows where microphones fit with the rest of the room.
