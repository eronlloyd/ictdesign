"""Split the built site's ``llms.txt`` into a short front page and an index for each area.

``scripts/docs_descriptions.py`` runs this last, once every page has its description. The build
lists every page in one file, which an agent's tools cut short. This keeps in ``llms.txt`` what an
agent needs to choose (how to start, which module to use, the topic guides, and a line for each
area) and moves the rest to an ``llms.txt`` in the area's own folder, such as
``reference/pathways/llms.txt``. Each module's line there says how firm its names are.

The *Which module to use* list is written by hand on ``docs/reference/index.md``, for people and
agents both. ``scripts/check_docs_weight.py`` holds the sizes."""

import re
from dataclasses import dataclass, replace
from pathlib import Path

from docs_descriptions import LEVEL, SITE_URL, shorten
from docs_indexes import GROUPS, front_matter
from docs_reference import CARDS, TITLES

ENTRY = re.compile(
    r"^- \[(?P<title>.*)\]\(<" + re.escape(SITE_URL) + r"(?P<page>\S*?)index\.md>\)"
    r"(?:: (?P<text>.*))?$",
    re.M,
)
LONG_KB, SHORT_TEXT = 30, 100  # an index over this size gets descriptions this short
MODULES = "## Which module to use"
AREA_NAMES = {"data": "Data files", "markups": "PDF markups", "refsheets": "Reference sheets",
              "routing": "Routing engine", "takeoff": "Drawing takeoff",
              "underlay": "Plan underlays"}  # fmt: skip
NOTE = f"""Links to an `llms.txt` below are indexes: open the one for your area to see its pages. A module \
marked stable keeps its names from release to release; a provisional one may still change them. \
Every page is at {SITE_URL}, followed by its path."""  # noqa: E501 (one paragraph of the page)


@dataclass(frozen=True, slots=True)
class Entry:
    """A page on the list: its title, its path on the site (``howto/ifc/``) and its description."""

    title: str
    page: str
    text: str

    def line(self, level: str = "") -> str:
        mark = f" ({level})" if level else ""
        text = f": {self.text}" if self.text else ""
        return f"- [{self.title}](<{SITE_URL}{self.page}index.md>){mark}{text}"


def source(page: str, docs: Path) -> str:
    """The Markdown in ``docs`` that the page at ``page`` comes from; empty if none."""
    for path in (docs / f"{page.rstrip('/')}.md", docs / page / "index.md"):
        if page and path.is_file():
            return path.read_text(encoding="utf-8")
    return ""


def level(page: str, docs: Path) -> str:
    """How firm a module's names are, ``stable`` or ``provisional``, from its reference page."""
    found = LEVEL.search(source(page, docs)) if page.startswith("reference/") else None
    return found[1].lower() if found else ""


def home(page: str, areas: set[str], docs: Path) -> str:
    """The folder whose index lists a page; empty for the front page."""
    parts = page.strip("/").split("/")
    if parts[0] == "howto" and len(parts) > 1:
        group = front_matter(source(page, docs)).get("group", "")
        return f"howto/{GROUPS[group]}/" if group in GROUPS else "howto/"
    if parts[0] == "reference":
        return f"reference/{parts[1]}/" if len(parts) > 1 and parts[1] in areas else "reference/"
    if parts[:2] == ["resources", "design-guides"] and len(parts) > 2:
        return "/".join(parts[:3]) + "/"
    return "releases/" if parts[0] == "releases" else ""


def module_list(docs: Path) -> str:
    """The *Which module to use* list of the reference's front page, its links made full."""
    text = (docs / "reference/index.md").read_text(encoding="utf-8")
    if MODULES not in text:
        return ""
    body = text.split(MODULES, 1)[1].split("\n## ", 1)[0].strip()

    def full(match: re.Match) -> str:
        page = match[2].removesuffix(".md").removesuffix("index")
        return f"[{match[1]}](<{SITE_URL}reference/{page.rstrip('/')}/index.md>)"

    return f"{MODULES}\n\n" + re.sub(r"\[([^\]]*)\]\(([\w/]+\.md)\)", full, body)


def _titles(entries: list[Entry]) -> str:
    return "; ".join(e.title for e in entries)


