"""Keynotes: numbered notes kept once for a whole drawing set and tagged where they apply.

A keynote is a short note with a key (``"T12"``, ``"27-05"``) that a drawing tags with a hexagon
holding the key (or the set's ``keynote_shape``: a circle, box, diamond or no frame), instead
of writing the note out beside every place it applies. The notes live in
one ``KeynoteRegister`` for the set, kept with the design (as TOML or canonical JSON, in version
control), and every sheet lists only the keynotes tagged on it, so a list never names a note its
sheet doesn't show.

A view tags a keynote in two ways:

* ``KeynoteRef``\\s in ``View.keynotes``, placed in the view drawing's units: ``at`` the point
  the note is about, and optionally ``tag_at`` where the tag sits, with a leader back;
* from the model: any part drawn with ``Meta`` data ``("keynote", "<key>")`` is tagged at the
  middle of what it draws (``refs_in``), so a pathway, rack or door that carries a keynote in
  the design is tagged on every view of it without placing anything by hand.

The register's tools keep it clean: ``add`` refuses a key already used and a note whose text is
already in the register under another key (``find`` returns that key, to reuse it), ``rename``
moves a key and ``remove`` drops one; ``check`` finds repeated keys and texts, keys out of form
and empty notes. ``SheetSet.keynote_usage()`` says which sheets tag each keynote, and
``SheetSet.check()`` reports a tag whose key isn't in the register (an error) and a keynote that
no sheet tags (a warning, so it can be removed or used).

>>> reg = KeynoteRegister().add("T1", "Bond the tray to the TGB.").add("T2", "Seal it.")
>>> reg.find("bond the tray  to the TGB."), "T2" in reg, len(reg)
('T1', True, 2)
>>> reg.add("T3", "Seal it.")
Traceback (most recent call last):
    ...
ictdesign.draw.keynotes.KeynoteError: Keynote T2 already says 'Seal it.': use T2.
"""

from __future__ import annotations

import json
import math
import re
import textwrap
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace

from .._reading import toml
from ..errors import ICTDesignError
from ..problems import Problem
from .drawing import INK, Drawing, annotation
from .shapes import Circle, Line, Meta, Polygon, Text
from .tags import Placed, Tag, _half, place

Point = tuple[float, float]

KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-]{0,11}")
_META_KEY = "keynote"  # the Meta data key a model part names its keynote by
TAG_MM = 2.5  # tag text height on paper
_LEADER_MM = 0.18  # leader width on paper
LAYER = "notes"
_TEXT_CHARS = 36  # a note written beside its tag wraps at this many characters


class KeynoteError(ICTDesignError, ValueError):
    """A keynote or register change that can't be made: a repeated key or text, a bad key."""


def _norm(text: str) -> str:
    """A note's text as compared for repeats: case and spacing ignored."""
    return " ".join(text.split()).casefold()


def _natural(key: str) -> tuple:
    """A sort key that puts T2 before T10."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p.casefold())
                 for p in re.findall(r"\d+|\D+", key))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Keynote:
    """One keynote: its ``key`` (up to 12 letters, digits, dots and hyphens, starting with a
    letter or digit), its ``text``, and optionally the ``spec`` section it refers to (a
    MasterFormat number such as ``"27 05 26"``)."""

    key: str
    text: str
    spec: str = ""


@dataclass(frozen=True, slots=True)
class KeynoteRef:
    """A keynote tag on a view: the keynote's ``key``, ``at`` the point it is about (in the
    view drawing's units) and, optionally, ``tag_at`` where the tag sits, with a leader back to
    ``at``. Without ``tag_at`` the tag sits on ``at``, or as near as it fits. With ``text``
    the note's text is written beside the tag too, as Revit's keynote tags can show the
    number and the text, for a note a reader shouldn't have to look up in the list."""

    key: str
    at: Point
    tag_at: Point | None = None
    text: bool = False


