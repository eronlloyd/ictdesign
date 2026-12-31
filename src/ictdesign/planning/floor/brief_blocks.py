"""The kinds of pod in the brief of a hall that mixes several, such as GPU pods with storage and
general compute (#1188).

``BriefBlock`` is one of them: a GPU system by name or cabinets of your own, and how many the hall
gets. ``planning.floor.hall_brief.HallBrief`` takes them as its ``blocks``, and lists what each one
leaves open.

Two kinds may call a cabinet the same, such as LEAF. The first keeps the name, and ``own_names``
gives the others one with their block's name before it, so that no cable, load or weight is taken
for another's.

>>> BriefBlock.read("GPU=dgx-gb200, count=6, sus=2")
BriefBlock(name='GPU', system='dgx-gb200', cabinets=None, count=6, at_least=0, pod_sus=2, \
trunks=None, aisle_mm=0)
>>> own_names([("GPU", ["GPU", "LEAF"]), ("Storage", ["DISK", "LEAF"])])
[{'GPU': 'GPU', 'LEAF': 'LEAF'}, {'DISK': 'DISK', 'LEAF': 'STORAGELEAF'}]
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from ...units import length_mm
from .hall_cabinets import HallCabinets, load
from .rules import RuleError

__all__ = ["BriefBlock", "BriefKind", "own_names"]

POD_SUS = 4  # the scalable units of a pod, unless the brief says
_LONGEST = 12  # letters in a cabinet's name
_KEYS = {"count": "count", "at-least": "at_least", "sus": "pod_sus", "trunks": "trunks",
         "aisle": "aisle_mm"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class BriefBlock:
    """One kind of pod: its ``name``, and a GPU ``system`` or your own ``cabinets``. The hall gets
    ``count`` of them, or ``at_least`` so many and more where they fit; with neither, as many as
    fit. A pod has ``pod_sus`` scalable units. ``trunks`` is how many go from each of its top
    network cabinets to each distribution area, 0 for none, and ``aisle_mm`` the narrowest aisle
    beside its rows, where that is wider than the hall's. What is None is recommended and listed."""

    name: str
    system: str = ""
    cabinets: HallCabinets | None = None
    count: int | None = None
    at_least: int = 0
    pod_sus: int | None = None
    trunks: int | None = None
    aisle_mm: float = 0

    def __post_init__(self) -> None:
        if not re.search("[A-Za-z]", self.name):
            raise RuleError(f"A kind of pod needs a name with a letter, not “{self.name}”.")
        if bool(self.system) == bool(self.cabinets):
            raise RuleError(f"{self.name}: give a GPU system or your own cabinets, one of the two.")
        if self.count is not None and (self.count < 1 or self.at_least):
            raise RuleError(f"{self.name}: count is 1 or more, and stands in place of at_least.")
        if min(self.at_least, self.trunks or 0, self.aisle_mm) < 0:
            raise RuleError(f"{self.name}: at_least, trunks and the aisle are 0 or more.")
        if self.sus < 1:
            raise RuleError(f"{self.name}: a pod has at least 1 scalable unit.")

    @property
    def sus(self) -> int:
        """The scalable units of a pod."""
        return POD_SUS if self.pod_sus is None else self.pod_sus

    @classmethod
    def read(cls, text: str) -> BriefBlock:
        """A kind of pod from text: its name, what it is, and the rest.

        Parameters
        ----------
        text
            Such as ``"GPU=dgx-gb200, count=6"`` or ``"Storage=storage.toml, count=1, sus=2"``,
            where a name that ends in ``.toml`` is the file with your own cabinets. ``at-least``,
            ``trunks`` and ``aisle`` can follow too.

        Returns
        -------
        BriefBlock
            The kind of pod.

        Raises
        ------
        RuleError
            It can't be read. The message says why.
        """
        first, *rest = text.split(",")
        name, _, what = (x.strip() for x in first.partition("="))
        if not name or not what:
            raise RuleError(f"“{text}”: give the kind of pod a name and say what it is, such as "
                            "GPU=dgx-gb200 or Storage=storage.toml.")  # fmt: skip
        given: dict[str, Any] = {}
        for part in rest:
            key, _, value = (x.strip() for x in part.partition("="))
            if key not in _KEYS:
                raise RuleError(f"{name}: there is no “{key}”; there are: {', '.join(_KEYS)}.")
            try:
                given[_KEYS[key]] = length_mm(value) if key == "aisle" else int(value)
            except ValueError:
                want = "a size, such as 5 ft" if key == "aisle" else "a whole number"
                raise RuleError(f"{name}: {key} is {want}, not “{value}”.") from None
        if Path(what).suffix == ".toml":
            return cls(name, cabinets=load(what), **given)
        return cls(name, what, **given)


@dataclass(frozen=True, slots=True)
class BriefKind:
    """What one pod of a kind comes to: its ``cabinets``, with the ``kept`` places for cooling units
    that are not among them, its ``gpus`` and its power, ``it_kw``. ``asked`` is how many the hall
    gets, in words, and ``count`` that number when it is settled."""

    name: str
    asked: str
    count: int | None
    cabinets: int
    kept: int
    gpus: int
    it_kw: float

    def row(self) -> dict[str, Any]:
        """It as plain values.

        Returns
        -------
        dict[str, Any]
            Each by its name.
        """
        return {f.name: getattr(self, f.name) for f in fields(self)}


def own_names(blocks: Sequence[tuple[str, Iterable[str]]]) -> list[dict[str, str]]:
    """A name of its own for every cabinet of several kinds of pod, none the start of another, as
    ``LEAF*`` stands for LEAF1 and LEAF2.

    Parameters
    ----------
    blocks
        The name of each kind of pod and those of its cabinets.

    Returns
    -------
    list[dict[str, str]]
        For each kind, what every cabinet is called now, by what it was.

    Raises
    ------
    RuleError
        A block's name is of no use for it.
    """
    every = [list(names) for _, names in blocks]
    taken = ["MDA", "SERVICE", "SU"]
    out: list[dict[str, str]] = []

    def free(name: str, others: Iterable[str]) -> bool:
        return not any(name.startswith(t) or t.startswith(name) for t in (*taken, *others))

    for n, (block, _) in enumerate(blocks):
        mine: dict[str, str] = {}
        letters = re.sub("[^A-Z]", "", block.upper())
        for name in every[n]:
            rest = [x for x in every[n] if x != name and x not in mine]
            rest += mine.values()
            new = name
            if not free(name, rest):
                short = letters[: max(1, _LONGEST - len(name))]
                tries = (f"{short[:k]}{x}{name}"[:_LONGEST]
                         for x in ("", *"BCDEFGHJKLMNPQRSTUVWXYZ")
                         for k in range(len(short) - len(x), -1, -1))  # fmt: skip
                later = {x for names in every[n + 1 :] for x in names}
                new = next((t for t in tries if t != name and free(t, (*rest, *later))), "")
                if not new:
                    raise RuleError(f"{block}: its cabinet {name} needs another name: another kind "
                                    "of pod has one like it.")  # fmt: skip
            mine[name] = new
        taken += mine.values()
        out.append(mine)
    return out
