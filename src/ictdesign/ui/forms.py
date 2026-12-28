"""The forms of the local page: each command's options, read from the ``ictutils`` parser.

The parser says what a command takes, so a new option appears on the page by itself. What it
can't say is which options are files: :data:`OFFERED` does, and lists the commands the page may
run at all. Any other command is refused.

>>> [f.dest for f in form("grid").fields]
['kind', 'spacing', 'band']
>>> arguments("grid", {"kind": "cwdm"})
['grid', 'cwdm']
"""

import argparse
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from importlib.util import find_spec
from typing import Any

RESULTS = "results"  # the folder in a job's own that a command writes to


class FormError(ValueError):
    """An answer on a form that its command can't take."""


@dataclass(frozen=True, slots=True)
class FileSlot:
    """An option that is a file. ``kind`` is ``file`` or ``files`` for what a command reads,
    ``folder`` for a folder of files it reads, and ``write`` for what it writes, which gets
    ``name`` in the results. ``on`` ticks a file that is written only if asked for, and
    ``always`` is one the command is no use without. ``label`` and ``hint`` replace the
    parser's words, which are about paths."""

    kind: str
    accept: str = ""
    name: str = ""
    on: bool = False
    needs: tuple[str, ...] = ()
    label: str = ""
    hint: str = ""
    always: bool = False


@dataclass(frozen=True, slots=True)
class Offer:
    """A command the page may run: its title there, its files, the options left out because they
    are for scripts, and the optional packages it needs."""

    title: str
    files: Mapping[str, FileSlot] = field(default_factory=dict)
    hide: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()


_PDF = ".pdf"
_READS = ("pypdf",)
_CROPS = ("pypdf", "pypdfium2", "PIL")
# Which extra of ictdesign installs a package.
_EXTRA = {"pypdf": "markups", "pypdfium2": "markups", "PIL": "markups", "reportlab": "pdf"}
# Never on a form: the page shows text, and problems rather than exit codes.
_SCRIPTS = ("help", "json", "quiet")

OFFERED: dict[str, Offer] = {
    "markups": Offer(
        "Punch list from a marked-up PDF",
        {
            "file": FileSlot("file", _PDF, label="Marked-up PDF", hint="The set with the comments"),
            "clean": FileSlot("file", _PDF, label="Clean PDF"),
            "csv": FileSlot("write", name="punch-list.csv", on=True, label="Punch list (CSV)"),
            "pdf": FileSlot("write", name="report.pdf", on=True, needs=("reportlab", *_CROPS),
                            label="Report (PDF)"),
            "crops": FileSlot("write", name="crops", needs=_CROPS, label="Pictures (PNG)"),
        },
        needs=_READS,
    ),
    "markups-clone": Offer(
        "Copy markups onto other sets",
        {
            "file": FileSlot("file", _PDF, label="Marked-up PDF", hint="The set to copy from"),
            "targets": FileSlot("folder", _PDF, label="Other sets",
                                hint="The PDFs to copy the markups onto; yours are not changed"),
            "out": FileSlot("write", name="marked", label="Marked copies",
                            hint="A copy of each of the other sets, with the markups on it"),
        },
        needs=_READS,
    ),
    "markups-scan": Offer(
        "Read the markups of many PDFs",
        {
            "paths": FileSlot("folder", _PDF, label="PDFs",
                              hint="The files, or a folder of them and its subfolders"),
            "db": FileSlot("write", name="markups.sqlite", always=True, label="Markup database",
                           hint="Every markup in one file, to make a punch list from"),
        },
        hide=("force", "retry_failed"),  # each run starts from an empty database
        needs=_READS,
    ),
    "markups-export": Offer(
        "Punch list from a markup database",
        {
            "db": FileSlot("file", ".sqlite", label="Markup database", always=True,
                           hint="The file that “Read the markups of many PDFs” made"),
            "csv": FileSlot("write", name="punch-list.csv", on=True, label="Punch list (CSV)"),
            "jsonl": FileSlot("write", name="markups.jsonl", label="Every detail (JSON)"),
        },
    ),
    "channel": Offer("Check a channel", {"file": FileSlot("file", ".toml", label="Channel file")}),
    "budget": Offer("Check an optical power budget"),
    "otdr": Offer(
        "Accept a link from its OTDR traces",
        {
            "traces": FileSlot("files", ".sor", label="Traces from the A end"),
            "channel": FileSlot("file", ".toml", label="Channel file"),
            "b_to_a": FileSlot("files", ".sor", label="Traces from the B end"),
        },
    ),
    "grid": Offer("List WDM channels"),
    "catalog": Offer(
        "Build a cable assembly catalog",
        {
            "skus": FileSlot("file", ".toml,.csv", label="SKU list"),
            "out": FileSlot("write", name="catalog", on=True, label="Catalog",
                            hint="An index, a sheet for each assembly and the PDF"),
        },
    ),
}  # fmt: skip
"""The commands the page may run, in the order it lists them."""


