"""Generate the API reference pages and their navigation from the package.

One page per public module, under ``docs/reference/``, each rendering the module with
mkdocstrings; and the Reference section of the navigation in ``zensical.toml``, between the
``# reference: start`` and ``# reference: end`` markers. Run it after adding or removing a
module; ``--check`` fails (exit 1) when the pages or the navigation are out of date, as CI runs
it, so a module cannot be left out of the docs. After a merge that conflicts in these files,
``scripts/resolve_generated.py`` takes either side and runs this again.

    uv run python scripts/docs_reference.py [--check]
"""

import pkgutil
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "ictdesign"
REF = ROOT / "docs" / "reference"
CONFIG = ROOT / "zensical.toml"
START, END = "# reference: start", "# reference: end"
SKIP = {"ictdesign.data"}  # data files have their own reference pages

# The order the areas appear in, as the package docstring introduces them.
AREAS = ["pathways", "supports", "cabling", "optical", "copper", "power", "spaces", "modules",
         "planning", "parts", "network", "security", "av", "draw", "schematic", "geometry",
         "ifc"]  # fmt: skip
TITLES = {
    "pathways": "Pathways", "supports": "Supports", "cabling": "Cabling",
    "optical": "Optical links",
    "copper": "Copper links", "power": "Power", "spaces": "Spaces", "modules": "Modules",
    "planning": "Planning", "parts": "Parts", "network": "Networks", "security": "Security",
    "av": "Audiovisual",
    "draw": "Drawings", "schematic": "Schematics", "geometry": "Geometry", "ifc": "IFC models",
}  # fmt: skip

# Each area's card on the reference's front page: its thumbnail's alt text, and what the
# area covers (after its title).
CARDS = {
    "pathways": (
        "Twelve Category 6A cables and two outside plant fiber cables packed in a 2 in EMT,"
        " its fill shown under it",
        "conduit, tray and duct bank fill, trade sizes, pulling tensions and microtrenches.",
    ),
    "supports": (
        "A two-tier strut trapeze on a pair of threaded rods, with the load on each anchor",
        "strut frames that hang trays and conduit, and racking that carries them from the floor: "
        "parts, load checks and the loads for the engineer.",
    ),
    "cabling": (
        "An MPO-8 to eight LC breakout: the MPO plug, the cable, a furcation and eight LC "
        "plugs, with both end faces and the lane map",
        "cables, connectors, assemblies, channels, polarity, splicing and patching: what "
        "joins one port to another.",
    ),
    "optical": (
        "An OTDR trace at 1310 nm of a 1.2 km link through two panels, its events marked",
        "loss budgets, media, interfaces, wavelength grids, dispersion, OSNR and OTDR traces.",
    ),
    "copper": (
        "The RJ45 plug faces for T568A and T568B with their wires in pin order, and a table"
        " of every pin",
        "twisted pair and coax channels, pinouts, PoE and transmission.",
    ),
    "power": (
        "A -48 V DC plant's single line: rectifiers and battery on the bus, a fuse bay and "
        "three fused feeds to their loads, one in red",
        "circuits, conductors, ampacity, UPS, batteries, DC plants, PoE and fault managed power.",
    ),
    "spaces": (
        "A data hall floor plan: the entrance room and main distribution area, rows of "
        "cabinets, aisles, pathways and grid lines",
        "racks and cabinets, their views and clearances, floor plans and data halls.",
    ),
    "modules": (
        "Six copies of a pod stamped on a data hall floor, each outlined and labeled, with its"
        " power, liquid and network interfaces on its boundary",
        "repeatable infrastructure (rows, pods, prefab blocks) defined once and stamped many "
        "times, with roll-ups, checks, interfaces and sheets.",
    ),
    "planning": (
        "Grouped bars of each space's IT load and heat against the power and cooling provided",
        "size a data hall from a compute requirement, and review its capacity.",
    ),
    "parts": (
        "LC, SC, MDC, MPO and 8P8C plugs from the side and from the face, in their TIA-568 colors",
        "detailed plugs and other parts for drawings where the detail is worth it.",
    ),
    "network": (
        "A leaf-spine fabric of two spines and four leaves with their servers, an east-west"
        " route highlighted",
        "topologies, fabrics, PON, ROADM paths, IP address plans and wireless.",
    ),
    "security": (
        "A room's walls and a door swing, the door tagged 101",
        "doors and their hardware, cameras and coverage, recording, lighting, and the "
        "schedules and plans they appear in.",
    ),
    "av": (
        "A training room's plan: a display on the front wall, classroom seats and devices",
        "rooms, displays and their viewing areas, seating, devices, and room plans and elevations.",
    ),
    "draw": (
        "Two revisions of a data hall's plan compared: the unchanged in gray and a moved "
        "cabinet clouded",
        "the drawing engine: shapes, layers, sheets, charts, comparisons, and SVG, PDF, DXF"
        " and PNG output.",
    ),
    "schematic": (
        "A building's backbone single line: telecom rooms on each floor joined to the main "
        "room by fiber and copper",
        "single line diagrams, drawn element by element or from a model.",
    ),
    "geometry": (
        "Cables of three sizes packed into a cable tray's cross section",
        "circle packing for conduit and tray fill, and boxes in plan for floors and halls.",
    ),
    "ifc": (
        "A telecom room as an IFC model seen at an angle: two cabinets, a cable runway and "
        "a conduit",
        "a layout written to IFC and read back, through IfcOpenShell.",
    ),
}
INDEX = REF / "index.md"
CARDS_START = "<!-- area cards: start (written by scripts/docs_reference.py from CARDS) -->\n"
CARDS_END = "<!-- area cards: end -->"


