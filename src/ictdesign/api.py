"""The library as plain functions over JSON: what an agent, a web API or the MCP server calls.

Each function takes strings, numbers, lists and dicts, and returns a dict that ``json.dumps``
writes as it is, so the same call works from Python, over HTTP or through MCP
(``ictdesign.mcp``). Nothing here keeps state or touches files or the network: a design goes in
as text (the line forms of ``cabling.build``, ``cabling.chain``, ``cabling.patching`` and
``spaces.rackbuild``) or as plain data, and comes back checked.

Every result carries ``ok`` and ``problems``: each problem has a ``kind``, a ``message`` that
says what is wrong and how to fix it, ``refs``, a ``severity`` and a ``source`` (the shared
``ictdesign.problems.Problem``). A line that does not read is a problem of kind ``line`` with
its ``line`` number, the ``span`` of the words it is about and a ``hint``, so an agent can
correct its own text:

>>> r = assembly("2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m")
>>> r["ok"], r["problems"][0]["message"], r["problems"][0]["hint"]
(False, '“OM6” is not a cable type.', 'Did you mean OM5?')
>>> r = assembly("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m")
>>> r["ok"], r["part_number"]
(True, '2LCU-2LCU-OS2-3M-B')

Inputs are capped (``MAX_TEXT_CHARS``, ``MAX_ITEMS``) so that a call can't ask for unbounded
work, and drawings come back inline as SVG text (``render``).
"""

import math
from dataclasses import fields, is_dataclass
from typing import Any

from .errors import ICTDesignError
from .lines import LineError
from .problems import Problem, as_dict

__all__ = [
    "MAX_ITEMS", "MAX_TEXT_CHARS", "RENDERS", "TABLES", "ApiError", "assembly", "channel",
    "cross_connect", "ip_check", "ip_plan", "lookup", "power_budget", "rack", "render",
]  # fmt: skip

MAX_TEXT_CHARS = 64_000  # a design's text: a few thousand lines
MAX_ITEMS = 2_000  # rows in a list argument, and rows a lookup returns


class ApiError(ICTDesignError):
    """A call the API can't take: an unknown table or drawing, or an input past its limit."""


# --- shared ------------------------------------------------------------------------------------


def _text(text: str, what: str) -> str:
    if not isinstance(text, str):
        raise ApiError(f"{what} is text.")
    if len(text) > MAX_TEXT_CHARS:
        raise ApiError(f"{what} is {len(text):,} characters; the limit is {MAX_TEXT_CHARS:,}.")
    return text


def _items(items: list, what: str) -> list:
    if not isinstance(items, list):
        raise ApiError(f"{what} is a list.")
    if len(items) > MAX_ITEMS:
        raise ApiError(f"{what} has {len(items):,} rows; the limit is {MAX_ITEMS:,}.")
    return items


def _line_problem(e: LineError) -> dict:
    """A line that does not read, as a problem: where it is and how to fix it."""
    out = {"kind": "line", "message": e.message, "refs": [], "severity": "error",
           "source": "", "text": e.text, "span": list(e.span) if e.span else None,
           "hint": e.hint}  # fmt: skip
    for key in ("line", "item"):
        if hasattr(e, key):
            out[key] = getattr(e, key)
    return out


def _problem(p: Problem | LineError | str) -> dict:
    if isinstance(p, LineError):
        return _line_problem(p)
    if isinstance(p, Problem):
        return _clean(as_dict(p))
    return {"kind": "check", "message": str(p), "refs": [], "severity": "error", "source": ""}


def _result(problems: list, **data: Any) -> dict:
    """``data`` with ``ok`` (no errors) and ``problems`` as dicts, warnings included."""
    out = [_problem(p) for p in problems]
    return {"ok": not any(p["severity"] == "error" for p in out), **data, "problems": out}


def _failed(e: Exception) -> dict:
    """A call whose input the library refused outright."""
    if isinstance(e, LineError):
        return _result([e])
    return _result([str(e)])


def _clean(value: Any) -> Any:
    """Plain JSON data: tuples as lists, non-finite numbers as None."""
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


# --- lookups -----------------------------------------------------------------------------------


