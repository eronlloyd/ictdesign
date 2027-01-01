"""A saved layout used as the template of a hall (#980)."""

import io
import json
from dataclasses import replace

import pytest

from ictdesign import api, serialize
from ictdesign.cli import main
from ictdesign.planning.floor.advice import advise
from ictdesign.planning.floor.hall_file import example, example_texts, load, loads, write_example
from ictdesign.planning.floor.hall_results import finish
from ictdesign.planning.floor.layout_template import LayoutTemplate
from ictdesign.planning.floor.mirror import mirror
from ictdesign.planning.floor.pods import PodPlan
from ictdesign.planning.floor.rows import Room
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect

HALL = example_texts()[0]


def saved(layout):
    """A layout as its file has it."""
    return serialize.loads(serialize.dumps(layout))


def again(request, layout, **how):
    return search(**request | {"template": LayoutTemplate.of(saved(layout))} | how)


def text(old="", new="", more=""):
    assert old in HALL
    return HALL.replace(old, new, 1) + more


def loads_turned():
    """The example with its room and its rows turned a quarter."""
    a, b = HALL.index("\n[room]\n") + 1, HALL.index("# What a pod is made of")
    room = """[room]
length_mm = 26000
width_mm = 50000
column = [{name = "A1", x_mm = 12800, y_mm = 24800, width_mm = 400, depth_mm = 400}]
door = [
    {name = "Way in", x_mm = 800, y_mm = 0, width_mm = 1800, depth_mm = 100},
    {name = "Exit", x_mm = 23400, y_mm = 49900, width_mm = 1200, depth_mm = 100},
]

"""
    return (HALL[:a] + room + HALL[b:]).replace('rows_along = "x" ', 'rows_along = "y" ')


@pytest.fixture(scope="module")
def request_():
    return example().request()


@pytest.fixture(scope="module")
def found(request_):
    return search(**request_)


def test_every_layout_found_comes_back_as_it_was(found, request_):
    for d in found.designs:
        got = again(request_, d.layout)
        [one] = got.designs
        assert one.plan == d.plan and one.layout == d.layout
        assert (one.goals, one.limits) == (d.goals, d.limits)
        assert (got.total, got.at_most) == (1, len(d.plan.pods))


@pytest.mark.parametrize(
    "hall",
    [
        loads_turned(),
        text(more="\n[racking]\n"),
        text(more='\n[power]\nit_kw = {"GPU*" = 30, "*" = 5}\nliquid_pct = {"GPU*" = 80}\n'),
        text(more='\n[power]\nit_kw = {"GPU*" = 60, "*" = 5}\nrear_door = ["GPU*"]\n'),
        text("mda = 8 ", "mda = 30 "),
        text("sus = 8 ", "sus = 11 "),
    ],
    ids=[
        "rows north to south",
        "racking",
        "cooling units",
        "rear doors",
        "large MDAs",
        "large pods",
    ],  # fmt: skip
)
def test_other_halls_come_back_too(hall):
    file = loads(hall)
    request = file.request(example().ruleset())
    designs = search(**request).designs
    # the first as the command saves it, with all that stands in it, and the rest as found
    [whole] = finish(file, designs[:1], example().ruleset())
    for d, layout in [(whole.design, whole.layout), *((d, d.layout) for d in designs[1:])]:
        got = again(request, layout).best
        assert got.layout.racks == d.layout.racks
        assert got.layout.pathways == d.layout.pathways
        assert got.goals == d.goals


@pytest.mark.parametrize("behind_mm", [0, 427])
def test_a_line_nobody_uses_keeps_its_number(behind_mm):
    """Two pods of two lines each side of a corridor and one line left over between."""
    request = {**example().request(), "behind_mm": behind_mm}
    found = search(**request)
    d = max(found.designs, key=lambda d: len(d.plan.pods))
    plan = d.plan
    line = next(m for m in plan.mdas).lines[0]
    used = tuple(p for p in plan.pods if not {line - 1} & set(p.lines))
    used = tuple(replace(p, number=n) for n, p in enumerate(used, 1))
    less = replace(plan, pods=used)
    room = example().layout()
    layout = less.place(room, example().rack())
    t = LayoutTemplate.of(saved(layout))
    assert t.lines[line - 1] is None
    got = again(request, layout).best
    assert [c.name for c in got.plan.cabinets()] == [c.name for c in less.cabinets()]
    rows = {r.rack.name: r.group.name for r in layout.racks}
    assert {r.rack.name: r.group.name for r in got.layout.racks} == rows
    assert len(got.plan.rows.lines) == len(plan.rows.lines)
    assert got.plan.rows.lines[line - 1].front == plan.rows.lines[line - 1].front


