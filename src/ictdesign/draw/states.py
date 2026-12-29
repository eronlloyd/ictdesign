"""Parts that change state: link lights, power LEDs, buttons, transceivers seated or empty.

A part's state is ``Meta.state`` (``"up"``, ``"off"``, ``"pressed"``), on a shape, a
``Group`` or a placed component (``Use``). Each state looks like a style of its own, named
``"<style>:<state>"``, drawn over the shape's named style: with
``styles={"led": Style(fill=GRAY), "led:up": Style(fill=GREEN)}``, a shape in style ``"led"``
inside a part in state ``"up"`` is green, and in any other state gray.

The library draws each state and writes it as data; which state a part is in, and keeping
track of it, is the app's work:

* Every output draws the state a part is in, so a spec sheet can show all links up
  (``with_states`` sets them by part id). A ``Style`` that isn't ``visible`` leaves its
  shapes out; a style's ``animation`` (``animations()``) is drawn still.
* SVG writes the state as ``data-state`` (and ``data-state-label``) on the part and its words
  in the part's title, so it is never told by color alone. With ``to_svg(classes=True)``,
  ``state_css`` gives a stylesheet with every state's look and animation, so a page shows
  another state by changing ``data-state`` alone (a script, or an HTMX swap of the part),
  without a redraw. Serve it as a file: the rules are never written inline, so the page keeps
  a strict Content-Security-Policy.

>>> from ictdesign.draw import Circle, Drawing, Meta, Style, to_svg
>>> d = Drawing(styles={"led": Style(fill="#52514e"), "led:up": Style(fill="#2e9e44")})
>>> d.add(Circle(5, 5, 1, style="led", meta=Meta.of("p1-led", "led", state="up",
...                                                 state_label="Link up")))
Drawing(...)
>>> d.style(d.items[0]).fill
'#2e9e44'
>>> to_svg(d, classes=True).split("<circle ")[1]
'cx="5" cy="5" r="1" fill="#2e9e44" class="d-led" data-id="p1-led" data-kind="led" \
data-state="up" data-state-label="Link up"><title>Link up</title></circle></svg>'
>>> print(state_css(d))
.d-led:not(text) { fill: #52514e; }
.d-led[data-state]:not(text) { fill: #52514e; }
[data-state="up"] .d-led:not(text), .d-led[data-state="up"]:not(text) { fill: #2e9e44; }
"""

import re
from collections.abc import Mapping
from dataclasses import replace

from .._compat import keywords
from ..errors import ICTDesignError
from .drawing import INK, STATE_SEP, Drawing
from .shapes import Group, Style

__all__ = ["ANIMATIONS", "StateError", "animations", "state_css", "state_styles", "with_states"]


class StateError(ICTDesignError):
    """A state that can't be drawn: an unknown animation, a part that isn't there, or a
    state's look that its style can't go back from."""


# Each animation: its keyframes and how it runs. Opacity only, so it never moves a part
# off its place, and a page that prefers reduced motion gets the still look.
ANIMATIONS: dict[str, tuple[str, str]] = {
    "blink": ("50% { opacity: 0.15; }", "1s step-end infinite"),
    "blink-fast": ("50% { opacity: 0.15; }", "0.4s step-end infinite"),
    "pulse": ("50% { opacity: 0.35; }", "2s ease-in-out infinite"),
}


# The same for a drawing at a moment (``draw.animate``): the period in seconds, the opacity at
# its middle, and whether it goes there smoothly or at once.
ANIMATION_S: dict[str, tuple[float, float, bool]] = {
    "blink": (1.0, 0.15, False),
    "blink-fast": (0.4, 0.15, False),
    "pulse": (2.0, 0.35, True),
}


_NAME = re.compile(r"[A-Za-z0-9_-]+")


def animations() -> tuple[str, ...]:
    """The names a ``Style``'s ``animation`` can take.

    >>> animations()
    ('blink', 'blink-fast', 'pulse')
    """
    return tuple(ANIMATIONS)


