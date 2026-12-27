"""The cables to buy for a hall (F11 to F14 of the test catalog of #994)."""

import csv
import doctest
import io
import json
from collections import Counter

import pytest

from ictdesign import api
from ictdesign.cli import main
from ictdesign.planning.floor import cable_bom as module
from ictdesign.planning.floor.cable_bom import NOT_COVERED, ROUTED, STOCK, cable_bill
from ictdesign.planning.floor.hall_file import example, example_texts, load, loads
from ictdesign.planning.floor.hall_results import bill, results
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search

from .test_planning_floor_fabrics import MAP, OOBM, PRODUCTION, STORAGE
from .test_planning_floor_pod_cables import CORD, one_pod, placed
from .test_planning_floor_pods import small_plan


def test_the_example_runs():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


@pytest.mark.parametrize("slack_mm", [0, 750])
def test_f11_each_cable_takes_the_shortest_length_that_reaches(slack_mm):
    p = one_pod()
    # by hand: each NET stands 600 mm from its own row's spine and 3,200 mm from the other's
    got = cabling(p, placed(p), [PodCable(CORD, "NET", "SPINE", 100)], slack_mm=slack_mm)
    bare = cabling(p, placed(p), [PodCable(CORD, "NET", "SPINE", 100)])
    drops_mm = bare.routes["P01-SU01-NET to P01-SPINE1"].length_mm - 600
    near_m, far_m = ((drops_mm + flat + 2 * slack_mm) / 1000 for flat in (600, 3200))
    exact = cable_bill(got, {"Cord": [far_m, near_m, 50]})  # in any order
    assert [(x.listed_by, x.stock_m, x.quantity) for x in exact.lines] == [
        (STOCK, near_m, 200), (STOCK, far_m, 200)]  # fmt: skip
    over = cable_bill(got, {"Cord": [near_m - 0.001, far_m - 0.001, 50]})  # 1 mm too short
    assert [(x.stock_m, x.quantity) for x in over.lines] == [(far_m - 0.001, 200), (50, 200)]
    assert [x.longest_run_m for x in over.lines] == pytest.approx([near_m, far_m], abs=0.001)


def three():
    p = small_plan()
    return cabling(p, placed(p), (*PRODUCTION, *OOBM, *STORAGE), slack_mm=300)


LENGTHS = {"Cord": (5, 10, 15, 20, 30), "Copper": (3, 5, 7), "Trunk": (20, 40, 60, 80)}


def test_f12_the_bill_adds_up_to_the_cables_routed():
    got = three()
    whole = cable_bill(got, LENGTHS)
    routed = Counter()
    for x in got.runs:
        routed[x.fabric, x.assembly] += x.quantity
    assert whole.total() == {"": sum(n.quantity for n in got.loads)}
    for by, at in (("fabric", 0), ("assembly", 1)):
        want = Counter()
        for k, n in routed.items():
            want[k[at]] += n
        assert whole.total(by) == dict(want)
    assert sum(whole.total("listed_by").values()) == whole.total()[""]
    # a scenario's bill is its fabrics' lines
    for on in (("Production",), ("Production", "OOBM"), got.fabrics):
        assert cable_bill(got.on(*on), LENGTHS).lines == tuple(
            x for x in whole.lines if x.fabric in on
        )
    # every cable has a length that reaches, and no shorter one would do
    for x in whole.lines:
        if x.listed_by == STOCK:
            assert x.longest_run_m <= x.stock_m + 1e-9
            assert all(m < x.shortest_run_m for m in LENGTHS[x.assembly] if m < x.stock_m)
    assert sum(x.quantity for x in whole.summary()) == whole.total()[""]
    with pytest.raises(RuleError, match="not color"):
        whole.total("color")


def test_f13_a_cable_longer_than_every_stock_length_is_listed():
    got = three()
    short = cable_bill(got, LENGTHS | {"Trunk": (20,)})
    left = [x for x in short.lines if x.listed_by == NOT_COVERED and x.assembly == "Trunk"]
    need = Counter()
    for r in got.runs:
        length_m = got.routes[r.route].length_mm / 1000
        if r.assembly == "Trunk" and length_m > 20:
            need[r.fabric, round(length_m, 3)] += r.quantity
    assert left and {(x.fabric, x.longest_run_m): x.quantity for x in left} == dict(need)
    assert all(x.stock_m is None and x.shortest_run_m == x.longest_run_m for x in left)
    assert short.total() == cable_bill(got, LENGTHS).total()
    assert any("Trunk: not covered: runs of " in n for n in short.notes())


