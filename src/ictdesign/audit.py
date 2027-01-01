"""Completeness audits: does a design have what it should, checked from the model rather than
by eye (#717 phase 3c).

A checklist is a provisions document (``provisions``) whose authority is ``practice`` or
``owner``, each row naming its test in ``check``: ``audit: count busbar per
telecommunications-room >= 1`` or ``audit: every sheet has legend``. ``audit(scene,
checklist)`` runs each row on a ``Scene``, the things a design holds, and says for each
whether it is there (``met``), not there (``missed``, with where), or can't be told from the
source (``unknown``), then ``provisions.assess`` rolls them up with any ``Deviation`` (a thing
left out on purpose), so the result reads as any assessment does and takes its schedule.

A scene comes from what you have: ``scene_from_layout`` (a floor's spaces, racks, pathways,
busbars, outlets, devices...), ``scene_from_sheet_set`` (the set, its title block and each
sheet's legend, notes, scales and north arrow) or ``scene_from_part_map`` (a PDF made by
ictdesign: the parts on each sheet, but not which room each is in). A scene says which kinds
of thing it can see, so a test on a kind it can't is unknown, never passed.

The library's checklists are in ``data/checklists/`` (``checklist(slug)``); a project's or an
owner's load from a path with ``provisions.load``.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> lay = Layout(Floor("L1", rect(0, 0, 12000, 8000)))
>>> lay.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000)))
>>> a = audit(scene_from_layout(lay), checklist("telecom-room"))
>>> [(r.provision.point, r.outcome) for r in a.rows][:3]
[('tr/rack', 'missed'), ('tr/busbar', 'missed'), ('tr/pathway', 'missed')]
>>> a.rows[0].where
('TR-1',)
"""

import csv
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import resources
from typing import TYPE_CHECKING

from .errors import ICTDesignError
from .provisions import Assessment, Deviation, Document, Provision, assess, loads

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .draw.partmap import PartMap
    from .draw.sheets import SheetSet
    from .spaces.floor import Layout


__all__ = ["PREFIX", "Audit", "AuditError", "AuditTest", "Item", "Row", "Scene", "audit",
           "checklist", "checklists", "parse_test", "scene_from_layout",
           "scene_from_part_map", "scene_from_sheet_set"]  # fmt: skip

PREFIX = "audit:"  # a provision's check that names an audit test


class AuditError(ICTDesignError):
    """A test that can't be read, or a checklist the library doesn't have."""


@dataclass(frozen=True, slots=True)
class Item:
    """One thing in a design: its ``id``, ``kind`` (a space's kind, ``rack``, ``busbar``,
    ``sheet``...), the ``space`` it stands in (a space item's id, or ``""``) and its
    ``attrs``, what is known of it (a missing key is not known; an empty value is known
    absent)."""

    id: str
    kind: str
    space: str = ""
    attrs: tuple[tuple[str, object], ...] = ()

    def attr(self, name: str, default: object = None) -> object:
        """One attribute, or ``default`` when it isn't known."""
        return dict(self.attrs).get(name, default)


@dataclass(frozen=True, slots=True)
class Scene:
    """The things a design holds (``items``) and the kinds its source can see (``kinds``):
    a test on a kind outside them is unknown. ``rooms`` says whether items know the space
    they stand in, which ``per`` tests need."""

    items: tuple[Item, ...]
    kinds: frozenset[str]
    rooms: bool = True
    source: str = ""

    def of(self, kind: str) -> list[Item]:
        """The items of one kind."""
        return [i for i in self.items if i.kind == kind]


@dataclass(frozen=True, slots=True)
class AuditTest:
    """A parsed audit test: ``count`` (how many of ``kind``, in each space of kind ``per``
    when given, compared by ``op`` with ``n``) or ``every`` (each item of ``kind`` ``has``
    an attribute)."""

    form: str
    kind: str
    per: str = ""
    op: str = ">="
    n: int = 1
    has: str = ""


_COUNT = re.compile(r"^count\s+([\w-]+)(?:\s+per\s+([\w-]+))?\s*(>=|<=|==)\s*(\d+)$")
_EVERY = re.compile(r"^every\s+([\w-]+)\s+has\s+([\w-]+)$")


