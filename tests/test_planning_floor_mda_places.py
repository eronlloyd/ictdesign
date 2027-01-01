"""What every block of a mixed hall yields, and a place for each MDA (R1 to R10 of the test catalog
of #994)."""

import doctest
import math
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from ictdesign import serialize
from ictdesign.cli import main
from ictdesign.planning.floor import distribution
from ictdesign.planning.floor.distribution import AreaRule, AreaRules, MdaPlace
from ictdesign.planning.floor.diverse_paths import diverse_paths
from ictdesign.planning.floor.hall_file import example_texts, load, loads
from ictdesign.planning.floor.hall_results import finish, results
from ictdesign.planning.floor.layout_template import LayoutTemplate
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.rules import loads as rules_of
from ictdesign.planning.floor.search import search
from ictdesign.planning.scorecard import BlockLoad, compare, score, score_hall

from .test_planning_floor_mixed import HALL as MIXED
from .test_planning_floor_mixed import POWER

TEXT = example_texts()[0]
RULES = rules_of(example_texts()[1])

CORNER = '[[distribution.mda]]\nname = "A"\ncorner = [0, 0]\nsize = ["15 m", "8 m"]\n'
LOADS = {"GPU": (32, 530), "Storage": (0, 12.5), "Compute": (0, 15)}  # of one SU, made up


def mda(name, more):
    return f'\n[[distribution.mda]]\nname = "{name}"\n{more}\n'


def found_in(text):
    return search(**loads(text).request(RULES))


def rows_of(plan):
    """Each MDA's main corridor and rows, both as the plan numbers them."""
    at = {}
    for c in plan.cabinets():
        if c.kind == "MDA":
            at.setdefault(c.name[4], set()).add(plan.rows.row_number(c.line, c.row))
    return {m.letter: (m.corridor + 1, sorted(at[m.letter])) for m in plan.mdas}


def described(text, loads=LOADS):
    """The mixed hall with what one SU of each block holds."""
    for name, (gpus, kw) in loads.items():
        text = text.replace(f'name = "{name}"\n', f'name = "{name}"\nsu_gpus = {gpus}\n'
                            f"su_kw = {kw}\n")  # fmt: skip
    return text


@pytest.fixture(scope="module")
def mixed():
    """The mixed hall's file and the layouts found."""
    hall = loads(MIXED)
    return hall, search(**hall.request(RULES))


def scored(text, found):
    """The best layout's score by a hall's file, which reads its rules from beside it."""
    with TemporaryDirectory() as folder:
        file = Path(folder, "hall.toml")
        file.write_text(text, encoding="utf-8")
        file.with_name("rules.toml").write_text(example_texts()[1], encoding="utf-8")
        return score_hall(load(file), found)


# --- R2 to R5: what every block yields ------------------------------------------------------


def test_r2_each_blocks_sus_gpus_and_load_by_hand(mixed):
    s = scored(described(MIXED), mixed[1])
    pods = Counter(p.block for p in mixed[1].best.plan.pods)
    sus = {"GPU": 6 * pods["GPU"], "Storage": 18, "Compute": 16}
    assert pods["GPU"] > 1 and pods["Storage"] == pods["Compute"] == 1
    for n, (gpus, kw) in LOADS.items():
        assert s[f"sus:{n}"].value == sus[n]
        assert s[f"gpus:{n}"].value == sus[n] * gpus
        assert s[f"it_mw:{n}"].value == pytest.approx(sus[n] * kw / 1000)
    assert s["sus"].value == sum(sus.values())
    assert s["gpus"].value == sus["GPU"] * 32
    mw = (sus["GPU"] * 530 + 18 * 12.5 + 16 * 15) / 1000
    assert s["it_mw"].value == pytest.approx(mw)
    assert s["density"].value == pytest.approx(mw * 1000 / (26 * 26))
    assert s["it_mw:Storage"].value == pytest.approx(0.225) and s["gpus:Storage"].value == 0
    assert "not counted" not in s["gpus"].note + s["it_mw"].note


def test_r3_a_block_nobody_described_is_named_and_nothing_is_guessed(mixed):
    told = {n: x for n, x in LOADS.items() if n != "Compute"}
    s = scored(described(MIXED, told), mixed[1])
    assert s["gpus:Compute"].value is None and s["it_mw:Compute"].value is None
    assert s["gpus:Compute"].note == "not given: what an SU holds"
    for id in ("gpus", "it_mw", "density"):
        assert s[id].note == "not counted: Compute, whose SUs nobody described"
    n = s["pods:GPU"].value * 6
    assert s["it_mw"].value == pytest.approx((n * 530 + 18 * 12.5) / 1000)
    bare = scored(MIXED, mixed[1])
    assert bare["gpus"].value is bare["it_mw"].value is bare["density"].value is None


