Fault managed power (#324, step 6): `power.fmp` and `data/fmp.toml`, for NEC Class 4
(Article 726, UL 1400-1 and -2) with VoltServer's PCX500E-AC transmitter and RX54-300,
RX54-2K and RXDC-336-2K4-01 receivers. `link` checks a run from a transmitter to a
receiver: 450 V peak, the cable type (CL4P, CL4R, CL4) for the space, conductors from 24 to
6 AWG, the FMP-XXA rating on 18 to 24 AWG cable, other power circuits in the same cable or
raceway, one maker's equipment, dwelling units (kept out by NEC 2023, let in by the 2026
drafts), and the current and power a pair delivers with the receiver above its lowest
voltage. `transmitter_check` adds links up against the transmitter's channels and its power
with the spare module out. `planning.graphs.fmp_graph` gives the system's paths, and
`schematic.models.from_fmp` draws its one-line.
