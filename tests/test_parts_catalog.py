"""Transceiver, cable and passive rows in a catalog, with your vendor fields (#364, step 6)."""

import pytest

from ictdesign.cabling import catalog
from ictdesign.draw.svg import svg_file

ROWS = """
[catalog]
title = "Optics and cords"
[[transceiver]]
slug = "qsfp28-100gbase-lr4"
vendor = "Example Optics"
vendor_part = "EX-100LR4"
price = 199
lead_time_days = 14
[[transceiver]]
part_number = "XCVR-QSFP28-100GBASE-SR4"
[[cable]]
text = "QSFP28 → 4 × SFP28, dac-passive, 3 m, legs 0.5 m"
vendor = "Example Cables"
price = "42.50"
[[passive]]
slug = "lc-adapter"
part_number = "LCA-01"
price = 2.5
"""


def test_rows_read_into_their_lists_with_vendor_fields():
    cat = catalog.read(ROWS)
    assert not cat.problems
    assert [t.slug for t in cat.transceivers] == ["qsfp28-100gbase-lr4", "qsfp28-100gbase-sr4"]
    assert [a.part_number for a in cat.assemblies] == ["QSFP28-4SFP28-DAC-3M-L0.5"]
    assert [(p.part_number, p.join.slug) for p in cat.passives] == [("LCA-01", "lc-adapter")]
    v = cat.vendors["XCVR-QSFP28-100GBASE-LR4"]
    assert (v.vendor, v.vendor_part, v.price, v.currency, v.lead_time_days) == (
        "Example Optics", "EX-100LR4", 199.0, "USD", 14)  # fmt: skip
    assert cat.vendors["QSFP28-4SFP28-DAC-3M-L0.5"].price == 42.5
    assert "XCVR-QSFP28-100GBASE-SR4" not in cat.vendors  # no fields given, none invented
    assert cat.sku("LCA-01").join.slug == "lc-adapter"


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ('[[transceiver]]\nslug = "nope"', "No transceiver 'nope'"),
        ('[[transceiver]]\nvendor = "X"', "needs a slug or a generic XCVR part number"),
        ('[[passive]]\nslug = "nope"', "No join part"),
        ('[[passive]]\nslug = "lc-adapter"\nprice = "cheap"', "price is a number"),
        ('[[passive]]\nslug = "lc-adapter"\nlead_time_days = -3', "can't be negative"),
    ],
)
def test_bad_rows_become_problems(row, message):
    cat = catalog.read(row)
    assert len(cat.problems) == 1 and message in cat.problems[0].message
    assert not cat.transceivers and not cat.passives


def test_index_adds_vendor_columns_only_when_given():
    plain = catalog.read('[[transceiver]]\nslug = "qsfp28-100gbase-lr4"')
    assert catalog.header(plain) == catalog.INDEX_HEADER
    row = catalog.index(plain)[0]
    assert row[:3] == ("XCVR-QSFP28-100GBASE-LR4",
                       "100GBASE-LR4 QSFP28, 100G, single-mode 1310 nm, LC/UPC duplex, 10 km",
                       "transceiver")  # fmt: skip
    assert row[3:] == ("qsfp28", "1 × LC/UPC", "", "10 km", "")
    cat = catalog.read(ROWS)
    assert catalog.header(cat)[-4:] == catalog.VENDOR_HEADER
    rows = {r[0]: r for r in catalog.index(cat)}
    assert rows["XCVR-QSFP28-100GBASE-LR4"][-4:] == ("Example Optics", "EX-100LR4", "199.00 USD",
                                                     "14 days")  # fmt: skip
    assert rows["XCVR-QSFP28-100GBASE-SR4"][-4:] == ("", "", "", "")
    assert rows["LCA-01"][2:6] == ("passive", "adapter", "1 × LC", "1 × LC")
    assert rows["QSFP28-4SFP28-DAC-3M-L0.5"][7] == ""  # a module cable has no fiber polarity
    assert catalog.index_csv(cat).splitlines()[0].endswith("Unit price,Lead time")
    assert "<th>Vendor</th>" in catalog.index_html(cat)


def test_a_repeated_row_adds_vendor_fields_to_a_listed_sku():
    cat = catalog.read('[[transceiver]]\nslug = "qsfp28-100gbase-lr4"\nprice = 150',
                       catalog=catalog.standards_catalog())  # fmt: skip
    assert len(cat.transceivers) == len(catalog.standards_catalog().transceivers)
    assert cat.vendors["XCVR-QSFP28-100GBASE-LR4"].price == 150


def test_standards_catalog_has_no_vendor_data():
    cat = catalog.standards_catalog()
    assert not cat.vendors and not cat.problems
    assert len(cat.assemblies) == len(catalog.STANDARD_CABLES)
    assert all(a.modules for a in cat.assemblies)
    kinds = {p.join.kind for p in cat.passives}
    assert kinds == {"adapter", "cassette", "splitter"}
    assert all(p.join.a != "8p8c" for p in cat.passives)
    pns = [r[0] for r in catalog.index(cat)]
    assert len(pns) == len(set(pns))


def test_sheets_cover_every_sku_with_purchasing_tables():
    cat = catalog.read(ROWS)
    pages = catalog.sheets(cat)
    assert [p.title for p in pages] == ["QSFP28-4SFP28-DAC-3M-L0.5", "XCVR-QSFP28-100GBASE-LR4",
                                        "XCVR-QSFP28-100GBASE-SR4", "LCA-01"]  # fmt: skip
    text = [svg_file(p).decode() for p in pages]
    assert "Purchasing" in text[1] and "EX-100LR4" in text[1] and "199.00 USD" in text[1]
    assert "Purchasing" not in text[2]
    assert "Purchasing" in text[0] and "42.50 USD" in text[0]
    assert "1 of 4" in text[0] and "4 of 4" in text[3]


def test_passive_sheets_draw_every_standard_part():
    for p in catalog.standards_catalog().passives:
        d = catalog.passive_sheet(p)
        assert d.title == p.part_number
        assert svg_file(d)
