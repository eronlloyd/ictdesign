Routing reviews and benchmarks: `routing.review` keeps a person's approve or reject verdict on
a route, with a reason from a fixed list, the route's stamp and its narrative, as JSON lines;
`routing.core.counting` counts the states every search settles, the same on any machine;
`routing.bench` and `scripts/bench_routing.py` measure halls of 40 to 3,200 cabinets, the two
smallest pinned in `tests/contracts/routing_bench.json`, with a nightly Routing benchmarks
workflow on each OS and Python for the timings.
