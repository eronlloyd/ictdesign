# The `.sor` trace file format

An OTDR saves a trace as a `.sor` file: the settings of the shot, the events the instrument
found and the curve itself. This page describes the format as
[`optical.otdr`](../reference/optical/otdr.md) reads it: how a file is laid out, what each
part means, how each fact was learned and how sure it is. The field-by-field table the reader
walks is [`sor.toml`](../reference/data/sor.md); this page is the explanation that goes with
it, and the two are kept in step.

## Where the facts come from

The format is the one Telcordia SR-4731 defines. That document is not free to copy, so
nothing here comes from it, or from a summary of it. The layout was worked out in a clean
room ([contributing](../contributing.md)), from four kinds of input only:

| Input | License | Used for |
| --- | --- | --- |
| `sor-format` (otdrmaster/sor-format) | CC BY 4.0 | a prose description of each block |
| OpenSOD RFC 0001 and the OTDRFile reader (BaldrAI) | Apache-2.0 | a second description and a reader to compare with |
| The bytes of sample files | the files' own | checking every claim the descriptions make |
| What vendor programs show for a file | observation | checking the values a reader should give |

The sample files are eleven public ones (a training emulator, an OptixS instrument and nine
Wavetek MTS 5100 files, all from the OTDRFile test data) and 77 private field traces from
two instrument models, which are not in the repository. Only general findings from the
private files are recorded: no values or events from them.

The source, tests and issue threads of other `.sor` readers under licenses that don't fit
Apache-2.0 were never read.

## How sure each fact is

Every row of the table carries one of three levels, and so does every statement below:

confirmed
:   Two independent sources agree, and at least one of them is file bytes checked by a test
    that would fail if the row were wrong.

provisional
:   One source, or sources that agree where no file could tell them apart.

disputed
:   The sources disagree and the files seen so far can't settle it.

The two prose descriptions build on the same earlier public work, so their agreement alone
never confirms anything: bytes are required. `Trace.unconfirmed` lists the fields of a file
you read that are not confirmed, so a report can say which values to trust less.

## The shape of a file

A file is a sequence of blocks. The first is a directory, the Map, which names every other
block with its revision and size in the order they follow. All numbers are little-endian, and
strings end with a zero byte. Nothing has a fixed offset: each field starts where the one
before it ended, which is why a reader has to know every field of a block to read any of it.

Here is a file to look at, made by the library so that this page runs as written:

```pycon
>>> import struct
>>> from ictdesign.optical import otdr
>>> # A made-up trace with one splice and one connector, as the bytes of a file
>>> splice, connector = otdr.SyntheticEvent(400.0, 0.2), otdr.SyntheticEvent(700.0, 0.3, -50.0)
>>> data = otdr.write(otdr.synthesize([splice, connector], 1000.0, seed=1))
>>> len(data), data[:4]
(10488, b'Map\x00')
```

The Map starts with its own name, then its revision (200 means version 2.00), its size in
bytes and the number of blocks, itself included. An entry for each other block follows:

```pycon
>>> # The file starts with a map: its version, its size and the number of blocks
>>> revision, map_size, count = struct.unpack_from("<HIH", data, 4)
>>> revision, map_size, count
(200, 102, 7)
>>> at, blocks = 12, []
>>> # Each entry: a name that ends in a zero byte, then a version and a size
>>> for _ in range(count - 1):
...     end = data.index(b"\0", at)
...     blocks.append((data[at:end].decode(), *struct.unpack_from("<HI", data, end + 1)))
...     at = end + 7
>>> blocks
[('GenParams', 200, 48), ('SupParams', 200, 50), ('FxdParams', 200, 92), ('KeyEvents', 200, 166), ('DataPts', 200, 10022), ('Cksum', 200, 8)]
>>> # The map and the blocks fill the whole file
>>> map_size + sum(size for _, _, size in blocks) == len(data)
True
```

That last line is the first check a reader makes: the Map's size and the sizes it lists add
up to the file (confirmed on all 88 sample files). The second is that reading a block's
fields in table order uses exactly the bytes the Map gives it.

