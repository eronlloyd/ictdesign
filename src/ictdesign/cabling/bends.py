"""Cable bend radius: the least radius a cable may bend to while it is pulled and once it is
installed, drawn to scale so a reader sees what 10 or 20 times the diameter looks like, and a
gauge printed at full size to check a bend in the field.

A bend radius is measured to the *inside* of the bend. "10 × OD" is ten times the cable's
outside diameter, as a radius: the loop it makes is twice that across on the inside, and wider
by two cable diameters on the outside. A cable is pulled at a larger radius than it rests at,
because the tension presses it against the bend.

``bend_rules()`` lists the rules for common cable families (``data/bend_radius.toml``, each
citing its standard or the makers' practice it follows), and ``bend_radii`` gives a cable's
least radius in both states, from a rule, its own outside diameter and any multiple you give
instead of the rule's:

>>> r = bend_radii("fiber-osp", 10.5)
>>> r.installed.radius_mm, r.installed.basis, r.pulling.radius_mm, r.pulling.basis
(105.0, '10 × OD', 210.0, '20 × OD')
>>> r.pulling.inside_diameter_mm, r.pulling.outside_diameter_mm
(420.0, 441.0)
>>> print(r.pulling.describe())
Pulling, under tension: R 210 mm (8.27 in), 20 × OD
>>> bend_radii("utp-4pair", 7.6, pulling_multiple=10).pulling.radius_mm
76.0

A fixed radius (indoor fiber of 2 or 4 fibers) or one that depends on the cable's diameter
(tray cable) works the same way, and a rule with no published value while pulling gives
``pulling`` as None unless you give a multiple:

>>> bend_radii("fiber-indoor-2-4", 4.8).installed.basis
'25 mm'
>>> bend_radii("power-tc", 30).installed.basis
'5 × OD'
>>> bend_radii("power-mc").pulling is None
True
>>> bend_radii("power-mc", pulling_multiple=12).pulling.radius_mm
152.4

In the field the radius is checked against a bend in one of two ways. A gauge cut to the
radius (``bend_gauge``, a page to print at 100 %) is held inside the bend: the cable may touch
it at one point and curve away on both sides, and a bend that touches at both ends with a gap
in the middle is too tight. Or a straightedge is held across the inside of the bend, touching
the cable at both ends: a gap at its middle wider than the ``sagitta_mm`` of that length means
the bend is too tight:

>>> round(sagitta_mm(105.0, 152.4), 1)
27.8

``bend_drawing`` draws a cable's two bends side by side, to scale, with a credit card beside
them for size, the radius, the loop's inside and outside diameters and the cable's diameter
dimensioned in millimeters and inches, and the straightedge check for each.
"""

import math
from dataclasses import dataclass

from .. import __release_date__, __version__, data
from ..draw import INK, MUTED, PAPER, Dim, Drawing, Line, Polygon, Rect, Style, Text, wrap
from ..draw.text import text_width
from ..errors import ICTDesignError
from ..precision import at_least, close, fmt, within
from ..units import in_to_mm, mm_to_in

STATES = ("installed", "pulling")
STATE_LABELS = {"installed": "Installed, no load", "pulling": "Pulling, under tension"}
FAMILIES = ("copper", "fiber", "coax", "power")
MIN_OD_MM, MAX_OD_MM = 0.5, 150.0
_MIN_MULTIPLE, _MAX_MULTIPLE = 1.0, 50.0
_MAX_RADIUS_MM = 5000.0
CARD_MM = (85.6, 53.98)  # an ID-1 card (a credit card, ISO/IEC 7810), for scale
STRAIGHTEDGES_IN = (1.0, 2.0, 3.0, 4.0, 6.0, 12.0, 24.0, 48.0)  # rulers and levels on site
CREDIT = "ictdesign.dev"
NOTICE = f"© {__release_date__[:4]} ictdesign.dev · CC BY 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
PAPERS_MM = {"letter": (215.9, 279.4), "a4": (210.0, 297.0)}
_COLORS = {"copper": "#257de0", "fiber": "#e8a33d", "coax": "#3d3c39", "power": "#a8551a",
           "custom": "#6b6a66"}  # fmt: skip


class BendError(ICTDesignError, ValueError):
    """A bend radius rule, cable or multiple the library can't use."""


@dataclass(frozen=True, slots=True)
class Band:
    """A multiple of the outside diameter that holds for cables up to ``up_to_od_mm`` across
    (None: any larger cable)."""

    od_multiple: float
    up_to_od_mm: float | None = None


