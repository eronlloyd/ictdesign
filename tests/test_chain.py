import doctest

import pytest

from ictdesign.cabling import chain
from ictdesign.cabling.assemblies import assembly
from ictdesign.cabling.build import Build, BuildError, Cable, Plug
from ictdesign.cabling.catalog import read
from ictdesign.cabling.chain import Chain, Join, Port, Run, describe, diagnose, parse
from ictdesign.cabling.channels import Bulk, Channel, Equipment, Part

FIBER = """channel Switch to server
equipment Switch, 2 × LC/UPC
lc-lc-duplex-om4-2m
part lc-adapter, panel AD02-35
2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
equipment Server, 2 × LC/UPC"""

COPPER = """channel "Desk 12, copper"
equipment Switch, RJ45
cat6a-8p8c-3m
part cat6a-jack, panel AD02-01
bulk Horizontal, Cat6A, 85 m
part cat6a-jack, label "Outlet 12, desk"
cat6a-8p8c-3m
equipment PC, RJ45"""

SPLICED = """equipment OLT, SC/APC
SC/APC → SC/APC, OS2, 2 m, type A
part sc-adapter
bulk Pigtail, OS2, 1.5 m, a SC/APC
part fusion-splice-40
bulk Feeder, OS2, 2 km, outside plant
part fusion-splice-40
bulk Pigtail, OS2, 1.5 m, b SC/APC
part sc-adapter
SC/APC → SC/APC, OS2, 2 m, type A
equipment ONT, SC/APC"""

TRUNKED = """equipment Switch, MPO/PC
MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 3 m, type B
part mpo-adapter-ku-kd
MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 30 m, type B
part cassette-mpo12-lc12, panel AD02-35
2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
equipment Server, 2 × LC/UPC"""


def test_module_doctests():
    assert doctest.testmod(chain).failed == 0


@pytest.mark.parametrize("text", [FIBER, COPPER, SPLICED])
def test_text_round_trips(text):
    ch = parse(text)
    assert describe(ch) == text
    assert parse(describe(ch)) == ch


def test_items_read_as_the_channel_models():
    ch = parse(FIBER)
    assert ch.name == "Switch to server"
    assert ch.items[0] == Equipment("Switch", "lc", 2, "upc")
    assert ch.items[1] == assembly("lc-lc-duplex-om4-2m")
    assert ch.items[2] == Part("lc-adapter", panel="AD02-35")
    assert ch.items[3].part_number == "2LCU-2LCU-OM4-2M-B"
    copper = parse(COPPER)
    assert copper.items[3] == Bulk("Horizontal", "cat6a", 85.0)
    assert copper.items[4].label == "Outlet 12, desk"
    spliced = parse(SPLICED)
    assert spliced.items[3].a.connector == "sc" and spliced.items[3].b is None
    assert spliced.items[5].length_m == 2000 and spliced.items[5].outside_plant


def test_polarity_problems_name_the_whole_channel():
    found = diagnose(TRUNKED)
    assert found and {e.item for e in found} == {0}
    assert found[0].message.startswith("Channel: Polarity: ") and not found[0].text


def test_pipes_comments_and_blank_lines():
    one = parse("equipment Switch, 2 × LC/UPC | lc-lc-duplex-om4-2m | lc-adapter | "
                "lc-lc-duplex-om4-2m | equipment Server, 2 × LC/UPC")  # fmt: skip
    many = parse("""
    # a comment
    equipment Switch, 2 × LC/UPC

    cord lc-lc-duplex-om4-2m
    join lc-adapter
    assembly 2LCU-2LCU-OM4-2M-B
    port Server, 2 × LC/UPC
    """)
    assert [type(i) for i in one.items] == [type(i) for i in many.items]
    assert many.items[3].part_number == "2LCU-2LCU-OM4-2M-B"


def test_part_options():
    text = 'part cassette-mpo12-lc12, count 1, label "C1", panel AD02-35, flip no'
    p = chain._read(1, text).item
    assert p == Part("cassette-mpo12-lc12", 1, "C1", "AD02-35", False)
    assert chain.describe_item(p) == ("part cassette-mpo12-lc12, count 1, label C1, "
                                      "panel AD02-35, flip no")  # fmt: skip
    assert chain._read(1, "part lc-adapter, flip").item.flip is True