def state_styles(drawing: Drawing, theme: dict[str, Style] | None = None) -> dict[str, tuple]:
    """Each style that has looks for states, with its states, in the order they're declared.

    Parameters
    ----------
    drawing
        The drawing.
    theme
        Named styles that override the drawing's.

    Returns
    -------
    dict[str, tuple]
        Each style's states.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Style
    >>> state_styles(Drawing(styles={"led": Style(), "led:up": Style(), "led:fault": Style()}))
    {'led': ('up', 'fault')}
    """
    found: dict[str, list[str]] = {}
    for key in [*drawing.styles, *(theme or {})]:
        if STATE_SEP in key:
            name, state = key.split(STATE_SEP, 1)
            states = found.setdefault(name, [])
            if state not in states:
                states.append(state)
    return {name: tuple(states) for name, states in found.items()}


def with_states(drawing: Drawing, states: Mapping[str, str | tuple[str, str]]) -> Drawing:
    """A copy of the drawing with parts in the states given by their ids: a state, or a
    (state, label) pair. Parts inside placed components are set through the ``Use``.

    Parameters
    ----------
    drawing
        The drawing.
    states
        A part's id to its state, or to (state, label).

    Returns
    -------
    Drawing
        The copy.

    Raises
    ------
    StateError
        If no part has one of the ids.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Meta, Rect
    >>> d = Drawing().add(Rect(0, 0, 2, 2, meta=Meta.of("p1", "port")))
    >>> with_states(d, {"p1": ("up", "Link up")}).items[0].meta
    Meta(id='p1', kind='port', data=(), state='up', state_label='Link up')
    """
    wanted = {k: (v, "") if isinstance(v, str) else v for k, v in states.items()}
    seen: set[str] = set()

    def visit(items) -> tuple:
        out = []
        for it in items:
            meta = getattr(it, "meta", None)
            if meta is not None and meta.id in wanted:
                state, label = wanted[meta.id]
                it = replace(it, meta=replace(meta, state=state, state_label=label))
                seen.add(meta.id)
            if isinstance(it, Group):
                it = replace(it, items=visit(it.items))
            out.append(it)
        return tuple(out)

    items = list(visit(drawing.items))
    missing = sorted(set(wanted) - seen)
    if missing:
        raise StateError(f"No part has the id {', '.join(map(repr, missing))}; a state is set "
                         "on a shape, group or placed component by its Meta id.")  # fmt: skip
    return replace(drawing, items=items)


# The fields of a style a state can change, in the order their rules are written.
_FIELDS = ("fill", "stroke", "width", "opacity", "visible", "animation", "color")


