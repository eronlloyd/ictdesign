Wireless and DAS, step 4 (#373): `network.wireless.das`. A passive DAS tree (a source, then coax,
fixed losses, pads, splitters, couplers and in-line two-ports out to named antennas) built from
elements or read from a one-line text form that reads like a riser diagram, and written back to it.
`downlink()` gives each antenna's composite, per-channel and EIRP levels and the input level at
every node; `uplink()` cascades each antenna's path ahead of the BDA's noise figure (Friis), with
IP3, adds the noise of amplified branches where they meet (noise funneling) and gives the noise
floor at each antenna port; `balance()` picks coupler values for the least EIRP spread; `check()`
reports parts outside their band or over their power rating, PIM, amplifier overdrive, coax past its
cutoff, antennas outside their band, low EIRP and spread. An `Amp` node is any two-port both ways
(gain, noise figure, IP3, maximum output), so a line amplifier or an RF over fiber link sits in the
tree.