@dataclass(frozen=True, slots=True)
class Limit:
    """How one state's least bend radius is set: a multiple of the cable's outside diameter,
    a fixed radius, or multiples by bands of outside diameter."""

    od_multiple: float | None = None
    radius_mm: float | None = None
    bands: tuple[Band, ...] = ()

    def radius_for(self, od_mm: float) -> tuple[float, str]:
        """The least radius for a cable ``od_mm`` across, and how it was set.

        Parameters
        ----------
        od_mm
            The cable's outside diameter.

        Returns
        -------
        tuple[float, str]
            The radius in mm and its basis, ``"10 × OD"`` or ``"25 mm"``.
        """
        if self.radius_mm is not None:
            return self.radius_mm, f"{_num(self.radius_mm)} mm"
        multiple = self.od_multiple
        for band in self.bands:
            if band.up_to_od_mm is None or within(od_mm, band.up_to_od_mm):
                multiple = band.od_multiple
                break
        if multiple is None:
            raise BendError("A bend radius limit needs a multiple, a radius or bands.")
        return round(multiple * od_mm, 6), f"{_num(multiple)} × OD"


@dataclass(frozen=True, slots=True)
class BendRule:
    """A cable family's least bend radius installed (no load) and while pulled (``None``
    where nothing is published: the maker's data sheet gives it), a typical cable's outside
    diameter for examples, and the source it follows."""

    slug: str
    label: str
    family: str
    example_od_mm: float
    installed: Limit
    pulling: Limit | None
    source: str


@dataclass(frozen=True, slots=True)
class Bend:
    """A cable's least bend in one state: the cable's outside diameter, the least inside
    radius and how it was set (``basis``)."""

    state: str
    od_mm: float
    radius_mm: float
    basis: str

    @property
    def label(self) -> str:
        """The state, in words."""
        return STATE_LABELS[self.state]

    @property
    def multiple(self) -> float:
        """The radius as a multiple of the outside diameter."""
        return self.radius_mm / self.od_mm

    @property
    def inside_diameter_mm(self) -> float:
        """Across the inside of a loop at this radius: twice the radius."""
        return 2 * self.radius_mm

    @property
    def outside_diameter_mm(self) -> float:
        """Across the outside of the loop: the inside diameter and the cable twice."""
        return round(2 * self.radius_mm + 2 * self.od_mm, 6)

    @property
    def centerline_radius_mm(self) -> float:
        """The radius to the cable's center line."""
        return self.radius_mm + self.od_mm / 2

    def sagitta_mm(self, chord_mm: float) -> float | None:
        """The gap a straightedge ``chord_mm`` long leaves in the middle of a bend at this
        radius (``sagitta_mm``).

        Parameters
        ----------
        chord_mm
            The straightedge's length.

        Returns
        -------
        float | None
            The gap in mm, or None when the straightedge is longer than the loop is across.
        """
        return sagitta_mm(self.radius_mm, chord_mm)

    def describe(self) -> str:
        """The bend in one line, in mm and inches.

        Returns
        -------
        str
            The description.
        """
        basis = "" if self.basis.endswith(" mm") else f", {self.basis}"
        return f"{self.label}: R {length_text(self.radius_mm)}{basis}"


@dataclass(frozen=True, slots=True)
class BendRadii:
    """A cable's least bends installed and while pulled (``pulling`` None when nothing is
    known), with its label, family, outside diameter and the source of the values."""

    label: str
    family: str
    od_mm: float
    installed: Bend
    pulling: Bend | None
    source: str
    rule: str = ""  # the rule's slug; "" for a custom cable

    @property
    def bends(self) -> tuple[Bend, ...]:
        """The bends there are, installed first."""
        return (self.installed,) if self.pulling is None else (self.installed, self.pulling)


def _num(v: float) -> str:
    return f"{v:.0f}" if close(v, round(v)) else f"{v:g}"


def length_text(mm: float) -> str:
    """A length in mm and inches as a technician reads them off a tape.

    Parameters
    ----------
    mm
        The length in mm.

    Returns
    -------
    str
        The length, ``"105 mm (4.13 in)"``.

    Examples
    --------
    >>> length_text(105), length_text(7.62), length_text(1234.5)
    ('105 mm (4.13 in)', '7.6 mm (0.30 in)', '1235 mm (48.60 in)')
    """
    shown = f"{mm:.0f}" if mm >= 100 or abs(mm - round(mm)) < 0.05 else f"{mm:.1f}"
    return f"{shown} mm ({mm_to_in(mm):.2f} in)"


def sagitta_mm(radius_mm: float, chord_mm: float) -> float | None:
    """The gap in the middle between a straightedge ``chord_mm`` long and an arc of
    ``radius_mm`` that it touches at both ends: ``r - sqrt(r² - (c/2)²)``.

    Held across the inside of a bend, a gap wider than this means the bend is tighter than
    the radius.

    Parameters
    ----------
    radius_mm
        The arc's radius.
    chord_mm
        The straightedge's length.

    Returns
    -------
    float | None
        The gap in mm, or None when the straightedge is longer than the arc is across.

    Examples
    --------
    >>> sagitta_mm(100, 200), round(sagitta_mm(100, 100), 2), sagitta_mm(100, 201)
    (100.0, 13.4, None)
    """
    if radius_mm <= 0 or chord_mm <= 0:
        raise BendError("A radius and a straightedge length must be more than 0.")
    half = chord_mm / 2
    if not within(half, radius_mm):
        return None
    return radius_mm - math.sqrt(max(radius_mm**2 - half**2, 0.0))


