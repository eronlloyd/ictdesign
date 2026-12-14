Wireless and DAS, step 7 (#373): `network.wireless.erces`. Emergency responder communication
enhancement system (ERCES, formerly emergency responder radio coverage system, ERRCS) profiles in
`data/erces.toml` for IFC 2021 section 510 and NFPA 1225 (2022) chapter 18 (coverage shares, signal
strength, DAQ, standby hours, isolation margin, enclosures, pathway survivability, supervised
conditions, the acceptance test grid), cited by section, marked `needs_validation` and overridable
per AHJ. `acceptance_grid()` lays the code's test grid (20 areas, 40 on retest, NFPA's size limits
and sectors) on a floor; `grade()` grades each area from a predicted coverage (signal strength, with
a fade margin, and uplink C/N at the BDA) or from measured dBm and DAQ, and applies the pass rule
(one failure, or two that don't touch on a retest); `shares()` checks the floor and critical-area
shares; `check()` reviews the installation, including uplink overload from a portable at full power
near an antenna; grading the uplink needs the radio system's C/N for DAQ 3.0 (TSB-88), which the
library never assumes. `geometry.plan` gains `clip_to_box()` and `area_and_centroid()`.