def test_r4_the_load_comes_from_the_power_of_each_cabinet():
    hall = loads(MIXED + POWER)
    found = search(**hall.request(RULES))
    best = found.best
    s = scored(MIXED + POWER, found)
    pods = Counter(p.block for p in best.plan.pods)
    # two cabinets of 40 kW and one of 5 in an SU, and two network cabinets of 5 in each pod
    want = {"GPU": pods["GPU"] * (6 * 85 + 10), "Storage": 18 * 12 + 10, "Compute": 16 * 15 + 10}
    for n, kw in want.items():
        assert s[f"it_mw:{n}"].value == pytest.approx(kw / 1000)
        said = next(a for a in s.assumptions if a.item == f"What the {n} pods hold")
        assert "the power of every cabinet, network cabinets included" in said.basis
    assert s["it_mw"].value == pytest.approx(sum(want.values()) / 1000)
    assert s["gpus"].value is None  # the power says nothing of GPUs
    given = MIXED.replace('name = "Storage"\n', 'name = "Storage"\nsu_kw = 10\n') + POWER
    s = scored(given, found)
    assert s["it_mw:Storage"].value == pytest.approx(0.18)  # what the SU was said to draw wins


def test_r5_two_layouts_are_compared_block_by_block(mixed):
    text = described(MIXED)
    fewer = MIXED.replace('count = 1\n[[block]]\nname = "Compute"',
                          'count = 2\n[[block]]\nname = "Compute"')  # fmt: skip
    other = found_in(fewer)
    c = compare(scored(text, mixed[1]), scored(described(fewer), other))
    rows = {r.id: r for r in c.rows}
    assert rows["sus:Storage"].values == ("18", "36")
    assert c.one["gpus:GPU"].value > c.two["gpus:GPU"].value and rows["gpus:GPU"].better == 0
    for s in (c.one, c.two):
        each = [s[f"it_mw:{n}"].value for n in LOADS]
        assert s["density"].value == pytest.approx(sum(each) * 1000 / (26 * 26))


def test_what_a_block_holds_has_to_make_sense(mixed):
    with pytest.raises(RuleError, match="block GPU: su_gpus and su_kw are 0 or more"):
        loads(MIXED.replace('name = "GPU"\n', 'name = "GPU"\nsu_kw = -1\n'))
    with pytest.raises(RuleError, match="no block called Tape; it has: GPU, Storage, Compute"):
        score(mixed[1].best, blocks={"Tape": BlockLoad(0, 5)}, test_count=False)
    with pytest.raises(RuleError, match="pods are all alike"):
        score(found_in(TEXT).best, blocks={"GPU": BlockLoad(0, 5)}, test_count=False)


# --- R6 to R9: where each MDA stands --------------------------------------------------------


def test_r6_each_mda_stands_in_its_own_rows_in_every_layout():
    found = found_in(TEXT + mda("A", 'rows = "1-2"') + mda("B", 'corridor = 2\nrows = "27-28"'))
    assert found.designs
    for d in found.designs:
        at = rows_of(d.plan)
        assert at["A"] == (1, [1, 2]) and at["B"] == (2, [27, 28])
        mine = {(c.line, c.row) for c in d.plan.cabinets() if c.kind == "MDA"}
        rest = [c for c in d.plan.cabinets() if c.kind != "MDA"]
        assert rest and not any((c.line, c.row) in mine for c in rest)
        everyone = [c.box for c in d.plan.cabinets()]
        assert len(set(everyone)) == len(everyone)


def test_r6_a_corridor_alone_leaves_the_rows_to_the_search():
    for d in found_in(TEXT + mda("B", "corridor = 1")).designs:
        assert rows_of(d.plan)["B"][0] == 1


def test_r7_every_cabinet_is_inside_the_part_of_the_room():
    for d in found_in(TEXT + CORNER).designs:
        boxes = [c.box for c in d.plan.cabinets() if c.name.startswith("MDA-A-")]
        assert len(boxes) == 8
        assert all(b[0] >= 0 and b[1] >= 0 and b[2] <= 15000 and b[3] <= 8000 for b in boxes)