@keywords("class_prefix")
def state_css(drawing: Drawing, theme: dict[str, Style] | None = None,
              *, class_prefix: str = "d-") -> str:  # fmt: skip
    """A stylesheet that shows each part's state from its ``data-state``, for a drawing
    written with ``to_svg(classes=True, class_prefix=...)``, and runs the animation of a style
    that has one (``Style.animation``), with states or without. It is empty when no style has
    either.

    Each style with states gets its own look as the rule for no state, then a rule for each
    state, for shapes in a part in that state or in it themselves (a shape's own state wins
    over its part's). Where parts in states hold parts in states, keep their styles apart:
    a stylesheet can't tell the nearer of two.

    Parameters
    ----------
    drawing
        The drawing.
    theme
        Named styles that override the drawing's.
    class_prefix
        The class prefix ``to_svg`` was given.

    Returns
    -------
    str
        The stylesheet.

    Raises
    ------
    StateError
        If a state sets a color (fill, stroke or text color) that its style leaves unset, so
        there is no look to go back to, or names an animation ``animations()`` doesn't list.
    """
    from .svg import class_name

    rules: list[str] = []
    animated: list[str] = []
    used: set[str] = set()
    for name, states in state_styles(drawing, theme).items():
        base = _look(drawing, theme, name)
        looks = {s: _look(drawing, theme, name + STATE_SEP + s) for s in states}
        changed = [f for f in _FIELDS if any(getattr(v, f) is not None
                                                        for v in looks.values())]  # fmt: skip
        if not changed:
            continue
        for field in changed:
            if field in ("fill", "stroke", "color") and getattr(base, field) is None:
                state = next(s for s, v in looks.items() if getattr(v, field) is not None)
                raise StateError(f"Style {name + STATE_SEP + state!r} sets {field} but {name!r} "
                                 f"doesn't, so a part can't go back to no state; give {name!r} "
                                 f"its own {field}.")  # fmt: skip
        cls = "." + class_name(name, class_prefix)
        rules += _rules(f"{cls}", base, changed, drawing, used)
        rules += _rules(f"{cls}[data-state]", base, changed, drawing, used)
        for state, look in looks.items():
            full = look.over(base)
            if not _NAME.fullmatch(state):
                raise StateError(f"State {state!r} of style {name!r} can't be written as CSS; "
                                 "use letters, digits, '-' and '_'.")  # fmt: skip
            q = f'"{state}"'
            rules += _rules(f"[data-state={q}] {cls}, {cls}[data-state={q}]", full, changed,
                            drawing, used)  # fmt: skip
        if "animation" in changed:
            animated.append(cls)
    stated = state_styles(drawing, theme)
    for name in dict.fromkeys([*drawing.styles, *(theme or {})]):
        look = _look(drawing, theme, name)
        if look.animation and STATE_SEP not in name and name not in stated:
            cls = "." + class_name(name, class_prefix)
            rules += _rules(cls, look, ["animation"], drawing, used)
            animated.append(cls)
    head = [f"@keyframes ictdraw-{a} {{ {ANIMATIONS[a][0]} }}" for a in ANIMATIONS if a in used]
    tail = ([f"@media (prefers-reduced-motion: reduce) {{ {', '.join(animated)} "
             "{ animation: none !important; } }"] if animated else [])  # fmt: skip
    return "\n".join(head + rules + tail)


def _look(drawing: Drawing, theme: dict[str, Style] | None, name: str) -> Style:
    """A named style as the theme and the drawing set it."""
    base, themed = drawing.styles.get(name), theme.get(name) if theme else None
    if themed is not None:
        return themed.over(base or Style())
    return base or Style()


def _rules(selector: str, s: Style, fields: list[str], drawing: Drawing,
           used: set[str]) -> list[str]:  # fmt: skip
    """The rules giving shapes ``selector`` matches the look ``s`` for ``fields``: one for
    shapes, one for text, whose color is its fill."""
    shape, text = [], []
    for field in fields:
        value = getattr(s, field)
        if field == "color":
            text.append(f"fill: {value or INK};")
        elif field in ("fill", "stroke"):
            shape.append(f"{field}: {value};")
        elif field == "width":
            shape.append(f"stroke-width: {_num(drawing.stroke if value is None else value)}px;")
        elif field == "opacity":
            shape.append(f"fill-opacity: {_num(1 if value is None else value)};")
        else:  # visible or animation: shapes and text alike
            if field == "visible":
                line = f"display: {'none' if value is False else 'inline'};"
            elif value and value not in ANIMATIONS:
                raise StateError(f"Unknown animation {value!r}; use one of "
                                 f"{', '.join(animations())}.")  # fmt: skip
            elif value:
                used.add(value)
                line = f"animation: ictdraw-{value} {ANIMATIONS[value][1]};"
            else:
                line = "animation: none;"
            shape.append(line)
            text.append(line)
    out = []
    if shape:
        out.append(f"{_each(selector, ':not(text)')} {{ {' '.join(shape)} }}")
    if text:
        out.append(f"{_each(selector, '', 'text')} {{ {' '.join(text)} }}")
    return out


def _each(selector: str, suffix: str, element: str = "") -> str:
    """Each selector of a list with ``suffix`` after it and ``element`` before its class."""
    parts = []
    for one in selector.split(", "):
        head, _, last = one.rpartition(" ")
        parts.append(f"{head} {element}{last}{suffix}".strip())
    return ", ".join(parts)


def _num(v: float) -> str:
    return f"{float(v):g}"