def parse_test(check: str) -> AuditTest:
    """Read an audit test from a provision's ``check``.

    Parameters
    ----------
    check
        ``audit: count <kind> [per <space kind>] >= | <= | == <n>`` or
        ``audit: every <kind> has <attribute>``.

    Returns
    -------
    AuditTest
        The test.

    Raises
    ------
    AuditError
        If it isn't one of those forms.

    Examples
    --------
    >>> parse_test("audit: count busbar per telecommunications-room >= 1")
    AuditTest(form='count', kind='busbar', per='telecommunications-room', op='>=', n=1, has='')
    >>> parse_test("audit: every sheet has legend").has
    'legend'
    """
    body = check.removeprefix(PREFIX).strip()
    if m := _COUNT.match(body):
        return AuditTest("count", m[1], m[2] or "", m[3], int(m[4]))
    if m := _EVERY.match(body):
        return AuditTest("every", m[1], has=m[2])
    raise AuditError(f"“{check}” is not an audit test: use “audit: count <kind> [per "
                     "<space kind>] >= <n>” or “audit: every <kind> has <attribute>”.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Row:
    """One checklist row on one scene: the provision, its ``outcome`` (``met``, ``missed``,
    ``unknown`` or ``not-applicable``), ``where`` it falls short (the spaces or items), and
    ``detail`` in words."""

    provision: Provision
    outcome: str
    where: tuple[str, ...] = ()
    detail: str = ""


def _compare(found: int, op: str, n: int) -> bool:
    return found >= n if op == ">=" else found <= n if op == "<=" else found == n


def _name(item: Item) -> str:
    return str(item.attr("name") or item.id)


def _run(test: AuditTest, scene: Scene) -> tuple[str, tuple[str, ...], str]:
    if test.kind not in scene.kinds or (test.per and test.per not in scene.kinds):
        missing = test.kind if test.kind not in scene.kinds else test.per
        return "unknown", (), f"the {scene.source or 'source'} doesn't show {missing}"
    if test.form == "every":
        items = scene.of(test.kind)
        if not items:
            return "not-applicable", (), f"no {test.kind} in the design"
        unknown = [_name(i) for i in items if i.attr(test.has) is None]
        short = [_name(i) for i in items if i.attr(test.has) is not None and not i.attr(test.has)]
        if short:
            return (
                "missed",
                tuple(short),
                f"{len(short)} of {len(items)} {test.kind} without {test.has}",
            )
        if unknown:
            return "unknown", tuple(unknown), f"{test.has} not known for {len(unknown)}"
        return "met", (), f"all {len(items)} {test.kind} have {test.has}"
    if not test.per:
        found = len(scene.of(test.kind))
        ok = _compare(found, test.op, test.n)
        return ("met" if ok else "missed"), (), f"{found} {test.kind} ({test.op} {test.n})"
    if not scene.rooms:
        return (
            "unknown",
            (),
            f"the {scene.source or 'source'} doesn't say which space each item is in",
        )
    spaces = scene.of(test.per)
    if not spaces:
        return "not-applicable", (), f"no {test.per} in the design"
    short = []
    for s in spaces:
        found = sum(1 for i in scene.of(test.kind) if i.space == s.id)
        if not _compare(found, test.op, test.n):
            short.append(_name(s))
    if short:
        return (
            "missed",
            tuple(short),
            f"{len(short)} of {len(spaces)} {test.per} short of {test.kind}",
        )
    return "met", (), f"every {test.per} has {test.kind} ({test.op} {test.n})"


@dataclass(frozen=True, slots=True)
class Audit:
    """A scene checked against a checklist: a ``Row`` per tested provision, and the
    ``assessment`` they roll up to (parents, deviations, problems, schedule)."""

    checklist: Document
    rows: tuple[Row, ...]
    assessment: Assessment
    source: str = ""

    def row(self, point: str) -> Row:
        """One row by its provision's point."""
        return next(r for r in self.rows if r.provision.point == point)

    @property
    def score(self) -> float | None:
        """The share of rows told that are met, from 0 to 1; None when none can be told."""
        told = [r for r in self.rows if r.outcome in ("met", "missed")]
        return sum(r.outcome == "met" for r in told) / len(told) if told else None

    def missing(self) -> list[Row]:
        """The rows missed, requirements first."""
        out = [r for r in self.rows if self.assessment.outcome(r.provision.point) == "missed"]
        return sorted(out, key=lambda r: r.provision.kind != "requirement")

    def table_rows(self) -> list[dict[str, str]]:
        """A row a provision: point, kind, summary, outcome (after deviations), where and
        detail."""
        return [{"point": r.provision.point, "kind": r.provision.kind,
                 "summary": r.provision.summary,
                 "outcome": self.assessment.outcome(r.provision.point),
                 "where": ", ".join(r.where), "detail": r.detail} for r in self.rows]  # fmt: skip

    def csv(self) -> str:
        """The rows as CSV."""
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=("point", "kind", "summary", "outcome", "where",
                                            "detail"), lineterminator="\n")  # fmt: skip
        w.writeheader()
        w.writerows(self.table_rows())
        return buf.getvalue()

    def __str__(self) -> str:
        score = "n/a" if self.score is None else f"{self.score:.0%}"
        lines = [f"{self.checklist.name}: {score} complete", str(self.assessment)]
        for r in self.missing():
            where = f" ({', '.join(r.where)})" if r.where else ""
            lines.append(f"missing: {r.provision.summary}{where}")
        return "\n".join(lines)