def _tables() -> dict:
    """Each table by name: a function giving its rows by slug."""
    from .cabling.assemblies import assemblies
    from .cabling.cables import CABLE_TYPES
    from .cabling.connectors import connectors
    from .optical.budget import POWER_PRESETS
    from .parts.joins import joins
    from .power.conductors import materials, sizes
    from .spaces.racks import device_types, rack_types

    return {
        "rack-types": rack_types,
        "device-types": device_types,
        "assemblies": assemblies,
        "connectors": connectors,
        "joins": joins,
        "cable-types": lambda: CABLE_TYPES,
        "conductor-sizes": lambda: {s.slug: s for s in sizes()},
        "conductor-materials": lambda: {m.slug: m for m in materials()},
        "power-presets": lambda: POWER_PRESETS,
    }


TABLES = ("rack-types", "device-types", "assemblies", "connectors", "joins", "cable-types",
          "conductor-sizes", "conductor-materials", "power-presets")  # fmt: skip


def _scalars(obj: Any) -> dict:
    """A row's plain fields: strings, numbers and booleans, nothing nested."""
    if not is_dataclass(obj):
        return {}
    out = {}
    for f in fields(obj):
        v = getattr(obj, f.name)
        if isinstance(v, str | int | float | bool) or v is None:
            out[f.name] = None if isinstance(v, float) and not math.isfinite(v) else v
    return out


def lookup(table: str, query: str = "", limit: int = 50) -> dict:
    """Rows of a data table (``TABLES``), each its ``slug`` and plain fields, those whose slug
    or name contain every word of ``query`` (case ignored), at most ``limit`` of them.

    >>> r = lookup("rack-types", "42u 600x1070")
    >>> [row["slug"] for row in r["rows"]]
    ['generic-cabinet-42u-600x1070']
    """
    if table not in TABLES:
        raise ApiError(f"No table “{table}”: the tables are {', '.join(TABLES)}.")
    limit = max(1, min(int(limit), MAX_ITEMS))
    words = _text(query, "query").lower().split()
    rows: list[dict] = []
    found = 0
    for slug, obj in _tables()[table]().items():
        row = {"slug": slug, **_scalars(obj)}
        hay = " ".join(str(row.get(k, "")) for k in ("slug", "name", "model", "label", "text"))
        if all(w in hay.lower() for w in words):
            found += 1
            if len(rows) < limit:
                rows.append(row)
    return {"table": table, "count": found, "rows": rows}


# --- cabling -----------------------------------------------------------------------------------


def assembly(line: str) -> dict:
    """An assembly from its line (``cabling.build``) or part number: its canonical line, part
    number, name, spec sheet rows and NetBox cable fields, a hybrid cable's power pairs
    included; or the problems that stop it."""
    from .cabling.assemblies import spec
    from .cabling.build import ARROWS, describe, diagnose, resolve

    text = _text(line, "line").strip()
    if any(a in text for a in ARROWS):
        found = diagnose(text)
        if found:
            return _result(found)
    try:
        asm = resolve(text)
    except ValueError as e:
        return _failed(e)
    return _result(list(asm.problems), line=describe(asm), part_number=asm.part_number,
                   name=asm.name, spec=[list(r) for r in spec(asm)],
                   netbox=_clean(asm.to_netbox()))  # fmt: skip


def channel(text: str, wavelengths_nm: list[int] | None = None, preset: str = "") -> dict:
    """A channel from its text (``cabling.chain``: one item a line, or items joined by ``|``):
    its length, its loss at each wavelength by TIA-568.3 maxima, item by item, and with an
    equipment ``preset`` (``lookup("power-presets")``) the power budget at the preset's
    wavelength."""
    from .cabling import chain
    from .cabling.catalog import wavelengths_for

    text = _text(text, "text")
    found = chain.diagnose(text)
    if found:
        return _result(found)
    ch = chain.parse(text)
    waves = [int(w) for w in _items(wavelengths_nm or list(wavelengths_for(ch)), "wavelengths")]
    loss = [{"wavelength_nm": nm, "total_db": round(ch.total_loss(nm), 3),
             "rows": [{"what": r.what, "db": round(r.db, 3)} for r in ch.loss(nm)]}
            for nm in waves]  # fmt: skip
    problems: list = list(ch.problems())
    data: dict = {"name": ch.name, "line": chain.describe(ch), "length_m": round(ch.length_m, 3),
                  "loss": loss}  # fmt: skip
    if preset:
        from .optical.budget import POWER_PRESETS

        p = POWER_PRESETS.get(preset)
        nm = p.wavelength_nm if p is not None and p.wavelength_nm else None
        if nm is None:
            nm, loss_db = max(((w, ch.total_loss(w)) for w in waves), key=lambda w: w[1])
        else:
            loss_db = ch.total_loss(nm)
        budget = power_budget(preset, round(loss_db, 2))
        data["budget"] = {**{k: v for k, v in budget.items() if k != "problems"},
                          "wavelength_nm": nm}  # fmt: skip
        problems += [Problem(**{k: v for k, v in p.items() if k in ("kind", "message",
                                                                     "severity", "source")})
                     for p in budget["problems"]]  # fmt: skip
    return _result(problems, **data)