def area_cards() -> str:
    """The front page's area cards, one per area in ``AREAS``, from ``CARDS``."""
    out = []
    for area in AREAS:
        alt, summary = CARDS[area]
        link = f"{area}/index.md"
        text = textwrap.fill(f":ict-{area}: **[{TITLES[area]}]({link})**: {summary}", width=100,
                             initial_indent="    ", subsequent_indent="    ",
                             break_on_hyphens=False)  # fmt: skip
        out += [f"-   [![{alt}](images/{area}.svg)]({link})", "", text, ""]
    return "\n".join(out)


def index_page(text: str) -> str:
    """``docs/reference/index.md`` with its area cards rewritten; the rest is by hand."""
    start, end = text.index(CARDS_START) + len(CARDS_START), text.index(CARDS_END)
    return text[:start] + "\n" + area_cards() + "\n" + text[end:]


def modules() -> list[str]:
    """Every public module of the package, sorted by area, then name."""
    sys.path.insert(0, str(ROOT / "src"))
    pkg = __import__(PACKAGE)
    found = []
    for info in pkgutil.walk_packages(pkg.__path__, PACKAGE + "."):
        name = info.name
        if any(part.startswith("_") for part in name.split(".")) or name in SKIP:
            continue
        found.append(name)
    return sorted(found)


def page_path(module: str) -> Path:
    """An area's own page is its section's index; every other module has a page of its own."""
    parts = module.split(".")[1:]
    if len(parts) == 1 and parts[0] in AREAS:
        return REF / parts[0] / "index.md"
    return REF.joinpath(*parts[:-1], parts[-1] + ".md")


def page(module: str) -> str:
    area = module.removeprefix("ictdesign.")
    icon = f":ict-{area}: " if area in AREAS else ""
    return (f"<!-- Generated by scripts/docs_reference.py: edit the docstrings, not this "
            f"page. -->\n\n# {icon}`{module}`\n\n{_level(module)}::: {module}\n")  # fmt: skip


def _level(module: str) -> str:
    """The line that says how firm the module's names are; nothing if it has none of its own."""
    from importlib import import_module

    from ictdesign.stability import is_public, level

    it = import_module(module)
    if not any(is_public(it, name) for name in dir(it)):
        return ""

    up = "../" * len(page_path(module).relative_to(REF).parts)
    link = f"[API stability]({up}topics/stability.md)"
    if level(module) == "stable":
        return f"**Stable**: its names keep working from release to release ({link}).\n\n"
    return f"**Provisional**: its names may still change in any release ({link}).\n\n"


