"""A planned hall's NetBox import files and its quantities (#980)."""

import csv
import io
import json
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.parts.prices import PriceList
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.trapezes import fit_trapezes
from ictdesign.planning.floor.cable_bom import (
    NOT_COVERED,
    ROUTED,
    STOCK,
    BillLine,
    CableBill,
    read_bill,
)
from ictdesign.planning.floor.hall_file import example
from ictdesign.planning.floor.hall_netbox import (
    HallNetBoxError,
    hall_name,
    hall_netbox,
    import_tables,
    left_to_add,
)
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.quantities import priced_rows, quantities
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.serialize import dumps
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackRole, Space, rect
from ictdesign.spaces.netbox import from_netbox
from ictdesign.spaces.racks import Rack, rack_type

CABINET = "generic-cabinet-42u-600x1070"
BILL = CableBill((
    BillLine("compute", "Cord", STOCK, 5.0, 2.5, 4.9, 100),
    BillLine("storage", "Cord", STOCK, 5.0, 3.0, 4.0, 20),
    BillLine("compute", "Cord", NOT_COVERED, None, 31.0, 32.5, 3),
    BillLine("compute", "Trunk", ROUTED, None, 7.5, 7.5, 2),
))  # fmt: skip


@pytest.fixture(scope="module")
def hall():
    file, rules = example(), example().ruleset()
    ask = file.request(rules)
    plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
    return plan, ask


@pytest.fixture(scope="module")
def layout(hall):
    plan, ask = hall
    return plan.place(ask["room"], ask["rack"])


def in_story(hall, name):
    """The same hall as one room of a story, as a hall read out of a building is."""
    plan, ask = hall
    room = ask["room"]
    spaces = [*room.spaces, Space("computer-room", name, room.floor.outline)]
    floor = replace(room.floor, name="Level 1")
    return plan.place(replace(room, floor=floor, spaces=spaces), ask["rack"])


def small():
    """Two cabinets under two trays of one size, 2.5 m and 4.5 m long, and one of another."""
    rack = Rack(rack_type(CABINET))
    racks = [PlacedRack(rack, 1000 + 600 * n, 1000, role=RackRole("su", "SU")) for n in (0, 1)]
    trays = [
        Pathway(name, ((500, y), (500 + mm, y)), width_mm=wide, elevation_mm=2400,
                depth_mm=101.6, carrier="basket")
        for name, y, mm, wide in (("Tray", 500, 2500, 304.8), ("Tray-2", 3000, 4500, 304.8),
                                  ("Main", 5000, 2500, 609.6))
    ]  # fmt: skip
    return Layout(Floor("TR", rect(0, 0, 8000, 6000), ceiling_mm=3000), racks=racks, pathways=trays)


# --- NetBox ---------------------------------------------------------------------------------


def test_every_reference_leads_to_an_object(hall):
    made = hall_netbox(in_story(hall, "Data hall 1"), "hq")
    slugs = {k: [x["slug"] for x in made[k]] for k in
             ("locations", "rack_groups", "rack_roles", "rack_types", "manufacturers")}  # fmt: skip
    assert all(len(set(v)) == len(v) for v in slugs.values())
    seen = set()
    for x in made["locations"]:  # a parent comes before what is in it
        assert x.get("parent") is None or x["parent"] in seen
        seen.add(x["slug"])
        served = x["custom_fields"].get("served_by")
        assert served is None or served in slugs["locations"]
    for x in made["racks"]:
        assert x["location"] in slugs["locations"] and x["group"] in slugs["rack_groups"]
        assert x["role"] in slugs["rack_roles"] and x["rack_type"] in slugs["rack_types"]
    assert made["rack_types"][0]["manufacturer"] in slugs["manufacturers"]
    assert len({(x["location"], x["name"]) for x in made["racks"]}) == len(made["racks"])


def test_custom_fields_define_just_what_is_used(layout):
    made = hall_netbox(layout, "hq")
    kinds = {"locations": "location", "rack_groups": "rackgroup", "racks": "rack"}
    used = {(k, f"dcim.{what}") for kind, what in kinds.items()
            for x in made[kind] for k in x["custom_fields"]}  # fmt: skip
    assert used == {(x["name"], t) for x in made["custom_fields"] for t in x["object_types"]}
    # NetBox 4.7's import refuses a custom field without these three
    assert all(x["search_weight"] and x["filter_logic"] and x["weight"]
               for x in made["custom_fields"])  # fmt: skip


def test_it_comes_back_as_the_same_hall(layout):
    back = from_netbox(hall_netbox(layout, "hq"), layout.floor)
    assert [(p.x_mm, p.y_mm, p.facing, p.rack.name, p.role, p.space.name) for p in back.racks] == [
        (p.x_mm, p.y_mm, p.facing, p.rack.name, p.role, p.space.name) for p in layout.racks
    ]
    assert [s.outline for s in back.spaces] == [s.outline for s in layout.spaces]
    assert [p.group.name for p in back.racks] == [f"Hall 1 {p.group.name}" for p in layout.racks]