def test_f14_an_assembly_with_no_stock_lengths_is_listed_as_routed():
    got = three()
    b = cable_bill(got, {"Cord": LENGTHS["Cord"], "Trunk": ()})
    lines = [x for x in b.lines if x.assembly != "Cord"]
    assert {x.listed_by for x in lines} == {ROUTED}
    assert {(x.fabric, x.assembly, x.longest_run_m) for x in lines} == {
        (r.fabric, r.assembly, round(got.routes[r.route].length_mm / 1000, 3))
        for r in got.runs
        if r.assembly != "Cord"
    }
    assert ("no stock lengths were given for Trunk, Copper: the bill lists the routed "
            "lengths.") in b.notes()  # fmt: skip
    assert cable_bill(got).total() == b.total()


@pytest.mark.parametrize("bad", ["[0, 5]", "[-1]"])
def test_a_stock_length_is_over_0(bad):
    text = example_texts()[0].replace("od_mm = 3.0", f"od_mm = 3.0\nlengths_m = {bad}")
    with pytest.raises(RuleError, match="MPO cord: a stock length is over 0 m"):
        loads(text).request(example().ruleset())
    with pytest.raises(RuleError, match="Cord: a stock length is over 0 m"):
        cable_bill(three(), {"Cord": json.loads(bad)})


def test_one_assembly_has_one_set_of_lengths_in_a_hall_and_its_maps(tmp_path):
    ours = example_texts()[0].replace("[[cable]]", '[[cable]]\nfabric = "Production"')
    ours = ours.replace('rules = "rules.toml"', 'rules = "rules.toml"\nfabric_maps = ["oobm.toml"]')
    ours += '\n[[assembly]]\nname = "Patch cord"\nbuild = "8P8C -> 8P8C, Cat6A, 30 m"\n'
    (tmp_path / "hall.toml").write_text(ours)
    line = 'build = "8P8C -> 8P8C, Cat6A, 30 m"\n'
    (tmp_path / "oobm.toml").write_text(MAP)
    assert list(load(tmp_path / "hall.toml").assemblies()) == [
        "MPO cord", "MPO trunk", "Patch cord"]  # fmt: skip
    (tmp_path / "oobm.toml").write_text(MAP.replace(line, line + "lengths_m = [3, 5]\n"))
    with pytest.raises(RuleError, match="Two assemblies are named Patch cord, and they differ"):
        load(tmp_path / "hall.toml").stock_lengths()


def test_the_command_the_tool_and_the_file_give_the_same_bill(tmp_path):
    text = example_texts()[0].replace("od_mm = 3.0", "od_mm = 3.0\nlengths_m = [5, 10, 15]")
    (tmp_path / "hall.toml").write_text(text)
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    out = io.StringIO()
    argv = ["hall-plan", str(tmp_path / "hall.toml"), "--quiet"]
    code = main([*argv, "-o", str(tmp_path / "out"), "--json"],
                out=out, err=io.StringIO(), stdin=io.StringIO())  # fmt: skip
    said = json.loads(out.getvalue())
    h = load(tmp_path / "hall.toml")
    found = search(**h.request())
    whole = bill(h, found.best)
    assert code == 0 and len(said["bill"]) == len(whole.summary())
    assert said["bill"] == json.loads(json.dumps(results(h, h.ruleset(), found)["bill"]))
    assert api.hall_plan(text, example_texts()[1])["bill"] == said["bill"]
    assert any("MPO cord: not covered" in n for n in said["notes"])
    assert not any(n.startswith("MPO cord is 30 m long") for n in said["notes"])
    with (tmp_path / "out" / "layout-1-bom.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(whole.lines)
    assert sum(int(r["quantity"]) for r in rows) == whole.total()[""]
    out = io.StringIO()
    main(argv, out=out, err=io.StringIO(), stdin=io.StringIO())
    text = out.getvalue()
    assert "Cables to buy for layout 1:\nAssembly   Listed by" in text  # no column for fabrics
