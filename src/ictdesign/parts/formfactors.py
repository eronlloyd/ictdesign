"""Pluggable transceiver form factors (SFP to SFP224, SFP-DD, QSFP+ to QSFP112, QSFP-DD to
QSFP-DD1600, OSFP, OSFP-RHS and OSFP-XD) from ``data/form_factors.toml``: each module's size
from its MSA or SFF specification, its electrical lanes and their rates, its management
interface and power classes, and the NetBox interface type a port of it takes, drawn as engine
components.

A module is drawn with its front, the end a cable plugs into, to the left (pointing -x) and its
card edge to the right, as the MSA figures draw it: ``module_top`` and ``module_side`` at full
length, ``module_end`` looking into the front. The body (width × height × the length inside the
cage) and the overall length are to the cited sizes; the front's shape, the pull tab or bail,
the heat sink fins and the card edge are drawn in proportion, not to a specification
(``SCHEMATIC``). ``tab_color`` gives the color the standards set for a pull tab or bail, by
wavelength and reach; a form factor drawn on its own has a gray one. The top view
carries an ``Anchor`` at the optical port and the component's ``Meta.kind`` is the form
factor, so ``draw.anchors.check_fit`` refuses a module in a cage that doesn't take it.

>>> ff = form_factor("qsfp28")
>>> ff.width_mm, ff.height_mm, ff.length_mm, ff.lanes, ff.gbps
(18.35, 8.5, 72.4, 4, (100,))
>>> form_factor("osfp").netbox
('400gbase-x-osfp', '800gbase-x-osfp', '1.6tbase-x-osfp1600')
>>> [f.slug for f in form_factors().values() if f.family == "sfp"]
['sfp', 'sfp-plus', 'sfp28', 'sfp56', 'sfp112']
>>> by_netbox("100gbase-x-qsfp28").name
'QSFP28'
"""

from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import rows
from ..draw import Anchor, Component, Line, Meta, Polygon, Rect, Style
from ..errors import ICTDesignError

TAB_COLORS = {"": "#8f949a", "beige": "#d9c9a3", "yellow": "#f2d34b", "green": "#3fa757",
              "blue": "#2f6db5", "red": "#d1372f", "white": "#fbfbf9"}  # fmt: skip
"""Pull tab and bail colors by name, near the standards' recommended inks; gray for a module
whose optics are not known."""
SCHEMATIC = (
    "front shape",
    "pull tab or bail",
    "heat sink fins",
    "card edge",
)  # drawn in proportion, not taken from a specification

MODULE_STYLES = {
    "module-body": Style(fill="#c9cdd1", stroke="#2b2a27", width=0.18),
    "module-front": Style(fill="#b4b9be", stroke="#2b2a27", width=0.18),
    "module-fin": Style(stroke="#8c9298", width=0.25),
    "module-port": Style(fill="#2b2a27", stroke="#2b2a27", width=0.1),
    "module-card": Style(fill="#3c7a3a", stroke="#24481f", width=0.1),
    "module-pad": Style(fill="#c9a227"),
    "module-envelope": Style(stroke="#6b6a64", width=0.15, dash=True),
} | {
    f"module-tab{f'-{name}' if name else ''}": Style(fill=fill, stroke="#2b2a27", width=0.15)
    for name, fill in TAB_COLORS.items()
}


@dataclass(frozen=True, slots=True)
class FormFactor:
    """A pluggable module's form factor: its size inside and outside the cage, its electrical
    lanes and their rates, its management interface, power classes and NetBox types."""

    slug: str
    name: str
    family: str  # sfp, qsfp or osfp: form factors of one family share a cage style
    width_mm: float
    height_mm: float
    length_mm: float  # overall, rear to the front of the pull tab or bail
    in_cage_mm: float
    front_w_mm: float
    lanes: int
    lane_gbps: tuple[int, ...]
    management: str
    source: str
    netbox: tuple[str, ...] = ()
    power_classes_w: tuple[float, ...] = ()
    power_above_w: float = 0.0

    @property
    def front_mm(self) -> float:
        """How far the module stands out of its cage."""
        return round(self.length_mm - self.in_cage_mm, 6)

    @property
    def gbps(self) -> tuple[int, ...]:
        """The port speeds, one for each lane rate: lanes × rate."""
        return tuple(self.lanes * r for r in self.lane_gbps)

    @property
    def max_power_w(self) -> float | None:
        """The most power of the highest class with a fixed maximum, or None if not cited."""
        return max(self.power_classes_w) if self.power_classes_w else None

    def speeds(self) -> list[str]:
        """Each speed in words: ``'4 × 25G = 100G'``."""
        return [f"{self.lanes} × {_g(r)} = {_g(self.lanes * r)}" if self.lanes > 1 else _g(r)
                for r in self.lane_gbps]  # fmt: skip