def test_a_second_hall_adds_only_what_is_new(hall):
    one, two = (hall_netbox(in_story(hall, f"Data hall {n}"), "hq") for n in (1, 2))
    left = left_to_add(two, [one])
    assert not any(left[k] for k in ("custom_fields", "manufacturers", "rack_roles", "rack_types"))
    assert "level-1" not in [x["slug"] for x in left["locations"]]
    assert "level-1-data-hall-2-pod-1" in [x["slug"] for x in left["locations"]]
    for kind in ("locations", "rack_groups"):  # NetBox keeps rack groups in one list for all sites
        slugs = [x["slug"] for x in one[kind] + left[kind]]
        assert len(set(slugs)) == len(slugs)
    assert list(import_tables(left)) == ["3-locations.csv", "5-rack-groups.csv", "7-racks.csv"]


def test_a_hall_that_is_there_or_a_field_too_narrow_is_refused(hall, layout):
    made = hall_netbox(layout, "hq")
    with pytest.raises(HallNetBoxError, match="Hall 1 Row 13 is already there"):
        left_to_add(made, [made])
    other = {"custom_fields": [{"name": "facing", "object_types": ["dcim.device"]}]}
    with pytest.raises(HallNetBoxError, match="custom field facing is there, but not for dcim"):
        left_to_add(made, [other])


def test_the_import_tables_find_objects_by_slug(layout):
    tables = import_tables(hall_netbox(layout, "hq"))
    head, first = tables["7-racks.csv"][:2]
    assert head == ("site.slug", "location.slug", "group.slug", "name", "status", "role.slug",
                    "rack_type.slug", "cf_part_id", "cf_plan_x_mm", "cf_plan_y_mm",
                    "cf_facing")  # fmt: skip
    assert first == ("hq", "hall-1-mda-a", "hall-1-row-13", "MDA-A-01", "planned", "mda", CABINET,
                     "rack:MDA-A-01", 6600, 11501, "south")  # fmt: skip
    pod = dict(zip(*(tables["3-locations.csv"][n] for n in (0, 4)), strict=True))
    assert pod["parent.slug"] == "hall-1" and len(json.loads(pod["cf_outline_mm"])) == 4


@pytest.mark.parametrize(("status", "location"), [("available", "active"), ("reserved", "planned"),
                                                  ("deprecated", "retired")])  # fmt: skip
def test_locations_take_a_status_netbox_has_for_them(layout, status, location):
    made = hall_netbox(layout, "hq", status=status)
    assert {x["status"] for x in made["racks"]} == {status}
    assert {x["status"] for x in made["locations"]} == {location}


def test_names(hall, layout):
    assert hall_name(layout) == "Hall 1" and hall_name(in_story(hall, "DH 2")) == "DH 2"
    assert hall_netbox(layout, "hq", hall="East")["rack_groups"][0]["name"] == "East Row 13"


@pytest.mark.parametrize(("site", "status", "said"), [
    ("Head Office", "planned", "head-office"), ("hq", "built", "no rack status built"),
])  # fmt: skip
def test_what_netbox_would_refuse(layout, site, status, said):
    with pytest.raises(HallNetBoxError, match=said):
        hall_netbox(layout, site, status=status)


def test_empty_and_doubled_layouts_are_refused(layout):
    with pytest.raises(HallNetBoxError, match="no cabinets"):
        hall_netbox(replace(layout, racks=[]), "hq")
    twice = [*layout.spaces, replace(layout.spaces[0], outline=rect(0, 0, 10, 10))]
    with pytest.raises(HallNetBoxError, match="one slug"):
        hall_netbox(replace(layout, spaces=twice), "hq")


# --- quantities -----------------------------------------------------------------------------


def test_quantities_against_a_count_by_hand():
    got = {x.part: x for x in quantities(small()).lines}
    assert (got[CABINET].quantity, got[CABINET].used_for) == (2, "SU")
    # sections are 2.997 m (118 in): one for 2.5 m, two for 4.5 m
    straight = got["generic:basket-12x4-straight"]
    assert straight.quantity == 3 and "for 7 m of tray" in straight.description
    assert "304.8 × 101.6 mm (12 × 4 in)" in straight.description
    assert got["generic:basket-24x4-straight"].quantity == 1
    # one joint, in the 4.5 m tray; tray_assemblies.toml gives a 12 in basket 4 kits a joint
    assert got["generic:basket-splice-kit"].quantity == 4