# The data files' groups in the menu, by first letter. A page carries only its own group's
# entries, so its menu stays under the limit of scripts/check_docs_weight.py.
DATA_LETTERS = (("a", "c"), ("d", "l"), ("m", "r"), ("s", "z"))


def nav() -> str:
    """The Reference section of the navigation, as TOML lines."""
    mods = modules()
    lines = [
        '  { "Reference" = [',
        '    "reference/index.md",',
        '    { "Command line (ictutils)" = "reference/commands.md" },',
        '    { "Standards" = [',
        '      "standards/index.md",',
        '      { "Telecom Rack And Cabling Exchange (TRACE) 0.1" = "standards/trace.md" },',
        '      { "TRACE records" = "standards/trace-format.md" },',
        '      { "Model records" = "standards/records.md" },',
        "    ] },",
    ]
    top = [m for m in mods if m.count(".") == 1 and m.split(".")[1] not in AREAS]
    for area in AREAS:
        members = [m for m in mods if m.split(".")[1] == area]
        if not members:
            continue
        lines.append(f'    {{ "{TITLES[area]}" = [')
        for m in members:
            rel = page_path(m).relative_to(ROOT / "docs").as_posix()
            if m.count(".") == 1:
                lines.append(f'      "{rel}",')
            else:
                lines.append(f'      {{ "{m.removeprefix(PACKAGE + ".")}" = "{rel}" }},')
        lines.append("    ] },")
    for m in top:
        rel = page_path(m).relative_to(ROOT / "docs").as_posix()
        lines.append(f'    {{ "{m.removeprefix(PACKAGE + ".")}" = "{rel}" }},')
    lines.append('    { "Data files" = [')
    lines.append('      "reference/data/index.md",')
    for first, last in DATA_LETTERS:
        lines.append(f'      {{ "{first.upper()} to {last.upper()}" = [')
        for path in data_files():
            if first <= path.name[0] <= last:
                lines.append(f'        {{ "{path.name}" = "reference/data/{path.stem}.md" }},')
        lines.append("      ] },")
    lines.append("    ] },")
    lines.append("  ] },")
    return "\n".join(lines)


COMMANDS = REF / "commands.md"


def commands_page() -> str:
    """The ``ictutils`` reference, from its argument parser, so it can't drift from the code.
    Built from the parser's actions rather than its help text, which varies by Python."""
    import argparse

    from ictdesign.cli import parser

    top = parser()
    sub = next(a for a in top._actions if isinstance(a, argparse._SubParsersAction))
    out = ["<!-- Generated by scripts/docs_reference.py from ictdesign.cli: edit the "
           "parser, not this page. -->", "", "# Command line: `ictutils`", "",
           top.description, "", "Run it as `ictutils` once the package is installed, or as "
           "`python -m ictdesign`. Every command takes `--json` for machine-readable "
           "output, and `-` in place of a file reads standard input.", "",
           "| Exit code | Meaning |", "|---|---|", "| 0 | Everything passed |",
           "| 1 | A check failed: a SKU that can't be built, a channel over budget or that "
           "doesn't mate, a trace that fails acceptance, an error `validate` "
           "finds in a design, or what a `--fail-on` option names |",
           "| 2 | Bad usage or input: an unknown option, a file that can't "
           "be read or parsed |", ""]  # fmt: skip
    for name, p in sub.choices.items():
        shown = name.replace("-", " ")  # markups-scan is run as ictutils markups scan
        out += [f"## `ictutils {shown}`", "", p.description, "",
                "| Argument | Description |", "|---|---|"]  # fmt: skip
        for a in p._actions:
            if isinstance(a, argparse._HelpAction):
                continue
            flag = ", ".join(f"`{o}`" for o in a.option_strings) or f"`{a.dest}`"
            if a.option_strings and a.nargs != 0:
                flag += f" *{a.dest.upper()}*"
            text = a.help or ""
            if a.choices:
                text += f" (one of {', '.join(f'`{c}`' for c in a.choices)})"
            if a.default not in (None, False) and a.option_strings:
                text += (
                    f" (default `{a.default:g}`)"
                    if isinstance(a.default, float)
                    else (f" (default `{a.default}`)")
                )
            out.append(f"| {flag} | {text} |")
        out.append("")
    return "\n".join(out)