def _g(gbps: float) -> str:
    return f"{gbps / 1000:g}T" if gbps >= 1000 else f"{gbps:g}G"


@cache
@read_only
def form_factors() -> dict[str, FormFactor]:
    """The form factors in ``data/form_factors.toml``, by slug."""
    out = {}
    for r in rows("form_factors", "form_factor"):
        r = dict(r)
        for k in ("lane_gbps", "netbox", "power_classes_w"):
            r[k] = tuple(r.get(k, ()))
        out[r["slug"]] = FormFactor(**r)
    return out


def form_factor(slug: str) -> FormFactor:
    """A form factor by slug; raises ``ValueError`` naming the ones there are.

    Parameters
    ----------
    slug
        The form factor's slug.

    Returns
    -------
    FormFactor
        The form factor.

    Raises
    ------
    ICTDesignError
        No form factor has that slug.
    """
    try:
        return form_factors()[slug]
    except KeyError:
        known = ", ".join(form_factors())
        raise ICTDesignError(f"No form factor “{slug}”; there are {known}.") from None


def by_netbox(interface_type: str) -> FormFactor:
    """The form factor of a NetBox interface type, such as ``400gbase-x-osfp``.

    Parameters
    ----------
    interface_type
        The NetBox interface type.

    Returns
    -------
    FormFactor
        The form factor.

    Raises
    ------
    ICTDesignError
        No form factor takes that type.
    """
    for f in form_factors().values():
        if interface_type in f.netbox:
            return f
    raise ICTDesignError(f"No form factor takes NetBox interface type “{interface_type}”.")


def tab_color(slug: str, nm: float, reach_m: float, media: str) -> str:
    """The color the standards set for the pull tab or bail of a form factor's optical module:
    ``beige``, ``blue`` and so on, a key of ``TAB_COLORS``.

    Parameters
    ----------
    slug
        The form factor's slug.
    nm
        The wavelength it sends at.
    reach_m
        Its longest reach.
    media
        ``mmf`` or ``smf``.

    Returns
    -------
    str
        The color, or an empty string when no standard sets one.

    >>> tab_color("qsfp28", 1310, 500, "smf"), tab_color("osfp", 1310, 500, "smf")
    ('blue', 'yellow')
    """
    family = form_factor(slug).family
    for r in rows("form_factors", "tab_color"):
        for_it = r["family"] == family and r.get("media", media) == media
        if for_it and r.get("nm", nm) == nm and reach_m <= r.get("reach_max_m", reach_m):
            return str(r["color"])
    return ""


def _tab_style(tab: str) -> str:
    if tab not in TAB_COLORS:
        raise ICTDesignError(f"No tab color “{tab}”: use {', '.join(filter(None, TAB_COLORS))}.")
    return f"module-tab-{tab}" if tab else "module-tab"