def test_no_part_of_a_tray_is_lost_or_named_after_it(layout):
    lines = [x for x in quantities(layout).lines if x.section != "Cabinets"]
    held = [t for t, _ in fit_trapezes(layout)]  # a long one under a tee takes a deeper strut
    assert sum(x.quantity for x in lines) == pytest.approx(
        sum(r[0] for r in bom(layout, hung=held)))  # fmt: skip
    assert not any("pathway:" in x.part + x.description for x in lines)
    assert len({(x.part, x.unit) for x in lines}) == len(lines)


def test_cables_keep_apart_what_no_stock_length_covers():
    lines = [x for x in quantities(small(), BILL).lines if x.section == "Cables"]
    assert [(x.part, x.used_for, x.quantity) for x in lines] == [
        ("Cord, 5 m", "compute", 100), ("Cord, 5 m", "storage", 20),
        ("Cord, not covered", "compute", 3), ("Trunk, cut to length", "compute", 2)]  # fmt: skip


def test_notes_say_what_is_not_counted(layout):
    assert "cables are not counted" in quantities(layout).notes[0]
    notes = quantities(replace(layout, perforated=[(1, 1)]), BILL).notes
    assert any("not covered" in n for n in notes)
    assert notes[-1] == "On the layout but not counted: perforated tiles."


def test_prices_come_only_from_the_list():
    prices = PriceList.from_csv(
        "part,unit,unit_price,currency,date\n"
        f'{CABINET},each,1000,USD,2026-12-01\n"Cord, 5 m",each,10.50,USD,2026-12-01\n'
    )
    priced = quantities(small(), BILL).priced(prices)
    amounts = {r.line.part: r.amount for r in priced.rows if r.amount is not None}
    assert {k: str(v) for k, v in amounts.items()} == {CABINET: "2000.00", "Cord, 5 m": "1260.00"}
    assert str(priced.totals["USD"]) == "3260.00" and not priced.complete
    rows = {r[0]: r for r in priced_rows(priced)}
    assert rows["Cord, 5 m"][2:] == (120, "each", "10.50", "1260.00", "USD", "2026-12-01")
    assert rows["Trunk, cut to length"][4:] == ("", "", "", "")


def test_the_table_has_every_line_under_its_heading(layout):
    q = quantities(layout, BILL)
    text = q.table().csv()
    assert all(x.part in text for x in q.lines) and "Cabinets" in text


def as_csv(rows):
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue()


def test_a_bill_of_cables_comes_back_from_its_file():
    assert read_bill(as_csv(BILL.rows())) == BILL
    with pytest.raises(RuleError, match="no column fabric"):
        read_bill("a,b\n1,2\n")
    with pytest.raises(RuleError, match="listed by weight"):
        read_bill(as_csv([BILL.rows()[0], ("", "Cord", "weight", 5, 1, 2, 3)]))
    with pytest.raises(RuleError, match="Line 2"):
        read_bill(as_csv([BILL.rows()[0], ("", "Cord", "stock", "five", 1, 2, 3)]))


# --- the commands ---------------------------------------------------------------------------


def test_hall_netbox_writes_the_files_once(tmp_path, layout, capsys):
    saved, out = tmp_path / "layout-1.json", tmp_path / "netbox"
    saved.write_text(dumps(layout), encoding="utf-8")
    args = ["hall-netbox", str(saved), "--site", "hq", "-o", str(out)]
    assert main(args) == 0
    assert len(list(csv.reader((out / "7-racks.csv").open(encoding="utf-8")))) == 369
    assert main(args) == 2 and "has files in it" in capsys.readouterr().err
    again = [*args[:-1], str(tmp_path / "other"), "--after", str(saved)]
    assert main(again) == 2 and "already there" in capsys.readouterr().err


def test_hall_quantities_lists_and_prices(tmp_path, layout, capsys):
    saved, bill = tmp_path / "layout-1.json", tmp_path / "bom.csv"
    prices, out = tmp_path / "prices.csv", tmp_path / "out.csv"
    saved.write_text(dumps(layout), encoding="utf-8")
    bill.write_text(as_csv(BILL.rows()), encoding="utf-8")
    prices.write_text(f"part,unit,unit_price,currency,date\n{CABINET},each,1000,USD,2026-12-01\n",
                      encoding="utf-8")  # fmt: skip
    args = ["hall-bom", str(saved), "--cables", str(bill), "-o", str(out)]
    assert main([*args, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["lines"][0]["quantity"] == 320 and "totals" not in data
    assert out.read_text(encoding="utf-8").startswith("section,part,")
    assert main([*args, "--prices", str(prices)]) == 0
    said = capsys.readouterr().out
    assert "Total: 368,000.00 USD, without the parts that have no price" in said
    assert "parts with no price in the list: generic:basket-30x6-straight; " in said
    assert main(["hall-bom", str(saved), "--cables", str(prices)]) == 2