Two versions exist. In version 2 the file opens with the text `Map`, and every block starts
with its own name again. Version 1 is described as having neither, with the Map's revision
as the file's first two bytes. No version 1 file has been seen, so everything about version 1
is provisional.

| Block | Holds | Required |
| --- | --- | --- |
| `Map` | the directory | yes |
| `GenParams` | what was tested: cable and fiber names, locations, wavelength, operator, comment | yes |
| `SupParams` | what tested it: maker, model, serial numbers, software | yes |
| `FxdParams` | how it was shot: time, wavelength, pulse, sample spacing, group index, thresholds | yes |
| `KeyEvents` | the events the instrument found, and the totals | yes |
| `DataPts` | the curve | yes |
| `LnkParams` | landmarks along the route (never seen with content) | no |
| `Cksum` | a checksum | no |
| anything else | a maker's own block | no |

`otdr.read()` gives the directory as `Trace.raw`, the single values of each block as
`Trace.fields` and the repeated ones (events, sample groups) as `Trace.records`, all in the
table's names and units, beside the attributes most work needs.

## Time, not distance

Positions in a file are times, not distances: the one-way travel time of light to the place,
in units of 100 ps. A distance is that time multiplied by the speed of light in the fiber,
which the file gives as a group index:

```pycon
>>> # The same bytes, read by the library
>>> trace = otdr.read(data)
>>> trace.group_index
1.4682
>>> # The first event, and its distance worked out from its time
>>> first = trace.records["KeyEvents"][0]
>>> first["time"]  # ps
1959000.0
>>> round(299_792_458 * first["time"] * 1e-12 / trace.group_index, 2)
400.01
>>> round(trace.events[0].position_m, 2)
400.01
```

The times are one-way already, so there is no division by two (confirmed: the last sample's
position then matches the stated range in every file, and the events sit on the steps of the
curve). This is why two programs can show the same file at different lengths: each applies
its own group index if you let it. The library uses the file's.

The spacing between samples is a time too, in a finer unit. The description gives it as the
time for 10,000 samples in 100 ps units, which comes to 10⁻¹⁴ s a count:

```pycon
>>> # The spacing between samples, in time and then in meters
>>> fixed = trace.fields["FxdParams"]
>>> fixed["sample_spacings"]  # ps, already scaled by the reader
(1224.35,)
>>> round(299_792_458 * fixed["sample_spacings"][0] * 1e-12 / trace.group_index, 4)
0.25
>>> round(trace.sample_spacing_m, 4)
0.25
```

Confirmed two ways on real files: samples times spacing equals the acquisition range the file
states, and the pulse length that the curve's own rise and fall shows on long-pulse shots
equals the pulse width times this speed, halved because a pulse is seen coming and going.

Where the first sample sits is less sure. The file has an acquisition offset, the time from
the front panel to the first sample, and the natural reading is that sample *i* is at the
offset plus *i* spacings. Only one sample file has a nonzero offset, of a few meters on a
pulse of a hundred, which can't test it. The reader leaves it out of `Trace.distances_m` and
the row stays provisional.

## The settings blocks

`GenParams` and `SupParams` are mostly strings in a fixed order, and their meanings were
confirmed by reading them: a string that says `OTDR Operator` is in the operator field. Three
points are worth knowing:

- The nominal wavelength in `GenParams` is whole nanometers; the actual one in `FxdParams` is
  in tenths.