@pytest.mark.parametrize("axis", ["x", "y"])
def test_a_mirrored_hall_keeps_its_own_numbers(found, request_, axis):
    plan = found.best.plan
    room = request_["room"]
    x1, y1 = room.floor.bounds[2:]

    def other(k):
        a, b = k.outline[0]
        c, d = k.outline[2]
        box = (x1 - c, b, x1 - a, d) if axis == "x" else (a, y1 - d, c, y1 - b)
        return replace(k, outline=rect(box[0], box[1], box[2] - box[0], box[3] - box[1]))

    twin = replace(room, floor=replace(room.floor, keepouts=[*map(other, room.floor.keepouts)]))
    rows = mirror(plan.rows, Room.of(twin), axis)
    rows = replace(rows, mirror_of="Hall 1")
    cross = tuple(y1 - y for y in plan.cross_mm) if axis == "y" else plan.cross_mm
    made = PodPlan(rows, plan.racks, plan.trays, plan.pods, plan.mdas, cross)
    layout = made.place(twin, request_["rack"])
    got = again(request_ | {"room": twin}, layout).best
    assert got.layout.racks == layout.racks
    assert got.layout.mirrored_from == "Hall 1"
    assert {w.name for w in got.layout.pathways} == {w.name for w in layout.pathways}


def test_the_same_rows_in_a_room_elsewhere(found, request_):
    """A room of the same size 100 m east, as in a building's own coordinates."""
    room = request_["room"]
    away = [replace(k, outline=tuple((x + 100_000, y + 7000) for x, y in k.outline))
            for k in room.floor.keepouts]  # fmt: skip
    b = room.floor.bounds
    there = Layout(Floor("Hall 2", rect(100_000, 7000, b[2], b[3]), away, ceiling_mm=4000))
    got = again(request_ | {"room": there}, found.best.layout).best
    assert got.goals == found.best.goals
    for a, c in zip(found.best.layout.racks, got.layout.racks, strict=True):
        assert (c.x_mm, c.y_mm) == (a.x_mm + 100_000, a.y_mm + 7000)


def test_other_pods_on_the_same_rows(found, request_):
    file = loads(text("sus = 8 ", "sus = 4 "))
    request = file.request(example().ruleset())
    got = again(request, found.best.layout, template_keep="rows")
    assert len(got.best.plan.pods) > len(found.best.plan.pods)
    for d in got.designs:
        assert d.plan.rows == found.best.plan.rows
    # and with the pods kept, each has four of its units
    kept = again(request, found.best.layout).best
    assert [(p.corridor, p.lines) for p in kept.plan.pods] == [
        (p.corridor, p.lines) for p in found.best.plan.pods]  # fmt: skip
    assert kept.plan.sus == 4 * len(found.best.plan.pods)


def test_a_cable_too_many_leaves_a_pod_out(found, request_):
    """The limits judge a template as they do any layout."""
    more = [replace(c, quantity=c.quantity * 3) for c in request_["cables"]]
    got = again(request_ | {"cables": more}, found.best.layout)
    assert got.broken and all(d.left_out for d in got.designs)


def test_results_are_kept_by_template(found, request_, tmp_path):
    one, two = (again(request_, d.layout, folder=tmp_path) for d in found.designs[:2])
    assert one.digest != two.digest != found.digest
    read = again(request_, found.best.layout, folder=tmp_path, stop=lambda: True)
    assert read.finished and read.best == one.best


def refused(request, layout, said, **how):
    with pytest.raises(RuleError, match=said):
        again(request, layout, **how)