def test_r7_one_millimeter_too_small_is_refused():
    best = found_in(TEXT + CORNER).best
    boxes = [c.box for c in best.plan.cabinets() if c.name.startswith("MDA-A-")]
    x0, y0 = (min(b[i] for b in boxes) for i in (0, 1))
    x1, y1 = (max(b[i] for b in boxes) for i in (2, 3))
    request = loads(TEXT + CORNER).request(RULES)
    plan = LayoutTemplate.of(best.layout)

    def laid(wide):
        place = MdaPlace("A", box_mm=(x0, y0, x0 + wide, y1))
        racks = replace(request["racks"], areas=AreaRules(place=(place,)))
        return search(**request | {"racks": racks, "template": plan})

    assert laid(x1 - x0).best.plan.mdas == best.plan.mdas
    with pytest.raises(RuleError, match="MDA"):
        laid(x1 - x0 - 1)
    # eight cabinets of 600 by 1070 mm need two rows of four: 2,400 mm by 2,140 mm at the least
    tight = TEXT + mda("A", 'corner = [0, 0]\nsize = ["2399 mm", "2140 mm"]')
    with pytest.raises(RuleError, match="holds 6 cabinets at most, and it needs 8"):
        loads(tight).request(RULES)


def apart(plan, one, two):
    """The least distance between two MDAs, from cabinet to cabinet."""
    a, b = ([c.box for c in plan.cabinets() if c.name.startswith(f"MDA-{n}-")] for n in (one, two))
    return min(math.hypot(max(0, p[0] - q[2], q[0] - p[2]), max(0, p[1] - q[3], q[1] - p[3]))
               for p in a for q in b)  # fmt: skip


def test_r8_the_search_places_the_mda_that_is_left_free():
    text = TEXT + mda("A", 'rows = "1-2"')
    free = found_in(text)
    assert all(rows_of(d.plan)["A"] == (1, [1, 2]) for d in free.designs)
    assert len(free.best.plan.pods) == len(found_in(TEXT).best.plan.pods)
    far = '\n[[distribution.rule]]\narea = "MDA"\nrows = "1-28"\nalone = false\napart_mm = 20000\n'
    for d in found_in(text + far).designs:
        assert rows_of(d.plan)["A"] == (1, [1, 2])
        assert apart(d.plan, "A", "B") >= 20000


@pytest.mark.parametrize(("more", "says"), [
    (mda("A", "corridor = 9"), "MDA A: there is no main corridor 9"),
    (mda("A", 'rows = "91-92"'), "MDA A: there is no row 92"),
    (mda("A", 'rows = "1-2"\ncorridor = 2'), "MDA A: rows 1-2 are beside main corridor 1, not 2"),
    (mda("A", 'rows = "1"'), "MDA A: an MDA takes the rows on both sides"),
    (mda("C", 'rows = "1-2"'), "MDA C"),
    (mda("A", 'rows = "1-2"') + mda("B", 'rows = "1-2"'), "MDA"),
    (mda("A", 'corner = ["40 m", 0]\nsize = ["15 m", "8 m"]'), "MDA A: its part of the room goes"),
    (mda("A", 'rows = "1-2"')
     + '[[distribution.rule]]\narea = "MDA"\nrows = "5-8"\n', "MDA"),  # a rule says otherwise
    ("\n" + CORNER + '[[area]]\nname = "Lifts"\ncorner = [2500, 0]\nsize = ["13 m", "8 m"]\n',
     "MDA A: "),
])  # fmt: skip
def test_r9_a_place_that_cannot_be_is_refused_with_its_line(tmp_path, capsys, more, says):
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    file = tmp_path / "hall.toml"
    file.write_text(TEXT + more)
    assert main(["hall-plan", str(file), "-o", str(tmp_path / "out")]) != 0
    said = capsys.readouterr()
    said = said.out + said.err
    assert says in said
    line = TEXT.count("\n") + 1
    at = [int(n) for n in re.findall(r"hall\.toml,? (?:line |:)?(\d+)", said)]
    assert at and all(n > line for n in at), said


def test_r9_a_column_in_the_way_is_said():
    column = '    {name = "A1", x_mm = 12300, y_mm = 12800, width_mm = 400, depth_mm = 400},\n'
    big = column + '    {name = "X", x_mm = 2500, y_mm = 0, width_mm = 13000, depth_mm = 8000},\n'
    assert column in TEXT
    with pytest.raises(RuleError, match="MDA A: "):
        found_in(TEXT.replace(column, big) + CORNER)


