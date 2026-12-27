"""The parts a PON is built from, each a generic row you can give your own part number, vendor and
price, and the order list of a plan built from them.

* ``parts``: every generic part: OLT line cards, ONTs, PON splitters, coexistence elements, fiber
  distribution hubs and drop terminals;
* ``part``: one of them by its slug, with your SKU fields when you give them;
* ``order``: what to buy for a plan's OLT ports, with each line's part and cost;
* ``order_table``: the same as a ``draw.sheets.Table``.

The library sells nothing and names no product: ``part_number``, ``vendor``, ``price`` and the
rest are empty until you fill them in, as in ``cabling.catalog``. Splitters come from the ITU-T
G.671 limits and coexistence elements from the G.9805 examples. No standard sets the sizes of
line cards, ONTs, hubs and terminals, so those rows of ``data/pon.toml`` are typical of data
sheets and need validation against the products a project names.

>>> from ictdesign.network.pon import centralized
>>> from ictdesign.network.pon.parts import order, part
>>> card = part("olt-card-xgs-pon-16")
>>> ont = part("ont-xgs-pon-1", part_number="ONT-10G", vendor="Example Optics", price=95)
>>> plan = {"OLT-1/1": centralized(32, 2000, distribution_m=300, drop_m=40, onts=28)}
>>> for line in order(plan, [card, ont]):
...     print(line.item, line.quantity, line.unit, line.cost)
OLT line card, 16 XGS-PON ports 1 each None
Splitter 1:32 1 each None
ONT-10G 28 each 2660
Fiber, feeder 2000.0 m None
Fiber, drop 9520.0 m None
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cache

from ..._compat import keywords
from ...cabling.catalog import Vendor
from ...data import rows
from ...draw.sheets import Column, Table
from ...optical.components import pon_splitters
from ...precision import round_up
from .cabinets import fdh_types
from .classes import PonError, system
from .odn import Odn
from .schedules import bom
from .wavelengths import coexistence_elements

__all__ = ["KINDS", "OrderLine", "PonPart", "order", "order_table", "part", "parts"]

KINDS = {
    "olt-card": "OLT line card",
    "ont": "ONT",
    "splitter": "PON splitter",
    "coexistence": "Coexistence element",
    "fdh": "Fiber distribution hub",
    "terminal": "Drop terminal",
}
COUNTED = ("olt-card", "ont", "splitter")  # the kinds a plan counts by itself


@dataclass(frozen=True, slots=True)
class PonPart:
    """A PON part: its ``kind`` (one of ``KINDS``), its generic ``name``, how many ``ports`` it
    has (PON ports on a line card, Ethernet ports on an ONT, outputs on a splitter, services on a
    coexistence element, distribution ports on a hub, drops on a terminal), the PON ``system`` a
    line card or ONT is for, and the ``source`` of the row. ``part_number`` and ``vendor`` are
    yours to give; both are empty on a generic part."""

    slug: str
    kind: str
    name: str
    ports: int
    source: str
    system: str = ""
    part_number: str = ""
    vendor: Vendor | None = None

    @property
    def item(self) -> str:
        """What to call it on an order: your part number, or its generic name."""
        return self.part_number or self.name

    def spec(self) -> list[tuple[str, str]]:
        """The rows of a spec sheet: label and value, with your purchasing fields last."""
        out = [("Kind", KINDS[self.kind]), ("Name", self.name), ("Ports", str(self.ports))]
        if self.system:
            out.append(("System", system(self.system).name))
        if self.part_number:
            out.append(("Part number", self.part_number))
        return out + (self.vendor.rows() if self.vendor else [])


@dataclass(frozen=True, slots=True)
class OrderLine:
    """A line of an order: the ``item``, its ``quantity`` and ``unit``, and the ``part`` it is,
    when you chose one."""

    item: str
    quantity: int | float
    unit: str
    part: PonPart | None = None

    @property
    def cost(self) -> float | None:
        """The line's cost in its vendor's currency, or None when its part has no price."""
        vendor = self.part.vendor if self.part else None
        return None if vendor is None or vendor.price is None else vendor.price * self.quantity


@cache
def _parts() -> dict[str, PonPart]:
    found = [
        PonPart(r["slug"], "olt-card", r["name"], r["ports"], r["source"], r["system"])
        for r in rows("pon", "olt_card")
    ]
    found += [
        PonPart(r["slug"], "ont", r["name"], r["ports"], r["source"], r["system"])
        for r in rows("pon", "ont")
    ]
    found += [
        PonPart(f"splitter-{s.slug}", "splitter", f"PON splitter {s.inputs}:{s.outputs}",
                s.outputs, s.source)
        for s in pon_splitters()
    ]  # fmt: skip
    found += [
        PonPart(c.slug, "coexistence", c.name, len(c.ports), c.source)
        for c in coexistence_elements()
    ]
    found += [PonPart(f.slug, "fdh", f.name, f.distribution_ports, f.source) for f in fdh_types()]
    found += [
        PonPart(r["slug"], "terminal", r["name"], r["ports"], r["source"])
        for r in rows("pon", "terminal")
    ]
    return {p.slug: p for p in found}


def parts(kind: str = "") -> tuple[PonPart, ...]:
    """Every generic part, or those of one kind.

    Parameters
    ----------
    kind
        One of ``KINDS``; all of them when empty.

    Returns
    -------
    tuple[PonPart, ...]
        The parts, with no SKU fields.

    Raises
    ------
    PonError
        The kind isn't one of ``KINDS``.

    >>> [p.slug for p in parts("terminal")]
    ['terminal-4', 'terminal-8', 'terminal-12']
    """
    if kind and kind not in KINDS:
        raise PonError(f"Unknown kind of part {kind!r}; one of {', '.join(KINDS)}.")
    return tuple(p for p in _parts().values() if kind in ("", p.kind))


@keywords("part_number", "vendor", "vendor_part", "price", "currency", "lead_time_days")
def part(slug: str, *, part_number: str = "", vendor: str = "", vendor_part: str = "",
         price: float | None = None, currency: str = "USD",
         lead_time_days: int | None = None) -> PonPart:  # fmt: skip
    """A generic part by its slug, with your own SKU fields when you give them.

    Parameters
    ----------
    slug
        The part's slug, such as ``ont-xgs-pon-1`` or ``splitter-1x32``.
    part_number
        Your part number.
    vendor
        Who sells it.
    vendor_part
        Their part number.
    price
        The unit price.
    currency
        The price's currency.
    lead_time_days
        How many days it takes to arrive.

    Returns
    -------
    PonPart
        The part.

    Raises
    ------
    PonError
        There is no such part, or the price or lead time is negative.

    >>> part("splitter-1x32", part_number="SPL-32", price=48).spec()[-2:]
    [('Part number', 'SPL-32'), ('Unit price', '48.00 USD')]
    """
    found = _parts().get(slug)
    if found is None:
        raise PonError(f"Unknown PON part {slug!r}; parts() lists them.")
    if (price or 0) < 0 or (lead_time_days or 0) < 0:
        raise PonError("price and lead_time_days can't be negative.")
    given = vendor or vendor_part or price is not None or lead_time_days is not None
    sold = Vendor(vendor, vendor_part, price, currency, lead_time_days) if given else None
    return replace(found, part_number=part_number, vendor=sold)


def _ratio(p: PonPart) -> str:
    """The ``bom`` item a splitter fills: ``Splitter 1:32``."""
    return p.name.replace("PON splitter", "Splitter")


@keywords("quantities")
def order(odns: Mapping[str, Odn], chosen: Iterable[PonPart] = (), *,
          quantities: Mapping[str, int] | None = None) -> list[OrderLine]:  # fmt: skip
    """What to buy for a plan: ``schedules.bom`` with the parts you chose in it.

    A line card takes the place of the OLT ports, as many cards as hold them; an ONT that of every
    ONT; and a splitter that of the splitters of its ratio. A plan doesn't say how many hubs,
    terminals or coexistence elements it uses, so give those in ``quantities``.

    Parameters
    ----------
    odns
        Each OLT port's ODN, by port name.
    chosen
        The parts to order, at most one line card, one ONT and one splitter of each ratio.
    quantities
        How many of each part the plan doesn't count, by slug.

    Returns
    -------
    list[OrderLine]
        The lines, in the order of ``bom``, then the parts it doesn't count.

    Raises
    ------
    PonError
        Two parts fill the same line, or a part the plan doesn't count has no quantity.

    >>> from ictdesign.network.pon import centralized
    >>> plan = {"OLT-1/1": centralized(32, 2000, drop_m=40)}
    >>> lines = order(plan, [part("fdh-144")], quantities={"fdh-144": 1})
    >>> lines[-1].item, lines[-1].quantity
    ('FDH cabinet, 144 distribution ports', 1)
    """
    counts = dict(quantities or {})
    fills: dict[str, PonPart] = {}
    extra: list[PonPart] = []
    for p in chosen:
        if p.kind not in COUNTED:
            extra.append(p)
            continue
        item = {"olt-card": "OLT PON port", "ont": "ONT"}.get(p.kind) or _ratio(p)
        if item in fills:
            raise PonError(f"{fills[item].item} and {p.item} are both chosen for {item}.")
        fills[item] = p
    lines = []
    for item, quantity, unit in bom(odns):
        fill = fills.get(item)
        if fill is None:
            lines.append(OrderLine(item, quantity, unit))
        else:
            n = round_up(quantity / fill.ports) if fill.kind == "olt-card" else quantity
            lines.append(OrderLine(fill.item, n, unit, fill))
    for p in extra:
        if p.slug not in counts:
            raise PonError(f"Say how many {p.item} to order: quantities={{{p.slug!r}: 1}}.")
        lines.append(OrderLine(p.item, counts[p.slug], "each", p))
    return lines


@keywords("text_mm", "title")
def order_table(lines: Iterable[OrderLine], *, text_mm: float = 2.0,
                title: str = "Order list") -> Table:  # fmt: skip
    """An order as a ``draw.sheets.Table``, with your purchasing fields.

    Parameters
    ----------
    lines
        The lines of ``order``.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The order list.
    """
    body = []
    for ln in lines:
        vendor = ln.part.vendor if ln.part else None
        name, number, price, days = vendor.columns() if vendor else ("", "", "", "")
        cost = "" if ln.cost is None or vendor is None else f"{ln.cost:.2f} {vendor.currency}"
        body.append((ln.item, f"{ln.quantity:g}", ln.unit, name, number, price, days, cost))
    cols = [Column("Item", 52), Column("Quantity", 18, "end"), Column("Unit", 12),
            Column("Vendor", 28), Column("Vendor part number", 32), Column("Unit price", 24, "end"),
            Column("Lead time", 18, "end"), Column("Cost", 28, "end")]  # fmt: skip
    return Table(
        title, cols, body, text_mm, notes=["Fiber is the plan's leg lengths, without slack."]
    )
