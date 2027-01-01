"""What one cabinet or one tray of a planned hall is (#980)."""

import doctest

import pytest

from ictdesign.draw.parts import part_tree
from ictdesign.planning.floor import part_facts as module
from ictdesign.planning.floor.hall_file import example, example_texts, loads
from ictdesign.planning.floor.hall_results import finish, plan
from ictdesign.planning.floor.part_facts import part_facts
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.rules import loads as rules_of
from ictdesign.planning.floor.search import search

POWER = """
[power]
rack_systems = {"GPU*" = "dgx-gb200"}
it_kw = {"*" = 10}
"""


@pytest.fixture(scope="module")
def made():
    hall = example()
    return finish(hall, search(**hall.request()).designs[:1], joins=False)[0]


def test_the_examples_run():
    assert doctest.testmod(module).failed == 0


def test_every_cabinet_and_tray_of_the_plan_has_facts(made):
    drawn = plan(example(), made.design, made)
    found = {p.id: p.kind for top in part_tree(drawn) for p in top.walk()}
    parts = [k for k, kind in found.items() if kind in ("rack", "pathway-run")]
    assert len(parts) == len(made.layout.racks) + len(made.layout.pathways)
    for part in parts:
        got = part_facts(made, part)
        assert got.id == part and got.title and got.facts
        assert got.kind == ("cabinet" if found[part] == "rack" else "tray")
        assert set(got.joined) <= set(parts) - {part}


def test_a_cabinets_cables_are_those_that_the_hall_asks_for(made):
    """The file asks for 72 cords from each GPU cabinet to its NET, 144 from each NET to each of 4
    SPINE, and 12 trunks from each SPINE to each MDA."""
    net = part_facts(made, "rack:P01-SU03-NET")
    assert {c.to: (c.quantity, c.cabinets) for c in net.cables} == {
        "GPU1": (72, 1), "GPU2": (72, 1), "GPU3": (72, 1), "GPU4": (72, 1),
        "SPINE": (4 * 144, 4)}  # fmt: skip
    assert dict(net.facts)["Cables"] == "864"
    spine = part_facts(made, "rack:P02-SPINE1")
    assert {c.to: c.quantity for c in spine.cables} == {"NET": 8 * 144, "MDA A": 12, "MDA B": 12}
    assert dict(spine.facts)["What it is"] == "SPINE, pod 2"
    assert dict(part_facts(made, "rack:MDA-A-01").facts)["What it is"] == (
        "Main distribution area A"
    )


def test_lengths_are_those_of_the_routes(made):
    routes = [r.length_mm / 1000 for r in made.design.cabling.routes.values()
              if "P01-SU03-NET" in (r.a, r.b) and "SPINE" in r.a + r.b]  # fmt: skip
    (spines,) = (c for c in part_facts(made, "rack:P01-SU03-NET").cables if c.to == "SPINE")
    assert (spines.shortest_m, spines.longest_m) == (min(routes), max(routes))


def test_a_cabinet_and_its_trays_name_each_other(made):
    cabinet = part_facts(made, "rack:P01-SU03-GPU2")
    trays = [x for x in cabinet.joined if x.startswith("pathway:")]
    assert trays and "rack:P01-SU03-NET" in cabinet.joined
    for tray in trays:
        assert cabinet.id in part_facts(made, tray).joined


def test_a_tray_says_how_full_its_fullest_place_is(made):
    name = "Corridor 1 backbone tray"
    facts = dict(part_facts(made, f"pathway:{name}").facts)
    for tier in (1, 2):
        fills = [s.fill for s in made.design.cabling.stretches()
                 if (s.fill.pathway, s.fill.tier) == (name, tier)]  # fmt: skip
        most = max(fills, key=lambda f: f.fill_pct)
        said = facts[f"Fullest place, tray tier {tier}"]
        assert said.startswith(f"{round(most.fill_pct, 1):g} % full, 50 % at most: ")
        assert f"{sum(n for _, n in most.loads):,} " in said


def test_a_cabinet_says_what_it_draws():
    hall = loads(example_texts()[0] + POWER)
    made = finish(hall, search(**hall.request(rules_of(example_texts()[1]))).designs[:1],
                  rules_of(example_texts()[1]), joins=False)[0]  # fmt: skip
    gpu = dict(part_facts(made, "rack:P01-SU01-GPU1").facts)
    assert gpu["Power"].startswith("120 kW, 85% of it to coolant")


def test_a_part_that_is_not_there_is_named(made):
    with pytest.raises(RuleError, match="no cabinet or tray rack:P99"):
        part_facts(made, "rack:P99")


def test_a_hall_that_mixes_kinds_says_the_kind_of_pod():
    blocks = """[pods]
mda = 4
mdas = 1
[[block]]
name = "Storage"
su = ["DISK"]
sus = 8
count = 1
[[block]]
name = "Compute"
su = ["CPU"]
sus = 8
count = 1
[[assembly]]
name = "Cord"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 30 m"
od_mm = 3.0
[[cable]]
assembly = "Cord"
a = "DISK"
b = "CPU"
quantity = 1
within = "hall"
"""
    room, rules = example_texts()
    hall = loads(room[: room.index("[pods]")] + blocks)
    design = search(**hall.request(rules_of(rules))).designs[0]
    made = finish(hall, [design], rules_of(rules), joins=False)[0]
    names = {"Storage": "DISK", "Compute": "CPU"}
    assert {p.block for p in design.plan.pods} == set(names)
    for p in design.plan.pods:
        kind = names[p.block]
        got = part_facts(made, f"rack:P0{p.number}-SU01-{kind}")
        said = f"{kind}, scalable unit 1 of pod {p.number} ({p.block})"
        assert got.facts[0] == ("What it is", said)