@dataclass(frozen=True)
class KeynoteRegister:
    """The keynotes of a drawing set, in the order kept. Every change returns a new register."""

    notes: tuple[Keynote, ...] = ()
    _by_key: dict[str, Keynote] = field(default_factory=dict, init=False, repr=False,
                                        compare=False)  # fmt: skip

    def __post_init__(self):
        object.__setattr__(self, "_by_key", {n.key: n for n in reversed(self.notes)})

    # reading
    def __iter__(self) -> Iterator[Keynote]:
        return iter(self.notes)

    def __len__(self) -> int:
        return len(self.notes)

    def __contains__(self, key: object) -> bool:
        return key in self._by_key

    def get(self, key: str) -> Keynote:
        """The keynote of ``key``; a ``KeynoteError`` when there is none."""
        try:
            return self._by_key[key]
        except KeyError:
            raise KeynoteError(f"No keynote {key!r} in the register.") from None

    def keys(self) -> list[str]:
        return [n.key for n in self.notes]

    def find(self, text: str) -> str:
        """The key of the keynote that already says ``text`` (case and spacing ignored), or
        ``""``: reuse it rather than add the same note twice."""
        want = _norm(text)
        return next((n.key for n in self.notes if _norm(n.text) == want), "")

    def sorted(self) -> KeynoteRegister:
        """The register in key order, T2 before T10."""
        return KeynoteRegister(tuple(sorted(self.notes, key=lambda n: _natural(n.key))))

    # changing
    def add(self, key: str, text: str, spec: str = "") -> KeynoteRegister:
        """The register with a new keynote. Refuses a key out of form or already used, empty
        text, and text another keynote already says."""
        _check_key(key)
        if key in self:
            raise KeynoteError(f"Keynote {key} is already in the register: "
                               f"{self.get(key).text!r}.")  # fmt: skip
        if not text.strip():
            raise KeynoteError(f"Keynote {key} needs text.")
        same = self.find(text)
        if same:
            raise KeynoteError(f"Keynote {same} already says {self.get(same).text!r}: use "
                               f"{same}.")  # fmt: skip
        return KeynoteRegister((*self.notes, Keynote(key, text.strip(), spec.strip())))

    def edit(self, key: str, text: str | None = None, spec: str | None = None
             ) -> KeynoteRegister:  # fmt: skip
        """The register with ``key``'s text or spec section changed, in place."""
        old = self.get(key)
        new = replace(old, text=old.text if text is None else text.strip(),
                      spec=old.spec if spec is None else spec.strip())  # fmt: skip
        if not new.text:
            raise KeynoteError(f"Keynote {key} needs text.")
        same = self.find(new.text)
        if same and same != key:
            raise KeynoteError(f"Keynote {same} already says {self.get(same).text!r}.")
        return KeynoteRegister(tuple(new if n.key == key else n for n in self.notes))

    def rename(self, old: str, new: str) -> KeynoteRegister:
        """The register with keynote ``old`` keyed ``new`` (``SheetSet.rename_keynote`` moves
        the tags too)."""
        _check_key(new)
        note = self.get(old)
        if new != old and new in self:
            raise KeynoteError(f"Keynote {new} is already in the register.")
        return KeynoteRegister(tuple(replace(n, key=new) if n is note else n
                                     for n in self.notes))  # fmt: skip

    def remove(self, key: str) -> KeynoteRegister:
        """The register without ``key``."""
        self.get(key)
        return KeynoteRegister(tuple(n for n in self.notes if n.key != key))

    def merge(self, other: KeynoteRegister) -> tuple[KeynoteRegister, dict[str, str]]:
        """This register with ``other``'s keynotes added, and how ``other``'s keys map onto the
        result: a note this register already says keeps this register's key; a new note keeps
        its key unless that key is taken, when it raises ``KeynoteError``."""
        out, keys = self, {}
        for n in other:
            same = out.find(n.text)
            if same:
                keys[n.key] = same
                continue
            out = out.add(n.key, n.text, n.spec)
            keys[n.key] = n.key
        return out, keys

    # checking
    def check(self) -> list[Problem]:
        """Repeated keys, repeated texts, keys out of form and empty notes. A register built
        with ``add`` has none of these; one read from a file may."""
        out: list[Problem] = []
        seen_key: set[str] = set()
        seen_text: dict[str, str] = {}
        for n in self.notes:
            if not KEY.fullmatch(n.key):
                out.append(Problem("keynote-key", f"Keynote key {n.key!r} is out of form: "
                                   "up to 12 letters, digits, dots and hyphens.",
                                   (n.key,)))  # fmt: skip
            if n.key in seen_key:
                out.append(Problem("keynote-duplicate", f"Keynote {n.key} is in the register "
                                   "twice.", (n.key,)))  # fmt: skip
            seen_key.add(n.key)
            if not n.text.strip():
                out.append(Problem("keynote-empty", f"Keynote {n.key} has no text.", (n.key,)))
                continue
            t = _norm(n.text)
            if t in seen_text and seen_text[t] != n.key:
                out.append(Problem("keynote-duplicate", f"Keynotes {seen_text[t]} and {n.key} "
                                   "say the same thing: keep one and tag it in both places.",
                                   (seen_text[t], n.key)))  # fmt: skip
            seen_text.setdefault(t, n.key)
        return out

    # storing
    def dumps(self) -> str:
        """The register as TOML, one ``[[keynote]]`` table a note, in the order kept."""
        out = []
        for n in self.notes:
            out.append("[[keynote]]")
            out.append(f"key = {json.dumps(n.key, ensure_ascii=False)}")
            out.append(f"text = {json.dumps(n.text, ensure_ascii=False)}")
            if n.spec:
                out.append(f"spec = {json.dumps(n.spec, ensure_ascii=False)}")
            out.append("")
        return "\n".join(out)

    @classmethod
    def loads(cls, text: str) -> KeynoteRegister:
        """A register from the TOML ``dumps`` writes. It is read as written: ``check`` finds
        what is wrong in it."""
        rows = toml(text, "The keynotes can't be read as TOML", KeynoteError).get("keynote", [])
        return cls(tuple(Keynote(str(r["key"]), str(r.get("text", "")), str(r.get("spec", "")))
                         for r in rows))  # fmt: skip