def audit(scene: Scene, checklist: Document, *, context: Mapping[str, object] | None = None,
          deviations: Iterable[Deviation] = ()) -> Audit:  # fmt: skip
    """Check ``scene`` against ``checklist``: each row whose ``check`` is an audit test is run,
    and the results go through ``provisions.assess`` with ``context`` and ``deviations``.

    Parameters
    ----------
    scene
        What the design holds.
    checklist
        The checklist, a provisions document.
    context
        What the design is, for each row's ``applies_when``.
    deviations
        The rows set aside on purpose.

    Returns
    -------
    Audit
        The rows and their assessment.

    Raises
    ------
    AuditError
        If a row's test can't be read.
    """
    rows, results, skip = [], {}, []
    for p in checklist.walk():
        if not p.check.startswith(PREFIX):
            continue
        outcome, where, detail = _run(parse_test(p.check), scene)
        rows.append(Row(p, outcome, where, detail))
        if outcome == "not-applicable":
            skip.append(p.point)
        else:
            results[p.point] = {"met": True, "missed": False}.get(outcome)
    a = assess(checklist, results, context, deviations, not_applicable=skip)
    return Audit(checklist, tuple(rows), a, scene.source)


def checklists() -> list[str]:
    """The slugs of the library's checklists."""
    folder = resources.files("ictdesign.data") / "checklists"
    return sorted(f.name.removesuffix(".toml") for f in folder.iterdir()
                  if f.name.endswith(".toml"))  # fmt: skip


def checklist(slug: str) -> Document:
    """One of the library's checklists.

    Parameters
    ----------
    slug
        Its file name without ``.toml`` (``checklists()``).

    Returns
    -------
    Document
        The checklist.

    Raises
    ------
    AuditError
        If the library has no such checklist.
    """
    if slug not in checklists():
        raise AuditError(f"No checklist “{slug}”; the library has {', '.join(checklists())}.")
    text = (resources.files("ictdesign.data") / "checklists" / f"{slug}.toml").read_text("utf-8")
    return loads(text, f"checklists/{slug}.toml")


# scenes

_LAYOUT_KINDS = ("rack", "pathway", "busbar", "outlet", "device", "switch", "enclosure",
                 "barrier", "entrance", "riser", "consolidation-point")  # fmt: skip


def _at(obj) -> tuple[float, float] | None:
    for xs, ys in (("x_mm", "y_mm"), ("x", "y")):
        if hasattr(obj, xs) and hasattr(obj, ys):
            return float(getattr(obj, xs)), float(getattr(obj, ys))
    for name in ("at", "point", "position"):
        p = getattr(obj, name, None)
        if isinstance(p, tuple) and len(p) == 2:
            return float(p[0]), float(p[1])
    pts = getattr(obj, "points", None)
    if pts:
        return float(pts[0][0]), float(pts[0][1])
    return None