DATA = ROOT / "src" / PACKAGE / "data"
# Data files whose values are still being checked against the standard, and the issues that
# track them (label needs-validation).
VALIDATION = {
    "assemblies": (77, 82), "joins": (77,), "fibers": (78,), "components": (77, 79),
    "plugs": (79,), "fiber_colors": (81,), "interfaces": (82, 85), "depth": (83,),
    "nema_ve1": (84,), "copper_cables": (136,), "conductors": (437,), "circuits": (434,),
    "ups": (436,), "ampacity": (434,), "fmp": (435,), "podl": (82,),
    "pathway_components": (354,),
    "copper_links": (136,), "poe": (82,), "copper_interfaces": (82, 136),
    "copper_components": (136,), "copper_testing": (136,), "copper_pinouts": (136,),
    "rf_bands": (373,), "av_rooms": (411,), "av_seating": (411,), "rf_cables": (373,),
    "rf_passives": (373,), "av_displays": (411,), "av_devices": (411,), "av_speakers": (411,),
    "av_acoustics": (411,), "av_amplifiers": (411,), "av_microphones": (411,),
    "av_cameras": (411,), "av_equipment": (411,), "av_scheduling": (411,), "av_verify": (411,),
    "av_transport": (411,), "campus": (763,), "raised_floors": (1140,), "structural_loads": (980,),
    "antennas": (373,), "rf_materials": (373,), "rf_propagation": (373,),
    "erces": (373,), "transport": (548,), "modules": (548,),
    "osp_structures": (670,), "underground": (670,), "strand": (670,),
    "aerial_loading": (670,), "aerial_clearances": (670,),
    "pole_loading": (670,), "osp_cables": (670,), "locates": (670,), "osp_bonding": (670,),
    "cvt": (925,), "linkhealth": (925,), "hall_survey": (925,),
}  # fmt: skip
ISSUES = "https://github.com/eronlloyd/ictdesign/issues"


def _cell(v) -> str:
    """A value as a table cell: lists and tables shown compactly, pipes escaped."""
    if isinstance(v, dict):
        text = ", ".join(f"{k} = {_cell(x)}" for k, x in v.items())
        text = "{" + text + "}"
    elif isinstance(v, list):
        text = "[" + ", ".join(_cell(x) for x in v) + "]"
    elif isinstance(v, bool):
        text = str(v).lower()
    elif isinstance(v, float):
        text = f"{v:g}"
    else:
        text = str(v)
    if len(text) > 80:
        text = text[:77] + "…"
    return text.replace("|", "\\|").replace("\n", " ")


def _intro(path: Path) -> str:
    """The comment block at the top of a data file, as prose."""
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            break
        lines.append(line[1:].strip())
    return "\n".join(lines).strip()


def _is_table(v) -> bool:
    """Whether a value is an array of tables with a source each, which gets a table of its own."""
    return isinstance(v, list) and bool(v) and all(isinstance(r, dict) for r in v)


def _table(name: str, rows: list[dict]) -> list[str]:
    """One array of tables: its fields as columns, each row's source as a numbered note."""
    keys = list(dict.fromkeys(k for r in rows for k in r if k != "source"))
    sources = list(dict.fromkeys(str(r.get("source", "")).strip() for r in rows))
    out = [f"## `[[{name}]]`", "", f"{len(rows)} row{'s' if len(rows) != 1 else ''}.", "",
           "| " + " | ".join(f"`{k}`" for k in keys) + " | Source |",
           "|" + "---|" * (len(keys) + 1)]  # fmt: skip
    for r in rows:
        cells = [_cell(r[k]) if k in r else "" for k in keys]
        n = sources.index(str(r.get("source", "")).strip()) + 1
        out.append("| " + " | ".join(cells) + f" | [{n}] |")
    out += ["", "**Sources**", ""]
    out += [f"{i}. {_cell(s) if len(s) <= 80 else s.replace('|', '/')}"
            for i, s in enumerate(sources, 1)]  # fmt: skip
    return out + [""]