def cross_connect(text: str) -> dict:
    """A cross-connect from its text (``cabling.patching``: the racks, then a line for each
    cable): its racks, its cables with their ends, and every cabling problem."""
    from .cabling import patching

    text = _text(text, "text")
    found = patching.diagnose(text)
    if found:
        return _result(found)
    xc = patching.parse(text)
    cables = [{"line": patching.describe_cable(c), **_clean(c.to_netbox())}
              for c in xc.plant.cables]  # fmt: skip
    return _result(list(xc.plant.problems()), name=xc.name, line=patching.describe(xc),
                   racks=[r.name for r in xc.racks], cables=cables)  # fmt: skip


# --- spaces ------------------------------------------------------------------------------------


def rack(text: str) -> dict:
    """A rack from its text (``spaces.rackbuild``: the rack line, then a line for each device):
    units used and free, weight and power against the rack's limits, and every problem,
    airflow warnings included."""
    from .spaces import rackbuild
    from .spaces.racks import check

    text = _text(text, "text")
    found = rackbuild.diagnose(text)
    errors = [e for e in found if "airflow" not in e.message.lower()]
    if errors:
        return _result(found)
    r = rackbuild.parse(text)
    rep = check(r)
    return _result(list(rep.problems), name=r.name, line=rackbuild.describe(r),
                   u_total=rep.u_total, u_used=rep.u_used,
                   utilization_pct=round(rep.utilization_pct, 1),
                   largest_free=rep.largest_free, weight_kg=round(rep.weight_kg, 2),
                   max_weight_kg=rep.max_weight_kg, allocated_w=rep.allocated_w,
                   power_budget_w=rep.power_budget_w,
                   devices=[{"position": d.position, "face": d.face, "name": d.label,
                             "device_type": d.device_type.slug} for d in r.devices])  # fmt: skip


# --- optical -----------------------------------------------------------------------------------


def power_budget(preset: str, loss_db: float, margin_db: float | None = None,
                 penalty_db: float | None = None) -> dict:  # fmt: skip
    """Whether an equipment ``preset`` (``lookup("power-presets")``) works over a path of
    ``loss_db``: the received power, the margin to sensitivity and overload, and the share
    of the budget used."""
    from .optical.budget import PowerInput, calculate_power

    try:
        inp = PowerInput.from_preset(preset, attenuation_max_db=float(loss_db),
                                     margin_db=margin_db, path_penalty_db=penalty_db)  # fmt: skip
    except ValueError as e:
        return _failed(e)
    r = calculate_power(inp)

    def rnd(v, n=3):
        return None if v is None else round(v, n)

    problems = [] if r.passes else [Problem("budget", r.problem or "", source="ictdesign.optical")]
    return _result(problems, preset=preset, label=r.preset.label, loss_db=float(loss_db),
                   max_attenuation_db=rnd(r.max_attenuation_db),
                   min_attenuation_db=rnd(r.min_attenuation_db),
                   rx_power_min_dbm=rnd(r.rx_power_min_dbm),
                   rx_power_max_dbm=rnd(r.rx_power_max_dbm),
                   sensitivity_margin_db=rnd(r.sensitivity_margin_db),
                   overload_headroom_db=rnd(r.overload_headroom_db),
                   used_pct=rnd(r.used_pct, 1), passes=r.passes)  # fmt: skip


# --- network -----------------------------------------------------------------------------------


def _subnet_dict(s) -> dict:
    return _clean({f.name: getattr(s, f.name) for f in fields(s)})


