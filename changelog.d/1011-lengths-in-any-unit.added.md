`units.length_mm` and `units.length_m` read a length in any unit as people write it (`3' 6"`,
`3 ft 6 in`, `1 1/2 in`, `900 mm`), `units.read_length` keeps the unit it was written in, and
`units.length_text` writes one in feet and inches or mm. The cable, channel, cross-connect, PON and
pole hardware text formats read lengths with them, and a `"` right after a digit is an inch mark in
their lines, not a quote (#1011).