def data_path(stem: str) -> Path:
    return REF / "data" / f"{stem}.md"


def data_page(path: Path) -> str:
    import tomllib

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    out = [f"<!-- Generated by scripts/docs_reference.py from data/{path.name}: edit the "
           "data file, not this page. -->", "", f"# `{path.name}`", ""]  # fmt: skip
    issues = VALIDATION.get(path.stem)
    if issues:
        links = ", ".join(f"[#{n}]({ISSUES}/{n})" for n in issues)
        out += ['!!! warning "Provisional"', "",
                f"    Some values in this file are still being checked against the published "
                f"standard ({links}). Use them for planning and check them against the "
                "standard before relying on them.", ""]  # fmt: skip
    intro = _intro(path)
    if intro:
        out += ["```text", intro, "```", ""]
    for key, v in data.items():
        if _is_table(v):
            out += _table(key, v)
        elif isinstance(v, dict):
            out += [f"## `[{key}]`", "", "| Key | Value |", "|---|---|"]
            tables = {k: x for k, x in v.items() if _is_table(x)}
            out += [f"| `{k}` | {_cell(x)} |" for k, x in v.items() if k not in tables]
            out.append("")
            for k, x in tables.items():
                out += _table(f"{key}.{k}", x)
        else:
            out += [f"`{key}` = {_cell(v)}", ""]
    return "\n".join(out).rstrip() + "\n"


def data_files() -> list[Path]:
    return sorted(DATA.glob("*.toml"))


def data_index() -> str:
    out = ["<!-- Generated by scripts/docs_reference.py: edit the data files, not this page. "
           "-->", "", "# Data files", "",
           "Every data file the library reads, generated from the TOML each time the "
           "documentation is built. Each row cites its source; see "
           "[Reference data and citations](../../topics/data.md) for the rules. Files marked "
           "provisional are still being checked against their standard.", "",
           "| File | Tables | Rows | |", "|---|---|---|---|"]  # fmt: skip
    import tomllib

    for path in data_files():
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        tables = [k for k, v in data.items() if isinstance(v, list)]
        n = sum(len(data[k]) for k in tables)
        mark = "provisional" if path.stem in VALIDATION else ""
        out.append(f"| [`{path.name}`]({path.stem}.md) | {', '.join(tables)} | {n} | {mark} |")
    return "\n".join(out) + "\n"


def expected() -> dict[Path, str]:
    pages = {page_path(m): page(m) for m in modules()}
    pages[COMMANDS] = commands_page()
    pages[REF / "data" / "index.md"] = data_index()
    for path in data_files():
        pages[data_path(path.stem)] = data_page(path)
    return pages


def config_with_nav(text: str) -> str:
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{nav()}\n  {END}{tail}"


def main(check: bool) -> int:
    want = expected()
    have = {p: p.read_text() for p in REF.rglob("*.md")}
    want[INDEX] = index_page(have[INDEX])
    config = CONFIG.read_text()
    new_config = config_with_nav(config)
    stale = sorted({p for p in want if have.get(p) != want[p]} | (have.keys() - want.keys()))
    if check:
        for p in stale:
            print(f"out of date: {p.relative_to(ROOT)}")
        if new_config != config:
            print("out of date: the Reference navigation in zensical.toml")
        if stale or new_config != config:
            print("Run: uv run python scripts/docs_reference.py")
            print("(after a merge conflict: uv run python scripts/resolve_generated.py)")
            return 1
        return 0
    for p in have.keys() - want.keys():
        p.unlink()
    for p, text in want.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    CONFIG.write_text(new_config)
    print(f"{len(want)} reference pages written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main("--check" in sys.argv[1:]))
