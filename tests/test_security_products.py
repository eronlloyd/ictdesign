import doctest

import pytest

from ictdesign.security import doors, egress
from ictdesign.security import products as products_module
from ictdesign.security.doors import DoorError, HardwareSet, Opening
from ictdesign.security.products import Product, products

ROWS = """
[[product]]
slug = "em-600"
maker = "Example"
model = "EM-600"
category = "electromagnetic-lock"
voltage_v = 24
current_a = 0.25
fail = "safe"
finishes = ["US32D"]
"""


def test_rows_read_and_finishes_normalized():
    (p,) = products(ROWS).values()
    assert p.name == "Example EM-600" and p.finishes == ("630",)
    assert p.voltage_v == 24 and p.current_a == 0.25


def test_product_hardware_is_checked_like_generic_items():
    p = products(ROWS)["em-600"]
    hs = HardwareSet("10", (doors.Hardware("hinge", quantity=3), p.hardware()))
    o = Opening("120", width_mm=915, height_mm=2134, hardware_set="10")
    kinds = [x.kind for x in egress.check(o, hs, egress.Use())]
    assert kinds == ["electromagnetic-lock"]
    assert hs.items[1].product == "Example EM-600"


_ROW = 'slug = "x"\nmaker = "M"\nmodel = "A"\n'


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (
            'slug = "x"\nmaker = "M"\nmodel = "A"\ncategory = "hinge"\nvoltage_v = 24',
            "not electrified",
        ),
        (
            'slug = "x"\nmaker = "M"\nmodel = "A"\ncategory = "hinge"\nfunction = "office"',
            "no lock function",
        ),
        (_ROW + 'category = "stop"\ngrade = 1', "no BHMA grade"),
        (
            'slug = "x"\nmaker = "M"\nmodel = "A"\ncategory = "hinge"\nshade = "red"',
            "unknown fields",
        ),
        ('slug = "x"\nmaker = "M"\ncategory = "hinge"', "needs model"),
        (_ROW + 'category = "nope"', "nope"),
    ],
)
def test_bad_rows_are_errors(row, message):
    with pytest.raises(DoorError, match=message):
        products("[[product]]\n" + row)


def test_duplicate_slugs_and_bad_toml():
    with pytest.raises(DoorError, match="twice"):
        products(ROWS + ROWS)
    with pytest.raises(DoorError, match="valid TOML"):
        products("[[product]\n")


def test_finish_must_be_one_it_comes_in():
    p = Product("x", "M", "A", "hinge", finishes=("652",))
    assert p.hardware(finish="652").finish == "652"
    with pytest.raises(DoorError, match="comes in 652"):
        p.hardware(finish="626")
    assert Product("y", "M", "B", "hinge").hardware(finish="626").finish == "626"


def test_module_doctests():
    assert doctest.testmod(products_module).failed == 0