def scene_from_layout(layout: "Layout") -> Scene:
    """What a floor layout (``spaces.floor.Layout``) holds: each space as an item of its kind
    (``telecommunications-room``, ``entrance-room``...), and its racks, pathways, busbars,
    outlets, devices, switches, enclosures, rated barriers, entrance items, risers and
    consolidation points, each in the space it says it is in, else the one it stands in (a
    pathway: any space it passes through).

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    Scene
        The scene.
    """
    from .geometry.plan import inside
    from .spaces.floor import SPACE_KINDS
    from .spaces.keys import rack_key, space_key

    spaces = [(space_key(s), s) for s in layout.spaces]

    def room(pt) -> str:
        if pt is None:
            return ""
        for key, s in reversed(spaces):  # the innermost, listed last
            if inside(pt, s.outline):
                return key
        return ""

    def stated(said: object, pt) -> str:
        """The space a part says it is in, by name or key, else the one it stands in."""
        here = room(pt)
        named = [key for key, s in spaces if said and said in (key, s.name)]
        return here if here in named or not named else named[0]

    items = [Item(key, s.kind, attrs=(("name", s.name),)) for key, s in spaces]
    for p in layout.racks:
        items.append(Item(rack_key(layout, p), "rack", room((p.x_mm, p.y_mm)),
                          (("clearance", p.clearance is not None or bool(
                              getattr(p.rack, "clearance", None))),
                           ("status", p.status), ("name", p.rack.name))))  # fmt: skip
    for w in layout.pathways:
        through = {room(pt) for pt in w.points} - {""}
        for s in sorted(through) or [""]:
            items.append(Item(w.name, "pathway", s, (("kind", w.kind), ("service", w.service))))
    groups = (
        ("busbar", [b for b in layout.bonding if hasattr(b, "role")]),
        ("outlet", layout.outlets),
        ("device", layout.devices),
        ("switch", layout.switches),
        ("enclosure", layout.enclosures),
        ("barrier", layout.barriers),
        ("entrance", layout.entrance),
        ("riser", layout.risers),
        ("consolidation-point", layout.consolidation_points),
    )
    for kind, objs in groups:
        for i, o in enumerate(objs, 1):
            name = str(getattr(o, "tag", "") or getattr(o, "name", "") or f"{kind}-{i}")
            space = stated(getattr(o, "space", ""), _at(o))
            attrs = (("role", o.role),) if hasattr(o, "role") else ()
            items.append(Item(name, kind, space, attrs))
    kinds = frozenset((*SPACE_KINDS, *_LAYOUT_KINDS))
    return Scene(tuple(items), kinds, True, "floor layout")


def scene_from_sheet_set(sheet_set: "SheetSet") -> Scene:
    """What a sheet set (``draw.sheets.SheetSet``) shows: a ``set`` item (``cover``,
    ``index``, ``general_notes``, ``revisions``, ``keyplan``), a ``project`` item (its title
    block fields: ``name``, ``number``, ``client``, ``date``, ``drawn``, ``checked``,
    ``issue``) and a ``sheet`` item a sheet (``views``, ``scale``: every view at a set
    scale, ``legend``, ``notes``, ``north_arrow``: some view has one); a plan sheet (a
    view whose drawing has spaces or racks) is also a ``plan-sheet`` item.

    Parameters
    ----------
    sheet_set
        The set.

    Returns
    -------
    Scene
        The scene.
    """
    ss, pr = sheet_set, sheet_set.project
    items = [
        Item("set", "set", attrs=(("cover", ss.cover), ("index", bool(ss.index_number)),
                                  ("general_notes", bool(ss.general_number or
                                                         ss.general_notes)),
                                  ("revisions", bool(ss.revisions)),
                                  ("keyplan", ss.keyplan is not None))),
        Item("project", "project", attrs=tuple((k, getattr(pr, k)) for k in
                                               ("name", "number", "client", "date", "drawn",
                                                "checked", "issue"))),
    ]  # fmt: skip
    for s in ss.sheets:
        views = s.views
        attrs = (("views", len(views)),
                 ("scale", bool(views) and all(str(v.scale) != "fit" for v in views)),
                 ("legend", s.legend is not None), ("notes", bool(s.notes)),
                 ("north_arrow", any(v.north_deg is not None for v in views)))  # fmt: skip
        items.append(Item(s.number, "sheet", attrs=attrs))
        if any(getattr(v.drawing, "title", "").lower().endswith("plan") for v in views):
            items.append(Item(s.number, "plan-sheet", attrs=attrs))
    return Scene(tuple(items), frozenset({"set", "project", "sheet", "plan-sheet"}), False,
                 "sheet set")  # fmt: skip


def scene_from_part_map(part_map: "PartMap") -> Scene:
    """What a PDF made by ictdesign shows through its part map (``markups.read_part_map``):
    each part as an item of its kind, and a ``sheet`` item a page. The map doesn't say which
    room a part is in, so ``per`` tests are unknown; kinds that appear on no page can't be told
    from those drawn without them, so only kinds seen count as visible.

    Parameters
    ----------
    part_map
        The map.

    Returns
    -------
    Scene
        The scene.
    """
    items = [Item(p.sheet or str(p.index + 1), "sheet") for p in part_map.pages]
    items += [Item(q.id, q.kind) for p in part_map.pages for q in p.parts if q.kind]
    return Scene(tuple(items), frozenset({"sheet", *(i.kind for i in items)}), False, "part map")
