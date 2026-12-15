`routing.exact`: an exact baseline for many-cable assignment (#605, R5). `solve` places every
cable with one CP-SAT model on the search's own turn-expanded graph, keeping tray fill,
stacking depth and conduit fill, and minimizing the engine's tie order part by part;
`compare` reports how far `routing.assign`'s greedy pass falls short. OR-Tools is the new
optional `exact` extra; the core still needs nothing. On the case where a wider tray made the
greedy pass strand 32 cables, the exact model places all 81.