def _count(entries: list[Entry], what: str) -> str:
    return f"{len(entries)} {what}{'' if len(entries) == 1 else 's'}"


def _heading(folder: str, entries: list[Entry]) -> str:
    """What an index is called, such as ``Pathways``."""
    kind, _, name = folder.rstrip("/").partition("/")
    if kind == "howto":
        return next((g for g, slug in GROUPS.items() if slug == name), "How-to guides")
    if kind == "reference":
        return TITLES.get(name) or AREA_NAMES.get(name) or name or "Modules outside the areas"
    main = next((e for e in entries if e.page == folder), entries[0])
    return main.title if name else "Release notes"


def _about(folder: str, entries: list[Entry]) -> str:
    """What the front page says of an index."""
    kind, _, name = folder.rstrip("/").partition("/")
    if kind == "howto":
        return _titles(entries)
    if kind == "releases":
        return "what each version changed."
    main = next((e.text for e in entries if e.page == folder), "")
    if kind == "reference":
        if name in CARDS:
            main = CARDS[name][1]
        elif not name:
            main = ", ".join(e.title.replace("\\", "") for e in entries if e.page != folder) + "."
            return f"{_count(entries, 'page')}: {main}"
        return f"{_count(entries, 'page')}. {main[:1].upper()}{main[1:]}"
    return f"{_count(entries, 'page')}. {main}"


def _index(name: str, entries: list[Entry], docs: Path) -> str:
    """An area's index: a line for each of its pages."""
    head = f"# ictdesign: {name}\n\nAll areas: <{SITE_URL}llms.txt>\n\n"
    text = head + "\n".join(e.line(level(e.page, docs)) for e in entries) + "\n"
    if len(text.encode()) <= LONG_KB * 1000:
        return text
    brief = [replace(e, text=shorten(e.text, SHORT_TEXT)) for e in entries]
    return head + "\n".join(e.line(level(e.page, docs)) for e in brief) + "\n"


def split(site: Path, docs: Path) -> dict[str, int]:
    """Split ``site/llms.txt`` in place: each file written, with its size in bytes. Nothing when it
    is split already."""
    front = site / "llms.txt"
    text = front.read_text(encoding="utf-8")
    if NOTE in text:
        return {}
    intro, *sections = re.split(r"^(?=## )", text, flags=re.M)
    seen: set[str] = set()
    found: list[tuple[str, list[Entry]]] = []
    for section in sections:
        entries = []
        for m in ENTRY.finditer(section):
            if m["page"] not in seen:  # a pattern of one section can match another's pages
                seen.add(m["page"])
                entries.append(Entry(m["title"], m["page"], m["text"] or ""))
        found.append((section.split("\n", 1)[0], entries))
    areas = {p.split("/")[1] for p in seen if re.match(r"reference/[^/]+/[^/]+/", p)}
    areas |= {p.split("/")[1] for p in seen if (docs / p / "index.md").is_file()
              and re.fullmatch(r"reference/[^/]+/", p)}  # fmt: skip

    files: dict[str, str] = {}
    out = [intro.strip(), NOTE]
    for i, (heading, entries) in enumerate(found):
        folders: dict[str, list[Entry]] = {}
        lines = []
        for e in entries:
            folder = home(e.page, areas, docs)
            if folder:
                folders.setdefault(folder, []).append(e)
            else:
                lines.append(e.line())
        order = [f"howto/{slug}/" for slug in GROUPS.values()]
        for folder in sorted(folders, key=lambda f: order.index(f) if f in order else len(order)):
            inside = folders[folder]
            name = _heading(folder, inside)
            lines.append(f"- [{name}](<{SITE_URL}{folder}llms.txt>): {_about(folder, inside)}")
            files[f"{folder}llms.txt"] = _index(name, inside, docs)
        if lines:
            out.append(f"{heading}\n\n" + "\n".join(lines))
        if i == 0 and (modules := module_list(docs)):
            out.append(modules)
    files["llms.txt"] = "\n\n".join(out) + "\n"
    for name, body in files.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(body, encoding="utf-8")
    return {name: len(body.encode()) for name, body in files.items()}