def test_r9_a_mixed_hall_says_which_mda_cannot_stand():
    with pytest.raises(RuleError, match="MDA A: there is no main corridor 2; the room has 1"):
        found_in(MIXED + mda("A", "corridor = 2"))


# --- R10: with everything else a hall can be ------------------------------------------------


@pytest.mark.parametrize("rows", ["1-2", "9-10"])
def test_r10_in_a_mixed_hall(rows):
    found = found_in(MIXED + mda("A", f'rows = "{rows}"'))
    a, b = map(int, rows.split("-"))
    free = found_in(MIXED).best.plan
    for d in found.designs:
        assert rows_of(d.plan)["A"] == (1, [a, b])
        assert Counter(p.block for p in d.plan.pods) >= Counter(Storage=1, Compute=1)
    assert len(found.best.plan.pods) == len(free.pods)  # a place alone keeps no spare positions


def test_r10_in_a_part_of_a_mixed_hall_whichever_way_its_rows_run():
    text = MIXED + mda("A", 'corner = [0, "18 m"]\nsize = ["26 m", "8 m"]')
    designs = found_in(text).designs
    assert {d.plan.rows.room.turned for d in designs} == {False, True}
    for d in designs:  # a plan whose rows run down the room has its own x and y the other way round
        y = 0 if d.plan.rows.room.turned else 1
        boxes = [c.box for c in d.plan.cabinets() if c.kind == "MDA"]
        assert len(boxes) == 4 and all(b[y] >= 18000 for b in boxes)


def test_r10_in_a_hall_planned_from_a_saved_layout():
    first = found_in(TEXT + mda("A", 'rows = "1-2"')).best
    saved = LayoutTemplate.of(serialize.loads(serialize.dumps(first.layout)))
    same = loads(TEXT + mda("A", 'rows = "1-2"')).request(RULES)
    assert search(**same, template=saved).best.plan.mdas == first.plan.mdas
    other = loads(TEXT + mda("A", 'rows = "9-10"')).request(RULES)
    with pytest.raises(RuleError, match=r'MDA A: it stands elsewhere.*keep = "rows"'):
        search(**other, template=saved)
    with_rows = loads(TEXT + mda("A", 'rows = "9-10"')).request(RULES)
    again = search(**with_rows, template=saved, template_keep="rows").best
    assert rows_of(again.plan)["A"] == (1, [9, 10])


def test_r10_in_a_phased_hall_with_its_trunks_and_the_check_of_two_paths():
    text = TEXT + mda("A", 'rows = "1-2"') + mda("B", 'rows = "27-28"') + (
        '\n[[buildout.phase]]\npods = [1, 2]\n[[buildout.phase]]\nrest = true\n')  # fmt: skip
    hall = loads(text)
    found = search(**hall.request(RULES))
    best = finish(hall, found.designs[:1], RULES, joins=False)[0]
    plan = best.design.plan
    assert rows_of(plan)["A"] == (1, [1, 2]) and rows_of(plan)["B"] == (2, [27, 28])
    assert len(best.buildout.ends) == 2
    cabling = best.design.cabling
    spots = {c.name: c.box for c in plan.cabinets()}
    for run in cabling.routes.values():  # every trunk ends at a cabinet of the MDA it was for
        for end in (run.a, run.b):
            if "MDA-" in end:
                assert any(n in end for n in spots if n.startswith("MDA-"))
    (paths,) = diverse_paths(cabling)
    assert (paths.a, paths.b) == ("MDA A", "MDA B") and min(paths.a_trunks, paths.b_trunks) > 0
    assert paths.gap_m == pytest.approx(apart(plan, "A", "B") / 1000, abs=0.05)
    notes = " ".join(results(hall, RULES, found, [best])["notes"])
    assert "MDA A stands in rows 1, 2 beside main corridor 1, where the hall's file" in notes


def test_r1_a_hall_with_no_fixed_mda_is_known_by_the_same_name():
    rules = AreaRules((AreaRule("MDA", "1-4", pod=1),), (("SPINE", "HDA"),))
    assert "place" not in repr(rules)
    assert "place=" in repr(replace(rules, place=(MdaPlace("A", 1),)))


def test_module_examples():
    assert doctest.testmod(distribution).failed == 0
