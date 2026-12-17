"""Score ``markups.check_integrity`` on synthetic sheets ``markups.tamper`` changes (#739).

Each change counts as found when a finding of a kind that answers it lands on it (boxes
overlapping by a third of the smaller, or anywhere for changes to the whole file); each
finding counts as right when it answers a change. Run three ways: the file alone, with its
part map, and with the clean copy too. Prints a Markdown table.

    uv run python scripts/integrity_scores.py --seeds 100 --controls 30
"""

import argparse
from collections import Counter

from ictdesign.markups import check_integrity, tamper

ANSWERS = {
    "redaction-pending": {"redaction-pending"},
    "redaction-leak": {"redaction-leak", "part-hidden"},
    "redaction-applied": {"redaction-applied", "part-hidden", "removed-content"},
    "redaction-title": {"redaction-applied", "removed-content"},
    "redaction-residue": {"redaction-residue"},
    "white-out": {"white-out", "part-hidden"},
    "covering-markup": {"covering-markup"},
    "hidden-layer": {"hidden-layer"},
    "pasted-form": {"pasted-copy"},
    "pasted-inline": {"pasted-copy"},
    "pasted-raster": {"raster-patch"},
    "pasted-stamp": {"pasted-copy"},
    "edited-after-signing": {"edited-after-signing", "revision"},
    "backdated": {"metadata"},
}
MODES = {"file": {"part_map": False}, "+part map": {}, "+clean copy": {"clean": True}}


def _hit(edit, finding) -> bool:
    if finding.kind not in ANSWERS[edit.kind]:
        return False
    if edit.box_mm is None or finding.box_mm is None:
        return edit.box_mm is None and finding.box_mm is None
    ax, ay, aw, ah = edit.box_mm
    bx, by, bw, bh = finding.box_mm
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    return w > 0 and h > 0 and w * h >= min(aw * ah, bw * bh) / 3


def score(seeds: int, controls: int):
    found = {m: Counter() for m in MODES}
    made = Counter()
    right = {m: Counter() for m in MODES}
    said = {m: Counter() for m in MODES}
    sources = Counter()
    cases = [(s, None) for s in range(seeds)] + [(10_000 + s, ()) for s in range(controls)]
    for seed, kinds in cases:
        t = tamper(seed, kinds=kinds)
        made.update(e.kind for e in t.edits)
        for mode, opts in MODES.items():
            args = {"part_map": opts.get("part_map", True)}
            if opts.get("clean"):
                args["clean"] = t.clean
            fs = check_integrity(t.pdf, **args)
            for e in t.edits:
                if any(_hit(e, f) for f in fs):
                    found[mode][e.kind] += 1
                    if mode == "file" and e.kind == "pasted-raster":
                        f = next(f for f in fs if _hit(e, f))
                        src = dict(f.evidence).get("source_mm")
                        if src:
                            x, y = (float(v) for v in src.split(","))
                            close = abs(x - e.source_mm[0]) < 5 and abs(y - e.source_mm[1]) < 5
                            sources["right" if close else "wrong"] += 1
                        else:
                            sources["none"] += 1
            for f in fs:
                said[mode][f.kind] += 1
                if any(_hit(e, f) for e in t.edits):
                    right[mode][f.kind] += 1
    return made, found, said, right, sources


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=100)
    ap.add_argument("--controls", type=int, default=30)
    a = ap.parse_args()
    made, found, said, right, sources = score(a.seeds, a.controls)
    print(f"{a.seeds} tampered sheets, {a.controls} untouched controls\n")
    print("| Change | Made | " + " | ".join(f"Found ({m})" for m in MODES) + " |")
    print("|---|---|" + "---|" * len(MODES))
    for k in ANSWERS:
        print(f"| {k} | {made[k]} | " + " | ".join(
            f"{found[m][k]} ({found[m][k] / made[k]:.0%})" if made[k] else "-" for m in MODES)
            + " |")  # fmt: skip
    print("\n| Finding | " + " | ".join(f"Right / said ({m})" for m in MODES) + " |")
    print("|---|" + "---|" * len(MODES))
    kinds = sorted({k for m in MODES for k in said[m]})
    for k in kinds:
        print(f"| {k} | " + " | ".join(
            f"{right[m][k]}/{said[m][k]} ({right[m][k] / said[m][k]:.0%})" if said[m][k] else "-"
            for m in MODES) + " |")  # fmt: skip
    print(f"\nRaster sources: {dict(sources)}")


if __name__ == "__main__":
    main()
