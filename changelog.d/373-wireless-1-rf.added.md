Wireless and DAS, step 1 (#373): a new `network.wireless` package (wireless, like wireline, is
a network). `network.wireless.rf` has the RF arithmetic every later step uses: dBm and
milliwatts, power sums, per-channel and composite power, dBmV at 50 or 75 Ω, dBi and dBd, EIRP
and ERP, kTB thermal noise and noise floors, noise temperature, a `cascade()` of `Stage`s (an
amplifier, a passive loss, or an RF over fiber link as one stage) giving gain, noise figure by
Friis's formula, input and output third-order intercepts and SFDR, SINR, and field strength in
dBµV/m. `network.wireless.bands` reads `data/rf_bands.toml`: VHF, UHF, T-band, 700 and 800 MHz
public safety, FirstNet band 14, common LTE and NR bands, CBRS and Wi-Fi, each with its edges
and the FCC part or 3GPP table that defines it; rows from public summaries are marked
`needs_validation`. A band's `segments` mark its gaps and the parts under their own rules: the
U-NII sub-bands (with DFS and 6 GHz standard power flagged), the NPSPAC and ESMR parts of 800
MHz, and the US C-band and 3.45 GHz parts of n77.
