"""Your own door hardware products, next to the generic BHMA rows of
``data/security_hardware.toml``.

The library ships generic, standards-defined rows only: categories, lock functions, grades and
finishes. The maker and model you specify are yours to supply, never scraped. A ``Product`` is
one of them, written in your own TOML file as ``[[product]]`` rows or made in code. It names its
BHMA category, so it is checked against the same rows as any generic item, and it can carry what
the generic rows can't: the finishes it comes in and, for an electrified item, its voltage,
current and fail mode, which the lock power checks use.

>>> rows = '''
... [[product]]
... slug = "ml-100"
... maker = "Example Hardware"
... model = "ML-100 mortise lock"
... category = "mortise-lock"
... function = "office"
... grade = 1
... finishes = ["626", "630"]
... source = "Example Hardware ML-100 data sheet, rev 2"
...
... [[product]]
... slug = "em-600"
... maker = "Example Hardware"
... model = "EM-600 electromagnetic lock"
... category = "electromagnetic-lock"
... voltage_v = 24
... current_a = 0.25
... fail = "safe"
... '''
>>> catalog = products(rows)
>>> lock = catalog["ml-100"]
>>> lock.name, lock.kind.standard
('Example Hardware ML-100 mortise lock', 'ANSI/BHMA A156.13')

``hardware`` turns a product into a hardware set's line, with its category, function, grade and
fail mode filled in and the product named, so the schedule, egress and fit checks work on it
as on a generic item:

>>> item = lock.hardware(finish="626", height_mm=1016)
>>> item.category, item.function, item.grade, item.finish, item.product
('mortise-lock', 'office', 1, '626', 'Example Hardware ML-100 mortise lock')
>>> catalog["em-600"].hardware().fail
'safe'

A finish the product doesn't come in, or a row that breaks the generic rules, is an error:

>>> lock.hardware(finish="605")
Traceback (most recent call last):
...
ictdesign.security.doors.DoorError: Example Hardware ML-100 mortise lock comes in 626, 630, not 605.
"""

import tomllib
from dataclasses import KW_ONLY, dataclass, field

from .._reading import toml
from .doors import Category, DoorError, Hardware, category, lock_function
from .doors import finish as find_finish

__all__ = ["Product", "products"]


@dataclass(frozen=True, slots=True)
class Product:
    """A maker's door hardware product of a BHMA ``category``: its lock ``function`` and
    ``grade`` where it has them, the ``finishes`` it comes in (BHMA codes; empty for any), and
    for an electrified item its ``voltage_v``, ``current_a`` at that voltage and ``fail`` mode.
    ``source`` says where the values come from, such as the data sheet and its revision."""

    slug: str
    maker: str
    model: str
    category: str
    _: KW_ONLY
    function: str = ""
    grade: int | None = None
    finishes: tuple[str, ...] = field(default_factory=tuple)
    voltage_v: float | None = None
    current_a: float | None = None
    fail: str = ""
    source: str = ""

    def __post_init__(self):
        if not str(self.slug).strip():
            raise DoorError("A product needs a slug.")
        c = category(self.category)
        codes = tuple(find_finish(f).slug for f in self.finishes)
        object.__setattr__(self, "finishes", codes)
        for value, unit in ((self.voltage_v, "voltage_v"), (self.current_a, "current_a")):
            if value is not None:
                if not c.electrified:
                    raise DoorError(f"{self.name}: a {self.category} is not electrified, so it "
                                    f"has no {unit}.")  # fmt: skip
                if not value > 0:
                    raise DoorError(f"{self.name}: {unit} must be above 0.")
        if self.function:
            lock_function(self.function)
        # The generic rules for function, grade and fail mode are Hardware's: build one to check.
        self.hardware()

    @property
    def name(self) -> str:
        """The maker and model, as a schedule names the product."""
        return f"{self.maker} {self.model}".strip()

    @property
    def kind(self) -> Category:
        return category(self.category)

    def hardware(
        self,
        *,
        quantity: int = 1,
        finish: str = "",
        height_mm: float | None = None,
        note: str = "",
    ) -> Hardware:
        """This product as a line of a hardware set, in ``finish`` (one it comes in)."""
        if finish and self.finishes and find_finish(finish).slug not in self.finishes:
            raise DoorError(f"{self.name} comes in {', '.join(self.finishes)}, not {finish}.")
        return Hardware(
            self.category,
            quantity=quantity,
            function=self.function,
            grade=self.grade,
            finish=finish,
            product=self.name,
            note=note,
            fail=self.fail,
            height_mm=height_mm,
        )


def products(text: str) -> dict[str, Product]:
    """Your products, by slug, from the ``[[product]]`` rows of a TOML document."""
    try:
        data = toml(text)
    except tomllib.TOMLDecodeError as e:
        raise DoorError(f"The product rows aren't valid TOML: {e}") from None
    keys = set(Product.__dataclass_fields__) - {"_"}
    found: dict[str, Product] = {}
    for n, row in enumerate(data.get("product", []), 1):
        unknown = sorted(set(row) - keys)
        if unknown:
            raise DoorError(f"Product row {n} has unknown fields: {', '.join(unknown)}.")
        missing = [k for k in ("slug", "maker", "model", "category") if k not in row]
        if missing:
            raise DoorError(f"Product row {n} needs {', '.join(missing)}.")
        if "finishes" in row:
            row = {**row, "finishes": tuple(row["finishes"])}
        p = Product(**row)
        if p.slug in found:
            raise DoorError(f"Product {p.slug!r} is listed twice.")
        found[p.slug] = p
    return found
