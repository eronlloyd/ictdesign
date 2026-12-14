"""Benchmark optical.otdr against the performance objectives of issue #153.

Until the library's SR-4731 table (data/sor.toml) is merged, it reads the made-up toy format
from tests/otdr_toy.py, which has the same kinds of structure, so the numbers measure the
engine. With ``--files DIR`` it reads every ``.sor`` there with the library's table instead.

    uv run python scripts/bench_otdr.py [--files DIR] [--batch 10000] [--processes 4]

It prints the median and 99th percentile parse time for a typical (64k-sample) and a large
(256k-sample) file, the time to read only the events, a batch run, and peak memory against
4 × file size + 1 MiB. With ``--analyze`` it then times ``analyze()`` and the trace drawing
(with its SVG size) on synthetic traces, or on the files of ``--files``.
"""

import argparse
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ictdesign.optical import otdr  # noqa: E402 (after the path is set)
from tests.otdr_toy import TOY_TABLE, Toy, build  # noqa: E402 (after the path is set)


def timed(data, runs: int, **kwargs) -> tuple[float, float]:
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        otdr.read(data, **kwargs)
        times.append((time.perf_counter() - start) * 1000)
    times.sort()
    return statistics.median(times), times[min(len(times) - 1, int(len(times) * 0.99))]


def best(call, runs: int) -> float:
    """The shortest of ``runs`` timings of ``call``, in ms."""
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        call()
        times.append((time.perf_counter() - start) * 1000)
    return min(times)


def analysis(traces, runs: int) -> None:
    """Print analyze() and drawing times for ``(name, trace)`` pairs."""
    from ictdesign.draw.svg import to_svg
    from ictdesign.optical.otdr.draw import trace_drawing

    print(f"\n{'trace':<28} {'samples':>8} {'analyze ms':>11} {'draw ms':>8} {'SVG kB':>7}")
    for name, trace in traces:
        found = otdr.analyze(trace).apply(trace)
        analyze_ms = best(lambda trace=trace: otdr.analyze(trace), runs)
        draw_ms = best(lambda found=found: to_svg(trace_drawing(found)), runs)
        size_kb = len(to_svg(trace_drawing(found))) / 1000
        print(f"{name[:28]:<28} {len(trace.samples):>8} {analyze_ms:>11.1f} {draw_ms:>8.1f} "
              f"{size_kb:>7.0f}")  # fmt: skip


def synthetic_traces():
    """Three synthetic fibers: short and sharp, long with a long pulse, and densely sampled."""
    e = otdr.SyntheticEvent
    return [
        ("2 km, 30 ns", otdr.synthesize([e(700.0, 0.2), e(1400.0, 0.4, -50.0)], 2000.0, seed=1)),
        (
            "150 km, 20 us",
            otdr.synthesize(
                [e(40_000.0, 0.3), e(90_000.0, 0.2)],
                150_000.0,
                pulse_width_ns=20_000,
                wavelength_nm=1550,
                attenuation_db_per_km=0.19,
                seed=2,
            ),
        ),
        (
            "60 km, 1 us, 65k samples",
            otdr.synthesize(
                [e(20_000.0, 0.3), e(41_000.0, 0.1)],
                60_000.0,
                pulse_width_ns=1000,
                sample_spacing_m=60_000 * 1.25 / 65_000,
                seed=3,
            ),
        ),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--files", type=Path, help="a folder of .sor files to read instead")
    parser.add_argument("--batch", type=int, default=1000, help="files in the batch run")
    parser.add_argument("--processes", type=int, default=1, help="worker processes for it")
    parser.add_argument("--runs", type=int, default=200, help="runs per timing")
    parser.add_argument("--analyze", action="store_true", help="time analyze() and drawing too")
    args = parser.parse_args()

    if args.files:
        files = sorted(args.files.glob("*.sor"))
        kwargs: dict = {}
        cases = [(f.name, f.read_bytes()) for f in files]
    else:
        kwargs = {"layout": otdr.Layout.from_toml(TOY_TABLE)}
        events = list(Toy().events) * 10
        cases = [
            (
                "typical, 64k samples",
                build(Toy(samples=[i % 60000 for i in range(65536)], events=events)),
            ),  # fmt: skip
            (
                "large, 256k samples",
                build(Toy(samples=[i % 60000 for i in range(262144)], events=events)),
            ),  # fmt: skip
        ]

    print(f"{'file':<28} {'median ms':>10} {'p99 ms':>8} {'events ms':>10} {'peak/limit':>11}")
    for name, data in cases:
        median, p99 = timed(data, args.runs, **kwargs)
        events, _ = timed(data, args.runs, samples=False, **kwargs)
        tracemalloc.start()
        otdr.read(data, **kwargs)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        limit = 4 * len(data) + 2**20
        print(f"{name[:28]:<28} {median:>10.2f} {p99:>8.2f} {events:>10.2f} "
              f"{peak / limit:>10.0%}")  # fmt: skip

    data = cases[0][1]
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i in range(args.batch):
            path = Path(tmp) / f"{i}.sor"
            path.write_bytes(data)
            paths.append(path)
        start = time.perf_counter()
        n = sum(1 for _ in otdr.read_many(paths, processes=args.processes, **kwargs))
        seconds = time.perf_counter() - start
    print(f"batch: {n} files in {seconds:.1f} s with {args.processes} process(es); "
          f"10,000 would take {seconds / n * 10_000:.0f} s")  # fmt: skip

    if args.analyze:
        traces = [(n, otdr.read(d)) for n, d in cases] if args.files else synthetic_traces()
        analysis(traces, max(3, args.runs // 40))


if __name__ == "__main__":
    main()
