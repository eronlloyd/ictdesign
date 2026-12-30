---
index: 393
group: "A/V"
summary: "absorption by octave band, Sabine and Eyring, targets by room type, background noise, a speech transmission index estimate and the acoustic summary table and sheet."
---

# Estimate reverberation time from finishes

[`av.acoustics`](../reference/av/acoustics.md) works out a room's reverberation time from its
finishes, in each octave band from 125 to 4000 Hz. It checks the result and the background
noise against the room type's targets, and estimates the speech transmission index. The
materials, the absorption a seated person adds and the targets are rows of
[`av_acoustics.toml`](../reference/data/av_acoustics.md). They are planning values, and every
one is pending validation (#411). For a real room, use the maker's tested coefficients.

This is an estimate for planning. It leaves out air absorption, the room's shape and where the
absorption sits. For halls and critical rooms, use a dedicated acoustic modeling tool.

## A room's finishes

A room's surfaces come from [`av.rooms`](../reference/av/rooms.md): the floor, the ceiling,
each wall less its openings, and each opening. `finishes` names the material of each, by
surface name (`"wall 2"`) or by kind (`"walls"`, `"door"`). This training room has a vinyl
floor, a gypsum ceiling, gypsum walls with glass along the east wall, and a wood door:

```pycon
>>> from ictdesign.av.acoustics import check, mid_rt60_s, rt60_s
>>> from ictdesign.av.rooms import Opening, Room
>>> from ictdesign.spaces.floor import rect
>>> # A finish for each surface; "wall 2" overrides the other walls
>>> finishes = {
...     "floor": "vinyl-tile",
...     "ceiling": "gypsum-ceiling",
...     "walls": "gypsum-board",
...     "wall 2": "glass",
...     "door": "wood-door",
... }
>>> room = Room(
...     "Training 1.20",
...     rect(0, 0, 9000, 12000),
...     ceiling_mm=3000,
...     type="training",
...     seats=30,
...     openings=(Opening(3, 915, 2135, name="Door"),),
...     finishes=finishes,
... )
>>> # Seconds for sound to die away, by frequency
>>> rt60_s(room)
(0.73, 1.63, 2.66, 3.35, 2.65, 2.43)
>>> # One number, for the speech range
>>> mid_rt60_s(room)
3.0

```

Every hard surface reflects, so the sound takes 3 s to die away at mid frequencies, five times
what a training room aims for. `check` says how much absorption to add:

```pycon
>>> for p in check(room):
...     print(p)  # doctest: +NORMALIZE_WHITESPACE
error (reverberation): Training 1.20: 3 s mid-frequency reverberation (Sabine), over the 0.6 s
a training room aims for. Add about 69.3 m² of absorption at 500 to 1000 Hz.

```

## Add absorption

An acoustic tile ceiling adds most of it, and the room comes in just under the target:

```pycon
>>> # Change the ceiling, and measure again
>>> room.finishes["ceiling"] = "acoustic-tile"
>>> rt60_s(room)
(0.55, 0.65, 0.62, 0.57, 0.53, 0.56)
>>> mid_rt60_s(room), check(room)
(0.59, [])

```

A full room is drier still: 30 seated people bring it to 0.51 s by Sabine's formula. Eyring's
formula, better suited to rooms with much absorption, gives a little less:

```pycon
>>> # People absorb sound too; two formulas give slightly different times
>>> mid_rt60_s(room, people=30), mid_rt60_s(room, people=30, method="eyring")
(0.51, 0.43)

```

## The acoustic summary

`rt60_table` sets the working out on one table: each surface with its material, area and
absorption in each band, the people, the totals, and the reverberation time by both formulas.
It is a [`draw.sheets.Table`](../reference/draw/sheets.md), ready for a sheet:

```pycon
>>> from ictdesign.av.acoustics import rt60_table
>>> from ictdesign.draw import Drawing
>>> table = rt60_table(room, people=30)
>>> d = Drawing(title="Acoustic summary").add(*table.draw(0, 0)).fit(4)

```

<!-- output: d as av-acoustic-summary.svg -->
![The acoustic summary of Training 1.20: one row per surface (floor, ceiling, walls 1 to 4, the door) with its material, area and absorption at 125 to 4000 Hz, a row for 30 seated people, the total absorption, and the reverberation time by Sabine and by Eyring in each band](images/av-acoustic-summary.svg)

## Noise and intelligibility

Background noise is given as an NC rating, from a mechanical engineer's prediction or a
measurement. `check` compares it with the room type's target:

```pycon
>>> # Add the noise of the room's air system
>>> for p in check(room, people=30, nc_value=35):
...     print(p)
error (background-noise): Training 1.20: background noise NC 35, over the NC 30 a training room aims for.

```

`sti` estimates the speech transmission index from the reverberation time in each band and the
speech level over the noise. With 15 dB of speech over the noise the room is good. With only
5 dB it falls to fair:

```pycon
>>> from ictdesign.av.acoustics import sti, sti_band
>>> # How clear speech is, then how clear over a noisy background
>>> full = rt60_s(room, people=30)
>>> sti(full), sti_band(sti(full))
(0.698, 'good')
>>> sti(full, snr_db=5), sti_band(sti(full, snr_db=5))
(0.547, 'fair')

```

The estimate follows the modulation transfer of a room's decay with noise, averaged over the
bands. It leaves out the band weights and masking corrections of IEC 60268-16, so measure the
room before relying on a value near a requirement. The reference sheet
[*Room acoustics at a glance*](../resources/reference-sheets.md#room-acoustics-at-a-glance) puts the room
type targets, the finishes' coefficients and the STI estimate on one page, and the
[A/V topic guide](../topics/av.md) shows how acoustics fits with the rest of the room.

## The acoustic summary sheet

`summary_sheet` puts the room's acoustics on one sheet for a design review: the reverberation
time in each band against the room type's target range, a results table that says whether each
check meets its target, and the working out from `rt60_table` below. Give it the background
noise and, from [`av.microphones`](../reference/av/microphones.md), the potential and needed
acoustic gain of the room's worst microphone, and it adds those results too:

```pycon
>>> from ictdesign.av.acoustics import summary_sheet
>>> from ictdesign.av.microphones import nag_db, pag_db
>>> # The gain the room allows, and the gain it needs
>>> gain = pag_db(d0_m=12, d1_m=4, d2_m=4.5, ds_m=0.3), nag_db(d0_m=12, ead_m=2)
>>> d = summary_sheet(room, people=30, nc_value=35, gain_db=gain)

```

<!-- output: d as av-acoustic-summary-sheet.svg -->
![The acoustic summary sheet of Training 1.20 with 30 seated: a chart of reverberation time from 125 to 4000 Hz by Sabine and Eyring between dashed target lines at 0.3 and 0.6 s; a results table where reverberation of 0.51 s meets the 0.3 to 0.6 s target, background noise of NC 35 is over the NC 30 target by 5, the speech transmission index is 0.70, good, and 25.0 dB of potential acoustic gain meets the 15.6 dB needed; and the absorption table by surface and band below](images/av-acoustic-summary-sheet.svg)