- The user offset (the launch cord's length as a time) is zero in every sample, and the
  descriptions disagree on its type and scale: disputed. Version 2 adds the same offset as a
  distance, equally untested.
- The fiber type is a number that reads like an ITU-T recommendation (652 for G.652). It is
  kept as written.

`FxdParams` holds the numbers that turn the file into measurements:

| Field | Unit as stored | Sure? | Notes |
| --- | --- | --- | --- |
| date and time | seconds from 1970, UTC | confirmed | |
| distance units | two letters (`mt`, `km`, `ft`, `kf`, `mi`) | confirmed | for display only: positions are times |
| actual wavelength | 0.1 nm | confirmed | |
| pulse widths | ns, one per sample group | confirmed | one group in every file seen |
| sample spacings | 10⁻¹⁴ s, one per group | confirmed | |
| point counts | one per group | confirmed | |
| group index | 10⁻⁵ | confirmed | 146820 is 1.46820 |
| backscatter coefficient | −0.1 dB | confirmed | stored as a magnitude; one maker stores it signed |
| averages | count | confirmed | counts pulses, not always the setting on the screen |
| averaging time | 0.1 s | provisional | no file with a known averaging time |
| acquisition range | 100 ps | confirmed | equals points times spacing |
| front panel offset | 100 ps | provisional | zero wherever seen |
| noise floor and its scale | −0.001 dB | disputed | see below |
| power offset | 0.001 dB | provisional | |
| loss threshold | 0.001 dB | confirmed | the smallest step the instrument reports |
| reflectance threshold | −0.001 dB | confirmed | |
| end-of-fiber threshold | 0.001 dB | provisional | |
| trace type | two letters (`ST`, `RT`, `DT`, `RF`) | confirmed | only `ST`, standard, seen |
| window | four numbers | confirmed layout | the instrument's display window; not used |

The noise floor is the one field whose meaning is still open. It should say where the curve
stops being fiber and becomes receiver noise, which is exactly what an analysis wants. But in
the files seen, the value and its scale follow neither the noise the curve shows nor the pulse
width nor the averaging, whichever way they are combined. So the library never uses it:
`analyze()` measures the noise from the curve.

## The events

`KeyEvents` is a count, then one record for each event, then the totals:

| Field | Unit as stored | Sure? |
| --- | --- | --- |
| number | counts from 1 | confirmed |
| time | 100 ps, one way | confirmed |
| slope of the fiber leading to the event | 0.001 dB/km | confirmed |
| loss | 0.001 dB, negative for a gain | confirmed |
| reflectance | 0.001 dB, negative; 0 where there is none | confirmed |
| code | six characters | confirmed |
| loss technique | `2P` two-point, `LS` least squares, `OT` other | confirmed |
| five marker positions (version 2) | 100 ps | layout confirmed, meaning provisional |
| comment | string | confirmed |

The slope and loss were confirmed by measuring them again from the curve of the files that
store them: a least-squares line through the samples between two events has the next event's
slope, and the step between the lines either side of an event is its loss.

The code's first character says what kind of event it is: `0` doesn't reflect, `1` reflects,
`2` reflects enough to saturate the receiver (described, never seen). The second says where it
came from: `F` found by the instrument, `A` added by a person, `M` moved by one, `E` the end
of the fiber, `D` an end set by a person, `O` beyond the measured range. The last four are a
landmark number, `9999` for none. Makers write the letters in either case.

The five markers are where the instrument put its cursors to measure the event. From the
files that fill them: the first is where the straight-line fit of the fiber before the event
starts (about a pulse length past the previous event), the second is the event, the third and
fourth bound the fit after it, and the fifth is the reflection's peak. Two-point events fill
only the first two.

The totals are an end-to-end loss with the two positions it is measured between, and an
optical return loss with its own two. On one instrument model the two positions are the A and
B cursors the operator left on the screen, not the ends of the fiber, so a total from a file
is only as good as where those cursors were. `analyze()` computes its own from the curve.

A zero reflectance means *not stated*, not a perfect mirror, and the event table of
[`optical.otdr.draw`](../reference/optical/otdr/draw.md) leaves it blank.

## The curve

`DataPts` holds the number of samples, the number of groups (one in every file seen), and for
each group its sample count, a scale factor and the samples as unsigned 16-bit numbers. A
sample is a level below the instrument's reference, in thousandths of a dB times the scale
factor over 1000:

```pycon
>>> # The curve: stored numbers, and the levels they stand for
>>> points = trace.records["DataPts"][0]
>>> points["points"], points["scale_factor"]
(5001, 1000)
>>> trace.samples[200], trace.samples_db[200]
(26299, -26.299)
```

Bigger numbers are weaker light, so the curve falls as the numbers rise. Levels are relative:
the file doesn't say what power 0 dB is. The scale factor is confirmed by the slopes: with it,
the curve of a file whose scale factor isn't 1000 falls at the dB/km its own events state.

One instrument family stores levels *above* its reference by wrapping them round: a strong
reflection at the front panel reads as a number just under 65,536 beside neighbors of a few
hundred. Read as stored, the curve dives 65 dB and returns between two samples, which no fiber
does. The reader unwraps them for that family only, as a named quirk; `quirks=False` gives the
samples as stored. This is provisional: it rests on the curve being continuous, on two
families of files.

## The checksum

`Cksum` holds a 16-bit CRC. The algorithm is the common CRC-16/CCITT-FALSE (polynomial
0x1021, starting value 0xFFFF, nothing reflected). What it covers depends on the maker:

- the bytes of the file before the value (all 77 private files; also what the library writes);
- or the whole file with the value's own two bytes taken as zero (all nine Wavetek files,
  where the checksum is the last block, so the two rules differ only by two zero bytes).

