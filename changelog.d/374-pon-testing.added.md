Testing an installed PON (#374, steps 17, 19 and 20): `network.pon.testing.otdr_events()` gives
the OTDR events to expect along one ONT's path from the ONT end or the OLT end at 1310, 1550
or 1625 nm, each splitter's step (from the OLT end its loss less the backscatter all its lit
outputs return together, about half for a balanced splitter), the branches the trace sums past
each splitter, and events read as one inside the dead zone. `power_meter_limits()` gives each
ONT's most loss at 1270, 1310, 1490, 1550 and 1577 nm, and `acceptance()` checks readings
against them as the library's `Problem` type, citing IEC 61280-4-3 (clauses need validation).
