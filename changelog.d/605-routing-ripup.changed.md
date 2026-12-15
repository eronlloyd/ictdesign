`routing.assign` rips up and reroutes (#605, R6): when the greedy pass leaves a cable out for
want of room, up to `iterations` rounds (8 by default, never a wall-clock limit) of negotiated
congestion add history costs to runs left over their limit, a final pass routes with them,
and the better pass is kept. Where a wider tray made the greedy pass strand 32 of 81 cables,
all 81 are now placed, matching the exact baseline. `iterations=0` gives the greedy pass
alone. `ALGORITHM_VERSION` is now 3; routes are unchanged, stamps are not.
