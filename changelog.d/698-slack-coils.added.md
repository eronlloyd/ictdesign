Assembly drawings show a long cable's slack as a coil: `assembly_drawing(asm, slack_over_m=3.0)`
coils the cable of an assembly longer than `slack_over_m`, one loop for each further
`slack_over_m` or part of it, up to `SLACK_MAX_LOOPS` (8), drawn denser the more loops there are
and never closer than the cord's width allows; `None` draws it straight. Hybrid cables coil
their jacket the same way. `slack_loops` and `slack_coil` give the count and the points (#698).
