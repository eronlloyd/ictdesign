`ictdesign.routing`: `verify` and `verify_assignment` check a finished route without the
search's code (connected, right ends, length, no square turn, bend radius, no pruned edge,
fill). The docs now say what `assign` is: one greedy pass, largest cables first, never
re-routed, and a blocked cable names an irreducible (not always the smallest) rule set.
Building the graph is about three times faster on a 640-cabinet hall and assigning 100 cables
about 40 % faster, with every route and stamp unchanged (`ALGORITHM_VERSION` stays 1).