@dataclass(frozen=True, slots=True)
class Field:
    """One question on a form. ``kind`` is one of ``file``, ``files``, ``folder``, ``write``,
    ``check``, ``choice``, ``number``, ``text`` and ``lines`` (one answer to a line)."""

    dest: str
    label: str
    kind: str
    hint: str = ""
    required: bool = False
    default: str = ""
    choices: tuple[str, ...] = ()
    accept: str = ""
    on: bool = False
    missing: str = ""  # how to install what it needs, if that isn't installed


@dataclass(frozen=True, slots=True)
class Form:
    """A command as the page shows it."""

    command: str
    title: str
    about: str
    fields: tuple[Field, ...]
    missing: str = ""


def _install(needs: Sequence[str]) -> str:
    extras = sorted({_EXTRA[n] for n in needs if find_spec(n) is None})
    return f'pip install "ictdesign[{",".join(extras)}]"' if extras else ""


def _words(dest: str) -> str:
    text = dest.replace("_", " ")
    return text[:1].upper() + text[1:]


def _hint(text: str) -> str:
    text = re.sub(r" ?\(- for standard input\)", "", text)
    text = re.sub(r",? repeatable$", "", text)
    text = re.sub(r"--([a-z][a-z-]*)", lambda m: f"“{_words(m[1].replace('-', '_'))}”", text)
    return text[:1].upper() + text[1:]


def _commands() -> dict[str, argparse.ArgumentParser]:
    from ..cli import parser

    subs = next(a for a in parser()._actions if isinstance(a, argparse._SubParsersAction))
    return dict(subs.choices)


def _offered(command: str) -> tuple[Offer, list[argparse.Action]]:
    if command not in OFFERED:
        raise FormError(f"the page can't run {command!r}")
    offer = OFFERED[command]
    actions = _commands()[command]._actions
    return offer, [a for a in actions if a.dest not in (*_SCRIPTS, *offer.hide)
                   and not a.dest.startswith("fail_on_")]  # fmt: skip


def _required(a: argparse.Action, slot: FileSlot | None = None) -> bool:
    if slot and slot.always:
        return True
    return a.required if a.option_strings else a.nargs not in ("?", "*")


def _field(a: argparse.Action, slot: FileSlot | None) -> Field:
    label, hint, required = _words(a.dest), _hint(a.help or ""), _required(a, slot)
    if slot:
        return Field(a.dest, slot.label or label, slot.kind, slot.hint or hint, required,
                     accept=slot.accept, on=slot.on or required,
                     missing=_install(slot.needs))  # fmt: skip
    if a.nargs == 0:
        return Field(a.dest, label, "check", hint)
    default = "" if a.default in (None, [], "") else str(a.default)
    if a.choices is not None:
        return Field(a.dest, label, "choice", hint, required, default,
                     tuple(str(c) for c in a.choices))  # fmt: skip
    if isinstance(a, argparse._AppendAction) or a.nargs in ("+", "*"):
        return Field(a.dest, label, "lines", hint, required, default)
    kind = "number" if a.type in (int, float) else "text"
    return Field(a.dest, label, kind, hint, required, default)