def _check_key(key: str) -> None:
    if not KEY.fullmatch(key):
        raise KeynoteError(f"Keynote key {key!r} is out of form: up to 12 letters, digits, dots "
                           "and hyphens, starting with a letter or digit.")  # fmt: skip


def refs_in(drawing: Drawing) -> list[KeynoteRef]:
    """A ``KeynoteRef`` for every part of ``drawing`` whose ``Meta`` data names a keynote
    (``("keynote", "T1")``, several keys split by commas), at the middle of what the part
    draws, in drawing order."""
    out: list[KeynoteRef] = []

    def walk(items) -> None:
        for it in items:
            keys = dict(getattr(it, "meta", Meta()).data).get(_META_KEY, "")
            if keys:
                b = Drawing(items=[it]).bounds()
                if b:
                    mid = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                    out.extend(KeynoteRef(k.strip(), mid) for k in keys.split(",") if k.strip())
                continue  # a tagged group is tagged once, not again for its parts
            inner = getattr(it, "items", None)
            if inner is not None and not isinstance(inner, str):
                walk(inner)

    walk(drawing.items)
    return out


def draw_tags(
    refs: Iterable[KeynoteRef],
    apply: Callable[[float, float], Point],
    size: float = TAG_MM,
    obstacles: tuple = (),
    notes: Mapping[str, str] | None = None,
    shape: str = "hexagon",
) -> list:
    """The tags of ``refs`` on paper, framed in ``shape`` (a ``draw.tags.SHAPES`` name), clear
    of each other; ``apply`` maps a point of the view's drawing to the sheet. A ref with
    ``text`` has its note from ``notes`` (key to text) written to the right of its tag,
    wrapped at ``_TEXT_CHARS``."""
    refs = list(refs)
    placed: list[Placed] = []
    free: list[Tag] = []
    for r in refs:
        tag = Tag(apply(*r.at), r.key, shape, LAYER,
                  Meta(kind="keynote", data=(("key", r.key),)))  # fmt: skip
        if r.tag_at is None:
            free.append(tag)
            continue
        hw, hh = _half(tag, size)
        center = apply(*r.tag_at)
        far = math.dist(center, tag.at) > max(hw, hh)
        placed.append(Placed(tag, center, hw, hh, size, far))
    placed += place(free, size=size, obstacles=tuple(p.box for p in placed) + tuple(obstacles))
    shapes = [s for p in placed for s in p.shapes()]
    order = [r for r in refs if r.tag_at is not None] + [r for r in refs if r.tag_at is None]
    for r, p in zip(order, placed, strict=True):
        note = (notes or {}).get(r.key, "") if r.text else ""
        if note:
            shapes.append(Text(p.box[2] + size * 0.5, p.center[1],
                               "\n".join(textwrap.wrap(note, _TEXT_CHARS)), size * 0.8,
                               color=INK, anchor="start", layer=annotation(LAYER),
                               title=f"{r.key}: {note}"))  # fmt: skip
    return printable(shapes)


def printable(shapes: list, width_mm: float = _LEADER_MM) -> list:
    """``shapes`` with frames and leaders no thinner than ``width_mm``, so a small tag still
    prints (``SheetSet.min_line_mm``)."""
    thin = (Circle, Line, Polygon)
    return [replace(s, width=max(s.width or 0.0, width_mm))
            if isinstance(s, thin) and s.stroke else s for s in shapes]  # fmt: skip


def keynote_list(register: KeynoteRegister, keys: Iterable[str]) -> list[Keynote]:
    """The keynotes of ``keys`` that are in ``register``, once each, in key order: what a
    sheet's keynote list shows."""
    want = set(keys)
    return [n for n in register.sorted() if n.key in want]