def ip_plan(parent: str, needs: list[dict], growth_pct: float = 25,
            gateway: str = "first") -> dict:  # fmt: skip
    """An address plan (``network.ipam.allocate``): ``needs`` are dicts with ``name`` and
    ``hosts``, and optionally ``vlan``, ``site``, ``reserved``, ``growth_pct``, ``prefixlen`` or
    an existing ``network``; the subnets come back placed in ``parent``, checked.

    >>> r = ip_plan("10.20.0.0/22", [{"name": "Staff", "hosts": 180, "vlan": 10}])
    >>> r["ok"], [(s["name"], s["network"]) for s in r["subnets"]]
    (True, [('Staff', '10.20.0.0/24')])
    """
    from .network.ipam import Need, allocate, check

    keys = {f.name for f in fields(Need)}
    needs, parent = _items(needs, "needs"), _text(parent, "parent")
    try:
        wanted = [Need(**{k: v for k, v in n.items() if k in keys})
                  for n in needs]  # fmt: skip
        plan = allocate(parent, wanted, growth_pct=float(growth_pct),
                        gateway=gateway)  # type: ignore[arg-type]  # fmt: skip  # allocate checks it
    except (ValueError, TypeError) as e:
        return _failed(e)
    return _result(check(plan, parent=parent), parent=plan.parent,
                   subnets=[_subnet_dict(s) for s in plan.subnets], free=list(plan.free),
                   utilization_pct=plan.utilization_pct)  # fmt: skip


def ip_check(subnets: list[dict], parent: str = "") -> dict:
    """Problems in subnets you bring (``network.ipam.check``): dicts with ``name`` and
    ``network``, and optionally ``vlan``, ``site``, ``gateway``, ``hosts`` and ``reserved``."""
    from .network.ipam import Subnet, check

    keys = {f.name for f in fields(Subnet)}
    subnets, parent = _items(subnets, "subnets"), _text(parent, "parent")
    try:
        given = [Subnet(**{k: v for k, v in s.items() if k in keys})
                 for s in subnets]  # fmt: skip
        found = check(given, parent=parent)
    except (ValueError, TypeError) as e:
        return _failed(e)
    return _result(found, subnets=[_subnet_dict(s) for s in given])


# --- drawings ----------------------------------------------------------------------------------

RENDERS = ("assembly", "channel", "rack", "cross-connect")
MAX_SVG_CHARS = 4_000_000


def render(kind: str, text: str, detail: str = "detailed") -> dict:
    """A drawing as SVG text, inline: an ``assembly`` from its line or part number, a
    ``channel``, a ``rack`` elevation or a ``cross-connect`` from their text. ``detail`` is
    ``detailed`` or ``simple`` for an assembly. A text with problems returns them instead.

    >>> r = render("assembly", "2 × LC/UPC → 2 × LC/UPC, OS2, 3 m")
    >>> r["ok"], r["svg"].startswith("<svg")
    (True, True)
    """
    from .draw.svg import to_svg

    if kind not in RENDERS:
        raise ApiError(f"No drawing “{kind}”: the drawings are {', '.join(RENDERS)}.")
    text = _text(text, "text")
    reader: dict[str, Any] = {"assembly": assembly, "channel": channel, "rack": rack,
                              "cross-connect": cross_connect}  # fmt: skip
    checked: dict = reader[kind](text)
    if not checked["ok"]:
        return _result(_back(checked["problems"]))
    if kind == "assembly":
        from .cabling.assemblies import assembly_drawing
        from .cabling.build import resolve

        d = assembly_drawing(resolve(text.strip()), detail)
    elif kind == "channel":
        from .cabling import chain
        from .cabling.channels import channel_drawing

        d = channel_drawing(chain.parse(text))
    elif kind == "rack":
        from .spaces import rackbuild
        from .spaces.racks import elevation

        d = elevation(rackbuild.parse(text))
    else:
        from .cabling import patching

        d = patching.parse(text).drawing()
    svg = to_svg(d, standalone=True)
    if len(svg) > MAX_SVG_CHARS:
        raise ApiError(f"The drawing is {len(svg):,} characters, past {MAX_SVG_CHARS:,}.")
    return _result(_back(checked["problems"]), svg=svg, title=d.title)


def _back(problems: list[dict]) -> list:
    """Problem dicts back as problems, to carry into another result."""
    out: list = []
    for p in problems:
        if p["kind"] == "line":
            e = LineError(p["message"], p.get("text", ""), tuple(p["span"]) if p.get("span")
                          else None, p.get("hint", ""))  # fmt: skip
            for key in ("line", "item"):
                if key in p:
                    setattr(e, key, p[key])
            out.append(e)
        else:
            out.append(Problem(p["kind"], p["message"], tuple(p.get("refs", ())),
                               p["severity"], p.get("source", "")))  # fmt: skip
    return out
