"""What belongs together in a drawing: its parts, one inside the other, and the tree they make.

A part is a ``Group``, a placed component (``Use``) or a single shape with a ``Meta``: its
``id`` is the part's key in the design, its ``kind`` what it is. A device in a rack is a part,
and so is each bay on its front, the module in the bay and the module's handle. SVG writes a
group for each, so a part can be found, selected and moved as one thing, and ``part_tree``
lists them again.

A device that comes back many times is drawn once: ``Blocks`` makes the component the first
time and places it after that. Ids inside a component start with the component's name, and
``part_tree`` puts the placed part's own id there, so two of the same device have ports of
their own:

>>> from ictdesign.draw import Drawing, Group, Meta, Rect
>>> blocks = Blocks()
>>> def switch(key):
...     port = Group((Rect(5, 5, 9, 8),), meta=Meta.of(f"port:{key}:1", "port"))
...     return (Rect(0, 0, 440, 44), port)
>>> d = Drawing().add(
...     blocks.place("switch-front", switch, (0, 0), Meta.of("rack:A1/switch:2", "device")),
...     blocks.place("switch-front", switch, (0, 44), Meta.of("rack:A1/switch:1", "device")))
>>> d.items[0].component is d.items[1].component
True
>>> for part in part_tree(d):
...     print(part.kind, part.id, [p.id for p in part.parts])
device rack:A1/switch:2 ['port:rack:A1/switch:2:1']
device rack:A1/switch:1 ['port:rack:A1/switch:1:1']

A drawing keeps its layers outermost, so a part with shapes on two layers is a group in each,
under one id; a part shown in two views has one id too. ``part_tree`` counts it once.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Any

from .drawing import Drawing, _split
from .shapes import Component, Group, Meta, Style, Use
from .transform import IDENTITY, Transform, translate

__all__ = ["Blocks", "DrawnPart", "bundle", "leaf_shapes", "part_tree", "rekeyed"]


class Blocks:
    """The components of one drawing, each drawn once. Two that would get the same name but
    are not drawn alike get a number after it.

    ``styles`` are the drawing's. They say which layers a component's shapes are on: one with
    shapes on two layers, such as a device and its label, becomes a component for each, so the
    layers still switch on and off on their own."""

    def __init__(self, styles: Mapping[str, Style] | None = None) -> None:
        self._look = Drawing(styles=dict(styles or {}))
        self._drawn: dict[str, tuple[object, tuple[tuple[str, Component], ...]]] = {}

    def place(self, name: str, draw: Callable[[str], Iterable], at: tuple[float, float],
              meta: Meta, *, title: str = "", like: object = None) -> Use | Group:  # fmt: skip
        """A component placed with its own 0, 0 at ``at``.

        Parameters
        ----------
        name
            The component's name.
        draw
            Gives the component's items from the key their ids start with, which is the
            component's name.
        at
            Where its 0, 0 goes.
        meta
            What the placed part is.
        title
            The part's title.
        like
            What the drawing depends on besides the name: the same means that it can be used
            again without drawing it.

        Returns
        -------
        Use | Group
            The placed component, or a group of one for each layer.
        """
        n, own = 1, name
        while own in self._drawn and self._drawn[own][0] != like:
            n += 1
            own = f"{name}-{n}"
        if own not in self._drawn:
            layers: dict[str, list] = {}
            for layer, it in _split(self._look, tuple(draw(own)), "0"):
                layers.setdefault(layer, []).append(it)
            made = []
            for i, (layer, items) in enumerate(layers.items()):
                each = f"{own}-{layer.replace('/', '-')}" if i else own
                made.append((layer, Component(each, rekeyed(items, own, each) if i
                                              else tuple(items), title)))  # fmt: skip
            self._drawn[own] = like, tuple(made)
        uses = tuple(Use(c, translate(*at), title, "" if layer == "0" else layer, meta)
                     for layer, c in self._drawn[own][1])  # fmt: skip
        return uses[0] if len(uses) == 1 else Group(uses)


def bundle(items: Iterable, parts: Iterable[tuple[Meta, str, Iterable]]) -> list:
    """Items with those of each part in a group of its own, where the first of them was.

    Parameters
    ----------
    items
        The items, such as ``Drawing.items``.
    parts
        What each part is, its title, and the items that are it, the very same ones. A part whose
        items are already in groups made by an earlier one takes those groups whole. A shape
        that has the part's own meta gives it up to the group, with its title when that is
        the part's.

    Returns
    -------
    list
        The items, grouped.
    """
    out: list = list(items)
    at = {id(it): i for i, it in enumerate(out)}
    into: dict[int, Group] = {}  # an item, or a group, to the group that took it
    for meta, title, mine in parts:
        held = {}
        for it in mine:
            while id(it) in into:
                it = into[id(it)]
            if id(it) in at:
                held[at[id(it)]] = it
        if not held:
            continue
        first, *rest = sorted(held)
        whole = Group(tuple(replace(h, meta=Meta(), title="" if h.title == title else h.title)
                            if getattr(h, "meta", None) == meta else h
                            for h in (held[i] for i in (first, *rest))),
                      title=title, meta=meta)  # fmt: skip
        out[first] = whole
        for i in rest:
            out[i] = None
        into.update((id(h), whole) for h in held.values())
        at[id(whole)] = first
    return [it for it in out if it is not None]


def leaf_shapes(items: Iterable, transform: Transform = IDENTITY) -> Iterator[tuple]:
    """Every shape in ``items`` with its transform to the drawing, through groups and placed
    components, in drawing order.

    Parameters
    ----------
    items
        The items, such as ``Drawing.items``.
    transform
        The transform already applied to them.

    Returns
    -------
    Iterator[tuple]
        Each shape and its transform.
    """
    for it in items:
        if isinstance(it, Group):
            yield from leaf_shapes(it.items, transform @ it.transform)
        elif isinstance(it, Use):
            yield from leaf_shapes(it.component.items, transform @ it.transform)
        else:
            yield it, transform


def rekeyed(items: Iterable, old: str, new: str) -> tuple:
    """Items with ids that start with the key ``new`` in place of ``old``, to use what one
    component holds in another."""
    out = []
    for it in items:
        if isinstance(it, Group):
            it = replace(it, items=rekeyed(it.items, old, new))
        if (meta := getattr(it, "meta", None)) and meta.id:
            it = replace(it, meta=replace(meta, id=meta.id.replace(old, new, 1)))
        out.append(it)
    return tuple(out)


@dataclass(frozen=True, slots=True)
class DrawnPart:
    """A part of a drawing: its ``id``, its ``kind``, its ``title`` and ``data``, the name of
    its ``component`` when it is a placed one, and the ``parts`` in it."""

    id: str
    kind: str
    title: str = ""
    data: tuple[tuple[str, str], ...] = ()
    component: str = ""
    parts: tuple[DrawnPart, ...] = ()

    def walk(self) -> Iterator[DrawnPart]:
        """The part and every part in it, from the outside in."""
        yield self
        for p in self.parts:
            yield from p.walk()


def part_tree(drawing: Drawing | Iterable) -> tuple[DrawnPart, ...]:
    """The parts of a drawing with an id, one inside the other, in drawing order.

    Parameters
    ----------
    drawing
        The drawing, or items of one.

    Returns
    -------
    tuple[DrawnPart, ...]
        The outermost parts, each with the parts in it. One that is drawn in several places
        under the same id is there once, with everything that is in it anywhere.
    """
    items = drawing.items if isinstance(drawing, Drawing) else drawing
    return _parts([(it, "", "") for it in items])


def _parts(items: list[tuple[object, str, str]]) -> tuple[DrawnPart, ...]:
    """The parts of items that each come with the component name their ids start with and what
    to put in its place."""
    found: dict[str, tuple[Any, list[tuple[object, str, str]]]] = {}
    queue = list(reversed(items))
    while queue:
        it, name, key = queue.pop()
        meta = getattr(it, "meta", None) or Meta()
        own = meta.id.replace(name, key, 1) if name else meta.id
        inside: list = []
        if isinstance(it, Use):
            # Without an id of its own, a placed component's parts keep the component's name.
            inside = [(i, it.component.name if own else "", own) for i in it.component.items]
        elif isinstance(it, Group):
            inside = [(i, name, key) for i in it.items]
        if own:
            found.setdefault(own, (it, []))[1].extend(inside)
        else:
            queue.extend(reversed(inside))
    return tuple(DrawnPart(k, it.meta.kind, getattr(it, "title", ""), it.meta.data,
                           it.component.name if isinstance(it, Use) else "", _parts(inside))
                 for k, (it, inside) in found.items())  # fmt: skip
