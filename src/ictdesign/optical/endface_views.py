"""An optical connector's end face drawn with its IEC 61300-3-35 inspection zones to scale,
from ``optical.testing.criteria``: each zone a ring, from the contact zone in to the core,
named on the face.

>>> from ictdesign.optical import testing
>>> c = testing.criteria()[0]
>>> d = endface_zones(c)
>>> sorted({t.text for t in d.items if getattr(t, "text", "").startswith("A ")})
['A core']
"""

from ..draw import Circle, Drawing, Text
from ..draw.drawing import INK
from .testing import Criteria

__all__ = ["ZONE_COLORS", "endface_zones", "short_name"]

#: Each zone's fill, from the core (A) out to the contact zone (D).
ZONE_COLORS = {"A": "#fdd0a2", "B": "#d1e5f0", "C": "#e5f5e0", "D": "#f0f0f0"}


def short_name(c: Criteria) -> str:
    """The criteria's name, short: ``Single-mode PC, 35 dB``.

    Parameters
    ----------
    c
        The criteria.

    Returns
    -------
    str
        The short name.
    """
    return c.name.split(" (")[0].replace("return loss ", "").replace(" or more", "")


def endface_zones(c: Criteria, scale: float = 0.45, *, text_mm: float = 3.6,
                  title: str | None = None) -> Drawing:  # fmt: skip
    """An end face's zones to scale, from the outside in, each named on its ring.

    Parameters
    ----------
    c
        The inspection criteria, whose zones are drawn.
    scale
        mm on paper per µm on the face.
    text_mm
        The title's text size; zone names are three quarters of it.
    title
        The heading over the face; the criteria's short name by default.

    Returns
    -------
    Drawing
        In mm, the face's center at (0, 0).
    """
    r_max = max(z.outer_um for z in c.zones) / 2 * scale
    d = Drawing(view=(-r_max - 2, -r_max - 8, 2 * r_max + 4, 2 * r_max + 10), units="mm",
                stroke=0.25, font=text_mm, title=c.name)  # fmt: skip
    d.add(Text(0, -r_max - 6, short_name(c) if title is None else title, text_mm * 0.9,
               color=INK, layer="notes"))  # fmt: skip
    for z in sorted(c.zones, key=lambda z: -z.outer_um):
        d.add(Circle(0, 0, z.outer_um / 2 * scale, fill=ZONE_COLORS.get(z.zone, "#eeeeee"),
                     stroke=INK, width=0.25, layer="data"))  # fmt: skip
    for z in c.zones:
        y = -(z.inner_um + z.outer_um) / 4 * scale if z.inner_um else 0.0
        d.add(Text(0, y, f"{z.zone} {z.name}", text_mm * 0.75, color=INK, layer="labels",
                   halo="#ffffff"))  # fmt: skip
    return d
