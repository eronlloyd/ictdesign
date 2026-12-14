Wireless and DAS, step 2 (#373): `network.wireless.passives`. `coax()` gives generic 50 Ω foam
coax by nominal size (3/8 to 1-5/8 in) and 1/4 and 3/8 in superflexible jumpers
(`data/rf_cables.toml`), with attenuation at any frequency from the coaxial line formulas
(conductor and dielectric loss), the dielectric diameter for 50 Ω, delay and the TE11 cutoff,
used up to 90 % of it; a maker's `[[coax]]` row of `copper_cables.toml` is found too.
`splitter()`, `coupler()` (tap and through loss) and `hybrid()` read generic low-PIM parts
from `data/rf_passives.toml` in four families (land mobile, public safety from VHF to 960 MHz
on one coax, DAS to 2700 MHz, wideband to 4000 MHz), couplers from 6 to 30 dB with their
tolerance, with `Attenuator` and `Load` for parts you rate yourself. `pim_dbm()` scales a PIM
rating to the design's tone power. `check()` reports a part used outside its band, fed more
composite power than its rating, or with PIM worse than required or unrated, and the load on a
hybrid used as a combiner, as `network.wireless.problems.Problem`s (the #128 shape). Every
generic row is marked `needs_validation`.