@pytest.mark.parametrize(
    ("text", "message", "hint", "span"),
    [
        ("equipmnt Switch, 2 × LC/UPC", "starts no item", "Did you mean equipment?", (0, 8)),
        ("part lc-adaptor", "is not a part", "Did you mean lc-adapter?", (5, 15)),
        ("part lc-adapter, pannel X", "not an option", "Did you mean panel?", (17, 25)),
        ("equipment Switch, 2 × LX", "is not a plug", "Did you mean LC?", (18, 24)),
        ("bulk H, Cat6A, 85 q", "is not a length", "85 m", (15, 19)),
        ("bulk H, Cat6A", "name, cable type and length", "bulk Horizontal", None),
        ("equipment Switch, MPO-12", "no fiber count", "Write MPO, not MPO-12.", (18, 24)),
        ("equipment Switch, MPO/PC/pinned", "no pins", "polish only", (18, 31)),
        ("part lc-adapter, flip maybe", "not yes or no", "flip yes", (22, 27)),
        ("part lc-adapter, count none", "not a count", "count 2", (23, 27)),
    ],
)
def test_item_errors_point_at_the_words(text, message, hint, span):
    (e,) = diagnose(text)
    assert e.item == 1 and message in e.message and hint in e.hint
    assert e.text == text
    if span:
        assert e.span == span


def test_an_assembly_line_error_points_into_the_item():
    (e,) = diagnose("equipment Switch, 2 × LC/UPC | cord 2 × LC/UPC → 2 × LC/APC, OM4, 2 m")
    assert e.item == 2 and e.message.startswith("Item 2: End B: APC")
    assert e.text[e.span[0] : e.span[1]] == "2 × LC/APC"


def test_every_item_that_does_not_read_is_listed():
    found = diagnose("part lc-adaptor | equipment Switch, 2 × LX | lc-adapter")
    assert [e.item for e in found] == [1, 2]


def test_channel_problems_name_the_item():
    (e,) = diagnose("equipment Switch, 2 × LC/UPC | equipment Server, 2 × LC/UPC")
    assert e.item == 2 and "Two sockets meet" in e.message
    with pytest.raises(BuildError, match="Two plugs meet"):
        parse("equipment Switch, 2 × LC/UPC | lc-lc-duplex-om4-2m | lc-lc-duplex-om4-2m")
    (e,) = diagnose(COPPER.replace("cat6a-jack, label", "cat6-jack, label"))
    assert e.item == 5 and e.message.startswith("Item 5 is Category 6")
    assert diagnose("") and "at least one item" in diagnose("")[0].message


def test_the_channel_name_goes_first():
    (e,) = diagnose("equipment Switch, 2 × LC/UPC | channel late")
    assert "first line" in e.message


def test_chain_builds_the_same_channel():
    with Chain("Switch to server") as c:
        c += Port("Switch", "2 × LC/UPC")
        c += "lc-lc-duplex-om4-2m"
        c += Join("lc-adapter").panel("AD02-35")
        b = Build()
        b += Plug("LC", 2).upc()
        b += Cable("OM4").length(2).polarity("B")
        b += Plug("LC", 2).upc()
        c += b
        c += Equipment("Server", "lc", 2, "upc")
    assert c.channel() == parse(FIBER)
    assert str(c) == FIBER


def test_chain_takes_runs_and_model_objects():
    with Chain("Desk 12, copper") as c:
        c += Port("Switch", "RJ45")
        c += assembly("cat6a-8p8c-3m")
        c += Join("cat6a-jack").panel("AD02-01")
        c += Run("Horizontal", "Cat6A").length(85)
        c += Join("cat6a-jack").label("Outlet 12, desk")
        c += "cat6a-8p8c-3m"
        c += Port("PC", "RJ45")
    assert c.channel() == parse(COPPER)
    pig = Run("Pigtail", "OS2").length(1.5).a("SC/APC").outside_plant().line()
    assert pig == "bulk Pigtail, OS2, 1.5 m, a SC/APC, outside plant"


def test_chain_errors():
    c = Chain()
    with pytest.raises(BuildError, match=r"Item 1: .* is not a part"):
        c += "part lc-adaptor"
    with pytest.raises(BuildError, match="not a part"):
        Join("lc-adaptor")
    with pytest.raises(BuildError, match="is not a plug"):
        Port("Switch", "2 × LX")
    with pytest.raises(BuildError, match="needs a length"):
        Run("H", "Cat6A").line()
    c += Port("Switch", "2 × LC/UPC")
    c += Port("Server", "2 × LC/UPC")
    with pytest.raises(BuildError, match="Item 2: Two sockets meet"):
        c.channel()


def test_catalog_kits_take_a_channel_text():
    cat = read(f'''
[[kit]]
name = "Server link"
part_number = "KIT-SRV-1"
text = """{FIBER}"""
''')
    assert not cat.problems
    (kit,) = cat.kits
    assert isinstance(kit.channel, Channel) and kit.channel.name == "Server link"
    bad = read("""
[[kit]]
name = "Bad"
part_number = "KIT-BAD"
text = "part lc-adaptor"
""")
    assert "lc-adapter" in bad.problems[0].message
