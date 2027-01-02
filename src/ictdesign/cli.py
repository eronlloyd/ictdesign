"""``ictutils``: the library's command-line utilities, for scripts, data pipelines and CI.

Each command wraps part of the library, reads files (or ``-`` for standard input) and prints
plain text, or JSON with ``--json`` for the next step of a pipeline. Exit codes are fixed, so a
job can stop on a failed check:

* 0: everything passed;
* 1: a check failed: a SKU that can't be built, a channel over its budget, a channel that
  doesn't mate, a trace that fails acceptance, an error in a design (``validate``), a markup
  still open (``--fail-on-open``), a rack short of clearance on a sheet
  (``--fail-on-clearance``), a drawing that carries no design or is no longer the one its design
  was embedded with (``--fail-on-change``);
* 2: the command or its input was wrong: an unknown option, a file that can't be read or
  parsed.

Problems go to standard error, results to standard output. Run it as ``ictutils`` once the
package is installed, or as ``python -m ictdesign``.

>>> main(["grid", "cwdm", "--json"], out := io.StringIO())
0
>>> json.loads(out.getvalue())["channels"][:3]
[{'n': 1, 'nm': 1271}, {'n': 2, 'nm': 1291}, {'n': 3, 'nm': 1311}]
"""

import argparse
import csv
import datetime as _dt
import io
import json
import os
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from ._reading import toml
from .precision import fmt

PASS, FAIL, USAGE = 0, 1, 2
_SHOWN = 10  # as many changes as hall-ifc prints


class InputError(Exception):
    """Input the command can't use: exit 2."""


def _read(path: str, stdin) -> str:
    if path == "-":
        return stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}") from None


def _read_bytes(path: str, stdin) -> bytes:
    if path == "-":
        return stdin.buffer.read() if hasattr(stdin, "buffer") else stdin.read().encode("latin-1")
    try:
        return Path(path).read_bytes()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}") from None


def _write(path: str, data: bytes) -> None:
    try:
        Path(path).write_bytes(data)
    except OSError as e:
        raise InputError(f"cannot write {path}: {e.strerror}") from None


def _toml(text: str, path: str) -> dict:
    try:
        return toml(text)
    except tomllib.TOMLDecodeError as e:
        raise InputError(f"{path} is not valid TOML: {e}") from None


def _emit(out, data: dict, as_json: bool, text: str) -> None:
    if as_json:
        out.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    else:
        out.write(text if text.endswith("\n") else text + "\n")


def _count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _table(rows: list[tuple], header: Sequence[str]) -> str:
    cells = [tuple(str(c) for c in header)] + [tuple(str(c) for c in r) for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(header))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in cells]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


# --- catalog ---------------------------------------------------------------------------------


def _write_atomic(cat, out: Path, page: str, pdf: bool | None) -> list[Path]:
    """Build the whole catalog in a temporary folder beside ``out``, then move each file into
    place and remove the sheets an earlier run left for SKUs no longer in the list. A failure
    while building leaves ``out`` as it was; the moves themselves go one file at a time."""
    from .cabling import catalog

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=f".{out.name}-") as tmp:
        written = catalog.write(cat, tmp, page=page, pdf=pdf)
        final = []
        for f in written:
            dest = out / f.relative_to(tmp)
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(f, dest)
            final.append(dest)
    for stale in sorted(set((out / "sheets").glob("*.svg")) - set(final)):
        stale.unlink()
    return final