def straightedge_mm(radius_mm: float) -> float:
    """The longest of the usual straightedges (1, 2, 3, 4, 6, 12, 24 and 48 in) no longer
    than ``radius_mm``, for the straightedge check: long enough that the gap reads clearly,
    short enough to fit a bend of a quarter turn or more.

    Parameters
    ----------
    radius_mm
        The bend's radius.

    Returns
    -------
    float
        The straightedge's length in mm.

    Examples
    --------
    >>> straightedge_mm(105), straightedge_mm(10)
    (101.6, 25.4)
    """
    fits = [s for s in STRAIGHTEDGES_IN if within(in_to_mm(s), radius_mm)]
    return in_to_mm(fits[-1] if fits else STRAIGHTEDGES_IN[0])


def _limit(row: dict, state: str) -> Limit | None:
    multiple, radius = row.get(f"{state}_od_multiple"), row.get(f"{state}_radius_mm")
    bands = tuple(Band(float(b["od_multiple"]),
                       in_to_mm(b["up_to_od_in"]) if "up_to_od_in" in b else None)
                  for b in row.get(f"{state}_bands", ()))  # fmt: skip
    if multiple is None and radius is None and not bands:
        return None
    return Limit(None if multiple is None else float(multiple),
                 None if radius is None else float(radius), bands)  # fmt: skip


def bend_rules() -> tuple[BendRule, ...]:
    """The bend radius rules for common cable families, from ``data/bend_radius.toml``.

    Returns
    -------
    tuple[BendRule, ...]
        The rules, in the file's order.

    Examples
    --------
    >>> [r.slug for r in bend_rules()][:3]
    ['utp-4pair', 'multipair', 'fiber-indoor-2-4']
    """
    rules = []
    for row in data.rows("bend_radius", "rule"):
        installed = _limit(row, "installed")
        if installed is None:
            raise BendError(f"Bend rule {row['slug']!r} has no installed value.")
        rules.append(BendRule(row["slug"], row["label"], row["family"],
                              float(row["example_od_mm"]), installed, _limit(row, "pulling"),
                              row["source"]))  # fmt: skip
    return tuple(rules)


def bend_rule(slug: str) -> BendRule:
    """The rule of that slug.

    Parameters
    ----------
    slug
        The rule's slug, one of ``bend_rules()``.

    Returns
    -------
    BendRule
        The rule.

    Raises
    ------
    BendError
        There is no such rule.
    """
    for r in bend_rules():
        if r.slug == slug:
            return r
    raise BendError(f"No bend radius rule {slug!r}; use one of "
                    f"{', '.join(r.slug for r in bend_rules())}.")  # fmt: skip


def _check_multiple(name: str, value: float | None) -> None:
    if value is not None and not (math.isfinite(value) and _MIN_MULTIPLE <= value <= _MAX_MULTIPLE):
        raise BendError(f"The {name} multiple must be from {_MIN_MULTIPLE:g} to {_MAX_MULTIPLE:g} "
                        f"times the outside diameter.")  # fmt: skip


