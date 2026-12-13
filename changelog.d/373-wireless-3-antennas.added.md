Wireless and DAS, step 3 (#373): `network.wireless.antennas`. Generic antenna types in
`data/antennas.toml` (ceiling omnis for DAS and for public safety from 136 MHz, wall panel,
65° sector, donor Yagi, half-wave dipole), each with its peak gain in dBi, band and a
pattern built from its beamwidths, downtilt and floor (the parabolic main lobe of 3GPP TR
38.901 and ITU-R F.1336). `gain_toward_dbi()` adds the two cuts toward any direction;
`gain_at_dbi()` takes a point's offset and the way the antenna faces, with mechanical tilt;
a wideband type gives its gain per band (`peak_gain_dbi(mhz)`), so the public safety omni
has less gain at VHF. `read_msi()` reads a maker's MSI (Planet) pattern file, gain in dBd by
default and kept in dBi, with the horizontal cut's direction a parameter, and `write_msi()`
writes one. Generic rows are marked `needs_validation`.