@cache
def module_top(slug: str, port: bool = True, *, tab: str = "") -> Component:
    """A module from above, front to the left: the body inside the cage from x = 0 to
    ``in_cage_mm``, the front outside it to x = -``front_mm`` with the pull tab (QSFP, OSFP)
    or bail (SFP) in the color ``tab`` names (``TAB_COLORS``), heat sink fins on an OSFP, and
    the card edge at the rear; its center line on y = 0. An ``Anchor`` marks the optical port
    at the front, unless ``port`` is False (a sheet that only shows the module)."""
    f = form_factor(slug)
    w, body, front, fw = f.width_mm, f.in_cage_mm, f.front_mm, f.front_w_mm
    items: list = [Rect(0, -w / 2, body, w, rx=0.5, style="module-body")]
    if f.family == "osfp":  # an integrated heat sink: fins along the length
        n = 6 if f.slug != "osfp-rhs" else 0  # a riding heat sink sits on the cage instead
        for k in range(n):
            y = -w / 2 + w * (k + 1) / (n + 1)
            items.append(Line(4.0, y, body - 6.0, y, style="module-fin"))
    nose = front * (0.45 if f.family == "sfp" else 0.4)
    items.append(Rect(-nose, -fw / 2, nose, fw, rx=0.6, style="module-front"))
    if f.family == "sfp":  # a bail: a wire loop around the front
        bw = fw * 0.8
        items.append(Polygon(((-nose, -bw / 2), (-front, -bw / 2), (-front, bw / 2),
                              (-nose, bw / 2), (-nose, bw / 2 - 1.0),
                              (-front + 1.0, bw / 2 - 1.0), (-front + 1.0, -bw / 2 + 1.0),
                              (-nose, -bw / 2 + 1.0)), style=_tab_style(tab)))  # fmt: skip
    else:  # a pull tab, narrower than the body, out past the front
        tw = w * 0.45
        items.append(Rect(-front, -tw / 2, front - nose + 2.0, tw, rx=1.0, style=_tab_style(tab)))
    card = min(4.0, body * 0.08)
    items.append(Rect(body, -w * 0.32, card, w * 0.64, style="module-card"))
    for k in range(5):
        y = -w * 0.26 + k * w * 0.13
        items.append(Rect(body + card * 0.25, y, card * 0.6, w * 0.06, style="module-pad"))
    if port:
        items.append(Anchor("optical", -nose, 0.0, direction=180.0, gender="female",
                            title=f"{f.name} optical port"))  # fmt: skip
    name = f"module-top-{slug}" + ("" if port else "-plain") + (f"-{tab}" if tab else "")
    return Component(name, tuple(items), title=f"{f.name} module, top view")


@cache
def module_side(slug: str, *, tab: str = "") -> Component:
    """A module from the side, front to the left, as ``module_top``: the body from y =
    -height/2 to height/2, the front outside the cage and the pull tab or bail, in the color
    ``tab`` names."""
    f = form_factor(slug)
    h, body, front = f.height_mm, f.in_cage_mm, f.front_mm
    nose = front * (0.45 if f.family == "sfp" else 0.4)
    items: list = [Rect(0, -h / 2, body, h, rx=0.4, style="module-body"),
                   Rect(-nose, -h / 2, nose, h, rx=0.5, style="module-front")]  # fmt: skip
    if f.family == "osfp" and f.slug != "osfp-rhs":
        for k in range(1, 4):
            y = -h / 2 + k * h * 0.12
            items.append(Line(4.0, y, body - 6.0, y, style="module-fin"))
    if f.family == "sfp":
        items.append(Rect(-front, -h * 0.1, front - nose, h * 0.2, rx=0.4, style=_tab_style(tab)))
    else:
        th = max(0.8, h * 0.1)
        items.append(
            Rect(-front, h / 2 - th, front - nose + 2.0, th, rx=0.4, style=_tab_style(tab))
        )
    card = min(4.0, body * 0.08)
    items.append(Rect(body, -0.5, card, 1.0, style="module-card"))
    return Component(
        f"module-side-{slug}{f'-{tab}' if tab else ''}",
        tuple(items),
        title=f"{f.name} module, side view",
    )


@cache
def module_end(slug: str, *, port: bool = True) -> Component:
    """Looking into a module's front: the body's width × height centered on (0, 0), the front
    envelope dashed around it where it is wider, and two optical openings, unless ``port`` is
    False (a module whose own openings are drawn over it)."""
    f = form_factor(slug)
    w, h, fw = f.width_mm, f.height_mm, f.front_w_mm
    items: list = []
    if fw > w:
        items.append(Rect(-fw / 2, -h / 2 - 0.4, fw, h + 0.8, style="module-envelope"))
    items.append(Rect(-w / 2, -h / 2, w, h, rx=0.5, style="module-body"))
    ow, oh = min(w * 0.3, 5.5), min(h * 0.55, 5.0)
    gap = w * 0.06
    for x in (-gap / 2 - ow, gap / 2) if port else ():
        items.append(Rect(x, -oh / 2, ow, oh, rx=0.3, style="module-port"))
    return Component(f"module-end-{slug}{'' if port else '-plain'}", tuple(items),
                     title=f"{f.name} module, front view")  # fmt: skip


def module_meta(slug: str) -> Meta:
    """What a placed module is, for pages and ``check_fit``: its kind is the form factor.

    Parameters
    ----------
    slug
        The form factor's slug.

    Returns
    -------
    Meta
        The module's ``Meta``.
    """
    f = form_factor(slug)
    return Meta(id="", kind=f.slug, data=(("family", f.family), ("lanes", str(f.lanes))))