def bend_radii(rule: str | None = "utp-4pair", od_mm: float | None = None, *,
               installed_multiple: float | None = None, pulling_multiple: float | None = None,
               label: str | None = None) -> BendRadii:  # fmt: skip
    """A cable's least bend radius installed and while pulled.

    Parameters
    ----------
    rule
        A rule's slug (``bend_rules()``), or None for a custom cable, which needs ``od_mm``
        and ``installed_multiple``.
    od_mm
        The cable's outside diameter; the rule's typical cable when not given.
    installed_multiple, pulling_multiple
        Multiples of the outside diameter to use instead of the rule's (a maker's values).
    label
        What to call the cable; the rule's label when not given.

    Returns
    -------
    BendRadii
        The bends.

    Raises
    ------
    BendError
        An unknown rule, or a diameter, multiple or radius out of range.

    Examples
    --------
    >>> c = bend_radii(None, 12.0, installed_multiple=8, pulling_multiple=16, label="Hybrid")
    >>> c.label, c.installed.radius_mm, c.pulling.radius_mm
    ('Hybrid', 96.0, 192.0)
    """
    _check_multiple("installed", installed_multiple)
    _check_multiple("pulling", pulling_multiple)
    if rule:
        r = bend_rule(rule)
        source = r.source
    else:
        if od_mm is None or installed_multiple is None:
            raise BendError("A custom cable needs its outside diameter and installed multiple.")
        r = BendRule("", "Custom cable", "custom", od_mm, Limit(installed_multiple),
                     None if pulling_multiple is None else Limit(pulling_multiple),
                     "Values given for the cable (a maker's data sheet)")  # fmt: skip
        source = r.source
    od = r.example_od_mm if od_mm is None else float(od_mm)
    if not (math.isfinite(od) and MIN_OD_MM <= od <= MAX_OD_MM):
        raise BendError(f"The outside diameter must be from {MIN_OD_MM:g} to {MAX_OD_MM:g} mm.")
    installed = r.installed if installed_multiple is None else Limit(float(installed_multiple))
    pulling = r.pulling if pulling_multiple is None else Limit(float(pulling_multiple))
    if rule and (installed_multiple is not None or pulling_multiple is not None):
        source += "; multiples given for the cable replace the rule's"
    bends: list[Bend | None] = []
    for state, limit in (("installed", installed), ("pulling", pulling)):
        if limit is None:
            bends.append(None)
            continue
        radius, basis = limit.radius_for(od)
        if radius > _MAX_RADIUS_MM:
            raise BendError(f"A bend radius of {radius:g} mm is more than this draws "
                            f"({_MAX_RADIUS_MM:g} mm).")  # fmt: skip
        bends.append(Bend(state, od, radius, basis))
    inst = bends[0]
    assert inst is not None  # every rule has an installed limit
    return BendRadii(r.label if label is None else label, r.family, od, inst, bends[1], source,
                     r.slug)  # fmt: skip


# --- drawings ---------------------------------------------------------------------------------


def _arc(cx: float, cy: float, r: float, a0: float, a1: float, n: int = 96):
    """Points on a circle from ``a0`` to ``a1`` degrees, counterclockwise on the page."""
    return [(round(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)), 4),
             round(cy - r * math.sin(math.radians(a0 + (a1 - a0) * k / n)), 4))
            for k in range(n + 1)]  # fmt: skip


def _styles(color: str) -> dict[str, Style]:
    return {
        "cable": Style(fill=color, stroke=INK, width=0.4),
        "card": Style(fill="#dfe8f2", stroke=MUTED, width=0.35),
        "note": Style(fill=MUTED),
        "ink": Style(fill=INK),
        "guide": Style(stroke=MUTED, width=0.3),
        "dim": Style(stroke=INK, fill=INK, width=0.3),
        "edge": Style(fill="#c9c7c0", stroke=MUTED, width=0.25),
    }


def _u_bend(cx: float, cy: float, r: float, od: float, leg: float) -> Polygon:
    """A cable turned back on itself over the top of a circle of radius ``r`` (to its inside),
    its legs running down ``leg`` from the circle's center line."""
    o = r + od
    pts = [(round(cx - o, 4), round(cy + leg, 4))]
    pts += _arc(cx, cy, o, 180, 0)
    pts += [(round(cx + o, 4), round(cy + leg, 4)), (round(cx + r, 4), round(cy + leg, 4))]
    pts += _arc(cx, cy, r, 0, 180)
    pts.append((round(cx - r, 4), round(cy + leg, 4)))
    return Polygon(tuple(pts), style="cable", layer="cabling")


def _gap_lines(bend: Bend) -> tuple[float, float, tuple[str, str]]:
    chord = straightedge_mm(bend.radius_mm)
    gap = sagitta_mm(bend.radius_mm, chord) or 0.0
    return chord, gap, (f"Gap {length_text(gap)}", f"under a {mm_to_in(chord):g} in edge")


def _panel_room(bend: Bend, f: float) -> tuple[float, float, bool]:
    """The room a panel needs left and right of its loop, and whether the straightedge's
    label fits inside the loop."""
    r, od = bend.radius_mm, bend.od_mm
    chord, gap, lines = _gap_lines(bend)
    gw = max(text_width(t, 0.85 * f) for t in lines)
    thick = max(1.2, 0.06 * chord)
    room = r - gap - thick - max(1.2 * f, 0.08 * r)  # from the straightedge down to the center
    inside = gw <= 1.5 * r and room >= 2.8 * f
    left = text_width(f"OD {length_text(od)} →", f) + 1.2 * f
    right = f if inside else gw + 1.8 * f
    return round(left, 3), round(right, 3), inside


