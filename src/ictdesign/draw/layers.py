"""Your own layers: what each is called, what goes on it, how it stacks and how it starts.

Drawings put their content on shared layers (``draw.drawing.STANDARD_LAYERS``). A ``LayerTable``
changes that to a firm's or a project's own, in code or in a TOML file, without touching the
drawings. ``draw.sheets.SheetSet(layers=...)`` uses it on every page, and ``LayerTable.apply`` on
one drawing. Each ``[[layer]]`` has a ``name`` and any of these:

* ``takes``: the layers whose content goes on it, their sublayers with them;
* ``label``, ``color`` (an AutoCAD color index) and ``linetype``, as in ``draw.drawing.Layer``;
* ``visible``, ``printable`` and ``locked``: how it starts when a file is opened;
* ``above`` or ``below``: the layer that it lies right over or under.

What a row leaves out stays as the drawing has it. A name with a slash is a sublayer, so
``static/photos`` and ``static/details`` switch on and off together with ``static``.

>>> from ictdesign.draw import Drawing, Rect, Text
>>> plan = Drawing().add(Rect(0, 0, 9, 9, layer="equipment"), Text(4, 4, "R1", 2, layer="labels"))
>>> table = loads_layers(\"\"\"
... [[layer]]
... name = "T-RACK"
... takes = ["equipment"]
... above = "labels"
...
... [[layer]]
... name = "labels"
... visible = false
... \"\"\")
>>> layer_names(table.apply(plan))
['labels', 'T-RACK']
"""

from collections.abc import Iterable
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

from .._reading import toml
from ..errors import ICTDesignError
from .drawing import SEP, Drawing, Layer, LayerError, check_layer_name, linetypes
from .shapes import Component, Group, Use

__all__ = ["LayerRow", "LayerTable", "LayerTableError", "layer_names", "loads_layers",
           "read_layers"]  # fmt: skip

_SETTINGS = tuple(f.name for f in fields(Layer))


class LayerTableError(ICTDesignError, ValueError):
    """A layer table that contradicts itself, or a file that isn't one."""


def _within(name: str, parent: str) -> bool:
    return name == parent or name.startswith(parent + SEP)


