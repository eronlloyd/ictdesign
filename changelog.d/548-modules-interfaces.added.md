`modules.interfaces`: an `Interface` declares where power (AC, 800 VDC, ±400 VDC), liquid
(ASHRAE water class, flow, pressure), air, network, structure, controls or life safety crosses a
module's boundary, with its ratings; an `out` interface supplies its module's roll-up. `Link`
joins copies, and `check_links` finds links that mismatch, overload either end or are missing
(#548, phase 4).
