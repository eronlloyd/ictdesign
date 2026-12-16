"""Benchmark the routing engine on generated data halls (#605, R14).

    uv run python scripts/bench_routing.py [--sizes 40,160,800,3200] [--json out.json]

For each hall in ``routing.bench.SIZES`` it prints the graph's size, the states one
corner-to-corner route and a batch assignment settle (the same on every machine), how many
cables found room, and the wall time of the build, the route and the assignment. The halls of
40 and 160 cabinets are also pinned by ``tests/test_routing_bench.py``; the nightly Routing
benchmarks workflow runs them all and keeps the JSON. The review's scale target is 2,000
cabinets and 100,000 cables in under ten minutes.
"""

import argparse
import json
import platform
import sys

from ictdesign.routing.bench import SIZES, measure


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sizes", default=",".join(str(r * p) for r, p, _ in SIZES),
                    help="cabinet counts to run, from routing.bench.SIZES")  # fmt: skip
    ap.add_argument("--json", help="write the results here as JSON")
    args = ap.parse_args(argv)
    wanted = {int(x) for x in args.sizes.split(",") if x}
    heads = ("cabinets", "nodes", "edges", "cables", "placed", "route st", "assign st",
             "build s", "route s", "assign s")  # fmt: skip
    print(" ".join(f"{h:>9}" for h in heads))
    out = []
    for rows, per, cables in SIZES:
        if rows * per not in wanted:
            continue
        m = measure(rows, per, cables=cables)
        out.append(m)
        times = (f"{t:.3f}" for t in (m.build_s, m.route_s, m.assign_s))
        row = (m.cabinets, m.nodes, m.edges, m.cables, m.placed, m.route_settled,
               m.assign_settled, *times)  # fmt: skip
        print(" ".join(f"{v:>9}" for v in row), flush=True)
    if args.json:
        from dataclasses import asdict

        doc = {"python": platform.python_version(), "platform": platform.platform(),
               "results": [asdict(m) for m in out]}  # fmt: skip
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