def _panel(d: Drawing, bend: Bend, x: float, y: float, width: float, f: float) -> float:
    """Draw one bend in a panel ``width`` wide from (x, y); return the panel's height."""
    r, od = bend.radius_mm, bend.od_mm
    o = r + od
    left, right, inside = _panel_room(bend, f)
    cx = x + left + o + (width - left - 2 * o - right) / 2
    top = y
    d.add(Text(cx, top, bend.label, 1.25 * f, anchor="middle", valign="top", style="ink",
               layer="labels"))  # fmt: skip
    top += 1.25 * f * 1.35
    basis = "" if bend.basis.endswith(" mm") else f" = {bend.basis}"
    d.add(Text(cx, top, f"R ≥ {length_text(r)}{basis}", f, anchor="middle", valign="top",
               style="note", layer="labels"))  # fmt: skip
    top += f * 1.6
    cy = top + 3.2 * f + o  # room above the loop for the outside diameter
    leg = max(0.45 * r, 4 * od, 6 * f)
    d.add(_u_bend(cx, cy, r, od, leg))
    # The outside of the loop, across its widest, above it.
    d.add(Dim(cx - o, cy, cx + o, cy, f"Outside ⌀ {length_text(bend.outside_diameter_mm)}",
              offset=o + 1.8 * f, style="dim", size=f))  # fmt: skip
    # The center and the radius to the inside of the bend.
    c = max(1.2 * f, 0.08 * r)
    d.add(
        Line(cx - c, cy, cx + c, cy, style="guide", layer="dimensions"),
        Line(cx, cy - c, cx, cy + c, style="guide", layer="dimensions"),
    )
    a = math.radians(150)
    tip = (round(cx + r * math.cos(a), 4), round(cy - r * math.sin(a), 4))
    d.add(Line(cx, cy, tip[0], tip[1], style="dim", arrow="end", layer="dimensions"))
    d.add(Text(cx, cy + 0.9 * f, f"R {length_text(r)}", f, anchor="middle", valign="top",
               style="ink", layer="dimensions", halo=PAPER))  # fmt: skip
    # The straightedge check: a straightedge across the inside of the bend, touching it at
    # both ends, and the gap it leaves at the middle.
    chord, gap, lines = _gap_lines(bend)
    sy = cy - r + gap
    thick = max(1.2, 0.06 * chord)
    d.add(Rect(cx - chord / 2, sy, chord, thick, style="edge", layer="dimensions"))
    d.add(Line(cx, cy - r, cx, sy, style="dim", layer="dimensions"))
    size = 0.85 * f
    if inside:
        for k, line in enumerate(lines):
            d.add(Text(cx, sy + thick + 0.4 * f + k * size * 1.25, line, size, anchor="middle",
                       valign="top", style="note", layer="dimensions", halo=PAPER))  # fmt: skip
    else:  # beside the loop, with a leader to the gap
        tx = cx + o + 1.2 * f
        d.add(Line(tx - 0.3 * f, sy, cx + 0.5, sy - gap / 2, style="guide", arrow="end",
                   layer="dimensions"))  # fmt: skip
        for k, line in enumerate(lines):
            d.add(Text(tx, sy - size * 0.7 + k * size * 1.25, line, size, anchor="start",
                       valign="middle", style="note", layer="dimensions"))  # fmt: skip
    # The cable's own diameter, across the left leg, and the inside of the loop below.
    yb = cy + leg
    d.add(Dim(cx - o, yb, cx - r, yb, "", offset=-1.2 * f, style="dim", size=f))
    d.add(Text(cx - o - 0.8 * f, yb + 1.2 * f, f"OD {length_text(od)} →", f, anchor="end",
               style="note", layer="dimensions"))  # fmt: skip
    d.add(Dim(cx - r, yb, cx + r, yb, f"Inside ⌀ {length_text(bend.inside_diameter_mm)} = 2 × R",
              offset=-3.6 * f, style="dim", size=f))  # fmt: skip
    return yb + 5.2 * f - y