@dataclass(frozen=True, slots=True)
class LayerRow:
    """One layer: its ``name``, the layers it ``takes``, its settings (None leaves one as the
    drawing has it), and the layer it lies right ``above`` or ``below``, a sublayer of the same
    parent."""

    name: str
    takes: tuple[str, ...] = ()
    label: str | None = None
    color: int | None = None
    linetype: str | None = None
    visible: bool | None = None
    printable: bool | None = None
    locked: bool | None = None
    above: str = ""
    below: str = ""

    def __post_init__(self) -> None:
        try:
            for name in (self.name, *self.takes, *filter(None, (self.above, self.below))):
                check_layer_name(name)
        except LayerError as exc:
            raise LayerTableError(str(exc)) from None
        where = f"Layer {self.name!r}"
        if "0" in (self.name, *self.takes):
            raise LayerTableError('Layer "0" holds what is on no layer, so it has no row.')
        if self.color is not None and not 1 <= self.color <= 255:
            raise LayerTableError(f"{where}: color is from 1 to 255, not {self.color}.")
        if self.linetype and self.linetype not in linetypes():
            raise LayerTableError(f"{where}: no line type {self.linetype!r}; use one of "
                                  f"{', '.join(linetypes())}.")  # fmt: skip
        if self.above and self.below:
            raise LayerTableError(f"{where} is above one layer or below one, not both.")
        beside = self.above or self.below
        if beside and (beside == self.name
                       or beside.rpartition(SEP)[0] != self.name.rpartition(SEP)[0]):  # fmt: skip
            raise LayerTableError(f"{where} can't be placed by {beside!r}: name another layer "
                                  "with the same parent.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class LayerTable:
    """Rows of layers, applied to a drawing or to every page of a sheet set."""

    rows: tuple[LayerRow, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "rows", tuple(self.rows))
        names = [r.name for r in self.rows]
        taken = [t for r in self.rows for t in r.takes]
        for what, found in (("has two rows", names), ("is taken by two rows", taken)):
            twice = next((n for n in found if found.count(n) > 1), None)
            if twice:
                raise LayerTableError(f"Layer {twice!r} {what}.")

    def layer_for(self, name: str) -> str:
        """The layer that content on layer ``name`` goes on.

        Parameters
        ----------
        name
            The layer the drawing has it on.

        Returns
        -------
        str
            The layer that takes it, or takes its nearest parent; else ``name``.

        >>> table = LayerTable((LayerRow("T-CABL", takes=("cabling",)),))
        >>> table.layer_for("cabling/fiber"), table.layer_for("power")
        ('T-CABL/fiber', 'power')
        """
        found = [(t, r.name) for r in self.rows for t in r.takes if _within(name, t)]
        if not found:
            return name
        taken, to = max(found, key=lambda pair: len(pair[0]))
        return to + name[len(taken) :]

    def apply(self, drawing: Drawing) -> Drawing:
        """The drawing on these layers; the one given isn't changed.

        Parameters
        ----------
        drawing
            The drawing.

        Returns
        -------
        Drawing
            A copy with its content on the table's layers, in the table's order and settings.
        """
        move = _Move(self)
        order: list[str] = []
        settings: dict[str, Layer] = {}
        for name in _stacked(drawing):
            to = self.layer_for(name)
            order.append(to)
            own = drawing.layer(name)
            settings.setdefault(to, own if to == name else replace(own, label=""))
        for row in self.rows:
            own = settings.get(row.name) or drawing.layer(row.name)
            given = {k: v for k in _SETTINGS if (v := getattr(row, k)) is not None}
            settings[row.name] = replace(own, **given)
            order.append(row.name)
        order = _nested(order)
        for row in self.rows:
            if row.above or row.below:
                order = _beside(order, row)
        return replace(
            drawing,
            items=move.items(drawing.items),
            styles={k: replace(s, layer=self.layer_for(s.layer)) if s.layer else s
                    for k, s in drawing.styles.items()},
            page_parts={k: tuple(move.items(v)) for k, v in drawing.page_parts.items()},
            layers={name: settings[name] for name in order if name != "0"},
        )  # fmt: skip


class _Move:
    """Puts shapes on the layers a table has for them, each component once."""

    def __init__(self, table: LayerTable) -> None:
        self.table = table
        self.done: dict[int, tuple[Component, Component]] = {}  # the old one too, so its id holds

    def items(self, items: Iterable[Any]) -> list[Any]:
        return [self.item(it) for it in items]

    def item(self, it: Any) -> Any:
        new: dict[str, Any] = {}
        layer = getattr(it, "layer", "")
        if layer and (to := self.table.layer_for(layer)) != layer:
            new["layer"] = to
        if isinstance(it, Group):
            inner = tuple(self.items(it.items))
            if any(a is not b for a, b in zip(inner, it.items, strict=True)):
                new["items"] = inner
        elif isinstance(it, Use) and (part := self.component(it.component)) is not it.component:
            new["component"] = part
        return replace(it, **new) if new else it

    def component(self, part: Component) -> Component:
        if id(part) not in self.done:
            inner = tuple(self.items(part.items))
            same = all(a is b for a, b in zip(inner, part.items, strict=True))
            self.done[id(part)] = (part, part if same else replace(part, items=inner))
        return self.done[id(part)][1]


def layer_names(drawing: Drawing) -> list[str]:
    """The layers a drawing's content is on, bottom to top, each parent before its sublayers:
    the names a table's rows can take.

    Parameters
    ----------
    drawing
        The drawing, or a page of a sheet set.

    Returns
    -------
    list[str]
        The names; none when everything is on layer "0".
    """
    return [node.name for top in drawing.layer_tree() for node in top.walk()]


def _stacked(drawing: Drawing) -> list[str]:
    """Every layer a drawing uses or declares, bottom to top."""
    used = layer_names(drawing)
    return _nested([*(["0"] if "0" in used and "0" not in drawing.layers else []),
                    *drawing.layers, *used])  # fmt: skip


def _nested(names: Iterable[str]) -> list[str]:
    """``names`` once each, a layer's sublayers right after it, in the order they first come."""
    tree: dict[str, Any] = {}
    there = set()
    for name in names:
        there.add(name)
        at = tree
        for part in name.split(SEP):
            at = at.setdefault(part, {})

    def flat(at: dict[str, Any], above: str) -> list[str]:
        out = []
        for part, subs in at.items():
            name = above + part
            out += [name] * (name in there) + flat(subs, name + SEP)
        return out

    return flat(tree, "")


def _beside(order: list[str], row: LayerRow) -> list[str]:
    """``order`` with a row's layer, and its sublayers, right over or under the one it names;
    as it is when that one isn't there."""
    block = [n for n in order if _within(n, row.name)]
    rest = [n for n in order if not _within(n, row.name)]
    there = [i for i, n in enumerate(rest) if _within(n, row.above or row.below)]
    if not there:
        return order
    at = there[-1] + 1 if row.above else there[0]
    return rest[:at] + block + rest[at:]


def read_layers(path: str | Path) -> LayerTable:
    """A layer table from its file.

    Parameters
    ----------
    path
        The TOML file.

    Returns
    -------
    LayerTable
        The table.

    Raises
    ------
    LayerTableError
        If it isn't a layer table, saying where and why.
    """
    return loads_layers(Path(path).read_text("utf-8"))


def loads_layers(text: str) -> LayerTable:
    """A layer table from the text of its file.

    Parameters
    ----------
    text
        The TOML text.

    Returns
    -------
    LayerTable
        The table.

    Raises
    ------
    LayerTableError
        If it isn't a layer table, saying where and why.
    """
    data = toml(text, "Not TOML", LayerTableError)
    rows = data.get("layer")
    if set(data) != {"layer"} or not isinstance(rows, list):
        raise LayerTableError("A layer table's file is a list of [[layer]], and nothing else.")
    return LayerTable(tuple(_row(r, f"Layer {n}") for n, r in enumerate(rows, 1)))


_KINDS: dict[str, type] = {"takes": list, "color": int, "visible": bool, "printable": bool,
                           "locked": bool}  # fmt: skip


def _row(data: Any, where: str) -> LayerRow:
    known = [f.name for f in fields(LayerRow)]
    if not isinstance(data, dict) or not data.get("name"):
        raise LayerTableError(f"{where} has no name.")
    for key, value in data.items():
        if key not in known:
            raise LayerTableError(f"{where} has no setting {key}; it can have {', '.join(known)}.")
        right = type(value) is _KINDS.get(key, str)
        if key == "takes" and isinstance(value, list):
            right = all(isinstance(v, str) for v in value)
        if not right:
            raise LayerTableError(f"{where}: {key} can't be {value!r}.")
    return LayerRow(**{**data, "takes": tuple(data.get("takes", ()))})