The library's own files check with nothing but the standard library:

```pycon
>>> import binascii
>>> # The checksum covers everything before its own two bytes
>>> binascii.crc_hqx(data[:-2], 0xFFFF) == struct.unpack_from("<H", data, len(data) - 2)[0]
True
>>> trace.checksum_ok
True
```

`Trace.checksum_ok` is True when either rule fits, and None, not False, when neither does:
one sample stores zero, and one fits no polynomial, starting value or range tried, so a
mismatch can't yet be called damage. The algorithm is confirmed; the coverage is provisional
until that last maker's rule is found.

## Makers' own blocks

A maker can add blocks of its own, listed in the Map like any other. The reader keeps their
bytes (`Trace.raw`), says so in `Trace.warnings`, and needs nothing from them. Seen so far:

| Block | Seen in | What is known |
| --- | --- | --- |
| `WaveMTSParams`, `WavetekTwoMTS`, `WavetekThreeMTS`, `WavetekFour4MTS`, `JDSUEvenementsMTS`, `BlocOtdrPrivate`, `ViaviExtraInfoSignatureBlock` | Wavetek MTS 5100 | presence and size only |
| `VgDataTraceHead` | the training emulator | presence and size only |
| `IITEvents`, `EmbData` | OptixS, and both private models | a single zero after the name |
| `IITParams` | the same | a few fixed words that read like analysis thresholds, a count, and a list of that many words; the count grows with the averaging setting |

What is in `IITParams` is a low-confidence reading of bytes alone, with no description to
compare it with. `LnkParams`, the standard's own block for landmarks, appears only empty.

## What makers do differently

Files that follow the layout still differ in what they put in it. Each difference the reader
corrects is a named quirk in the table, applied only to that maker's files, reported in
`Trace.warnings`, and switched off with `quirks=False`:

| Quirk | Whose | What |
| --- | --- | --- |
| samples wrap | one long-haul family | levels above the reference stored modulo 65,536 |
| end not coded | the same | every event coded as added by a person, none as the end; the last one is taken as the end |
| positive reflectance | the training emulator | reflective events store a positive placeholder |
| signed backscatter | the same | the coefficient written signed, not as a magnitude |
| loss not stored | the same | every event loss is zero; reported as stored, not guessed |
| lowercase codes | the same | event codes in lowercase |
| empty build condition | Wavetek | two zero bytes where two letters belong |
| zero-size block | any | a block listed with size 0 has no bytes at all, not even its name |

All are provisional: each rests on one maker's files.

## What is still open

| Question | What would settle it |
| --- | --- |
| Version 1 layout | any version 1 file |
| Acquisition offset in sample positions | a file with a large offset and a sharp event at a known distance |
| User offset type and scale | a file shot with a launch cord entered on the instrument |
| Averaging time scale | a file whose averaging time is known |
| Noise floor | files from an instrument whose manual says what it writes there |
| Checksum coverage for the one maker that fits neither rule | more files from that maker |
| Saturated reflective events (`2`) | a file that has one |
| More than one sample group | a file that has two |
| `LnkParams` contents | a file with landmarks |

If you have a file that answers one of these and can share it, or what your instrument's
program shows for it, an [issue](https://github.com/eronlloyd/ictdesign/issues) is welcome.