def bend_drawing(radii: BendRadii) -> Drawing:
    """The cable's least bends side by side, installed then pulling, drawn to scale in mm,
    with a credit card for size, each bend's radius, the inside and outside diameters of its
    loop and the cable's outside diameter dimensioned in mm and inches, the straightedge check
    for each, the source of the values, and the credit and notice.

    Parameters
    ----------
    radii
        The bends (``bend_radii``).

    Returns
    -------
    Drawing
        The drawing, in mm at full size.

    Examples
    --------
    >>> d = bend_drawing(bend_radii("utp-4pair", 7.6))
    >>> d.title
    'Bend radius: 4-pair twisted pair (Cat 5e, 6, 6A), OD 7.6 mm (0.30 in)'
    """
    bends = radii.bends
    span = sum(2 * (b.radius_mm + b.od_mm) for b in bends) + CARD_MM[0]
    f = round(max(3.0, span / 55), 2)  # text grows with the drawing so it reads at any size
    gap = 3 * f
    widths = []
    for b in bends:
        o = b.radius_mm + b.od_mm
        texts = (text_width(f"Inside ⌀ {length_text(b.inside_diameter_mm)} = 2 × R", f),
                 text_width(f"Outside ⌀ {length_text(b.outside_diameter_mm)}", f),
                 text_width(b.label, 1.25 * f), text_width(f"R ≥ {length_text(b.radius_mm)}"
                                                         f" = {b.basis}", f))  # fmt: skip
        left, right, _ = _panel_room(b, f)
        widths.append(round(max(left + 2 * o + right, max(texts) + f), 3))
    card_w = CARD_MM[0] + 2 * f
    m = 2 * f
    inner = sum(widths) + gap * len(widths) + max(card_w, text_width("Credit card, to scale", f))
    title = f"Bend radius: {radii.label}, OD {length_text(radii.od_mm)}"
    d = Drawing(title=title, font=f, styles=_styles(_COLORS.get(radii.family, _COLORS["custom"])))
    y = m
    d.add(Text(m, y, title, 1.5 * f, anchor="start", valign="top", style="ink", layer="labels"))
    y += 1.5 * f * 1.4
    lede = (
        "Drawn to scale. R is the least radius, measured to the inside of the bend; "
        "the loop is 2 × R across on the inside and 2 × R + 2 × OD on the outside."
    )
    for line in wrap(lede, f, inner):
        d.add(Text(m, y, line, f, anchor="start", valign="top", style="note", layer="notes"))
        y += f * 1.3
    y += f
    x = m
    tallest = 0.0
    for b, w in zip(bends, widths, strict=True):
        tallest = max(tallest, _panel(d, b, x, y, w, f))
        x += w + gap
    # A credit card beside the bends, standing on the same line as their legs' ends.
    base = y + tallest - 5.2 * f
    cw, ch = CARD_MM
    d.add(Rect(x + f, base - ch, cw, ch, rx=3.18, style="card", layer="notes"))
    d.add(Text(x + f + cw / 2, base - ch / 2, "Credit card\n85.6 × 54 mm\n(3.37 × 2.13 in)",
               0.8 * f, anchor="middle", valign="middle", style="note", layer="notes"))  # fmt: skip
    d.add(Text(x + f + cw / 2, base + f, "Credit card, to scale", f, anchor="middle",
               valign="top", style="note", layer="notes"))  # fmt: skip
    y += tallest + f
    if radii.pulling is None:
        notes = ["Pulling: no value is published for this cable; the maker's data sheet gives "
                 "it (give a pulling multiple to draw it)."]  # fmt: skip
    else:
        notes = []
    for b in bends:
        s_len = straightedge_mm(b.radius_mm)
        s = b.sagitta_mm(s_len)
        notes.append(f"Field check, {b.label.lower()}: hold a {mm_to_in(s_len):g} in "
                     f"({fmt(s_len, 'length_mm', places=0)}) straightedge across the inside of "
                     f"the bend, touching "
                     f"the cable at both ends; a gap in the middle wider than "
                     f"{length_text(s or 0.0)} means the bend is tighter than R.")  # fmt: skip
    notes.append(f"Source: {radii.source}. A maker's data sheet wins over these values.")
    for note in notes:
        for line in wrap(note, f, inner):
            d.add(Text(m, y, line, f, anchor="start", valign="top", style="note",
                       layer="notes"))  # fmt: skip
            y += f * 1.3
        y += 0.4 * f
    y += 0.6 * f
    d.add(Line(m, y, m + inner, y, style="guide", layer="notes"))
    y += 0.8 * f
    d.add(Text(m, y, f"Drawn with {CREDIT} {__version__}", 0.85 * f, anchor="start",
               valign="top", style="note", layer="notes"),
          Text(m + inner, y, NOTICE, 0.85 * f, anchor="end", valign="top", style="note",
               layer="notes"))  # fmt: skip
    y += 0.85 * f * 1.3 + m
    d.view = (0.0, 0.0, round(inner + 2 * m, 3), round(y, 3))
    d.desc = (
        f"{radii.label}, {length_text(radii.od_mm)} across, drawn to scale: "
        + "; ".join(b.describe() for b in bends)
        + "."
    )
    return d


def bends_side_by_side(radii: BendRadii, *, font_mm: float = 3.6, gap_mm: float = 8.0,
                       color: str = "#e08214") -> Drawing:  # fmt: skip
    """The cable's least bends, installed then (where there is one) pulling, side by side in
    mm, each with its radius, its loop's inside and outside diameters and the straightedge
    check, without the title block of ``bend_drawing``: for a sheet of your own.

    >>> d = bends_side_by_side(bend_radii("fiber-indoor-2-4", 4.8))
    >>> round(d.view[2]) > 2 * (50 + 4.8)
    True
    """
    d = Drawing(units="mm", stroke=0.25, font=font_mm, styles=_styles(color),
                title="Bends to scale")  # fmt: skip
    x, h = 0.0, 0.0
    for bend in (b for b in (radii.installed, radii.pulling) if b is not None):
        left, right, _ = _panel_room(bend, font_mm)
        width = left + 2 * (bend.radius_mm + bend.od_mm) + right + 2 * font_mm
        h = max(h, _panel(d, bend, x, 0.0, width, font_mm))
        x += width + gap_mm
    d.view = (0.0, 0.0, x - gap_mm, h)
    return d