def form(command: str) -> Form:
    """The form of one command.

    Parameters
    ----------
    command
        Its name in :data:`OFFERED`.

    Returns
    -------
    Form
        The form, its fields in the parser's order.
    """
    offer, actions = _offered(command)
    about = _commands()[command].description or ""
    fields = tuple(_field(a, offer.files.get(a.dest)) for a in actions)
    return Form(command, offer.title, about, fields, _install(offer.needs))


def all_forms() -> list[Form]:
    """Every form the page offers.

    Returns
    -------
    list[Form]
        The forms, in the order of :data:`OFFERED`.
    """
    return [form(c) for c in OFFERED]


def _typed(a: argparse.Action, value: Any) -> str:
    text = str(value).strip()
    if "\0" in text or "\n" in text:
        raise FormError(f"{_words(a.dest)}: give one line")
    if a.choices is not None and text not in [str(c) for c in a.choices]:
        raise FormError(f"{_words(a.dest)}: choose one of {', '.join(map(str, a.choices))}")
    if callable(a.type):
        try:
            a.type(text)
        except (TypeError, ValueError):
            raise FormError(f"{_words(a.dest)}: {text!r} is not a number") from None
    return text


def _given(a: argparse.Action, slot: FileSlot | None, answers: Mapping[str, Any],
           uploads: Mapping[str, Sequence[str]]) -> list[str]:  # fmt: skip
    """The values of one option, empty when it is left out."""
    if slot and slot.kind == "write":
        wanted = _required(a, slot) or answers.get(a.dest) is True
        return [f"{RESULTS}/{slot.name}"] if wanted else []
    if slot:
        files = list(uploads.get(a.dest, ()))
        # a folder goes as one name, since a command line can't hold a thousand
        return [a.dest] if files and slot.kind == "folder" else files
    value = answers.get(a.dest)
    if value in (None, "", False):
        return []
    many = isinstance(a, argparse._AppendAction) or a.nargs in ("+", "*")
    lines = str(value).splitlines() if many else [value]
    return [t for t in (_typed(a, x) for x in lines) if t]


def arguments(command: str, answers: Mapping[str, Any],
              uploads: Mapping[str, Sequence[str]] | None = None) -> list[str]:  # fmt: skip
    """The arguments that run a command as its form was answered.

    Only the command's own options are read from ``answers``, and each value is joined to its
    option (``--title=-x``), so an answer can't add an option of its own.

    Parameters
    ----------
    command
        Its name in :data:`OFFERED`.
    answers
        The answers by field: text, or true for a box that is ticked.
    uploads
        The files given for each field, as paths in the job's folder.

    Returns
    -------
    list[str]
        The arguments for :func:`ictdesign.cli.main`.
    """
    offer, actions = _offered(command)
    positional: list[str] = []
    options: list[str] = []
    for a in actions:
        slot = offer.files.get(a.dest)
        if a.option_strings and a.nargs == 0:
            if answers.get(a.dest) is True:
                options.append(a.option_strings[-1])
            continue
        values = _given(a, slot, answers, uploads or {})
        if not values and _required(a, slot):
            raise FormError(f"{slot.label if slot else _words(a.dest)} is needed")
        if not a.option_strings:
            if any(v.startswith("-") for v in values):
                raise FormError(f"{_words(a.dest)}: can't start with a hyphen")
            positional += values
        elif a.nargs in ("+", "*"):
            options += [a.option_strings[-1], *values] if values else []
        else:
            options += [f"{a.option_strings[-1]}={v}" for v in values]
    return [command, *positional, *options]


__all__ = ["OFFERED", "RESULTS", "Field", "FileSlot", "Form", "FormError", "Offer", "all_forms",
           "arguments", "form"]  # fmt: skip
