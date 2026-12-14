Splitter losses come from one cited source (#374, step 2; part of #127): `data/components.toml`
now holds the ITU-T G.671 (11/2025) clause 6.6 limits for PON splitters, 1 or 2 inputs to 2 to
64 outputs, with the minimum and maximum insertion loss per path for normal and extended reach
in wavelength ranges WR1 (to 1625 nm) and WR2 (to 1660 nm), uniformity, PDL, reflectance
(-55 dB) and directivity (55 dB). `optical.components.pon_splitter()` reads them.
`optical.budget.SPLITTERS`, which had uncited planning values, is now the clause 6.6 WR1
normal-reach maximum and gains the 2xN splits (a 1:8 is 10.6 dB, was 10.7; a 1:32 17.5 dB, was
17.4). `network.pon.ont_losses()` takes each splitter's limit at the wavelength it budgets, for
the node's `reach`, and a `2:n` split; a tap or an unbalanced splitter, whose losses G.671
leaves for further study, takes its data sheet's `insertion_loss_db`. The new calls take their options by keyword: `pon_splitter(outputs, *, inputs=1)`,
`PonSplitter.il_db(wavelength_nm, *, reach="normal")` and `uniformity_db()` likewise.