def bend_gauge(bend: Bend, *, label: str = "", paper: str = "letter") -> Drawing:
    """A page that prints a gauge for one bend at full size: an arc of the bend's radius to
    cut out and hold inside a bend, with squares to check the print's scale, how to use it,
    the straightedge gaps for the usual lengths, and the credit and notice.

    A radius up to half the page's width is a half circle; a larger one is the part of its
    circle that fits across the page, which checks a bend just as well.

    Parameters
    ----------
    bend
        The bend (one of ``BendRadii.bends``).
    label
        The cable, for the title.
    paper
        ``"letter"`` or ``"a4"``.

    Returns
    -------
    Drawing
        The page, its view the paper in mm, so a PDF prints it at 1:1 (``gauge_pdf``).

    Raises
    ------
    BendError
        An unknown paper size.

    Examples
    --------
    >>> g = bend_gauge(bend_radii("fiber-osp", 10.5).installed, label="OSP fiber")
    >>> g.view, g.title
    ((0.0, 0.0, 215.9, 279.4), 'Bend radius gauge: OSP fiber, installed, no load')
    """
    if paper not in PAPERS_MM:
        raise BendError(f"Paper must be one of {', '.join(PAPERS_MM)}.")
    pw, ph = PAPERS_MM[paper]
    m, f = 12.7, 3.6
    inner = pw - 2 * m
    r = bend.radius_mm
    name = f"{label}, " if label else ""
    title = f"Bend radius gauge: {name}{bend.label.lower()}"
    d = Drawing(view=(0.0, 0.0, pw, ph), title=title, font=f, styles=_styles("#dfe8f2"))
    y = m
    for line in wrap(title, 1.4 * f, inner):
        d.add(Text(m, y, line, 1.4 * f, anchor="start", valign="top", style="ink",
                   layer="labels"))  # fmt: skip
        y += 1.4 * f * 1.3
    basis = "" if bend.basis.endswith(" mm") else f" = {bend.basis} {length_text(bend.od_mm)}"
    d.add(Text(m, y, f"R {length_text(r)}{basis}", f, anchor="start", valign="top",
               style="ink", layer="labels"))  # fmt: skip
    y += f * 1.8
    # Print check: a 25 mm square and a 1 in square.
    one = in_to_mm(1.0)
    d.add(
        Rect(m, y, 25.0, 25.0, style="guide", layer="notes"),
        Rect(m + 25.0 + 2 * f, y, one, one, style="guide", layer="notes"),
    )
    d.add(Text(m + 12.5, y + 12.5, "25 mm", 0.8 * f, style="note", layer="notes"),
          Text(m + 25.0 + 2 * f + one / 2, y + one / 2, "1 in", 0.8 * f, style="note",
               layer="notes"))  # fmt: skip
    tx = m + 25.0 + 2 * f + one + 2 * f
    for k, line in enumerate(wrap("Print at 100 % (actual size), then check: the squares "
                                  "measure 25 mm and 1 in.", f, pw - m - tx)):  # fmt: skip
        d.add(Text(tx, y + k * f * 1.3, line, f, anchor="start", valign="top", style="note",
                   layer="notes"))  # fmt: skip
    y += one + 2 * f
    # The gauge: an arc of radius r over a base strip, as wide as the page allows.
    half = min(r, (inner - 4) / 2)
    rise = r - math.sqrt(max(r**2 - half**2, 0.0))  # the arc's height over its chord
    base_h = 18.0
    cx = pw / 2
    cy = y + r  # the circle's center: the arc's top touches y
    a0 = math.degrees(math.asin(min(half / r, 1.0)))  # from the top, each way
    arc = _arc(cx, cy, r, 90 + a0, 90 - a0, 120)
    chord_y = y + rise
    shape = Polygon((*arc, (round(cx + half, 4), round(chord_y + base_h, 4)),
                     (round(cx - half, 4), round(chord_y + base_h, 4))), style="card",
                    layer="cabling")  # fmt: skip
    d.add(shape)
    whole = at_least(half, r)
    if whole:  # the radius, from the circle's center on the base line
        a = math.radians(135)
        d.add(Line(cx, cy, round(cx + r * math.cos(a), 4), round(cy - r * math.sin(a), 4),
                   style="dim", arrow="end", layer="dimensions"),
              Text(cx, cy + base_h / 2, f"R {length_text(r)}", f, anchor="middle",
                   style="ink", layer="dimensions"))  # fmt: skip
        what = "Half circle of R: cut along the outline"
    else:  # the center is off the page: give what can be measured instead
        d.add(Line(cx - half, chord_y, cx + half, chord_y, style="guide", dash=True,
                   layer="dimensions"),
              Line(cx, chord_y, cx, y, style="dim", arrow="both", layer="dimensions"),
              Text(cx + 0.6 * f, (y + chord_y) / 2 + 0.6 * f, f"rise {length_text(rise)}",
                   0.85 * f, anchor="start", style="ink", layer="dimensions"),
              Text(cx, chord_y + base_h / 2, f"chord {length_text(2 * half)}", 0.85 * f,
                   anchor="middle", style="ink", layer="dimensions"))  # fmt: skip
        what = (
            f"Part of a circle of R {length_text(r)}, its center {length_text(r - rise)} "
            f"below the arc's ends: cut along the outline"
        )
    y = chord_y + base_h + 1.2 * f
    for line in wrap(what, f, inner):
        d.add(Text(cx, y, line, f, anchor="middle", valign="top", style="ink", layer="labels"))
        y += f * 1.3
    y += f
    how = (
        "How to use it: hold the curved edge inside the bend. If the cable touches the arc "
        "at one point and curves away from it on both sides, the bend is at least R. If it "
        "touches near both ends with a gap in the middle, or the gauge won't fit, the bend "
        "is too tight."
    )
    for line in wrap(how, f, inner):
        d.add(Text(m, y, line, f, anchor="start", valign="top", style="note", layer="notes"))
        y += f * 1.3
    y += f
    d.add(Text(m, y, "Straightedge check: hold it across the inside of the bend, touching the "
               "cable at both ends.", f, anchor="start", valign="top", style="note",
               layer="notes"))  # fmt: skip
    y += f * 1.3
    d.add(Text(m, y, "Too tight if the gap in the middle is wider than:", f, anchor="start",
               valign="top", style="note", layer="notes"))  # fmt: skip
    y += f * 1.6
    for inches in STRAIGHTEDGES_IN:
        s = sagitta_mm(r, in_to_mm(inches))
        if s is None or in_to_mm(inches) > 2 * r * 0.9:
            break
        if s < 1.0:  # too small to read off a rule
            continue
        d.add(Text(m + 4, y, f"{inches:g} in ({fmt(in_to_mm(inches), 'in_to_mm', places=0)}) "
                             f"straightedge: "
                   f"{length_text(s)}", f, anchor="start", valign="top", style="ink",
                   layer="notes"))  # fmt: skip
        y += f * 1.35
    d.add(Line(m, ph - m - 1.6 * f, pw - m, ph - m - 1.6 * f, style="guide", layer="notes"))
    d.add(Text(m, ph - m, f"Drawn with {CREDIT} {__version__}", 0.85 * f, anchor="start",
               valign="bottom", style="note", layer="notes"),
          Text(pw - m, ph - m, NOTICE, 0.85 * f, anchor="end", valign="bottom", style="note",
               layer="notes"))  # fmt: skip
    if y > ph - m - 2.5 * f:
        raise BendError("The gauge's notes run past the page.")
    d.desc = f"A full-size gauge for {bend.describe()}, to print and cut out."
    return d


