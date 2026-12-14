Wireless and DAS, step 7b (#373): DAS checks from the design review. `das.intermod()` finds the
third-order PIM products of the downlink carriers, given as centers or (center, bandwidth), whose
span (2·B1 + B2) lands in a carried uplink band, and power-sums them per frequency at the BDA
against its noise floor less a 6 dB margin (`IM3_MARGIN_DB`). Sources are rated splitters, couplers
and pads, antennas with a `pim_dbc` (`ant:type:name:offset:pim` in the text form) and, given
`connector_pim_dbc`, both connectors of every cable, each from its own tones at f1 and f2.
`das.tolerance_spread_db()` gives the most the antenna spread can reach within the couplers'
tolerance, or with `rss=True` the root-sum-square figure; `Balance` carries both (`worst_spread_db`,
`rss_spread_db`), and `check()` warns when the worst case passes the target. An antenna takes an
`offset_db` (`ant:type:name:offset`) to sit above or below the others on purpose, as a stairwell or
elevator antenna may.