def _cmd_catalog(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .cabling import catalog

    fmt = args.format or ("csv" if args.skus.lower().endswith(".csv") else "toml")
    try:
        cat = catalog.read(_read(args.skus, stdin), format=fmt)
    except tomllib.TOMLDecodeError as e:
        raise InputError(f"{args.skus} is not valid TOML: {e}") from None
    for p in cat.problems:
        err.write(f"{args.skus}, {p.kind} row {p.refs[0]} ({p.refs[1]}): {p.message}\n")
    files = []
    if args.out and not args.check:
        pdf = False if args.no_pdf else None
        files = [str(f) for f in _write_atomic(cat, Path(args.out), args.page, pdf)]
    data = {
        "title": cat.title,
        "assemblies": [{"part_number": a.part_number, "name": a.name, "type": a.type,
                        "profile": a.profile.slug, "length_m": a.length_m,
                        "polarity": a.polarity, "power": [c.text for c in a.power]}
                       for a in cat.assemblies],
        "kits": [{"part_number": k.part_number, "name": k.name,
                  "length_m": round(k.channel.length_m, 3)} for k in cat.kits],
        "problems": [{"table": p.kind, "row": p.refs[0], "sku": p.refs[1], "message": p.message}
                     for p in cat.problems],
        "files": files,
    }  # fmt: skip
    rows = [r[:3] + r[6:7] for r in catalog.index(cat)]
    hybrids = sum(1 for a in cat.assemblies if a.power)
    text = _table(rows, ("Part number", "Description", "Type", "Length"))
    text += (
        f"\n\n{_count(len(cat.assemblies), 'assembly', 'assemblies')}, "
        + (f"{_count(hybrids, 'hybrid cable')} among them, " if hybrids else "")
        + f"{_count(len(cat.kits), 'kit')}, {_count(len(cat.problems), 'problem')}"
    )
    if files:
        text += f"; {len(files)} files written to {args.out}"
    _emit(out, data, args.json, text)
    return FAIL if cat.problems else PASS


# --- budget ------------------------------------------------------------------------------------


def _power(preset: str, loss: float, args):
    from .optical.budget import PowerInput, calculate_power

    inp = PowerInput.from_preset(
        preset, attenuation_max_db=loss, attenuation_min_db=getattr(args, "loss_min", None),
        margin_db=args.margin, path_penalty_db=args.penalty,
    )  # fmt: skip
    return calculate_power(inp)


def _power_data(r) -> dict:
    return {
        "preset": r.inp.preset, "label": r.preset.label,
        "attenuation_db": r.inp.attenuation_max_db,
        "max_attenuation_db": round(r.max_attenuation_db, 3),
        "min_attenuation_db": round(r.min_attenuation_db, 3),
        "rx_power_min_dbm": _r(r.rx_power_min_dbm), "rx_power_max_dbm": _r(r.rx_power_max_dbm),
        "sensitivity_margin_db": _r(r.sensitivity_margin_db),
        "overload_headroom_db": _r(r.overload_headroom_db),
        "used_pct": _r(r.used_pct, 1), "passes": r.passes, "problem": r.problem,
    }  # fmt: skip


def _r(v, n: int = 3):
    return None if v is None else round(v, n)


def _power_text(r, wavelength_nm: int | None = None) -> str:
    at = f" at {wavelength_nm} nm" if wavelength_nm else ""
    rows = [
        ("Equipment", r.preset.label),
        ("Path attenuation", f"{fmt(r.inp.attenuation_max_db, 'db')}{at}"),
        (
            "Supported attenuation",
            f"{fmt(r.min_attenuation_db, 'db', unit=False)} to {fmt(r.max_attenuation_db, 'db')}",
        ),
        (
            "Received power",
            f"{fmt(r.rx_power_min_dbm, 'dbm', unit=False)} to {fmt(r.rx_power_max_dbm, 'dbm')}",
        ),
        ("Sensitivity margin", fmt(r.sensitivity_margin_db, "db")),
        ("Budget used", fmt(r.used_pct, "pct")),
        ("Result", "pass" if r.passes else f"FAIL: {r.problem}"),
    ]
    w = max(len(k) for k, _ in rows)
    return "\n".join(f"{k.ljust(w)}  {v}" for k, v in rows)


def _cmd_budget(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .optical.budget import POWER_PRESETS

    if args.list:
        rows = [(k, p.label) for k, p in POWER_PRESETS.items()]
        _emit(out, {"presets": [{"preset": k, "label": v} for k, v in rows]}, args.json,
              _table(rows, ("Preset", "Equipment")))  # fmt: skip
        return PASS
    if args.preset is None or args.loss is None:
        raise InputError("budget needs --preset and --loss (or --list).")
    r = _power(args.preset, args.loss, args)
    _emit(out, _power_data(r), args.json, _power_text(r))
    if not r.passes:
        err.write(f"budget: {r.problem}\n")
    return PASS if r.passes else FAIL


# --- channel -----------------------------------------------------------------------------------


def _budget_loss(ch, preset: str, waves) -> tuple[int, float]:
    """The wavelength the power budget is checked at and the channel's loss there: the
    preset's own wavelength, or for a preset without one the listed wavelength with the most
    loss."""
    from .optical.budget import POWER_PRESETS

    p = POWER_PRESETS.get(preset)
    if p is not None and p.wavelength_nm:
        return p.wavelength_nm, ch.total_loss(p.wavelength_nm)
    return max(((int(nm), ch.total_loss(int(nm))) for nm in waves), key=lambda w: w[1])


def _cmd_channel(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .cabling.catalog import channel, wavelengths_for

    spec = _toml(_read(args.file, stdin), args.file)
    if "items" not in spec:
        raise InputError(f"{args.file} needs items = [...] (part numbers or join slugs).")
    ch = channel(spec["items"], spec.get("name", ""))
    waves = args.wavelength or spec.get("wavelengths_nm") or list(wavelengths_for(ch))
    problems = [p.message for p in ch.problems()]
    for p in problems:
        err.write(f"{args.file}: {p}\n")
    data: dict[str, Any] = {"name": ch.name, "length_m": round(ch.length_m, 3),
                            "problems": problems, "loss": []}  # fmt: skip
    lines = [f"{ch.name or 'Channel'}: {ch.length_m:g} m"]
    for nm in waves:
        rows = ch.loss(int(nm))
        total = ch.total_loss(int(nm))
        data["loss"].append(
            {
                "wavelength_nm": int(nm),
                "total_db": round(total, 3),
                "rows": [{"what": r.what, "db": round(r.db, 3)} for r in rows],
            }
        )
        lines += ["", f"Loss at {nm} nm (TIA-568.3 maxima)"]
        lines += [f"  {r.what}: {fmt(r.db, 'db')}" for r in rows]
        lines.append(f"  Total: {fmt(total, 'db')}")
    ok = not problems
    preset = args.preset or spec.get("preset")
    if preset and not problems:
        nm, loss_db = _budget_loss(ch, preset, waves)
        r = _power(preset, round(loss_db, 2), args)
        data["budget"] = {**_power_data(r), "wavelength_nm": nm}
        lines += ["", _power_text(r, nm)]
        if not r.passes:
            err.write(f"{args.file}: {r.problem}\n")
        ok = r.passes
    data["passes"] = ok
    _emit(out, data, args.json, "\n".join(lines))
    return PASS if ok else FAIL


# --- otdr --------------------------------------------------------------------------------------


def _traces(paths, what: str, analyze: bool = False, splitters: bool = False) -> dict:
    from .optical import otdr

    out = {}
    for path in paths or ():
        try:
            t = otdr.read(path)
        except OSError as e:
            raise InputError(f"cannot read {path}: {e.strerror}") from None
        except otdr.OtdrError as e:
            raise InputError(f"{path}: {e}") from None
        if t.wavelength_nm is None:
            raise InputError(f"{path} gives no wavelength")
        if t.wavelength_nm in out:
            raise InputError(f"two {what} traces at {t.wavelength_nm:g} nm")
        if analyze:
            t = otdr.analyze(t, splitters=splitters).apply(t)
        out[t.wavelength_nm] = (path, t)
    return out


def _cmd_otdr(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .cabling.catalog import channel
    from .optical import otdr

    spec = _toml(_read(args.channel, stdin), args.channel)
    if "items" not in spec:
        raise InputError(f"{args.channel} needs items = [...] (part numbers or join slugs).")
    ch = channel(spec["items"], spec.get("name", ""))
    analyze = args.analyze or args.splitters
    a_to_b = _traces(args.traces, "A-to-B", analyze, args.splitters)
    b_to_a = _traces(args.b_to_a, "B-to-A", analyze, args.splitters)
    unpaired = sorted(b_to_a.keys() - a_to_b.keys())
    if unpaired:
        raise InputError(f"the B-to-A trace at {unpaired[0]:g} nm has no A-to-B trace to pair with")
    results: list[dict] = []
    lines: list[str] = []
    for nm, (path, t) in sorted(a_to_b.items()):
        others = [o for n, (_, o) in sorted(a_to_b.items()) if n != nm]
        b = b_to_a.get(nm)
        try:
            r = otdr.compare(t, ch, b_to_a=b[1] if b else None,
                             other=others[0] if others else None,
                             grade=args.grade, rl_grade=args.rl_grade,
                             fiber_length_factor=args.fiber_length_factor)  # fmt: skip
        except otdr.OtdrError as e:
            raise InputError(f"{path}: {e}") from None
        for p in r.problems:
            if p.severity == "error":
                err.write(f"{path}: {p.message}\n")
        results.append({"file": path, "b_to_a_file": b[0] if b else None, **r.to_dict()})
        lines += ([""] if lines else []) + [f"{path}"] + r.lines()
    ok = all(r["passes"] for r in results)
    data = {"name": ch.name, "passes": ok, "traces": results}
    _emit(
        out, data, args.json, "\n".join([f"{ch.name or 'Channel'}: {ch.length_m:g} m", ""] + lines)
    )
    return PASS if ok else FAIL


# --- grid --------------------------------------------------------------------------------------


def _cmd_grid(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .optical import grid

    if args.kind == "cwdm":
        chans: list[dict[str, float]] = [
            {"n": i, "nm": nm} for i, nm in enumerate(grid.cwdm_channels(), 1)
        ]
        text = _table([(c["n"], c["nm"]) for c in chans], ("Channel", "nm"))
        _emit(out, {"grid": "cwdm", "channels": chans}, args.json, text)
        return PASS
    freqs = grid.fixed_grid(args.spacing, args.band)
    chans = [{"n": grid.channel_number(f, args.spacing), "thz": round(f, 4),
              "nm": round(grid.wavelength_nm(f), 3)} for f in freqs]  # fmt: skip
    text = _table([(c["n"], f"{c['thz']:.4f}", f"{c['nm']:.3f}") for c in chans],
                  ("n", "THz", "nm"))  # fmt: skip
    text += f"\n\n{len(chans)} channels at {args.spacing:g} GHz in the {args.band} band"
    _emit(out, {"grid": "dwdm", "spacing_ghz": args.spacing, "band": args.band,
                "channels": chans}, args.json, text)  # fmt: skip
    return PASS


# --- markups -----------------------------------------------------------------------------------


def _cmd_markups_scan(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .markups import MarkupError, scan

    shown = [0.0]

    def progress(done: int, total: int, result: Any) -> None:
        now = time.monotonic()
        if args.quiet or (done < total and now - shown[0] < 1.0):
            return
        shown[0] = now
        err.write(f"\r{done}/{total} files" + ("\n" if done == total else ""))
        err.flush()

    try:
        run = scan(args.paths, args.db, exclude=args.exclude or (), jobs=args.jobs,
                   timeout_s=args.timeout, max_mb=args.max_mb, force=args.force,
                   retry_failed=args.retry_failed, flattened=args.flattened,
                   progress=progress)  # fmt: skip
    except MarkupError as e:
        raise InputError(str(e)) from None
    text = (f"{_count(run.seen, 'PDF')} found: {run.seen - run.cached - run.failed} read, "
            f"{run.cached} unchanged, {run.failed} failed; "
            f"{_count(run.markups, 'markup')} read into {args.db} "
            f"in {run.seconds:.1f} s")  # fmt: skip
    if run.failures:
        text += "\n\nFailed:\n" + "\n".join(f"  {p}: {e}" for p, e in run.failures)
    data = {"run": run.id, "seen": run.seen, "read": run.read, "cached": run.cached,
            "failed": run.failed, "markups": run.markups, "seconds": run.seconds,
            "failures": [{"path": p, "error": e} for p, e in run.failures],
            "db": args.db}  # fmt: skip
    _emit(out, data, args.json, text)
    return FAIL if args.fail_on_error and run.failed else PASS


def _boxes_mm(places: Sequence[str]) -> dict[str, list[tuple[float, float, float, float]]]:
    """The places of ``--ignore`` by sheet, those for every sheet under an empty name."""
    out: dict[str, list[tuple[float, float, float, float]]] = {}
    for text in places:
        sheet, _, box = text.rpartition(":")
        try:
            x, y, w, h = (float(v) for v in box.split(","))
        except ValueError:
            raise InputError("--ignore takes X,Y,W,H in mm, or SHEET:X,Y,W,H, "
                             f"not {text!r}") from None  # fmt: skip
        out.setdefault(sheet, []).append((x, y, w, h))
    return out


def _cmd_markups_diff(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .markups import MarkupError, diff_sets

    renamed = {}
    for pair in args.rename or ():
        was, _, now = pair.partition("=")
        if not (was and now):
            raise InputError(f"--rename takes OLD=NEW, such as T-101=T-201, not {pair!r}")
        renamed[was] = now
    given = {Path(p).resolve() for p in (args.old, args.new)}
    for path in (args.pdf, args.marked, args.csv):
        if path and Path(path).resolve() in given:
            raise InputError(f"{path} is one of the sets compared; write to another file")
    try:
        found = diff_sets(_read_bytes(args.old, stdin), _read_bytes(args.new, stdin), by=args.by,
                          sheets=renamed, ignore_mm=_boxes_mm(args.ignore or ()),
                          dpi=args.dpi)  # fmt: skip
    except MarkupError as e:
        raise InputError(str(e)) from None
    rows, files = found.rows(), []
    if args.pdf:
        _write(args.pdf, found.pdf(old_name=Path(args.old).name, new_name=Path(args.new).name))
        files.append(args.pdf)
    if args.marked:
        _write(args.marked, found.marked())
        files.append(args.marked)
    if args.csv:
        text = io.StringIO()
        columns = ("sheet", "was", "old_page", "new_page", "number", "change", "x_mm", "y_mm",
                   "w_mm", "h_mm", "before", "after")  # fmt: skip
        table = csv.DictWriter(text, columns, lineterminator="\n")
        table.writeheader()
        table.writerows(rows)
        _write(args.csv, text.getvalue().encode())
        files.append(args.csv)
    sheets = [{"sheet": s.sheet, "was": s.was, "status": s.status, "changes": len(s.changes)}
              for s in found.sheets]  # fmt: skip
    said = found.summary() + (f"\n\nWrote {', '.join(files)}" if files else "")
    _emit(out, {"sheets": sheets, "changes": rows, "files": files}, args.json, said)
    return FAIL if args.fail_on_change and found.changed else PASS


def _cmd_markups_export(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .markups import MarkupError, Store

    if not Path(args.db).is_file():
        raise InputError(f"no markup store at {args.db}; run ictutils markups scan first")
    try:
        store = Store(args.db)
    except MarkupError as e:
        raise InputError(str(e)) from None
    with store:
        where = {
            "sheet": args.sheet,
            "author": args.author,
            "open": True if args.open else None,
            "flattened": {"flattened": True, "live": False}.get(args.state),
        }
        files = []
        if args.csv:
            Path(args.csv).write_text(store.to_csv(**where), encoding="utf-8")
            files.append(args.csv)
        if args.jsonl:
            Path(args.jsonl).write_text(store.to_jsonl(**where), encoding="utf-8")
            files.append(args.jsonl)
        n = len(store.rows(**where))
        failed = store.files("failed")
    text = f"{_count(n, 'markup')} from {args.db}"
    text += f"; wrote {', '.join(files)}" if files else ""
    if failed:
        text += f" ({_count(len(failed), 'file')} could not be read: see ictutils markups scan)"
    _emit(out, {"markups": n, "files": files, "failed_files": len(failed)}, args.json, text)
    return PASS


def _cmd_markups(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from dataclasses import replace

    from .markups import (
        MarkupError,
        compare_xfdf,
        crop_png,
        find_flattened,
        punch_list,
        read_markups,
        read_xfdf,
        report_pdf,
        summary,
        to_csv,
        to_json,
        to_xfdf,
    )

    data = _read_bytes(args.file, stdin)
    name = Path(args.file).name if args.file != "-" else ""
    comments = b""
    if name.lower().endswith(".xfdf"):  # the comments alone: the PDF is another file
        comments, name = data, Path(args.on or "").name
        if args.on:
            data = _read_bytes(args.on, stdin)
        elif args.pdf or args.crops or args.clean or args.flattened or args.xfdf or args.compare:
            raise InputError(f"{args.file} has only the comments; give the PDF with --on")
    elif args.on or args.compare:
        raise InputError("--on and --compare go with an .xfdf file")
    try:
        if args.compare:
            found = compare_xfdf(comments, data)
            added, missing = list(found.added), list(found.missing)
            lists = {
                "only in the XFDF file": added,
                "only in the PDF": missing,
                "changed, as the XFDF file has them": [b for _, b in found.changed],
            }
            text = "\n\n".join(f"{len(some)} {what}" + (f"\n{punch_list(some)}" if some else "")
                               for what, some in lists.items())  # fmt: skip
            changed = [dict(zip(("pdf", "xfdf"), to_json(list(pair)), strict=True))
                       for pair in found.changed]  # fmt: skip
            _emit(out, {"added": to_json(added), "missing": to_json(missing), "changed": changed},
                  args.json, text)  # fmt: skip
            return PASS
        ms = read_xfdf(comments, data if args.on else None) if comments else read_markups(data)
        if args.flattened or args.clean:
            clean = None
            if args.clean:
                try:
                    clean = Path(args.clean).read_bytes()
                except OSError as e:
                    raise InputError(f"cannot read {args.clean}: {e.strerror}") from None
            on_page: dict[int, int] = {}
            for m in ms:
                on_page[m.page] = max(on_page.get(m.page, 0), m.number)
            ms += [replace(f, number=f.number + on_page.get(f.page, 0))
                   for f in find_flattened(data, clean)]  # fmt: skip
    except MarkupError as e:
        raise InputError(f"{args.file}: {e}") from None
    if args.sheet:
        ms = [m for m in ms if m.sheet in args.sheet]
    if args.author:
        ms = [m for m in ms if m.author in args.author]
    if args.open:
        ms = [m for m in ms if m.open]
    if args.state:
        ms = [m for m in ms if m.flattened == (args.state == "flattened")]
    files = []
    if args.csv:
        Path(args.csv).write_text(to_csv(ms), encoding="utf-8")
        files.append(args.csv)
    if args.xfdf:
        Path(args.xfdf).write_bytes(to_xfdf(ms, data, name=name))
        files.append(args.xfdf)
    if args.pdf:
        title = args.title or (Path(args.file).name if args.file != "-" else "Markups")
        Path(args.pdf).write_bytes(report_pdf(data, ms, title=title, crops=not args.no_crops))
        files.append(args.pdf)
    if args.crops:
        folder = Path(args.crops)
        folder.mkdir(parents=True, exist_ok=True)
        for m in ms:
            name = f"{m.sheet}-{m.number:03d}.png".replace("/", "_")
            (folder / name).write_bytes(crop_png(data, m))
            files.append(str(folder / name))
    s = summary(ms)
    text = punch_list(ms) if ms else "No markups."
    text += (f"\n\n{_count(s['markups'], 'markup')}, {s['open']} open, on "
             f"{_count(len(s['by_sheet']), 'sheet')}")  # fmt: skip
    if files:
        text += f"; wrote {', '.join(files) if len(files) < 4 else _count(len(files), 'file')}"
    _emit(out, {"summary": s, "markups": to_json(ms), "files": files}, args.json, text)
    return FAIL if args.fail_on_open and s["open"] else PASS


# --- the parser --------------------------------------------------------------------------------


# --- plan --------------------------------------------------------------------------------------


def _cmd_plan(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .planning import case as cases
    from .planning.reference import PlanningError

    try:
        c = cases.loads(_read(args.case, stdin))
    except tomllib.TOMLDecodeError as e:
        raise InputError(f"{args.case} is not valid TOML: {e}") from None
    except (PlanningError, TypeError) as e:
        raise InputError(f"{args.case}: {e}") from None
    if args.no_fit:
        from dataclasses import replace

        c = replace(c, fit=False)
    study = cases.run(c)
    files = []
    if args.out:
        files = [str(f) for f in cases.write(study, Path(args.out), pdf=args.pdf)]
    o = study.chosen
    for f in study.failures:
        for p in f.problems:
            err.write(f"N-1: {p.message}\n")
    data = {
        "name": c.requirement.name,
        "options": [{"settings": x.settings, "feasible": x.feasible, "scores": x.scores,
                     "error": x.error} for x in study.options],
        "front": [x.label() for x in study.front],
        "chosen": o.settings if o else None,
        "failures": [list(f.failed) for f in study.failures],
        "files": files,
    }  # fmt: skip
    keys = list(c.objectives or ("floor_m2", "facility_kw", "ups_modules", "stranded_power_kw"))
    rows = [(x.label() or "as stated", "yes" if x.feasible else "no",
             *(f"{x.scores[k]:,.0f}" if k in x.scores else "-" for k in keys),
             "*" if x is o else "") for x in study.options]  # fmt: skip
    text = _table(rows, ("Option", "Feasible", *keys, "Chosen"))
    text += (f"\n\n{_count(len(study.options), 'option')}, {len(study.front)} on the front; "
             + (f"chosen: {o.label() or 'as stated'}" if o else "nothing feasible"))  # fmt: skip
    if o:
        text += f"; {_count(len(study.failures), 'N-1 failure')} not carried"
    if files:
        text += f"; {len(files)} files written to {args.out}"
    _emit(out, data, args.json, text)
    return PASS if o else FAIL


# --- tray-study --------------------------------------------------------------------------------


def _cmd_tray_study(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .routing.density_report import density_pdf
    from .routing.graph import RoutingError
    from .routing.tray_records import TrayRecords, example_text, layout_of, run
    from .routing.tray_report import fill_words, length_rows, tray_report
    from .serialize import SerializationError, loads

    if args.example:
        out.write(example_text())
        return PASS
    hall = _hall(args.ifc) if args.ifc else None
    if not args.case:
        if args.nodes and hall is not None:
            return _node_plan(hall, args, out)
        raise InputError("give the study file, or --example to print one to start from")
    for option in ("through", "save", "column"):
        if getattr(args, option) and not args.changes:
            raise InputError(f"--{option} goes with --changes LOG")
    stands = args.standing or args.changes
    text = _read(args.case, stdin)
    if text.startswith("ISO-10303-21"):
        raise InputError(f"{args.case} is an IFC model: give it with --ifc, beside a study file "
                         "that lists the assemblies and cables")  # fmt: skip
    try:
        records = loads(text, TrayRecords)
        if args.nodes:
            return _node_plan(layout_of(records, hall), args, out)
        changes = _tray_changes(records, hall, args, err, stdin) if stands else None
        case = run(changes["now"] if changes else records, hall)
    except json.JSONDecodeError as e:
        raise InputError(f"{args.case} is not valid JSON: {e}") from None
    except (SerializationError, RoutingError) as e:
        raise InputError(f"{args.case}: {e}") from None
    if args.out:
        _write(args.out, density_pdf(case))
    if args.sheets:
        _write(args.sheets, tray_report(case, paper=args.paper).pdf())
    files = [f for f in (args.out, args.sheets) if f]
    for p in case.problems:
        err.write(f"{p}\n")
    data = case.to_data() | {"files": files}
    if changes:
        files += [args.save] if args.save else []
        data |= changes["data"]
    rows = [(f.pathway, f.tier, f"{f.cables:,}", f"{f.fill_pct:.1f}%",
             "-" if f.limit_pct is None else f"{f.limit_pct:.1f}%", fill_words(f))
            for f in case.study.fills()]  # fmt: skip
    text = _table(rows, ("Tray", "Tray tier", "Cables", "Fill", "Limit", "Verdict"))
    lengths = length_rows(case)
    short = sum(r.quantity for r in case.reaches if r.short)
    text += (f"\n\n{_count(sum(x['quantity'] for x in lengths), 'cable')} on "
             f"{_count(len({x['route'] for x in lengths}), 'route')}, {short:,} too short; "
             f"{_count(len(case.problems), 'problem')}")  # fmt: skip
    if args.out:
        text += f"; report written to {args.out}"
    if args.sheets:
        text += f"; drawings written to {args.sheets}"
    if changes:
        text += changes["text"]
    _emit(out, data, args.json, "\n".join([text, *(f"Note: {n}" for n in case.notes)]))
    return FAIL if case.problems or (changes and changes["refused"]) else PASS


def _tray_changes(records, hall, args: argparse.Namespace, err: TextIO, stdin: TextIO) -> dict:
    """The study as it stands, after the log of ``--changes``: ``now``, the records to run; the
    ``data`` and ``text`` to report; and the rows ``refused``."""
    from .routing.tray_changes import apply, read_changes, reclaimable, standing
    from .serialize import dumps

    data: dict[str, Any] = {}
    text = ""
    refused: tuple[Any, ...] = ()
    if args.changes:
        columns = dict(c.partition("=")[::2] for c in args.column or ())
        log = read_changes(_read(args.changes, stdin), columns)
        got = apply(records, log, through=args.through or "", hall=hall)
        records, refused = got.records, got.refused
        for r in refused:
            err.write(f"{args.changes}: {r}\n")
        if args.save:
            _write(args.save, dumps(records).encode())
        data["changes"] = {"as_of": records.as_of, "done": len(got.done), "skipped": got.skipped,
                           "refused": [{"row": r.row, "ticket": r.ticket, "reason": r.reason}
                                       for r in refused]}  # fmt: skip
        text = (
            f"\n{_count(len(got.done), 'change')} applied, {len(refused):,} refused, "
            f"{got.skipped:,} already in the file; up to date to {records.as_of or 'no day'}"
        )
        if args.save:
            text += f"; saved to {args.save}"
    now = standing(records, hall)
    if not now.cables:
        raise InputError("no cable is in the trays yet, so there is nothing to report")
    data["reclaimable"] = reclaimable(records, hall=hall)
    for x in data["reclaimable"]:
        gains = []
        if (gain := x["fill_pct"] - x["pulled_pct"]) >= 0.05:
            gains.append(f"{gain:.1f} from decommissioned cables")
        if x["coils_pct"] >= 0.05:
            gains.append(f"{x['coils_pct']:.1f} where its coils lie")
        if gains:
            text += (f"\n{x['pathway']}, tray tier {x['tray_tier']}, could give back points of "
                     f"fill: {', '.join(gains)}")  # fmt: skip
    return {"now": now, "data": data, "text": text, "refused": refused}


def _hall_model_layout(path: str):
    """The racks and trays of an IFC model: one the library wrote is read back as it was, and any
    other as a site."""
    from .errors import ICTDesignError
    from .ifc.read import read_ifc, to_layout
    from .ifc.site import site_layout

    if not Path(path).is_file():
        raise InputError(f"cannot read {path}: no such file")
    try:
        model = read_ifc(path, kernel=True)
        ours = any(name == "ICT_Floor" for name, _ in model.story_psets)
        hall = to_layout(model)[0] if ours else site_layout(model, racks=True)
    except (ICTDesignError, ValueError, RuntimeError, OSError) as e:
        raise InputError(f"{path} cannot be read as an IFC model: {e}") from None
    return hall


def _hall(path: str):
    """The racks and trays of an IFC model, for ``tray-study``."""
    hall = _hall_model_layout(path)
    if not hall.racks or not hall.pathways:
        what = " or ".join(w for w, found in (("racks", hall.racks), ("trays", hall.pathways))
                           if not found)  # fmt: skip
        raise InputError(f"{path} has no {what} that could be read, so there is nothing to route")
    return hall


# --- hall-plan ----------------------------------------------------------------------------------


def _cmd_hall_plan(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .errors import ICTDesignError
    from .planning.floor.advice import advise
    from .planning.floor.hall_file import load, write_example
    from .planning.floor.hall_results import finish
    from .planning.floor.search import search

    if args.workers < 1 or args.together < 1:
        raise InputError("--workers and --together are 1 or more")
    say: Callable[[str], str] = str
    try:
        if args.example:
            files = [str(p) for p in write_example(args.example)]
            _emit(out, {"files": files}, args.json, f"written: {', '.join(files)}")
            return PASS
        if not args.hall:
            raise InputError("give the hall's file, or --example FOLDER to write one to start from")
        for option in ("model", "assemblies", "study", "handoff", "sheets", "explain"):
            if getattr(args, option) and not args.out:
                raise InputError(f"--{option} needs --out FOLDER to write to")
        if args.model:
            _needs_ifc()
        if args.assemblies or args.handoff or args.sheets:
            _needs_pdf()
        hall = load(args.hall)
        say = hall.located
        if hall.template and args.target is not None:
            raise InputError("--target tries other layouts, and this hall keeps the one in its "
                             "[template]: leave one of the two out")  # fmt: skip
        if hall.template and args.out:
            kept = Path(hall.folder) / hall.template.layout
            if kept.resolve().parent == Path(args.out).resolve():
                raise InputError(f"--out {args.out}: the [template] {kept} is in that folder, "
                                 "where new layouts would take its place")  # fmt: skip
        how: dict[str, Any] = hall.request() | {"workers": args.workers}
        if args.out:
            how["folder"] = Path(args.out) / "searched"
        now = "" if args.target is None else "the rules as they are"

        def said(p, what: str) -> None:
            if args.quiet:
                return
            best = "" if not p.best else "; best so far: " + _goals(how["rules"], p.best)
            err.write(f"{what}{': ' if what else ''}{p.done} of {p.total} starts{best}\n")

        advice = None
        if args.target is None:
            found = search(**how, progress=lambda p: said(p, now))
        else:
            advice = advise(
                **how, target_value=args.target, together=args.together,
                progress=lambda t: said(t.search, " and ".join(map(str, t.changes)) or now),
            )  # fmt: skip
            found = advice.now
    except (ICTDesignError, OSError) as e:
        raise InputError(say(str(e))) from None
    try:
        made = finish(hall, found.designs, how["rules"])
        data, text = _hall_data(hall, how["rules"], found, made, advice)
    except ICTDesignError as e:
        raise InputError(str(e)) from None
    files = _hall_files(hall, made, args) if args.out else []
    data["files"] = files
    if made and args.handoff:
        files += (sheets := _hall_handoff(hall, made[0], how["rules"], Path(args.out)))[0]
        data["handoff"] = sheets[1]
        text += "\n" + sheets[2]
    if made and args.sheets:
        file, data["sheets"], said_too = _hall_sheets(hall, made[0], how["rules"], Path(args.out))
        files.append(file)
        text += "\n" + said_too
    if made and args.explain:
        file, data["explained"] = _hall_explained(hall, found, made, how["rules"], Path(args.out))
        files.append(file)
        text += f"\n\nThe result, step by step:\n{data['explained']}"
    if files:
        text += f"\nWritten: {', '.join(files)}"
    _emit(out, data, args.json, text)
    return PASS if found.designs and (advice is None or advice.met) else FAIL


def _hall_explained(hall, found, made, rules, folder: Path) -> tuple[str, str]:
    """The best layout's result as an animation, and its steps in words."""
    from .planning.floor.explain import explain

    shown = explain(hall, found, rules=rules, finished=made)
    file = str(folder / "layout-1-explained.svg")
    _write(file, shown.svg())
    return file, shown.script()


def _goals(rules, got) -> str:
    return ", ".join(f"{g.name.lower()} {got[g.id]:g}" for g in rules.goals)


def _hall_files(hall, made, args) -> list[str]:
    """Each layout as a record, a plan of the best with how full its trays are, its bill of cables,
    a list of every cable when the hall has fabrics, and a section through what is overhead."""
    from .draw import svg_file
    from .parts.assembly import BOM_HEADER
    from .planning.floor.coolant_loops import coolant_loops, loops_sheet
    from .planning.floor.door_sheet import door_sheet
    from .planning.floor.fabrics import cable_list
    from .planning.floor.hall_results import bill, device_plans, every_cable, loads_plan, plan
    from .planning.floor.mv_sources import single_line
    from .planning.floor.overhead import overhead_section
    from .planning.floor.phase_sheet import phase_sheet
    from .planning.floor.power_sheet import power_sheet
    from .planning.floor.recheck import INDEX, write_index
    from .planning.floor.way_sheet import way_sheet
    from .refsheets.layout import credited
    from .serialize import dumps

    folder, files = Path(args.out), []
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise InputError(f"cannot write {folder}: {e.strerror}") from None
    for n, m in enumerate(made, 1):
        files.append(str(folder / f"layout-{n}.json"))
        _write(files[-1], (dumps(m.layout) + "\n").encode())
    if made:
        fills = [(len(m.design.plan.pods),
                  max((f.fill_pct for f in m.design.cabling.fills()), default=None))
                 for m in made]  # fmt: skip
        saved = [(Path(f), *x) for f, x in zip(files, fills, strict=True)]
        files.append(str(write_index(folder, saved)))
    else:
        (folder / INDEX).unlink(missing_ok=True)
    n = len(made)
    while (old := folder / f"layout-{(n := n + 1)}.json").is_file():  # an earlier, longer list
        old.unlink()
    for name in (
        "layout-1-cables.csv",
        "layout-1-bom.csv",
        "layout-1-assemblies.pdf",
        "layout-1-study.json",
        "layout-1-study-underfloor.json",
        "layout-1-phases.svg",
        "layout-1-phases-bom.csv",
        "layout-1-phases-parts.csv",
        "layout-1-floor-work.csv",
        "layout-1-power.svg",
        "layout-1-loops.svg",
        "layout-1-sources.svg",
        "layout-1-doors.svg",
        "layout-1-way-in.svg",
        "layout-1-handoff.pdf",
        "layout-1-assumptions.csv",
        "layout-1-sheets.pdf",
        "layout-1-explained.svg",
    ):  # an earlier search's
        (folder / name).unlink(missing_ok=True)
    if made:
        files.append(str(folder / "layout-1.svg"))
        _write(files[-1], svg_file(credited(plan(hall, made[0].design, made[0]))))
        plans = device_plans(made[0])
        if loads := loads_plan(hall, made[0]):
            plans["loads"] = loads
        if (served := made[0].served) and served.power:
            plans["power"] = power_sheet(served, made[0].layout, hall.name)
            if coolant_loops(served):
                plans["loops"] = loops_sheet(served, hall.name)
            if served.sources:
                plans["sources"] = single_line(served.sources, served.power.assumptions, hall.name)
        if made[0].secured:
            plans["doors"] = door_sheet(made[0].secured, hall.name)
        if made[0].ways:
            plans["way-in"] = way_sheet(made[0].ways, hall.name)
        for name, d in plans.items():
            files.append(str(folder / f"layout-1-{name}.svg"))
            _write(files[-1], svg_file(credited(d)))
        tables: dict[str, list[tuple]] = {}
        if hall.fabrics():
            tables["layout-1-cables.csv"] = cable_list(every_cable(hall, made[0].design))
        if hall.cables():
            tables["layout-1-bom.csv"] = bill(hall, made[0].design).rows()
        if phased := made[0].buildout:
            files.append(str(folder / "layout-1-phases.svg"))
            _write(files[-1], svg_file(credited(phase_sheet(phased))))
            bills = [phased.bill(end.number).rows() for end in phased.ends]
            if hall.cables():
                tables["layout-1-phases-bom.csv"] = _by_phase(bills[0][0], [b[1:] for b in bills])
            if made[0].under and len(phased.phases) > 1:
                orders = [phased.floor_work(n) for n in range(2, len(phased.phases) + 1)]
                tables["layout-1-floor-work.csv"] = _by_phase(
                    ("step", "what", "tile", "panel", "cut"), [[], *(w.rows() for w in orders)]
                )
            if args.model:
                tables["layout-1-phases-parts.csv"] = _by_phase(BOM_HEADER, phased.materials)
        for name, rows in tables.items():
            files.append(str(folder / name))
            _write_csv(files[-1], rows)
        files.append(str(folder / "layout-1-overhead.svg"))
        raised = made[0].raised
        above = overhead_section(made[0].layout, floor=raised.floor if raised else None)
        _write(files[-1], svg_file(credited(above)))
        files += _hall_cabling(hall, made[0], args, folder)
        if args.model:
            files += _hall_model(folder, made[0])
    return files


def _by_phase(head: Sequence, phases: Iterable[Iterable[Sequence]]) -> list[tuple]:
    """The rows of each phase in one table, with the phase in its first column."""
    rows = [(n, *row) for n, each in enumerate(phases, 1) for row in each]
    return [("phase", *head), *rows]


def _hall_cabling(hall, made, args, folder: Path) -> list[str]:
    """The best layout's schedule of cable assemblies, and its cables for a tray study."""
    from .planning.floor.assembly_schedule import schedule_pdf
    from .planning.floor.hall_results import every_cable
    from .planning.floor.rules import RuleError
    from .planning.floor.study_file import OVERHEAD, study_files
    from .serialize import dumps

    files, design = [], made.design
    if args.assemblies and hall.cables():
        files.append(str(folder / "layout-1-assemblies.pdf"))
        _write(files[-1], schedule_pdf(hall, every_cable(hall, design)))
    if args.study:
        try:
            phase = made.buildout.of_route if made.buildout else None
            studies = study_files(hall, design.cabling, args.study, phase=phase)
        except RuleError as e:
            raise InputError(str(e)) from None
        for where, records in studies.items():
            end = "" if where == OVERHEAD else f"-{where}"
            files.append(str(folder / f"layout-1-study{end}.json"))
            _write(files[-1], (dumps(records) + "\n").encode())
    return files


def _hall_handoff(hall, made, rules, folder: Path) -> tuple[list[str], dict[str, Any], str]:
    """The sheets for each person who has to agree to the best layout, and the list of what it
    assumes: the files, how many values each person is asked for, and the same in words."""
    from .planning.floor.assumptions import assumptions
    from .planning.floor.handoff import handoff_pdf

    listed = assumptions(hall, made, rules)
    files = [str(folder / "layout-1-handoff.pdf"), str(folder / "layout-1-assumptions.csv")]
    _write(files[0], handoff_pdf(hall, made, rules, listed))
    _write_csv(files[1], listed.rows())
    asked = {who: n for who, values in listed.by_person().items()
             if (n := sum(v.open for v in values))}  # fmt: skip
    data = {"assumed": len(listed.assumed), "confirmed": len(listed.confirmed), "asked": asked}
    people = ", ".join(f"{who} {n}" for who, n in asked.items())
    text = f"To confirm: {len(listed.assumed)} assumed values{f' ({people})' if people else ''}; "
    return files, data, text + f"{len(listed.confirmed)} confirmed."


def _hall_sheets(hall, made, rules, folder: Path) -> tuple[str, dict[str, Any], str]:
    """The best layout as a drawing set: its file, its sheets and what its check found, and the
    same in words."""
    from .planning.floor.hall_set import hall_sheets
    from .planning.floor.rules import RuleError

    try:
        drawn = hall_sheets(hall, made, rules)
    except RuleError as e:
        raise InputError(str(e)) from None
    pages, file = drawn.pages(), str(folder / "layout-1-sheets.pdf")
    _write(file, drawn.pdf(pages))
    found = drawn.check(pages)
    data = {"paper": hall.sheets.paper,
            "sheets": [{"number": s.number, "title": s.title} for s in drawn.sheets],
            "problems": [{"kind": p.kind, "sheets": list(p.refs), "severity": p.severity,
                          "message": p.message} for p in found]}  # fmt: skip
    text = f"Drawing set: {len(pages)} sheets on {hall.sheets.paper}"
    if not found:
        return file, data, text + ", with no problems found."
    return file, data, "\n".join(
        [f"{text}, to look at before it is issued:",
         *(f"{', '.join(map(str, p.refs))}: {p.message}" for p in found)])  # fmt: skip


def _write_csv(path: str, rows: Iterable[Sequence]) -> None:
    table = io.StringIO()
    csv.writer(table, lineterminator="\n").writerows(rows)
    _write(path, table.getvalue().encode())


def _needs_pdf() -> None:
    """Stop before a long search when the PDF asked for can't be written."""
    from importlib.util import find_spec

    if find_spec("reportlab") is None:
        raise InputError("PDF output needs reportlab: pip install ictdesign[pdf]")


def _needs_ifc() -> None:
    """Stop before a long search when the building model it ends in can't be written."""
    from .ifc import require_ifcopenshell

    try:
        require_ifcopenshell()
    except ImportError as e:
        raise InputError(str(e)) from None


def _hall_model(folder: Path, best) -> list[str]:
    """The best layout's parts list and its building model."""
    from .ifc.write import model_to_ifc
    from .parts.assembly import BOM_HEADER
    from .planning.floor.hall_parts import materials, model

    listed, built = folder / "layout-1-parts.csv", folder / "layout-1.ifc"
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows([BOM_HEADER, *materials(best)])
    _write(str(listed), text.getvalue().encode())
    _write(str(built), model_to_ifc(model(best)).to_string().encode())
    return [str(listed), str(built)]


def _hall_data(hall, rules, found, made, advice) -> tuple[dict, str]:
    """What a search found, as data and as text."""
    from .planning.floor.block_totals import BlockTotals, block_table
    from .planning.floor.hall_results import results
    from .planning.floor.rules import measures
    from .planning.floor.search import PAST_COLUMNS

    data = results(hall, rules, found, made)
    unit = {m.name: "" if m.unit in ("areas", "racks") else f" ({m.unit})"
            for m in measures().values()}  # fmt: skip
    asked = [(g.measure, dict(g.args)) for g in rules.goals]
    more = [x for x in rules.limits if (x.measure, dict(x.args)) not in asked]  # each once
    rows = []
    for n, d in enumerate((m.design for m in made), 1):
        got = [d.goals[g.id] for g in rules.goals] + [d.limits[x.id] for x in more]
        row = [n, *(f"{v:.5g}" for v in got), d.left_out]
        if hall.racking:
            r = data["layouts"][n - 1]["racking"]
            row += [r["posts"], f"{r['steel_kg']:.0f}"] if r else ["none works", ""]
        if hall.block:
            row += [str(v) for v in data["layouts"][n - 1]["pods"].values()]
        rows.append(tuple(row))
    if rows:
        head = [x.name + unit[x.measure] for x in (*rules.goals, *more)]
        steel = ("Posts", "Steel (kg)") if hall.racking else ()
        blocks = [b.name for b in hall.block]
        text = _table(rows, ("Layout", *head, "Pods left out", *steel, *blocks))
        if hall.template:
            what = "Its rows" if hall.template.keep == "rows" else "Its rows, pods and MDAs"
            text += (f"\n\nFrom the template {hall.template.layout}. {what} stand as they did, and "
                     "no others were tried.")  # fmt: skip
        else:
            most = _count(found.at_most, "pod")
            text += f"\n\nNo layout under these rules can hold more than {most}."
    else:
        text = f"No layout found meets every limit. {found.reason}".rstrip()
    if len(hall.files) > 1:
        text = f"From {', which extends '.join(hall.files)}.\n\n{text}"
    broke = {x.id: x.name for x in rules.limits} | {PAST_COLUMNS: "no way past a column over a row"}
    if found.broken:
        by = ", ".join(f"{broke[k]} ({n})" for k, n in found.broken.items())
        text += f"\nPlans ruled out by a limit: {by}."
    if totals := data.get("blocks"):
        text += "\n\nEach kind of block in layout 1:\n"
        by_kind = block_table([BlockTotals(**x) for x in totals])
        said = [tuple(r) for r in by_kind.rows if isinstance(r, tuple)]
        text += _table(said, [c.label for c in by_kind.columns])
    if every := data.get("scenarios"):
        lines = [(x["scenario"], x["cables"], x["tray"], x["tray_tier"], f"{x['fill_pct']:.4g}",
                  "" if x["limit_pct"] is None else f"{x['limit_pct']:g}",
                  "yes" if x["keeps"] else "no", x["adds_most"]) for x in every]  # fmt: skip
        text += f"\n\nFabrics in layout 1, planned for {data['planned_for']}:\n"
        text += _table(lines, ("Scenario", "Cables", "Tray nearest its limit", "Tray tier",
                               "Fill (%)", "Limit (%)", "Keeps it", "Adds most"))  # fmt: skip
    if bought := data.get("bill"):
        cables = [(x["fabric"], x["assembly"], x["listed_by"],
                   "" if x["stock_m"] is None else f"{x['stock_m']:g}",
                   f"{x['longest_run_m']:.4g}", x["quantity"]) for x in bought]  # fmt: skip
        columns = ("Fabric", "Assembly", "Listed by", "Stock (m)", "Longest run (m)", "Quantity")
        some = 0 if any(x["fabric"] for x in bought) else 1  # no column when there are no fabrics
        text += "\n\nCables to buy for layout 1:\n"
        text += _table([x[some:] for x in cables], columns[some:])
    if phases := data.get("phases"):
        heads = ["Phase", "Pods", "Cabinets", "Cables", "Tray nearest its limit", "Tray tier",
                 "Fill (%)", "Limit (%)"]  # fmt: skip
        lines = [(x["phase"], len(x["pods"]), x["cabinets"], x["cables"], x.get("tray", ""),
                  x.get("tray_tier", ""), f"{x['fill_pct']:.4g}" if "tray" in x else "",
                  "" if x.get("limit_pct") is None else f"{x['limit_pct']:g}",
                  *([f"{x['it_kw']:,.0f}"] if "it_kw" in x else [])) for x in phases]  # fmt: skip
        if "it_kw" in phases[0]:
            heads.append("IT load (kW)")
        text += "\n\nLayout 1 at the end of each phase:\n" + _table(lines, heads)
    if advice is not None:
        text += f"\n\n{advice}"
        data["advice"] = {
            "goal": advice.goal.id, "target_value": advice.target_value, "met": advice.met,
            "most_pods_possible": advice.at_most, "left": dict(advice.left),
            "options": [{"changes": [{"rule": c.rule.id, "from": c.before, "to": c.value}
                                     for c in o.changes],
                         "result": o.result, "ask": list(o.ask), "value": o.value,
                         "most_pods_possible": o.at_most, "plans_broken": dict(o.broken)}
                        for o in advice.options],
        }  # fmt: skip
    return data, "\n".join([text, *(f"Note: {n}" for n in data["notes"])])


# --- hall-size ----------------------------------------------------------------------------------


def _cmd_hall_size(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .errors import ICTDesignError
    from .planning.floor.brief_blocks import BriefBlock, BriefKind
    from .planning.floor.columns import HallColumnGrid
    from .planning.floor.hall_brief import HallBrief
    from .planning.floor.hall_file import load
    from .planning.floor.hall_size import LEAVES_OUT, hall_sizes, of_each
    from .planning.floor.search import sizes
    from .planning.scorecard import SuLoad
    from .units import length_mm

    kinds: Sequence[BriefKind] = ()
    named = {"system": args.system, "pod_sus": args.pod_sus, "mda_cabinets": args.mda,
             "cooling": args.cooling, "rules": _rule_values(args.rule)}  # fmt: skip
    named = {k: v for k, v in named.items() if v}
    if args.hall and (named or args.block):
        raise InputError("the hall's file has the pod and the rules: leave out --system, --block, "
                         "--pod-sus, --mda, --cooling and --rule, or leave out --hall")  # fmt: skip
    if args.block and (args.system or args.pod_sus):
        raise InputError("each --block says what its pods are: leave out --system and --pod-sus")
    try:
        if args.hall:
            hall, su = load(args.hall), None
            ask = hall.request()
        else:
            # the room is what we are after: any will do to say what a pod is
            brief = HallBrief(50_000, 26_000, **named,
                              blocks=tuple(map(BriefBlock.read, args.block)))  # fmt: skip
            ask = brief.hall().request(brief.ruleset())
            kinds = brief.kinds
            su = None if args.block else SuLoad.of(brief.system)
        columns = None
        if args.column_span:
            columns = HallColumnGrid(length_mm(args.column_span), length_mm(args.column_size))
            err.write("Planning every room around its columns: this can take a few minutes\n")
        racks = ask["racks"]
        if args.pods is None and not racks.mixed:
            raise InputError("say how many pods the hall must hold: ictutils hall-size 8")
        found = hall_sizes(
            sizes(ask["rules"], ask.get("post_gap_mm", 0), ask.get("bay_cabinets", (4,)),
                  rack=ask["rack"], behind_mm=ask.get("behind_mm", 0))[0],
            racks, {} if args.pods is None else args.pods, ask["trays"], columns=columns,
            keep=args.keep,
            step_mm=round(length_mm(args.step)), most_length_mm=round(length_mm(args.longest)),
            most_width_mm=round(length_mm(args.widest)), mda_lines=ask["mda_lines"],
        )  # fmt: skip
        if args.out:
            found.drawing().save(args.out)
    except (ICTDesignError, ValueError, OSError, ImportError) as e:
        raise InputError(str(e)) from None
    mix = dict(found.kinds)
    data: dict[str, Any] = {
        "pods": found.pods, **({"kinds": mix} if mix else {"pod_cabinets": racks.racks}),
        "found": found.found,
        "options": [{"length_mm": o.length_mm, "width_mm": o.width_mm, "area_m2": o.area_m2,
                     "ratio": round(o.ratio, 2), "pods": o.pods,
                     **({"kinds": o.kinds, "more_of": o.more_of} if mix else {}),
                     "cabinets_pct": round(o.cabinets_pct, 1), "open": o.open,
                     "more_mm": o.more_mm, "more_pods": o.more_pods} for o in found.options],
        "leaves_out": list(LEAVES_OUT), "files": [args.out] if args.out else [],
    }  # fmt: skip
    asked = of_each(mix) or _count(found.pods, "pod")
    text = asked if mix else f"{asked} of {_count(racks.racks, 'cabinet')}"
    if su:
        data["gpus"] = found.pods * racks.sus * su.gpus
        data["it_mw"] = found.pods * racks.sus * su.it_kw / 1000
    elif kinds:
        data["gpus"] = sum(mix[k.name] * k.gpus for k in kinds)
        data["it_mw"] = sum(mix[k.name] * k.it_kw for k in kinds) / 1000
    if su or kinds:
        text += f": {data['gpus']:,} GPUs, "
        text += f"{fmt(data['it_mw'], 'it_mw', places=1)} MW in the compute racks"
    rows = [(n, f"{o.length_mm / 1000:g} x {o.width_mm / 1000:g} m",
             f"{fmt(o.area_m2, 'area_m2', False, commas=True, places=0)} m²",
             f"{o.ratio:.1f}", of_each(o.kinds) or o.pods,
             fmt(o.cabinets_pct, 'cabinets_pct', places=0), o.open,
             f"{o.more_mm / 1000:g} m longer: {o.more_pods} {o.more_of}".rstrip() if o.more_mm
             else "none near")
            for n, o in enumerate(found.options, 1)]  # fmt: skip
    text += "\n\n" + _table(rows, ("", "Along the rows x across", "Floor", "Shape", "Pods",
                                   "Cabinets", "Left over", "More pods"))  # fmt: skip
    text += f"\n\nThe least floor first, {len(rows)} of {_count(found.found, 'size')} that hold "
    text += f"{asked}."
    text += "\nShape: the longer side over the shorter one. Cabinets: the share of the floor under "
    text += "them.\nLeft over: places in the rows that no pod uses."
    if columns:
        text += "\nThe columns are assumed, and a room no wider than the span has none: the "
        text += "structural engineer has to confirm them."
    text += "\nNot counted:\n" + "\n".join(f"- {x}" for x in LEAVES_OUT)
    if args.out:
        text += f"\nWritten: {args.out}"
    if not args.hall:
        data["next"] = _brief_for(found.options[0], columns, args)
        text += f"\nNext, with a door at each end corridor: {data['next']}"
    _emit(out, data, args.json, text)
    return PASS


def _brief_for(o, columns, args) -> str:
    """The command that starts the hall's file for a size, with a door in line with its first
    corridor and one with its last."""
    import shlex

    from .planning.floor.columns import column_grid
    from .planning.floor.hall_brief import DOOR_MM

    def m(mm: float) -> str:
        return f"{mm / 1000:.6g} m"

    words = ["ictutils", "hall-brief", "hall-1", "--length", m(o.length_mm), "--width",
             m(o.width_mm)]  # fmt: skip
    ends = [(a + b - DOOR_MM) / 2 for a, b in (o.corridors_mm[0], o.corridors_mm[-1])]
    for wall, at in zip(("north", "south"), ends, strict=True):
        words += ["--door", f"{wall} {m(at)}"]
    if columns:
        grid = column_grid(columns, o.room.floor.outline)
        if o.plan.rows.room.columns:
            words += ["--column-rows", str(len(grid.spans_y_mm) - 1), "--column-bay",
                      m(grid.spans_x_mm[0]), "--column-size", m(columns.size_mm)]  # fmt: skip
    for option in ("system", "pod_sus", "mda", "cooling"):
        if value := getattr(args, option):
            words += [f"--{option.replace('_', '-')}", str(value)]
    for kind in args.block:
        many = "count" in kind or "at-least" in kind
        words += ["--block", kind if many else f"{kind}, at-least={args.pods}"]
    for rule in args.rule:
        words += ["--rule", rule]
    return shlex.join(words)


def _rule_values(given: list[str]) -> dict[str, float]:
    """Values for rules, from ``ID=VALUE``."""
    rules = {}
    for text in given:
        rule, _, value = text.partition("=")
        try:
            rules[rule.strip()] = float(value)
        except ValueError:
            raise InputError(f"--rule {text}: give a rule's id and a number: walk=60") from None
    return rules


# --- hall-brief ---------------------------------------------------------------------------------


def _cmd_hall_brief(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from dataclasses import asdict

    from .errors import ICTDesignError
    from .planning.floor.brief_blocks import POD_SUS, BriefBlock
    from .planning.floor.hall_brief import SYSTEM, BriefDoor, HallBrief
    from .planning.floor.hall_cabinets import load as load_cabinets
    from .units import length_mm

    sizes = {"length_mm": args.length, "width_mm": args.width, "ceiling_mm": args.ceiling,
             "column_bay_mm": args.column_bay, "column_mm": args.column_size}  # fmt: skip
    rules = _rule_values(args.rule)
    if args.system and args.cabinets:
        raise InputError("give a GPU system or your own cabinets: leave out --system or --cabinets")
    if args.block and (args.system or args.cabinets or args.pod_sus is not None):
        raise InputError("each --block says what its pods are: leave out --system, --cabinets and "
                         "--pod-sus")  # fmt: skip
    try:
        brief = HallBrief(
            **{k: length_mm(v) for k, v in sizes.items()},
            column_rows=args.column_rows, doors=tuple(BriefDoor.read(d) for d in args.door),
            system=args.system or SYSTEM, pod_sus=POD_SUS if args.pod_sus is None else args.pod_sus,
            mda_cabinets=args.mda,
            cabinets=load_cabinets(args.cabinets) if args.cabinets else None,
            cooling=args.cooling, rules=rules, name=args.name,
            blocks=tuple(map(BriefBlock.read, args.block)),
        )  # fmt: skip
        every = brief.assumptions()
        files = [str(p) for p in brief.write(args.folder)]
        more = _another_door(brief, err) if args.another_door else None
    except (ICTDesignError, ValueError, OSError) as e:
        raise InputError(str(e)) from None
    kinds = [k.row() for k in brief.kinds]
    rows: list[tuple[str, ...]]
    rows = [(a.how, a.name, a.value, a.ask, a.rule) for a in every]
    heads: tuple[str, ...] = ("How", "What", "Value", "Confirm with", "Rule")
    text = ""
    if kinds:
        rows = [(a.block or "The hall", *r) for a, r in zip(every, rows, strict=True)]
        heads = ("Kind of pod", *heads)
        text = _kinds_table(kinds) + "\n\n"
    text += _table(rows, heads)
    text += f"\n\nWritten: {', '.join(files)}\nNext: ictutils hall-plan {files[0]} -o "
    text += str(Path(args.folder) / "layouts")
    text += "\nAn early plan. It leaves out:\n" + "\n".join(
        f"- {x}" for x in brief.leaves_out)  # fmt: skip
    data: dict[str, Any] = {"files": files, "pod_gpus": brief.pod_gpus,
                            "leaves_out": list(brief.leaves_out),
                            "assumptions": [asdict(a) for a in every]}  # fmt: skip
    if kinds:
        data["kinds"] = kinds
    if more:
        data |= more[0]
        text += f"\n{more[1]}"
    _emit(out, data, args.json, text)
    return PASS


def _kinds_table(kinds: list[dict[str, Any]]) -> str:
    """What one pod of each kind comes to, and how many the hall gets."""
    return _table([(k["name"], k["asked"], k["cabinets"], k["kept"], f"{k['gpus']:,}",
                    fmt(k["it_kw"], "it_kw", commas=True, places=0)) for k in kinds],
                  ("Kind of pod", "How many", "Cabinets in each", "Kept for cooling", "GPUs",
                   "IT load"))  # fmt: skip


def _another_door(brief, err) -> tuple[dict, str]:
    """What one more door would do for the hall, as data and as text."""
    err.write("Searching the hall as it is, then with a door in each wall\n")
    try:
        now = brief.search().designs if brief.doors else ()
    except ValueError as e:
        raise InputError(str(e)) from None
    pods = len(now[0].plan.pods) if now else 0
    has = f"The hall holds {_count(pods, 'pod')}" if pods else "No layout meets every limit"
    if not (found := brief.another_door(pods)):
        data = {"pods": pods, "another_door": None}
        return data, f"{has}, and one more door in the middle of a wall doesn't help."
    door, with_it = found
    data = {"wall": door.wall, "at_mm": door.at_mm, "pods": with_it}
    return {"pods": pods, "another_door": data}, (
        f"{has}. One more door in the {door.wall} wall, {door.at_mm / 1000:g} m along, "
        f"gives {with_it}."
    )


# --- hall-ifc -----------------------------------------------------------------------------------


def _layout(path: str, stdin: TextIO):
    from .serialize import SerializationError, loads
    from .spaces.floor import Layout

    try:
        layout = loads(_read(path, stdin))
    except (SerializationError, ValueError) as e:
        raise InputError(f"{path} is not a layout: {e}") from None
    if not isinstance(layout, Layout):
        raise InputError(f"{path} is a {type(layout).__name__}, not a layout, such as the "
                         "layout-1.json that hall-plan writes")  # fmt: skip
    return layout


def _cmd_hall_check(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .errors import ICTDesignError
    from .planning.floor.recheck import recheck, saved_layouts, write_index
    from .serialize import dumps

    if args.columns is not None:
        if args.building or args.out:
            raise InputError("--columns checks layouts in the room they are in: leave --building "
                             "and --out out")  # fmt: skip
        return _hall_columns(args, out, stdin)
    if args.out and not args.building:
        raise InputError("--out is for the layouts in a newer model: give that with --building")
    if args.out and Path(args.out).resolve().is_relative_to(Path(args.folder).resolve()):
        raise InputError("--out writes the layouts of a newer model: give another folder, so that "
                         "the ones you have stay as they are")  # fmt: skip
    if args.building:
        if not Path(args.building).is_file():
            raise InputError(f"cannot read {args.building}: no such file")
        _needs_ifc()
    try:
        saved = saved_layouts(args.folder)
    except (ICTDesignError, OSError) as e:
        raise InputError(str(e)) from None
    if not saved:
        raise InputError(f"there are no layouts in {args.folder}, such as hall-plan writes")
    rows: list[tuple] = []
    data: list[dict[str, Any]] = []
    for s in saved:
        file, at = s.path.relative_to(args.folder).as_posix(), s.building
        fill = "" if s.fullest_pct is None else f"{s.fullest_pct:g}"
        rows.append((at.file if at else "made up", at.story if at else "", at.room if at else "",
                     s.layout.name, s.pods, fill, s.layout.mirrored_from, file))  # fmt: skip
        data.append({"file": file, "name": s.layout.name, "pods": s.pods,
                     "fullest_tray_pct": s.fullest_pct,
                     "building": None if at is None else {
                         "file": at.file, "story": at.story, "room": at.room},
                     "mirrored_from": s.layout.mirrored_from or None})  # fmt: skip
    some = 7 if any(r[6] for r in rows) else 6  # no column when nothing is mirrored
    head = ("Building", "Story", "Hall", "Layout", "Pods", "Fullest tray (%)", "Mirrored from")
    text = _table([(*r[:some], r[7]) for r in rows], (*head[:some], "File"))
    if not args.building:
        _emit(out, {"layouts": data}, args.json, text)
        return PASS
    folder, fits = Path(args.out) if args.out else None, True
    written: dict[Path, list[tuple[Path, int, float | None]]] = {}
    for s, entry in zip(saved, data, strict=True):
        text += f"\n\n{entry['file']} in {Path(args.building).name}\n"
        if s.building is None and not any(x.source_id for x in s.layout.spaces):
            entry["check"] = None
            text += "Its room is made up, so there is nothing to check."
            continue
        try:
            r = recheck(s.layout, args.building)
        except (ICTDesignError, ValueError, RuntimeError) as e:
            entry["check"], fits = {"fits": False, "problems": [str(e)]}, False
            text += str(e)
            continue
        fits &= r.fits
        entry["check"] = {
            "fits": r.fits, "newer": r.newer, "changes": [c.message for c in r.changes],
            "moved_mm": list(r.moved_mm), "problems": [p.message for p in r.problems],
            "notes": list(r.notes),
        }  # fmt: skip
        text += str(r)
        if folder:
            to = folder / entry["file"]
            to.parent.mkdir(parents=True, exist_ok=True)
            _write(str(to), (dumps(r.layout) + "\n").encode())
            written.setdefault(to.parent, []).append((to, s.pods, s.fullest_pct))
    for where, those in written.items():
        write_index(where, those)
    _emit(out, {"layouts": data, "fits": fits}, args.json, text)
    return PASS if fits else FAIL


def _hall_columns(args: argparse.Namespace, out: TextIO, stdin: TextIO) -> int:
    """What the columns are in the way of, in every layout of a folder, or in one file."""
    from .errors import ICTDesignError
    from .planning.floor.column_checks import check_columns
    from .planning.floor.recheck import saved_layouts
    from .planning.floor.rules import load

    path = Path(args.folder)
    try:
        rules = load(args.columns) if args.columns else None
        if path.suffix.casefold() == ".ifc":
            _needs_ifc()
            layouts = {path.name: _hall_model_layout(args.folder)}
        elif path.is_file():
            layouts = {path.name: _layout(args.folder, stdin)}
        else:
            layouts = {s.path.relative_to(path).as_posix(): s.layout for s in saved_layouts(path)}
        found = {name: check_columns(layout, rules=rules) for name, layout in layouts.items()}
    except (ICTDesignError, OSError) as e:
        raise InputError(str(e)) from None
    if not layouts:
        raise InputError(f"there are no layouts in {args.folder}, such as hall-plan writes")
    data, lines = [], []
    for name, hits in found.items():
        columns = sum(k.kind == "column" for k in layouts[name].floor.keepouts)
        data.append({"file": name, "columns": columns, "problems": [
            {"kind": h.kind, "column": h.column, "what": h.what, "distance_mm": h.distance_mm,
             "keep_mm": h.keep_mm, "message": str(h)} for h in hits]})  # fmt: skip
        lines += [f"{name}, {_count(columns, 'column')}:",
                  *(f"- {h}" for h in hits)]  # fmt: skip
        if not hits:
            lines[-1] += " nothing is in the way of any." if columns else " nothing to check."
    fits = not any(found.values())
    _emit(out, {"layouts": data, "fits": fits}, args.json, "\n".join(lines))
    return PASS if fits else FAIL


def _cmd_hall_ifc(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from dataclasses import asdict

    from .errors import ICTDesignError
    from .ifc.beside import change_counts, change_rows, part_changes, write_ifc_beside

    if args.changes and not args.since:
        raise InputError("--changes lists what changed since a layout: give that one with --since")
    layout = _layout(args.layout, stdin)
    since = _layout(args.since, stdin) if args.since else None
    if not Path(args.building).is_file():
        raise InputError(f"cannot read {args.building}: no such file")
    try:
        host = write_ifc_beside(layout, args.out, args.building, story=args.story,
                                scope=args.scope, schema=args.schema or "", since=since,
                                issued=args.date, notice=args.notice)  # fmt: skip
        changes = part_changes(since, layout, host.scope) if since is not None else []
    except (ICTDesignError, ValueError, OSError) as e:
        raise InputError(str(e)) from None
    files = [args.out]
    on = f"{host.story.name}, {host.space}" if host.space else host.story.name
    text = (f"{_count(len(layout.racks), 'cabinet')} and {_count(len(layout.pathways), 'pathway')} "
            f"on {on} of {host.file}")  # fmt: skip
    if since is not None:
        counts = [f"{part}, {kind}: {n:,}" for (part, kind), n in change_counts(changes).items()]
        text += f"\nSince {args.since}: " + ("; ".join(counts) or "no changes")
        if changes:
            text += "\n" + _table([(c.kind, c.message, c.global_id) for c in changes[:_SHOWN]],
                                  ("Change", "What changed", "GlobalId"))  # fmt: skip
        if len(changes) > _SHOWN:
            text += f"\n{len(changes) - _SHOWN:,} more lines: --changes writes them all"
    if args.changes:
        table = io.StringIO()
        csv.writer(table, lineterminator="\n").writerows(change_rows(changes))
        _write(args.changes, table.getvalue().encode())
        files.append(args.changes)
    data = {"building": host.file, "story": host.story.name, "space": host.space,
            "scope": host.scope, "cabinets": len(layout.racks), "pathways": len(layout.pathways),
            "changes": None if since is None else [asdict(c) for c in changes],
            "files": files}  # fmt: skip
    _emit(out, data, args.json, f"{text}\nWritten: {', '.join(files)}")
    return PASS


# --- hall-netbox and hall-bom ------------------------------------------------------------


def _csv_file(path: str, rows) -> None:
    table = io.StringIO()
    csv.writer(table, lineterminator="\n").writerows(rows)
    _write(path, table.getvalue().encode())


def _cmd_hall_netbox(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .errors import ICTDesignError
    from .planning.floor.hall_netbox import hall_netbox, import_tables, left_to_add

    layout = _layout(args.layout, stdin)
    there = [_layout(x, stdin) for x in args.after]
    try:
        data = hall_netbox(layout, args.site, hall=args.hall, status=args.status)
        data = left_to_add(data, [hall_netbox(x, args.site) for x in there])
        folder = Path(args.out)
        folder.mkdir(parents=True, exist_ok=True)
    except ICTDesignError as e:
        raise InputError(str(e)) from None
    except OSError as e:
        raise InputError(f"cannot write {args.out}: {e.strerror}") from None
    if any(folder.iterdir()):
        raise InputError(f"{args.out} has files in it: give a new or empty folder, so no file of "
                         "an earlier export is imported with these")  # fmt: skip
    rows, files = [], []
    for name, table in import_tables(data).items():
        files.append(str(folder / name))
        _csv_file(files[-1], table)
        rows.append((name, len(table) - 1))
    text = _table(rows, ("Import in this order", "Objects"))
    text += f"\nThe site {args.site} has to be in NetBox first."
    if n := len(data.get("devices", [])):
        text += f"\n{_count(n, 'device')} in the cabinets left out: their types come first."
    _emit(out, {"site": args.site, "objects": {k: len(v) for k, v in data.items()},
                "files": files}, args.json, f"{text}\nWritten in {args.out}")  # fmt: skip
    return PASS


def _cmd_hall_bom(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from dataclasses import asdict

    from .errors import ICTDesignError
    from .parts.prices import PriceList
    from .planning.floor.cable_bom import read_bill
    from .planning.floor.part_list import part_list, part_rows
    from .planning.floor.quantities import priced_rows, quantities

    layout = _layout(args.layout, stdin)
    try:
        bill = read_bill(_read(args.cables, stdin)) if args.cables else None
        got = quantities(layout, bill)
        priced = got.priced(PriceList.from_csv(_read(args.prices, stdin))) if args.prices else None
    except ICTDesignError as e:
        raise InputError(str(e)) from None
    table = got.rows() if priced is None else priced_rows(priced)
    notes = list(got.notes)
    if priced is not None:
        bare = [str(p.refs[0]) for p in priced.problems if p.kind == "no-price"]
        if bare:
            notes.append(f"{_count(len(bare), 'part')} with no price in the list: "
                         f"{'; '.join(bare)}.")  # fmt: skip
        notes += [p.message for p in priced.problems if p.kind != "no-price"]
    data: dict[str, Any] = {"lines": [asdict(x) for x in got.lines], "notes": notes, "files": []}
    files: list[str] = data["files"]
    if priced is None:
        lines = [(x.section, f"{round(x.quantity, 1):,}", x.unit, x.part, x.used_for)
                 for x in got.lines]  # fmt: skip
        text = _table(lines, ("Section", "Quantity", "Unit", "Part", "For"))
    else:
        data["totals"] = {k: str(v) for k, v in priced.totals.items()}
        data["complete"] = priced.complete
        text = _table([(r.line.part, f"{round(r.line.quantity, 1):,}", r.line.unit,
                        *((f"{r.price.unit_price:,}", f"{r.amount:,}", r.price.currency)
                          if r.price and r.amount is not None else ("", "", "")))
                       for r in priced.rows],
                      ("Part", "Quantity", "Unit", "Unit price", "Amount", "Currency"))  # fmt: skip
        whole = "" if priced.complete else ", without the parts that have no price"
        text += "".join(f"\nTotal: {v:,} {k}{whole}" for k, v in sorted(priced.totals.items()))
    text += "".join(f"\nNote: {n}" for n in notes)
    if args.out:
        _csv_file(args.out, table)
        files.append(args.out)
    if args.parts:
        _csv_file(args.parts, part_rows(part_list(layout)))
        files.append(args.parts)
    if files:
        text += f"\nWritten: {', '.join(files)}"
    _emit(out, data, args.json, text)
    return PASS


# --- hall-profile -------------------------------------------------------------------------------


def _cmd_hall_profile(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .errors import ICTDesignError
    from .planning.floor.hall_file import load
    from .planning.platform_profiles import check_hall, check_platform, platforms

    if args.list:
        every = [(p.slug, p.name, str(len(p.attributes))) for p in platforms().values()]
        data = {"platforms": [{"slug": a, "name": b, "attributes": int(n)} for a, b, n in every]}
        _emit(out, data, args.json, _table(every, ("Platform", "Name", "Attributes")))
        return PASS
    if not args.layout or not args.profile:
        raise InputError("give the layout and --profile, or --list to see the platforms")
    layout = _layout(args.layout, stdin)
    dock = tuple(args.dock_mm) if args.dock_mm else None
    try:
        if args.hall:
            found = check_hall(load(args.hall), layout, args.profile, dock_mm=dock)
        else:
            found = check_platform(layout, args.profile, dock_mm=dock)
    except (ICTDesignError, OSError) as e:
        raise InputError(str(e)) from None
    wrong = found.problems(args.grade)
    text = _table(found.table(), ("Clause", found.platform.name, "Hall", "Asked for", "Grade"))
    text += "".join(f"\n{p}" for p in wrong)
    text += "".join(f"\nNote: {f.attribute.name}: {f.note}" for f in found.findings if f.note)
    data = found.to_data() | {"problems": [str(p) for p in wrong]}
    _emit(out, data, args.json, text)
    return FAIL if any(p.is_error or args.strict for p in wrong) else PASS


# --- hall-score ---------------------------------------------------------------------------------


def _cmd_hall_score(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .errors import ICTDesignError
    from .planning.floor.hall_file import load
    from .planning.floor.search import search
    from .planning.scorecard import SuLoad, compare, score_hall, score_sheets

    if len(args.halls) > 2:
        raise InputError("give one hall's file, or two to compare")
    if (args.su_gpus is None) != (args.su_kw is None) or (args.ra and args.su_gpus is not None):
        raise InputError("say what an SU holds with --ra, or with --su-gpus and --su-kw together")
    picks = args.layout or [1] * len(args.halls)
    halls = args.halls * len(picks) if len(args.halls) == 1 else args.halls
    if len(halls) != len(picks) or len(picks) > 2:
        raise InputError("give --layout once for each layout, two at most")
    scores = []
    rows: list[tuple[str, ...]]
    try:
        su = SuLoad.of(args.ra) if args.ra else None
        if args.su_gpus is not None:
            su = SuLoad(args.su_gpus, args.su_kw, "as given")
        read = {}
        for file, n in zip(halls, picks, strict=True):
            if file not in read:
                hall = load(file)
                read[file] = hall, search(**hall.request(), workers=args.workers,
                                          folder=args.searched)  # fmt: skip
            hall, found = read[file]
            scores.append(score_hall(hall, found, n - 1, su=su, rack_kg=_weights(args.rack_kg),
                                     floor_rating_kn_m2=args.floor_rating))  # fmt: skip
    except (ICTDesignError, OSError) as e:
        raise InputError(str(e)) from None
    if args.out:
        _write(args.out, score_sheets(*scores).pdf())
    if len(scores) == 2:
        c = compare(*scores)
        data = c.to_data()
        rows = [(r.name + (f" ({r.unit})" if r.unit else ""), *r.values, r.difference,
                 "" if r.better is None else "AB"[r.better]) for r in c.rows]  # fmt: skip
        text = _table(rows, ("Measure", "A", "B", "B less A", "Better"))
        text += "".join(f"\n{x} is {s.name}." for x, s in zip("AB", scores, strict=True))
    else:
        s = scores[0]
        data = s.to_data()
        rows = [(m.name + (f" ({m.unit})" if m.unit else ""), m.text,
                 ", ".join(x for x in ("assumed" if m.assumed else "", m.note) if x))
                for m in s.measures]  # fmt: skip
        text = _table(rows, (s.name, "", "Note"))
    text += "\n"
    taken: dict[str, None] = {}
    for x, s in zip("AB", scores, strict=False):
        which = f"{x}: " if len(scores) == 2 else ""
        text += f"\n{which}What limited the count: {s.limited_by}"
        text += "".join(f"\n{which}Problem: {p}" for p in s.problems)
        taken |= dict.fromkeys(f"\nAssumed: {a.item}: {a.value} ({a.basis}). To confirm: "
                               f"{a.confirm}." for a in s.assumptions)  # fmt: skip
    text += "".join(taken)
    data["files"] = [args.out] if args.out else []
    if args.out:
        text += f"\nWritten: {args.out}"
    _emit(out, data, args.json, text)
    return PASS if all(s.ok for s in scores) else FAIL


def _weights(given: list[str]) -> dict[str, float]:
    """What cabinets weigh, from ``KIND=KG``."""
    out = {}
    for x in given:
        kind, _, kg = x.partition("=")
        try:
            out[kind] = float(kg)
        except ValueError:
            raise InputError(f"--rack-kg {x}: write a kind of cabinet and its weight, such as "
                             "GPU*=1472") from None  # fmt: skip
    return out


# --- packages -----------------------------------------------------------------------------------


def _open_package(path: str, *, broken: bool = False):
    from . import package, script

    try:
        if Path(path).suffix == ".py":  # a design written in Python: run it, with its versions
            return script.read(path, broken=broken)
        return package.load(path)
    except script.ScriptError as e:
        raise InputError(str(e)) from None
    except package.PackageError as e:
        raise InputError(f"{path}: {e}") from None
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}") from None


def _any_design(path: str, stdin):
    """A design to validate, and what to call it: a package, or one record saved as JSON."""
    from . import serialize

    if path != "-" and Path(path).suffix != ".json":
        p = _open_package(path)
        return p, p.name or Path(path).stem
    try:
        return serialize.loads(_read(path, stdin)), "Design" if path == "-" else Path(path).stem
    except serialize.SerializationError as e:
        raise InputError(f"{path}: {e}") from None


def _rules(name: str):
    """A rule file, or one of the library's checklists by its name."""
    from . import audit, provisions
    from .data import DataError

    try:
        if name in audit.checklists():
            return audit.checklist(name)
        return provisions.load(name)
    except DataError as e:
        raise InputError(str(e)) from None
    except OSError as e:
        raise InputError(f"cannot read {name}: {e.strerror}") from None


def _cmd_validate(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .design_validation import validate
    from .errors import ICTDesignError

    design, name = _any_design(args.file, stdin)
    rules = [_rules(r) for r in args.rules]
    try:
        found = validate(design, rules=rules, name=name)
    except ICTDesignError as e:
        raise InputError(str(e)) from None
    if args.csv and args.csv != "-":
        _write(args.csv, found.csv().encode())
    if args.csv == "-" and not args.json:
        out.write(found.csv())
    else:
        _emit(out, found.to_dict(), args.json, str(found))
    return FAIL if not found.ok or (args.strict and found.of("not-known")) else PASS


def _said(p, where: str, args, out, err) -> int:
    from . import package, serialize

    found = package.check(p)
    for x in found:
        err.write(f"{x}\n")
    if p.unknown:
        err.write(f"Kept as they are, from a newer ictdesign: {', '.join(p.unknown)}\n")
    held = {path: serialize.model_name(r) for path, r in p.records.items()}
    held |= dict.fromkeys(p.files, "file")
    text = "\n".join([f"{p.name or 'Design'}: {where}", *(f"  {n}" for n in sorted(held))])
    _emit(out, {"name": p.name, "written": where, "holds": held}, args.json, text)
    return FAIL if found else PASS


def _cmd_pack(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from . import package

    p = _open_package(args.folder)
    where = args.out or f"{Path(args.folder).resolve().name}.ict"
    _write(where, package.dumps(p))
    return _said(p, where, args, out, err)


def _cmd_unpack(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from . import package

    p = _open_package(args.file)
    where = args.out or str(Path(args.file).with_suffix(""))
    try:
        package.save_folder(p, where)
    except OSError as e:
        raise InputError(f"cannot write {where}: {e.strerror}") from None
    return _said(p, where, args, out, err)


def _save_over(p, path: str) -> None:
    from . import package, script

    try:
        package.update(p, script.package_path(path) if Path(path).suffix == ".py" else path)
    except OSError as e:
        raise InputError(f"cannot write {path}: {e.strerror}") from None


def _date(given: str | None) -> str:
    """The date of a new version: the one given, else ``SOURCE_DATE_EPOCH``, else today."""
    if given is not None:
        return given
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        return _dt.datetime.fromtimestamp(int(epoch), _dt.UTC).date().isoformat()
    return _dt.date.today().isoformat()


def _line(v) -> str:
    said = [v.name, v.date, v.by, v.purpose or v.kind, v.note]
    return "  ".join(x for x in said if x)


def _cmd_version(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from . import versions

    p = _open_package(args.file)
    try:
        p = versions.save(p, args.name, purpose=getattr(args, "purpose", ""),
                          date=_date(args.date), by=args.by, note=args.note)  # fmt: skip
    except versions.VersionError as e:
        raise InputError(str(e)) from None
    _save_over(p, args.file)
    v = versions.versions(p)[-1]
    _emit(out, {"id": v.id, "kind": v.kind, **_record_data(v)}, args.json, f"Saved {_line(v)}")
    return PASS


def _record_data(v) -> dict:
    from . import serialize

    return serialize.to_dict(v)


def _cmd_versions(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from . import versions

    p = _open_package(args.file)
    found, wrong, new = versions.versions(p), versions.check(p), versions.unsaved(p)
    for x in wrong:
        err.write(f"{x}\n")
    lines = [_line(v) for v in found] or ["No versions yet."]
    if found:
        lines.append(f"Changed since {found[-1].name}: {', '.join(new) or 'nothing'}")
    data = {"versions": [{"id": v.id, "kind": v.kind, **_record_data(v)} for v in found],
            "unsaved": list(new), "problems": [str(x) for x in wrong]}  # fmt: skip
    _emit(out, data, args.json, "\n".join(lines))
    return FAIL if wrong else PASS


def _cmd_diff(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from dataclasses import asdict

    from . import versions

    p = _open_package(args.file)
    found = versions.versions(p)
    if not found:
        raise InputError(f"{args.file} has no versions yet.")
    old = args.old or found[-1].name
    try:
        was = versions.at(p, old)
        now = versions.at(p, args.new) if args.new else p
    except versions.VersionError as e:
        raise InputError(str(e)) from None
    changes = versions.diff(was, now)
    title = f"From {old} to {args.new or 'now'}:"
    text = [title, *(f"  {c.message}" for c in changes)] if changes else [f"{title} no changes"]
    _emit(out, {"from": old, "to": args.new or "", "changes": [asdict(c) for c in changes]},
          args.json, "\n".join(text))  # fmt: skip
    return PASS


def _cmd_restore(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from . import script, versions

    p = _open_package(args.file, broken=True)
    had = len(versions.versions(p))
    try:
        p = versions.restore(p, args.name, date=_date(args.date), by=args.by)
    except versions.VersionError as e:
        raise InputError(str(e)) from None
    _save_over(p, args.file)
    if Path(args.file).suffix == ".py":
        script.write_sources(p, args.file)
    made = [v.name for v in versions.versions(p)[had:]]
    text = f"The design is as it was in {args.name}. Saved: {', '.join(made)}"
    _emit(out, {"restored": args.name, "saved": made}, args.json, text)
    return PASS


# --- the design a drawing carries ----------------------------------------------------------------


def _holds(model) -> str:
    """A model in a few words: ``design “Level 1”: 1 rack, 2 devices, 1 cable``."""
    from .design import Design
    from .serialize import model_name
    from .spaces.floor import Layout

    name = getattr(model, "name", "")
    said = model_name(model) + (f" “{name}”" if isinstance(name, str) and name else "")
    if isinstance(model, Layout):
        counts = [(len(model.spaces), "space"), (len(model.racks), "rack"),
                  (len(model.pathways), "pathway"), (len(model.outlets), "outlet"),
                  (len(model.devices), "device")]  # fmt: skip
    elif isinstance(model, Design):
        counts = [(len(model.spaces), "space"), (len(model.racks), "rack"),
                  (sum(len(r.devices) for r in model.racks), "device"),
                  (len(model.cables), "cable")]  # fmt: skip
    else:
        return said
    return f"{said}: {', '.join(_count(n, one) for n, one in counts if n) or 'empty'}"


def _save_embedded(one, path: str, out) -> None:
    """The records as one JSON file, or as a ``*.ict`` package; ``-`` prints the JSON."""
    from . import package, serialize

    version = one.version
    records = [r for r in one.records if r is not version]
    if path.endswith(".ict"):
        name = next((n for r in records if isinstance(n := getattr(r, "name", ""), str) and n),
                    "")  # fmt: skip
        try:
            if version is None:
                held = package.package(name, *records)
            else:  # each record under the name the version has it by
                paths = {digest: file for file, digest in version.files.items()}
                held = package.Package(name, {paths[serialize.content_hash(r)]: r
                                              for r in records})  # fmt: skip
            data = package.dumps(held)
        except package.PackageError as e:
            raise InputError(str(e)) from None
        _write(path, data)
        return
    if len(records) > 1:
        raise InputError(f"the design holds {len(records)} records; write it to a .ict file")
    text = serialize.dumps(records[0]).rstrip("\n") + "\n"
    if path == "-":
        out.write(text)
    else:
        _write(path, text.encode("utf-8"))


def _recovery(args, out, data: bytes) -> int:
    """The report on what is left of a design, with the designs in ``--known`` to look among."""
    from dataclasses import asdict

    from .draw import embed, recover

    known: dict[str, Any] = {}
    try:
        for path in args.known or ():
            found = recover.designs_in(path)
            several = len(args.known) > 1
            known |= {str(Path(path) / n) if several else n: m for n, m in found.items()}
        r = recover.recover(data, known=known)
    except embed.EmbedError as e:
        raise InputError(f"{args.file}: {e}") from None
    except ImportError as e:
        raise InputError(str(e)) from None
    said = {"level": r.level, "advice": r.advice, "ids": list(r.ids),
            "carriers": [asdict(c) for c in r.carriers],
            "known": [{"name": k.name, "by": k.by, "share": _r(k.share)} for k in r.known],
            "parts": [{**asdict(p), "data": dict(p.data)} for p in r.parts],
            "layers": list(r.layers), "words": list(r.words)}  # fmt: skip
    _emit(out, said, args.json, str(r))
    return PASS if r.designs or r.source else FAIL


def _cmd_design(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .draw import embed
    from .serialize import model_name

    if args.parts and not args.strip:
        raise InputError("--parts goes with --strip")
    if args.out == "-" and args.json:
        raise InputError("-o - and --json both print; use one")
    data = _read_bytes(args.file, stdin)
    if args.recover or args.known:
        if args.out or args.strip or args.id or args.fail_on_change:
            raise InputError("--recover only reports; run it without -o, --strip, --id or "
                             "--fail-on-change")  # fmt: skip
        return _recovery(args, out, data)
    try:
        if args.strip:
            stripped = embed.strip_design(data, parts=args.parts)
        found = embed.read_designs(data)
    except embed.EmbedError as e:
        raise InputError(f"{args.file}: {e}") from None
    except ImportError as e:
        raise InputError(str(e)) from None
    want = args.id.lower().removeprefix("ict-").replace("-", "")
    chosen = [e for e in found if want in ("", e.id)]
    if args.id and not chosen:
        raise InputError(f"{args.file} carries no design {args.id}; it carries "
                         f"{', '.join(e.id for e in found) or 'none'}")  # fmt: skip
    if args.out and len(chosen) > 1:
        raise InputError(f"{args.file} carries {len(chosen)} designs; choose one with --id: "
                         f"{', '.join(e.id for e in chosen)}")  # fmt: skip
    if args.out and chosen:
        _save_embedded(chosen[0], args.out, out)
    if args.strip:
        _write(args.strip, stripped)
    lines = []
    says = {True: "as it was when the design went in", None: "can't tell if it was edited",
            False: "changed since the design went in"}  # fmt: skip
    for one in chosen:
        lines += [
            f"Design {one.id}, embedded by ictdesign {one.library}",
            f"  Drawing: {says[one.matches]}",
            *([f"  Shows: {one.version.said}"] if one.version else []),
            *(f"  Holds: {_holds(r)}" for r in one.records if r is not one.version),
        ]
    if not chosen:
        lines.append(f"{args.file} carries no design.")
    if args.out and chosen and args.out != "-":
        lines.append(f"Wrote {args.out}")
    if args.strip:
        lines.append(f"Wrote {args.strip}, without the design")
    said = {"designs": [{"id": e.id, "library": e.library, "matches": e.matches,
                         "version": {"id": e.version.id, "kind": e.version.kind,
                                     **_record_data(e.version)} if e.version else None,
                         "records": [{"model": model_name(r), "holds": _holds(r)}
                                     for r in e.records if r is not e.version]}
                        for e in chosen]}  # fmt: skip
    if args.out != "-":
        _emit(out, said, args.json, "\n".join(lines))
    if args.strip and not args.out:
        return PASS  # a file with nothing to take out is as good as stripped
    changed = args.fail_on_change and any(e.matches is not True for e in chosen)
    return FAIL if changed or not chosen else PASS


def _node_plan(layout, args, out) -> int:
    """Write the plan of the numbered tray nodes, for a file whose routes are still to write."""
    from .draw import svg_file
    from .draw.pdf import pdf_file
    from .routing import build
    from .routing.branch_views import tray_node_plan
    from .routing.tray_study import tray_nodes

    nodes = tray_nodes(build(layout))
    d = tray_node_plan(layout, nodes)
    pdf = args.nodes.lower().endswith(".pdf")
    _write(args.nodes, pdf_file(d, page=(1224.0, 792.0)) if pdf else svg_file(d))
    data = {"nodes": [{"node": k, "id": n.id, "at_mm": list(n.at)} for k, n in nodes.items()],
            "files": [args.nodes]}  # fmt: skip
    _emit(out, data, args.json, f"{_count(len(nodes), 'tray node')} drawn in {args.nodes}")
    return PASS


# --- takeoff -----------------------------------------------------------------------------------


def _example(text: str, kind: str):
    """An ``Example`` from ``X,Y,W,H`` or ``X,Y,W,H,FACING``."""
    from .takeoff import Example

    parts = [v.strip() for v in text.split(",")]
    try:
        x, y, w, h = (float(v) for v in parts[:4])
    except ValueError:
        parts = []
    if len(parts) not in (4, 5):
        raise InputError(f"“{text}” is not a box: give X,Y,W,H or X,Y,W,H,FACING, in mm from the "
                         "sheet's top left corner, such as 565,360,25,45,south")  # fmt: skip
    return Example(kind, (x, y, w, h), *parts[4:])


def _examples(args) -> list:
    out = [_example(text, "rack") for text in args.rack]
    for text in args.symbol or ():
        kind, eq, box = text.partition("=")
        if not eq or not kind.strip():
            raise InputError(f"“{text}” is not a symbol: give KIND=X,Y,W,H, such as "
                             "ups=300,120,25,45")  # fmt: skip
        out.append(_example(box, kind.strip()))
    return out


def _quantities_csv(quantities) -> str:
    text = io.StringIO()
    rows = csv.writer(text, lineterminator="\n")
    rows.writerow(("kind", "item", "quantity", "unit", "confidence", "names"))
    for q in quantities:
        rows.writerow((q.kind, q.item, q.quantity, q.unit,
                       "" if q.confidence is None else round(q.confidence, 2),
                       "; ".join(q.names)))  # fmt: skip
    return text.getvalue()


def _required_clearance(args: argparse.Namespace):
    """The clearance ``--clearance`` names: a slug of data/clearances.toml, or a provision's id
    with what its limits depend on (``--given``)."""
    from .spaces.clearances import provision_clearance

    given: dict[str, object] = {}
    for text in args.given:
        name, eq, said = text.partition("=")
        if not eq or not name:
            raise InputError(f"--given is NAME=VALUE, such as condition=2, not {text!r}")
        try:
            given[name] = float(said) if "." in said else int(said)
        except ValueError:
            given[name] = said
    if "/" in args.clearance:
        return provision_clearance(args.clearance, given)
    if given:
        raise InputError("--given goes with a provision's id in --clearance, such as "
                         "nfpa-70:2023/working-space")  # fmt: skip
    return args.clearance


def _cmd_takeoff(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    from .takeoff import markup, recreate

    if args.csv == "-" and args.json:
        raise InputError("--csv - and --json both print to standard output; give --csv a path")
    if args.page < 1:
        raise InputError("pages count from 1")
    if args.scale is not None and not 0 < args.scale < float("inf"):
        raise InputError("--scale is the 48 of 1:48, more than 0")
    examples = _examples(args)
    data = _read_bytes(args.file, stdin)
    if not 0 <= args.tray_above_rack < float("inf"):
        raise InputError("--tray-above-rack is a distance in mm, 0 or more")
    required = _required_clearance(args)
    t = recreate(data, examples, page=args.page - 1, ratio=args.scale,
                 tray_above_rack_mm=args.tray_above_rack)  # fmt: skip
    quantities, clears = t.quantities(), t.clearances(required)
    problems = t.problems(required)
    for p in problems:
        err.write(f"{args.file}: {p.message}\n")
    files = []
    if args.csv and args.csv != "-":
        _write(args.csv, _quantities_csv(quantities).encode())
        files.append(args.csv)
    if args.markup:
        _write(args.markup, markup(data, t, required=required))
        files.append(args.markup)
    count = {k: sum(c.outcome == k for c in clears) for k in ("met", "missed", "unknown")}
    cal = t.calibration
    objects = []
    for name, d in t.names.items():
        x, y, w, h = d.box_mm
        objects.append({"name": name, "kind": d.kind, "facing": d.facing or None,
                        "confidence": round(d.confidence, 3), "method": d.method,
                        "sheet_box_mm": [round(v, 2) for v in (x, y, w, h)]})  # fmt: skip
    result = {
        "file": args.file, "page": args.page,
        "scale": {"ratio": round(cal.ratio, 3), "basis": cal.basis},
        "quantities": [{"kind": q.kind, "item": q.item, "quantity": q.quantity, "unit": q.unit,
                        "confidence": _r(q.confidence), "names": list(q.names)}
                       for q in quantities],
        "objects": objects,
        "trays": [{"name": w.name, "carrier": w.carrier, "width_mm": w.width_mm,
                   "points_mm": [list(p) for p in w.points], "elevation_mm": w.elevation_mm,
                   "confidence": t.trays[w.name].confidence,
                   "sheet_box_mm": [round(v, 2) for v in t.trays[w.name].box_mm]}
                  for w in t.layout.pathways],
        "rack_heights": [{"rack": h.rack, "height_mm": h.height_mm, "side": h.side,
                          "scale": h.scale, "sheet_box_mm": [round(v, 2) for v in h.box_mm]}
                         for h in t.heights.values()],
        "outside_room": len(t.elsewhere),
        "clearances": [{"rack": c.rack, "side": c.side, "clear_mm": c.clear_mm,
                        "against": c.against, "required_mm": c.required_mm, "outcome": c.outcome}
                       for c in clears],
        "problems": [p.message for p in problems],
        "notes": list(t.notes),
        "files": files,
    }  # fmt: skip
    if args.csv == "-":
        out.write(_quantities_csv(quantities))
    else:
        rows = [(q.quantity, q.unit, q.kind, q.item,
                 "-" if q.confidence is None else f"{q.confidence:.2f}", ", ".join(q.names))
                for q in quantities]  # fmt: skip
        text = f"{args.file}, page {args.page}: 1:{cal.ratio:.4g}, from {cal.basis}\n\n"
        text += _table(rows, ("Qty", "Unit", "Kind", "Item", "Confidence", "Names"))
        text += (f"\n\nClearances: {count['met']} met, {count['missed']} missed, "
                 f"{count['unknown']} unknown")  # fmt: skip
        if t.elsewhere:
            text += (f"\nNot counted: {_count(len(t.elsewhere), 'copy', 'copies')} outside the "
                     "room, such as a legend's or another room's")  # fmt: skip
        text += "\n\nAssumed or left out:\n" + "\n".join(f"  {n}" for n in t.notes)
        if files:
            text += f"\n\nWrote {', '.join(files)}"
        _emit(out, result, args.json, text)
    return FAIL if args.fail_on_clearance and count["met"] < len(clears) else PASS


def _cmd_preview(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    """``ictutils preview``: show a design file's drawings, and draw them again on every save."""
    import threading
    import webbrowser

    from .preview import HOST, Preview, serve

    preview = Preview(args.file)
    if args.once:
        run = preview.refresh()
        if args.json:
            names = [name for name, _ in run.drawings]
            result = {"ok": run.ok, "text": run.text, "error": run.error, "drawings": names}
            out.write(json.dumps(result) + "\n")
        else:
            out.write(run.text)
            err.write(run.error)
            out.write("".join(f"{name}\n" for name, _ in run.drawings))
        return PASS if run.ok else FAIL
    server, stop = serve(preview, port=args.port), threading.Event()
    address = f"http://{HOST}:{server.server_address[1]}/"
    threading.Thread(target=preview.watch, args=(stop,), daemon=True).start()
    out.write(f"{preview.path.name} is at {address} and redraws when you save it. "
              "Press Ctrl+C to stop.\n")  # fmt: skip
    out.flush()
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        out.write("\n")
    finally:
        stop.set()
        server.server_close()
    return PASS


# Runs the file as ``python story.py`` would, then writes the timeline it made
_ANIMATE = """
import runpy, sys
from ictdesign.draw.animate import Timeline
if __name__ == "__main__":
    script, to, name, *options = sys.argv[1:]
    sys.argv = [script]
    sys.path.insert(0, ".")
    made = {n: v for n, v in runpy.run_path(script, run_name="__main__").items()
            if isinstance(v, Timeline)}
    one = made.get(name or "story") or made.get(name or "timeline")
    if one is None and not name and len(made) == 1:
        one = next(iter(made.values()))
    if one is None:
        sys.exit(f"it makes no Timeline named {name}." if name else
                 f"it makes {len(made)} Timelines; say which with --name." if made else
                 "it makes no Timeline (ictdesign.draw.animate).")
    one.save(to, **{k: int(v) if k != "fps" else float(v)
                    for k, v in (o.split("=") for o in options)})
    print(f"{one.duration_s:g}")
"""


def cmd_animate(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    """``ictutils animate``: play the timeline a Python file makes, as a picture or a video."""
    import subprocess

    from .draw.movie import IMAGES, VIDEOS

    script, to = Path(args.file), Path(args.out).resolve()
    if not script.is_file():
        raise InputError(f"no file {args.file}")
    kind = to.suffix.lower().lstrip(".")
    if kind not in ("svg", *IMAGES, *VIDEOS):
        raise InputError(f"--out ends in .svg, .{', .'.join((*IMAGES, *VIDEOS))}, "
                         f"not {to.suffix!r}")  # fmt: skip
    options = {"fps": args.fps, "width_px": args.width, "loops": args.loops}
    given = {k: v for k, v in options.items() if v is not None}
    unused = {"svg": {"fps", "width_px"}}.get(kind, {"loops"} if kind in VIDEOS else set())
    if wrong := unused & set(given):
        flag = {"width_px": "width"}.get(first := sorted(wrong)[0], first)
        raise InputError(f"--{flag} doesn't apply to a .{kind} file")
    ran = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", _ANIMATE, script.name, str(to), args.name or "",
         *(f"{k}={v}" for k, v in given.items())],
        cwd=script.resolve().parent, stdin=subprocess.DEVNULL, capture_output=True,
        encoding="utf-8", errors="replace", check=False)  # fmt: skip
    if ran.returncode:
        said = ran.stderr.strip().splitlines()
        raise InputError(f"{script.name}: {said[-1] if said else 'it failed'}")
    seconds = float(ran.stdout.splitlines()[-1])
    size = to.stat().st_size
    _emit(out, {"file": str(to), "seconds": seconds, "bytes": size}, args.json,
          f"{args.out}: {seconds:g} s, {size / 1000:,.0f} kB\n")  # fmt: skip
    return PASS


def _budget_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--margin", type=float, help="system margin, dB (default: the preset's)")
    p.add_argument("--penalty", type=float, help="optical path penalty, dB (default: the preset's)")


def parser() -> argparse.ArgumentParser:
    """The ``ictutils`` argument parser, with a subparser per command."""
    top = argparse.ArgumentParser(
        prog="ictutils", description="Command-line utilities from ictdesign.",
        epilog="Exit codes: 0 pass, 1 a check failed, 2 bad usage or input.",
    )  # fmt: skip
    top.add_argument("--version", action="version", version=f"ictutils {__version__}")
    sub = top.add_subparsers(dest="command", required=True, metavar="command")

    def command(name: str, help: str, *, listed: bool = True) -> argparse.ArgumentParser:
        # an unlisted command is reached through another's name (ictutils markups scan)
        if listed:
            p = sub.add_parser(name, help=help, description=help)
        else:
            p = sub.add_parser(name, description=help)
        p.add_argument("--json", action="store_true", help="print JSON instead of text")
        return p

    p = command("catalog", "Build a cable assembly catalog from a SKU list.")
    p.add_argument("skus", help="the SKU list, TOML or CSV (- for standard input)")
    p.add_argument("-o", "--out", help="folder to write the index, sheets and PDF to")
    p.add_argument("--format", choices=("toml", "csv"), help="input format (default: by name)")
    p.add_argument("--page", choices=("Letter", "A4"), default="Letter", help="sheet size")
    p.add_argument("--no-pdf", action="store_true", help="write no PDF")
    p.add_argument("--check", action="store_true", help="only check the SKUs; write nothing")
    p.set_defaults(run=_cmd_catalog)

    p = command("preview", "Show a design file's drawings in the browser, redrawn on every save.")
    p.add_argument("file", help="the design, a Python file that writes SVG drawings")
    p.add_argument("--port", type=int, default=8321, help="port on this computer (default: 8321)")
    p.add_argument("--no-browser", action="store_true", help="don't open the browser")
    p.add_argument("--once", action="store_true", help="run it once and list its drawings")
    p.set_defaults(run=_cmd_preview)

    p = command("animate", "Play the timeline a Python file makes, as an SVG, a GIF or a video.")
    p.add_argument("file", help="a Python file that makes a draw.animate Timeline")
    p.add_argument("-o", "--out", required=True,
                   help="the file to write: .svg, .gif, .png, .webp, .mp4, .mov or .webm (video "
                   "needs FFmpeg)")  # fmt: skip
    p.add_argument("--name", help="the Timeline's name in the file (default: story, timeline, or "
                   "the only one)")  # fmt: skip
    p.add_argument("--fps", type=float, help="frames a second (default: 15, a video 30)")
    p.add_argument("--width", type=int, help="width in pixels (default: 960, a video 1920)")
    p.add_argument("--loops", type=int, help="times an image plays (default: on and on)")
    p.set_defaults(run=cmd_animate)

    p = command("budget", "Check an optical power budget for a path attenuation.")
    p.add_argument("--preset", help="equipment preset, such as 10gbase-lr (see --list)")
    p.add_argument("--loss", type=float, help="worst-case path attenuation, dB")
    p.add_argument("--loss-min", type=float, help="best-case path attenuation, dB")
    _budget_options(p)
    p.add_argument("--list", action="store_true", help="list the equipment presets")
    p.set_defaults(run=_cmd_budget)

    p = command("channel", "Loss budget and checks for a channel described in TOML.")
    p.add_argument("file", help="TOML with name, items and wavelengths_nm (- for standard input)")
    p.add_argument(
        "-w",
        "--wavelength",
        type=int,
        action="append",
        help="wavelength in nm, repeatable (default: the file's, else 850 and 1300 for "
        "multimode, 1310 and 1550 for single-mode)",
    )
    p.add_argument(
        "--preset", help="also check the power budget for this equipment preset, at its wavelength"
    )
    _budget_options(p)
    p.set_defaults(run=_cmd_channel)

    p = command("otdr", "Accept a link from its OTDR traces: events against the design.")
    p.add_argument("traces", nargs="+", help="A-to-B trace files (.sor), one per wavelength")
    p.add_argument(
        "-c",
        "--channel",
        required=True,
        help="the designed channel, TOML with name and items (- for standard input)",
    )
    p.add_argument(
        "--b-to-a",
        nargs="+",
        metavar="TRACE",
        help="the traces from the B end, for bidirectional losses",
    )
    p.add_argument("--grade", default="", help="connection attenuation grade (default: TIA)")
    p.add_argument("--rl-grade", default="", help="return loss grade, for reflectance limits")
    p.add_argument(
        "--fiber-length-factor",
        type=float,
        default=1.0,
        metavar="FACTOR",
        help="meters of fiber per meter of cable, for stranded cable (such as 1.02)",
    )
    p.add_argument(
        "--analyze",
        action="store_true",
        help="find the events in the samples instead of using the instrument's",
    )
    p.add_argument(
        "--splitters",
        action="store_true",
        help="with --analyze (implied): a big loss the fiber goes on past is a splitter, not "
        "the end",
    )
    p.set_defaults(run=_cmd_otdr)

    p = command("grid", "List WDM channels: a DWDM fixed grid or the CWDM wavelengths.")
    p.add_argument("kind", choices=("dwdm", "cwdm"), help="which grid")
    p.add_argument("--spacing", type=float, default=100.0, help="DWDM spacing, GHz")
    p.add_argument("--band", default="C", help="DWDM band (O, E, S, C, L, U)")
    p.set_defaults(run=_cmd_grid)

    p = command("markups", "List the markups on a PDF as a punch list, and write a report.")
    p.add_argument("file", help="the marked-up PDF (- for standard input) or an .xfdf file")
    p.add_argument("--on", metavar="PDF", help="the PDF that an .xfdf file's comments are on")
    p.add_argument("--compare", action="store_true",
                   help="list what the .xfdf file and the PDF don't both have")  # fmt: skip
    p.add_argument("--xfdf", metavar="PATH", help="write the markups as XFDF, for another editor")
    p.add_argument("--csv", metavar="PATH", help="write the punch list as CSV")
    p.add_argument("--pdf", metavar="PATH", help="write a PDF report: key plans and crops")
    p.add_argument("--crops", metavar="FOLDER", help="write a PNG of each marked region")
    p.add_argument("--no-crops", action="store_true", help="leave the crops out of the PDF")
    p.add_argument("--title", help="the report's title (default: the file's name)")
    p.add_argument("--flattened", action="store_true",
                   help="also find markups burned into the page, by their color")  # fmt: skip
    p.add_argument("--clean", metavar="PDF",
                   help="also find flattened markups, against this copy before markup")  # fmt: skip
    p.add_argument("--sheet", action="append", help="only this sheet, repeatable")
    p.add_argument("--author", action="append", help="only this author, repeatable")
    p.add_argument("--open", action="store_true", help="only markups still open")
    p.add_argument("--state", choices=("live", "flattened"),
                   help="only live (annotation) or only flattened markups")  # fmt: skip
    p.add_argument("--fail-on-open", action="store_true", help="exit 1 if any markup is open")
    p.set_defaults(run=_cmd_markups)

    p = command("markups-scan", "Read the markups of every PDF under folders and globs into "
                "one database.", listed=False)  # fmt: skip
    p.add_argument("paths", nargs="+", help="PDFs, folders (with their subfolders) and globs")
    p.add_argument("--db", default="markups.sqlite", help="the database")
    p.add_argument("--exclude", action="append", metavar="PATTERN",
                   help="leave out paths or names matching this, repeatable")  # fmt: skip
    p.add_argument("--jobs", type=int, default=1, help="files read at once")
    p.add_argument("--timeout", type=float, default=120.0, metavar="SECONDS",
                   help="stop reading a file after this long (0: no limit)")  # fmt: skip
    p.add_argument("--max-mb", type=float, default=200.0,
                   help="leave larger files unread")  # fmt: skip
    p.add_argument("--force", action="store_true", help="read every file again")
    p.add_argument("--retry-failed", action="store_true",
                   help="read again the files that failed last time")  # fmt: skip
    p.add_argument("--flattened", action="store_true",
                   help="also find flattened markups in each file, by color")  # fmt: skip
    p.add_argument("--quiet", action="store_true", help="no progress on standard error")
    p.add_argument("--fail-on-error", action="store_true", help="exit 1 if a file failed")
    p.set_defaults(run=_cmd_markups_scan)

    p = command("markups-diff", "Say what changed from one issue of a drawing set to the next, "
                "sheet by sheet, from any two PDFs.", listed=False)  # fmt: skip
    p.add_argument("old", help="the earlier set")
    p.add_argument("new", help="the later set")
    p.add_argument("--pdf", metavar="PATH",
                   help="write the sheets that differ: old in blue, new in red")  # fmt: skip
    p.add_argument("--marked", metavar="PATH", help="write the new set with a cloud on each change")
    p.add_argument("--csv", metavar="PATH", help="write the changes as CSV")
    p.add_argument("--by", choices=("sheet", "page"), default="sheet",
                   help="pair the pages by sheet number or by their order")  # fmt: skip
    p.add_argument("--rename", action="append", metavar="OLD=NEW",
                   help="a sheet that was renumbered, repeatable")  # fmt: skip
    p.add_argument("--ignore", action="append", metavar="[SHEET:]X,Y,W,H",
                   help="a place not to compare, on every sheet or the one named, in mm from the "
                        "sheet's top left corner; "
                        "write it as --ignore=-150,-60,150,60 for a negative X or Y, which is "
                        "from the right or bottom edge; repeatable")  # fmt: skip
    p.add_argument("--dpi", type=float, default=150.0, help="the resolution compared")
    p.add_argument("--fail-on-change", action="store_true", help="exit 1 if any sheet differs")
    p.set_defaults(run=_cmd_markups_diff)

    p = command("markups-export", "Write the punch list across every file of a markup "
                "database.", listed=False)  # fmt: skip
    p.add_argument("--db", default="markups.sqlite", help="the database")
    p.add_argument("--csv", metavar="PATH", help="write the punch list as CSV, a file column first")
    p.add_argument("--jsonl", metavar="PATH", help="write every markup in full, one a line")
    p.add_argument("--sheet", help="only this sheet")
    p.add_argument("--author", help="only this author")
    p.add_argument("--open", action="store_true", help="only markups still open")
    p.add_argument("--state", choices=("live", "flattened"),
                   help="only live (annotation) or only flattened markups")  # fmt: skip
    p.set_defaults(run=_cmd_markups_export)

    p = command("plan", "Run a planning case: sweep, choose, check N-1, draw the review.")
    p.add_argument("case", help="the case file, TOML (- for standard input)")
    p.add_argument("-o", "--out", help="folder for the options, plan, summary and drawings")
    p.add_argument("--pdf", action="store_true", help="also write the review set as one PDF")
    p.add_argument("--no-fit", action="store_true", help="skip the test fit of each option")
    p.set_defaults(run=_cmd_plan)

    p = command("tray-study", "Report how full cable trays get, from one JSON file of a hall.")
    p.add_argument("case", nargs="?", help="the study file, JSON (- for standard input)")
    p.add_argument("--ifc", metavar="FILE",
                   help="read the racks and trays from this IFC model, so the study file only has "
                   "to list the assemblies and cables")  # fmt: skip
    p.add_argument("-o", "--out", metavar="PDF", help="write the density report")
    p.add_argument(
        "--sheets",
        metavar="PDF",
        help="also write the drawing set: plans, coils, cable lengths, tray nodes",
    )
    p.add_argument("--paper", default="ANSI C", help="the drawing set's sheet size")
    p.add_argument("--nodes", metavar="FILE",
                   help="only draw the numbered tray nodes routes are written by, SVG or PDF; "
                   "the cables and routes are not checked")  # fmt: skip
    p.add_argument("--standing", action="store_true",
                   help="report the trays as they stand: cables still planned are left out, and "
                   "what could be reclaimed is added")  # fmt: skip
    p.add_argument("--changes", metavar="CSV",
                   help="first apply this log of closed tickets, one change a row, and report the "
                   "trays as they then stand")  # fmt: skip
    p.add_argument("--column", action="append", metavar="OURS=THEIRS",
                   help="a column the log calls something else, such as 'ticket=Change number'; "
                   "may be given more than once")  # fmt: skip
    p.add_argument("--through", metavar="DATE", help="the last day of the log to apply, as "
                   "2027-01-31, for the trays as they stood then")  # fmt: skip
    p.add_argument("--save", metavar="FILE", help="write the study file with the log applied")
    p.add_argument("--example", action="store_true", help="print an example file to start from")
    p.set_defaults(run=_cmd_tray_study)

    p = command("hall-plan", "Find the best layouts of a data hall, from one TOML file.")
    p.add_argument("hall", nargs="?", help="the hall's file, TOML, with its rule file beside it")
    p.add_argument("-o", "--out", metavar="FOLDER",
                   help="write each layout as JSON and a plan of the best over those of an earlier "
                   "run, and keep the search, to answer the same question at once")  # fmt: skip
    p.add_argument("--target", type=float, metavar="N",
                   help="also test which rule change would bring the first goal to N")  # fmt: skip
    p.add_argument("--together", type=int, default=1, metavar="N",
                   help="with --target, the most rules to change at once (default: 1)")  # fmt: skip
    p.add_argument("--workers", type=int, default=1, metavar="N",
                   help="how many processes to run (default: 1)")  # fmt: skip
    p.add_argument("--model", action="store_true",
                   help="with --out, also write the best layout's parts list (CSV) and building "
                   "model (IFC), with the cameras, access points and lights")  # fmt: skip
    p.add_argument(
        "--assemblies",
        action="store_true",
        help="with --out, also write the schedule of cable assemblies, by fabric (PDF)",
    )
    p.add_argument("--study", metavar="CABINETS",
                   help="with --out, also write the best layout as the file tray-study reads, with "
                   "the cables of these cabinets: 'P01-*' for pod 1, '*' for all")  # fmt: skip
    p.add_argument(
        "--handoff",
        action="store_true",
        help="with --out, also write a sheet for each person who has to agree (PDF), and every "
        "value the plan assumes, with who confirms it (CSV)",
    )
    p.add_argument(
        "--sheets",
        action="store_true",
        help="with --out, also write the best layout as a numbered drawing set (PDF): a cover, an "
        "index, plans, sections, schedules and the hand-off sheets",
    )
    p.add_argument(
        "--explain",
        action="store_true",
        help="with --out, also write an animation that explains the best layout: what limits it, "
        "its rules, its problems and what is still to confirm (SVG)",
    )
    p.add_argument("--quiet", action="store_true", help="don't say how far the search is")
    p.add_argument("--example", metavar="FOLDER",
                   help="write an example hall and its rules there, to start from")  # fmt: skip
    p.set_defaults(run=_cmd_hall_plan)

    p = command("hall-size", "Say how big a data hall must be for a number of pods.")
    p.add_argument("pods", type=int, nargs="?",
                   help="how many pods it must hold; in a mix, how many of the one kind that has "
                   "no number of its own")  # fmt: skip
    p.add_argument("--block", action="append", default=[], metavar="KIND",
                   help="one kind of pod of a hall that mixes several, and how many: "
                   "'GPU=dgx-gb200, count=8' or 'Storage=storage.toml, count=1'; repeat it for "
                   "each kind")  # fmt: skip
    p.add_argument("--system", metavar="NAME",
                   help="the GPU system: dgx-gb200, dgx-gb300, dgx-vera-rubin-nvl72 or amd-helios "
                   "(default: dgx-gb200)")  # fmt: skip
    p.add_argument("--pod-sus", type=int, metavar="N",
                   help="the scalable units in a pod (default: 4)")  # fmt: skip
    p.add_argument("--mda", type=int, metavar="N",
                   help="the cabinets in each of two distribution areas (default: 8)")  # fmt: skip
    p.add_argument("--cooling", choices=("rows", "outside"),
                   help="where the cooling units stand (default: rows)")  # fmt: skip
    p.add_argument("--rule", action="append", default=[], metavar="ID=VALUE",
                   help="your own value for a rule, such as aisle-min=2400; repeat it")  # fmt: skip
    p.add_argument("--hall", metavar="FILE",
                   help="take the pod, the trays and the rules from a hall's file")  # fmt: skip
    p.add_argument("--column-span", metavar="SIZE",
                   help="the longest span between columns, '12 m' (default: none)")  # fmt: skip
    p.add_argument("--column-size", default="600 mm", metavar="SIZE",
                   help="a column's side, with its finish (default: 600 mm)")  # fmt: skip
    p.add_argument("--longest", default="100 m", metavar="SIZE",
                   help="the longest hall, along its rows (default: 100 m)")  # fmt: skip
    p.add_argument("--widest", default="60 m", metavar="SIZE",
                   help="the widest hall, across its rows (default: 60 m)")  # fmt: skip
    p.add_argument("--step", default="1 m", metavar="SIZE",
                   help="how far apart the sizes tried are (default: 1 m)")  # fmt: skip
    p.add_argument("--keep", type=int, default=6, metavar="N",
                   help="how many sizes to show (default: 6)")  # fmt: skip
    p.add_argument("-o", "--out", metavar="FILE",
                   help="draw their plans side by side, SVG, PDF, PNG or DXF")  # fmt: skip
    p.set_defaults(run=_cmd_hall_size)

    p = command("hall-brief", "Write a data hall's file from a short brief.")
    p.add_argument("folder", help="where to write hall.toml and rules.toml")
    p.add_argument("--length", required=True, metavar="SIZE", help="west to east, such as '50 m'")
    p.add_argument("--width", required=True, metavar="SIZE", help="north to south")
    p.add_argument("--ceiling", default="4 m", metavar="SIZE",
                   help="the clear height (default: 4 m)")  # fmt: skip
    p.add_argument("--door", action="append", default=[], metavar="PLACE",
                   help="a door's wall and how far along it: 'west 0.8 m'; repeat it")  # fmt: skip
    p.add_argument("--column-rows", type=int, default=0, metavar="N",
                   help="rows of columns along the length (default: none)")  # fmt: skip
    p.add_argument("--column-bay", default="12.5 m", metavar="SIZE",
                   help="from one column to the next (default: 12.5 m)")  # fmt: skip
    p.add_argument("--column-size", default="400 mm", metavar="SIZE",
                   help="a column's side (default: 400 mm)")  # fmt: skip
    p.add_argument("--system", metavar="NAME",
                   help="the GPU system: dgx-gb200, dgx-gb300, dgx-vera-rubin-nvl72 or amd-helios "
                   "(default: dgx-gb200)")  # fmt: skip
    p.add_argument("--cabinets", metavar="FILE",
                   help="your own cabinets in place of a GPU system: a TOML file with their size, "
                   "power, weight and cables")  # fmt: skip
    p.add_argument("--block", action="append", default=[], metavar="KIND",
                   help="one kind of pod of a hall that mixes several, a GPU system or a file with "
                   "your own cabinets, and how many: 'GPU=dgx-gb200, count=6' or "
                   "'Storage=storage.toml, count=1, sus=2'; repeat it for each kind")  # fmt: skip
    p.add_argument("--pod-sus", type=int, metavar="N",
                   help="the scalable units in a pod (default: 4)")  # fmt: skip
    p.add_argument("--mda", type=int, default=8, metavar="N",
                   help="the cabinets in each of two distribution areas (default: 8)")  # fmt: skip
    p.add_argument("--cooling", choices=("rows", "outside"), default="rows",
                   help="where the cooling units stand (default: rows)")  # fmt: skip
    p.add_argument("--rule", action="append", default=[], metavar="ID=VALUE",
                   help="your own value for a rule, such as walk=60; repeat it")  # fmt: skip
    p.add_argument("--name", default="Hall 1", help="the hall's name (default: Hall 1)")
    p.add_argument("--another-door", action="store_true",
                   help="also search the hall with one more door in each wall")  # fmt: skip
    p.set_defaults(run=_cmd_hall_brief)

    p = command(
        "hall-check", "List saved hall layouts, or check them against columns or a newer model."
    )
    p.add_argument("folder", help="the folder with the layouts that hall-plan wrote; with "
                   "--columns also a layout, JSON, or an IFC model with cabinets")  # fmt: skip
    p.add_argument("--columns", nargs="?", const="", metavar="RULES",
                   help="say which cabinets, trays and aisles the room's columns are in the way "
                   "of, in a layout made by hand too; RULES is a rule file for the way to keep "
                   "beside one (default: 1200 mm)")  # fmt: skip
    p.add_argument("--building", metavar="FILE",
                   help="the building's newer IFC file: say what changed in each hall and what no "
                   "longer fits; it is only read")  # fmt: skip
    p.add_argument("-o", "--out", metavar="FOLDER", help="with --building, write each layout as it "
                   "stands in the newer model")  # fmt: skip
    p.set_defaults(run=_cmd_hall_check)

    p = command("hall-ifc", "Write a hall's layout as an IFC file that lies on the architect's.")
    p.add_argument("layout", help="the layout, JSON, as hall-plan writes it")
    p.add_argument(
        "--building",
        required=True,
        metavar="FILE",
        help="the architect's IFC file that the hall was read from; it is only read",
    )
    p.add_argument("-o", "--out", required=True, metavar="FILE", help="the IFC file to write")
    p.add_argument("--since", metavar="LAYOUT",
                   help="the layout as it was last issued, JSON: say what changed, and mark it in "
                   "the model")  # fmt: skip
    p.add_argument("--changes", metavar="FILE", help="with --since, write the changes, CSV")
    p.add_argument("--story", metavar="NAME", help="the story it is on, by name or GlobalId "
                   "(default: the one its room is on)")  # fmt: skip
    p.add_argument("--scope", default="", metavar="GLOBALID",
                   help="make its GlobalIds with this one and not the room's, for a second layout "
                   "to open in the same room")  # fmt: skip
    p.add_argument("--schema", choices=("IFC4", "IFC4X3_ADD2"),
                   help="the IFC schema (default: the building's)")  # fmt: skip
    p.add_argument("--date", metavar="YYYY-MM-DD", help="the date of issue (default: now)")
    p.add_argument("--notice", default="", metavar="WORDS", help="a copyright notice of your own")
    p.set_defaults(run=_cmd_hall_ifc)

    p = command("hall-netbox", "Write a hall's pods, rows and cabinets as NetBox import files.")
    p.add_argument("layout", help="the layout, JSON, as hall-plan writes it")
    p.add_argument("--site", required=True, metavar="SLUG", help="the NetBox site it is in")
    p.add_argument("-o", "--out", required=True, metavar="FOLDER", help="a new or empty folder")
    p.add_argument("--hall", default="", metavar="NAME",
                   help="what its rows' names start with (default: the hall's name)")  # fmt: skip
    p.add_argument("--status", default="planned", metavar="STATUS",
                   help="the racks' status in NetBox (default: planned)")  # fmt: skip
    p.add_argument("--after", action="append", default=[], metavar="LAYOUT",
                   help="another hall that is imported before this one: leave out what they share; "
                   "give it once for each")  # fmt: skip
    p.set_defaults(run=_cmd_hall_netbox)

    p = command("hall-bom", "Count what a hall takes: cabinets, trays, supports and cables.")
    p.add_argument("layout", help="the layout, JSON, as hall-plan writes it")
    p.add_argument("--cables", metavar="FILE",
                   help="its bill of cables, CSV, as hall-plan writes it")  # fmt: skip
    p.add_argument("--prices", metavar="FILE", help="your price list, CSV, with the columns part, "
                   "unit, unit_price, currency and date")  # fmt: skip
    p.add_argument("--parts", metavar="FILE", help="write the list part by part too, each with its "
                   "id on the drawings and in the building model, CSV")  # fmt: skip
    p.add_argument("-o", "--out", metavar="FILE", help="write the list, CSV")
    p.set_defaults(run=_cmd_hall_bom)

    p = command("hall-profile", "Grade a hall's layout against what an OCP platform asks for.")
    p.add_argument("layout", nargs="?", help="the layout, JSON, as hall-plan writes it")
    p.add_argument("--profile", metavar="NAME", help="the platform, such as ocp-colo")
    p.add_argument("--list", action="store_true", help="list the platforms")
    p.add_argument("--hall", metavar="FILE",
                   help="the hall's file, for its floor's ratings and raised floor")  # fmt: skip
    p.add_argument("--grade", choices=("acceptable", "optimum"), default="acceptable",
                   help="the grade the hall should reach (default: acceptable)")  # fmt: skip
    p.add_argument("--dock-mm", type=float, nargs=2, metavar=("WIDTH", "HEIGHT"),
                   help="the narrowest place from the dock to the goods-in area")  # fmt: skip
    p.add_argument("--strict", action="store_true", help="also fail on what isn't known")
    p.set_defaults(run=_cmd_hall_profile)

    p = command("hall-score", "Say what a hall's layout yields, or compare two layouts.")
    p.add_argument("halls", nargs="+", metavar="hall",
                   help="the hall's file, as hall-plan reads it, or two to compare")  # fmt: skip
    p.add_argument("--layout", type=int, action="append", metavar="N",
                   help="which layout, by hall-plan's number (default: 1); give it twice to "
                   "compare two layouts")  # fmt: skip
    p.add_argument("-o", "--out", metavar="FILE", help="write the scores as sheets, PDF")
    p.add_argument("--searched", metavar="FOLDER",
                   help="where hall-plan kept its search (its folder's searched), to read it again "
                   "instead of searching")  # fmt: skip
    p.add_argument("--ra", metavar="NAME", help="an SU is this reference architecture's, such as "
                   "dgx-gb200")  # fmt: skip
    p.add_argument("--su-gpus", type=int, metavar="N", help="the GPUs in an SU")
    p.add_argument("--su-kw", type=float, metavar="KW", help="what an SU's compute racks draw")
    p.add_argument("--rack-kg", action="append", default=[], metavar="KIND=KG",
                   help="what a kind of cabinet weighs loaded, such as 'GPU*=1472'")  # fmt: skip
    p.add_argument("--floor-rating", type=float, metavar="KN_M2",
                   help="the load the floor may carry, from the structural engineer")  # fmt: skip
    p.add_argument("--workers", type=int, default=1, metavar="N",
                   help="how many processes to search with (default: 1)")  # fmt: skip
    p.set_defaults(run=_cmd_hall_score)

    p = command("pack", "Make one *.ict file from the folder of a design.")
    p.add_argument("folder", help="the folder, with its ictdesign.toml")
    p.add_argument("-o", "--out", metavar="FILE", help="the file (default: named as the folder)")
    p.set_defaults(run=_cmd_pack)

    p = command("unpack", "Turn a *.ict file into a folder, for git or to edit by hand.")
    p.add_argument("file", help="the *.ict file")
    p.add_argument("-o", "--out", metavar="FOLDER",
                   help="the folder, new or empty (default: named as the file)")  # fmt: skip
    p.set_defaults(run=_cmd_unpack)

    def dated(p) -> None:
        p.add_argument("--by", default="", help="who saved it")
        p.add_argument("--date", metavar="YYYY-MM-DD", help="when (default: today)")

    p = command("checkpoint", "Save the design as it is now as a named version, in its own file.")
    p.add_argument("file", help="the *.ict file, the folder or a Python design")
    p.add_argument("name", help="the version's name")
    p.add_argument("--note", default="", help="what it is, or what changed")
    dated(p)
    p.set_defaults(run=_cmd_version)

    p = command("issue", "Save the design as it was sent to someone, with the purpose.")
    p.add_argument("file", help="the *.ict file, the folder or a Python design")
    p.add_argument("name", help="the version's name")
    p.add_argument("--purpose", required=True, metavar="WORDS",
                   help='what it is for, such as "For construction"')  # fmt: skip
    p.add_argument("--note", default="", help="what it is, or what changed")
    dated(p)
    p.set_defaults(run=_cmd_version)

    p = command("versions", "List the versions in a design's file, and check them.")
    p.add_argument("file", help="the *.ict file, the folder or a Python design")
    p.set_defaults(run=_cmd_versions)

    p = command("diff", "Say what changed in a design since a version, or between two.")
    p.add_argument("file", help="the *.ict file, the folder or a Python design")
    p.add_argument("old", nargs="?", help="the earlier version (default: the latest)")
    p.add_argument("new", nargs="?", help="the later version (default: the design as it is)")
    p.set_defaults(run=_cmd_diff)

    p = command("validate", "Check a whole design against the library's rules and your own.")
    p.add_argument("file", help="the design: a *.ict file, its folder, a Python design or a "
                   "record saved as JSON (- for JSON from standard input)")  # fmt: skip
    p.add_argument("--rules", action="append", default=[], metavar="FILE",
                   help="also run your own rules, a provisions file (TOML), or one of the "
                   "library's checklists by name; repeatable")  # fmt: skip
    p.add_argument(
        "--strict", action="store_true", help="exit 1 also when a rule can't be answered"
    )
    p.add_argument(
        "--csv", metavar="PATH", help="write the results as CSV (- to print it, not the report)"
    )
    p.set_defaults(run=_cmd_validate)

    p = command("restore", "Go back to a version; what you have now is saved first.")
    p.add_argument("file", help="the *.ict file, the folder or a Python design")
    p.add_argument("name", help="the version to go back to")
    dated(p)
    p.set_defaults(run=_cmd_restore)

    p = command("design", "Show, save or take out the design a PDF, SVG, DXF or PNG carries.")
    p.add_argument("file", help="the drawing (- for standard input)")
    p.add_argument(
        "-o",
        "--out",
        metavar="FILE",
        help="save the design: a .json file, a .ict package, or - to print the JSON",
    )
    p.add_argument("--id", default="", metavar="ID",
                   help="the design to use, when the file carries several")  # fmt: skip
    p.add_argument("--strip", metavar="FILE", help="write a copy without the design, to share")
    p.add_argument("--parts", action="store_true",
                   help="with --strip, take out the names of parts too: a PDF's part map, and "
                   "what a DXF's entities say")  # fmt: skip
    p.add_argument("--fail-on-change", action="store_true",
                   help="exit 1 if the drawing was edited since, or it can't be told")  # fmt: skip
    p.add_argument("--recover", action="store_true",
                   help="report everything the file still says about its design, what other "
                   "programs took out and what can be rebuilt")  # fmt: skip
    p.add_argument("--known", action="append", metavar="PATH",
                   help="with --recover, a file or folder of your designs to look for it among; "
                   "repeatable")  # fmt: skip
    p.set_defaults(run=_cmd_design)

    p = command("takeoff", "Count what a room holds on a bare PDF plan, from one example rack.")
    p.add_argument("file", help="the vector PDF (- for standard input)")
    p.add_argument("--rack", action="append", required=True, metavar="X,Y,W,H[,FACING]",
                   help="a box round one rack, mm from the sheet's top left, and the side its "
                   "front is on (south if left out); repeatable, one for each size")  # fmt: skip
    p.add_argument("--symbol", action="append", metavar="KIND=X,Y,W,H",
                   help="a box round one copy of another symbol to find, such as "
                   "ups=300,120,25,45; repeatable")  # fmt: skip
    p.add_argument("--page", type=int, default=1, help="the page, from 1")
    p.add_argument(
        "--scale",
        type=float,
        metavar="RATIO",
        help="the scale when you know it, 48 for 1:48 (default: read from the sheet)",
    )
    p.add_argument(
        "--tray-above-rack",
        type=float,
        default=300.0,
        metavar="MM",
        help="the gap from the tallest rack to the trays over it, which a plan doesn't give "
        "(default: 300)",
    )
    p.add_argument(
        "--clearance",
        default="tia-569-equipment-room",
        metavar="SLUG",
        help="the clearance to hold the racks against: a slug of data/clearances.toml, or a "
        "provision's id, such as nfpa-70:2023/working-space",
    )
    p.add_argument(
        "--given",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="what the provision's limits depend on, such as voltage_to_ground_v=277 or "
        "condition=2; repeat it for each",
    )
    p.add_argument(
        "--csv",
        metavar="PATH",
        help="write the quantities as CSV (- to print them instead of the table)",
    )
    p.add_argument("--markup", metavar="PATH", help="write the sheet with the takeoff marked up")
    p.add_argument(
        "--fail-on-clearance",
        action="store_true",
        help="exit 1 if a rack is short of clearance, or it can't be told",
    )
    p.set_defaults(run=_cmd_takeoff)
    return top


def main(
    argv: list[str] | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    stdin: TextIO | None = None,
) -> int:
    """Run ``ictutils`` with ``argv``; returns the exit code.

    Parameters
    ----------
    argv
        The arguments; the command line's by default.
    out
        Where output goes; standard output by default.
    err
        Where errors go; standard error by default.
    stdin
        Where input comes from; standard input by default.

    Returns
    -------
    int
        The exit code.
    """
    out, err, stdin = out or sys.stdout, err or sys.stderr, stdin or sys.stdin
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["markups"] and argv[1:2] in (["scan"], ["export"], ["diff"]):
        argv = [f"markups-{argv[1]}", *argv[2:]]  # ictutils markups scan|export|diff ...
    try:
        args = parser().parse_args(argv)
    except SystemExit as e:  # --help, --version, or a usage error argparse has reported
        return PASS if e.code in (0, None) else USAGE
    try:
        return args.run(args, out, err, stdin)
    except (InputError, ValueError, KeyError) as e:
        msg = f"missing field {e}" if type(e) is KeyError else str(e)
        err.write(f"ictutils {args.command}: error: {msg}\n")
        return USAGE


def run() -> None:  # pragma: no cover - the console script
    sys.exit(main())


__all__ = ["FAIL", "PASS", "USAGE", "main", "parser"]