def gauge_pdf(radii: BendRadii, *, paper: str = "letter") -> bytes:
    """A PDF of the cable's gauges, a page for each bend, to print at 100 % (needs
    ``ictdesign[pdf]``), credited to ictdesign.dev with the notice in its metadata.

    Parameters
    ----------
    radii
        The bends.
    paper
        ``"letter"`` or ``"a4"``.

    Returns
    -------
    bytes
        The PDF.
    """
    from ..draw.pdf import pdf_pages

    pages = [bend_gauge(b, label=radii.label, paper=paper) for b in radii.bends]
    return pdf_pages(pages, title=f"Bend radius gauges: {radii.label}", invariant=True,
                     creator=f"Drawn with {CREDIT} {__version__}", author=CREDIT,
                     producer=CREDIT, subject=NOTICE, keywords=(NOTICE, LICENSE_URL))  # fmt: skip


def metadata(radii: BendRadii) -> dict[str, str]:
    """What a bend drawing's SVG metadata says: its title, credit, notice, license and source.

    Parameters
    ----------
    radii
        The bends.

    Returns
    -------
    dict[str, str]
        The metadata, for ``draw.svg_file``.
    """
    return {"title": f"Bend radius: {radii.label}", "creator": f"Drawn with {CREDIT} {__version__}",
            "publisher": CREDIT, "date": __release_date__[:4], "rights": NOTICE,
            "license": LICENSE_URL, "source": radii.source}  # fmt: skip


__all__ = ["CARD_MM", "FAMILIES", "STATES", "STATE_LABELS", "STRAIGHTEDGES_IN",
           "Band", "Bend", "BendError", "BendRadii", "BendRule", "Limit",
           "bend_drawing", "bend_gauge", "bend_radii", "bend_rule", "bend_rules", "gauge_pdf",
           "length_text", "metadata", "sagitta_mm", "straightedge_mm"]  # fmt: skip
