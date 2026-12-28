"""Units in names (docs/topics/units.md): every public float quantity says its unit.

The check reads the source: module-level float constants, public dataclass fields and public
function parameters annotated ``float``. A name passes when it ends in a unit (``length_m``,
``loss_db``, ``wavelength_nm``), is a unit itself (``mhz``), or is unitless by nature
(``ratio``, ``efficiency``). Drawing coordinates (``draw``, ``schematic``, ``geometry``,
``refsheets``, ``markups``) are in the drawing's own units and are left out, as are names that
take whatever unit the thing checked has (``value``, ``limit``, ``at_most``) or have it
in a field beside them (``quantity``, on a bill of materials). tests/units_baseline.txt lists
the names written before this check: rename them (keeping the old name, deprecated) and take
them off the list, never add to it.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

_UNITS = (
    "mm|cm|m|km|ft|in|mi|mph|kft|u|nm|um|mm2|mm3|mm4|m2|m3|in2|ft2|yd3|db|dbm|dbi|dbd|dbc|dbw|dbmv|dbuv|hz|"
    "khz|"
    "mhz|ghz|thz|w|mw|kw|wh|kwh|ah|va|kva|v|kv|a|ma|ohm|kg|g|lb|lbf|n|kn|c|k|s|ms|us|ns|ps|seconds|"
    "minutes|min|hours|days|years|deg|degrees|rad|pct|percent|ppm|bps|kbps|mbps|gbps|gbd|lux|lm|"
    "l|lpm|gal|cfm|btu|awg|kcmil|cell|h|cm3|100m|100ft|pa|kpa|pt|dpi"
)
UNIT = re.compile(rf"(^|_)({_UNITS})(_per_({_UNITS})(_({_UNITS}))?)?_?$", re.I)
# NetBox's own field names, kept as NetBox has them: U, and watts for a device's draw.
NETBOX = {"u_height", "u_used", "position", "maximum_draw", "allocated_draw"}
UNITLESS = re.compile(
    r"(^|_)(ratio|fraction|efficiency|reliability|factor|multiple|scale|opacity|count|order|"
    r"share|probability|exponent|alpha|gamma|weight|index|ber|sdr|friction|derating|correction|"
    r"confidence|uniformity|tan_delta|quantity|value|values|limit|low|high|lo|hi|tolerance|"
    r"tol|at_most|at_least|"
    r"price)$",  # a price is in the currency its row names, as a value takes its thing's unit
    re.I,
)
DRAWING = ("ictdesign/draw/", "ictdesign/schematic/", "ictdesign/geometry/",
           "ictdesign/refsheets/", "ictdesign/markups/")  # fmt: skip


def _is_float(annotation) -> bool:
    return annotation is not None and bool(
        re.fullmatch(r"float( \| None)?|Optional\[float\]", ast.unparse(annotation))
    )


def _ok(name: str) -> bool:
    return (name.startswith("_") or name in NETBOX
            or bool(UNIT.search(name) or UNITLESS.search(name)))  # fmt: skip


def _unitless_names() -> set[str]:
    found = set()
    for p in sorted((SRC / "ictdesign").rglob("*.py")):
        rel = p.relative_to(SRC).as_posix()
        if rel.startswith(DRAWING) or any(
            part.startswith("_") and part != "__init__.py" for part in rel.split("/")
        ):
            continue
        mod = rel.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        for n in ast.parse(p.read_text()).body:
            if isinstance(n, ast.Assign | ast.AnnAssign):
                t = n.targets[0] if isinstance(n, ast.Assign) else n.target
                v = n.value
                if (isinstance(t, ast.Name) and t.id.isupper() and isinstance(v, ast.Constant)
                        and type(v.value) is float and not _ok(t.id)):  # fmt: skip
                    found.add(f"{mod}.{t.id}")
            funcs = []
            if isinstance(n, ast.FunctionDef):
                funcs = [("", n)]
            elif isinstance(n, ast.ClassDef) and not n.name.startswith("_"):
                for f in n.body:
                    if (isinstance(f, ast.AnnAssign) and isinstance(f.target, ast.Name)
                            and _is_float(f.annotation) and not _ok(f.target.id)):  # fmt: skip
                        found.add(f"{mod}.{n.name}.{f.target.id}")
                funcs = [(n.name + ".", f) for f in n.body if isinstance(f, ast.FunctionDef)]
            for owner, f in funcs:
                if f.name.startswith("_") and f.name != "__init__":
                    continue
                a = f.args
                for arg in a.posonlyargs + a.args + a.kwonlyargs:
                    if _is_float(arg.annotation) and not _ok(arg.arg):
                        found.add(f"{mod}.{owner}{f.name}({arg.arg})")
    return found


def test_public_quantities_name_their_unit():
    baseline = set((ROOT / "tests/units_baseline.txt").read_text().split())
    found = _unitless_names()
    new = sorted(found - baseline)
    assert not new, "Put the unit in the name (docs/topics/units.md): " + ", ".join(new)
    done = sorted(baseline - found)
    assert not done, "Named with units now; remove from tests/units_baseline.txt: " + ", ".join(
        done
    )


def test_the_check_reads_units_and_unitless_names():
    named = ("length_m", "loss_db", "wavelength_nm_", "mhz", "ratio", "attenuation_db_per_km",
             "float_v_per_cell", "MAX_SECONDS")  # fmt: skip
    assert all(_ok(n) for n in named)
    assert not any(_ok(n) for n in ("length", "margin", "width", "DEFAULT_MARGIN"))