def test_what_does_not_fit_is_said(found, request_):
    layout, room = found.best.layout, request_["room"]
    floor = room.floor
    rules = request_["rules"]

    def ruled(rule, value):
        every = [replace(s, value=value) if s.id == rule else s for s in rules.settings]
        return request_ | {"rules": replace(rules, settings=tuple(every))}

    def with_(*more, size=None):
        x, y = size or floor.bounds[2:]
        return request_ | {"room": replace(room, floor=replace(
            floor, outline=rect(0, 0, x, y), keepouts=[*floor.keepouts, *more]))}  # fmt: skip

    refused(ruled("aisle-min", 1900), layout, "is 1,829 mm wide; the least is 1,900 mm.*ask: ")
    refused(ruled("corridor-min", 2000), layout, "The corridor after row 1 .* 2,000 to 3,050 mm")
    refused(ruled("row-max", 20), layout, "Row 4 of a line has 26 positions; .* 10 to 20")
    door = Keepout("Side door", rect(5000, 0, 1000, 100), "door")
    refused(with_(door), layout, "A row would stand in front of Side door")
    refused(with_(size=(46_000, 26_000)), layout, "after the last row of a line")
    block = Keepout("Lift", rect(31_000, 2900, 9000, 900), "reserved")
    refused(with_(block), layout, 'Pod 3 no longer has room .*keep = "rows"')
    refused(request_ | {"racks": replace(request_["racks"], mdas=1)}, layout, "2 MDAs and 1")
    wide = loads(text('"generic-cabinet-42u-600x1070"', '"generic-cabinet-45u-800x1200"'))
    refused(wide.request(example().ruleset()), layout, "600 by 1070 mm and the hall's 800 by 1200")
    refused(request_ | {"post_gap_mm": 120}, layout, "other gaps for the posts")
    refused(request_, layout, 'template_keep is "pods"', template_keep="mdas")
    refused(request_, room, "no pods in numbered rows")
    with pytest.raises(RuleError, match="advice on the hall without it"):
        advise(**request_, template=LayoutTemplate.of(layout), target_value=9)


# --- the hall's file ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    """The example with its layouts, and a file that starts from the first."""
    at = tmp_path_factory.mktemp("hall")
    write_example(at)
    assert run(at / "hall.toml", "-o", at / "layouts")[0] == 0
    return at


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["hall-plan", *map(str, argv)], out, err)
    return code, out.getvalue(), err.getvalue()


def variation(folder, name, body):
    file = folder / f"{name}.toml"
    file.write_text('format = "ictdesign.hall-layout"\nschema = 1\nextends = "hall.toml"\n' + body)
    return file


def test_a_hall_from_its_own_layout(folder):
    file = variation(folder, "again", '[template]\nlayout = "layouts/layout-1.json"\n')
    code, out, _ = run(file, "-o", folder / "again", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["most_pods_possible"] is None and len(data["layouts"]) == 1
    for name in ("layout-1.json", "layout-1.svg", "layout-1-bom.csv"):
        assert (folder / "again" / name).read_text() == (folder / "layouts" / name).read_text()
    said = run(file, "--quiet")[1]
    assert "From the template layouts/layout-1.json. Its rows, pods and MDAs stand" in said
    assert "can hold more than" not in said


def test_the_template_is_found_from_the_file_that_names_it(folder):
    variation(folder, "base", '[template]\nlayout = "layouts/layout-3.json"\n')
    (folder / "deep").mkdir()
    file = folder / "deep" / "hall.toml"
    file.write_text('format = "ictdesign.hall-layout"\nschema = 1\nextends = "../base.toml"\n'
                    '[template]\nkeep = "rows"\n')  # fmt: skip
    request = load(file).request()
    assert request["template"].name == "layout-3.json" and request["template_keep"] == "rows"


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ('[template]\nlayout = "nope.json"\n', "line 5: template.layout: .*nope.json can't be"),
        ('[template]\nlayout = "rules.toml"\n', "template.layout: .*can't be read"),
        ('[template]\nlayout = "layouts/layout-1.json"\nkeep = "all"\n', "template.keep"),
        ('[template]\nlayout = "rack.json"\n', "rack.json isn't a layout"),
    ],
)
def test_a_mistake_in_the_file_is_named(folder, body, said):
    (folder / "rack.json").write_text(serialize.dumps(example().rack()))
    with pytest.raises(RuleError, match=said):
        load(variation(folder, "wrong", body)).request()


def test_what_the_command_refuses(folder):
    file = variation(folder, "keep", '[template]\nlayout = "layouts/layout-1.json"\n')
    before = (folder / "layouts" / "layout-1.json").read_bytes()
    code, _, err = run(file, "-o", folder / "layouts")
    assert code == 2 and "is in that folder" in err
    assert (folder / "layouts" / "layout-1.json").read_bytes() == before
    code, _, err = run(file, "--target", "9")
    assert code == 2 and "--target tries other layouts" in err


def test_columns_cannot_move_and_a_call_reads_no_files():
    grid = text(more='\n[template]\nlayout = "x.json"\n')
    with pytest.raises(api.ApiError, match=r"leave \[template\] out"):
        api.hall_plan(grid, example_texts()[1])
    a, b = grid.index("column = ["), grid.index("door = [")
    moves = grid[:a] + "column_grid = {longest_span_mm = 12000, move = true}\n" + grid[b:]
    with pytest.raises(RuleError, match="leave move out"):
        loads(moves)
