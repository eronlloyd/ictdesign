"""Kinds of corridor, recommended limits and limits that follow another value, which rules win,
mains under a raised floor, air handlers' own power and cabinets in line with their tray (P1 to
P10 of the test catalog of #994)."""

import doctest
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.conventions import glossary
from ictdesign.draw import Text, to_svg
from ictdesign.geometry.plan import boxes_overlap, grow_box
from ictdesign.pathways import connections as connections_module
from ictdesign.pathways.services import check_services, column_boxes
from ictdesign.pathways.underfloor import posts_to_clear
from ictdesign.planning.floor import corridors as corridors_module
from ictdesign.planning.floor.corridors import KINDS, add_corridors, check_fronts, corridors
from ictdesign.planning.floor.hall_file import example, example_texts, loads
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.hall_services import HallPower, HallService
from ictdesign.planning.floor.handoff import handoff_pages, limit_rows, terms
from ictdesign.planning.floor.main_joins import with_joins
from ictdesign.planning.floor.power_sheet import power_sheet
from ictdesign.planning.floor.racking import HallRacking
from ictdesign.planning.floor.raised import HallRaisedFloor
from ictdesign.planning.floor.rules import CODE_WINS, RuleError
from ictdesign.planning.floor.rules import loads as rules_from
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.underfloor import HallUnderfloor
from ictdesign.spaces.cooling import flow_lpm, fluid
from ictdesign.spaces.floor import floor_plan
from ictdesign.spaces.review import review
from ictdesign.supports.racking import tube

from .test_planning_floor_hall_services import HALL, PIPES, POWER, planned

RULES = example_texts()[1]


def rule(at, **more):
    """A limit on a measure, such as ``rule("aisle_mm", at_least=1200)``."""
    said = "\n".join(f"{k} = {v}" for k, v in more.items())
    return (
        f'\n[[limit]]\nid = "x"\nname = "The size"\nmeasure = "{at}"\n{said}\nbasis = "owner"\n'
        'tied_to = "a test"\nwhy = "a test"\nask = "owner"\n'
    )


@pytest.fixture(scope="module")
def small():
    return planned(HALL)


@pytest.fixture(scope="module")
def layout(small):
    return small[3][0].layout


def test_the_examples_run():
    r = doctest.testmod(corridors_module)
    assert r.attempted and not r.failed


# --- kinds of corridor ---


def test_p2_each_corridor_is_of_the_kind_its_place_makes_it(layout):
    got = corridors(layout)
    backbone = [w for w in layout.pathways if w.name.endswith("backbone tray")]
    main = [c for c in got if c.kind == "main"]
    assert main and {c.name for c in main} == {" ".join(w.name.split()[:2]) for w in backbone}
    for c in main:  # its tray runs inside it, from end to end of the rows
        tray = next(w for w in backbone if w.name.startswith(c.name))
        assert c.box_mm[0] < tray.points[0][0] < c.box_mm[2]
    x0, _y0, _x1, _y1 = layout.floor.bounds
    left = min(p.box_mm[0] for p in layout.racks)
    west = next(c for c in got if c.name == "West perimeter corridor")
    assert west.kind == "perimeter" and west.width_mm == left - x0
    for c in got:  # no cabinet stands in any
        assert not any(
            p.box_mm[0] < c.box_mm[2] - 1
            and c.box_mm[0] + 1 < p.box_mm[2]
            and p.box_mm[1] < c.box_mm[3] - 1
            and c.box_mm[1] + 1 < p.box_mm[3]
            for p in layout.racks
        ), c


def test_p2_a_side_corridor_with_a_door_at_its_end_is_a_way_out():
    layout = search(**example().request(), target_value=4).designs[0].layout
    less = replace(layout, pathways=[w for w in layout.pathways if "backbone" not in w.name])
    plain = [c for c in corridors(less) if c.kind in ("side", "middle")]
    assert plain and all(c.kind == "middle" or "Side" in c.name for c in plain)
    at = plain[0]
    door = next(k for k in layout.floor.keepouts if k.kind == "door")
    mid, top = (at.box_mm[0] + at.box_mm[2]) / 2, layout.floor.bounds[1]
    spot = [(mid - 500, top - 100), (mid + 500, top - 100), (mid + 500, top), (mid - 500, top)]
    other = [k for k in layout.floor.keepouts if k.kind != "door"]

    def with_doors(*doors):
        floor = replace(layout.floor, keepouts=(*other, *doors))
        return [c.kind for c in corridors(replace(less, floor=floor)) if c.box_mm == at.box_mm]

    assert with_doors() == ["side"]
    assert with_doors(replace(door, outline=tuple(spot))) == ["middle"]


def test_p2_each_kind_is_a_term_and_named_on_the_plan_and_the_terms_sheet(small, layout):
    hall, _, _, (made,) = small
    words = {t.slug: t for t in glossary()}
    assert all(words[f"{k}-corridor"].source for k in KINDS)
    drawn = [i.text for i in plan(hall, made.design, made).items if isinstance(i, Text)]
    assert "Corridor 1 (main)" in drawn and "West perimeter corridor" in drawn
    named = {t.name for t in terms(made)}
    there = {c.kind for c in corridors(layout)}
    assert {f"{k} corridor" for k in there} <= named
    d = add_corridors(floor_plan(layout), layout)
    assert d.layers["corridors"].label == "Corridors"


# --- limits ---


def test_p3_a_recommended_value_warns_and_says_how_far_off(small):
    hall, _, found, made = small
    wide = min(w for *_, w, _ in made[0].layout.aisles())
    text = RULES + rule("aisle_mm", at_least=wide - 100, recommended=wide + 200)
    asks = rules_from(text)
    judged = asks.judge(made[0].design.cabling.study())
    assert judged.ok and [p.severity for p in judged.advice] == ["warning"]
    _, rules, found, made = planned(HALL, asks)
    said = results(hall, rules, found, made)
    line = f"The size is {wide:g} mm: within the limit, and 200 mm short of the {wide + 200:g} mm"
    assert any(line in n for n in said["notes"]), said["notes"]
    row = next(r for r in limit_rows(rules, made[0]) if r.name == "The size")
    assert row.met and row.recommended and line in row.short
    # as good as recommended, or better, says nothing
    asks = rules_from(RULES + rule("aisle_mm", at_least=900, recommended=wide))
    assert not asks.judge(made[0].design.cabling.study()).advice
    # a recommended value has to be within the limit
    with pytest.raises(RuleError, match="x: recommended is 800, outside the limit itself, 900"):
        rules_from(RULES + rule("aisle_mm", at_least=900, recommended=800))


def test_p4_a_value_follows_the_cabinet_or_another_rule():
    deep = rule("aisle_mm", at_least='{cabinet = "depth_mm"}')
    asks = rules_from(RULES + deep)
    with pytest.raises(RuleError, match="x follows the cabinet's depth_mm"):
        asks.judge(None)
    hall = loads(HALL)
    size = hall.request(asks)["rules"].value("x")
    from ictdesign.spaces.racks import rack_type

    assert size == rack_type("generic-cabinet-42u-600x1070").outer_depth_mm == 1070
    assert asks.for_cabinet(600, 1200, 2000).value("x") == 1200
    # another rule, and one that follows that one
    twice = rules_from(RULES + rule("corridor_mm", at_least='{rule = "aisle-min", times = 2}'))
    assert twice.value("x") == 2 * 1829
    assert twice.changed("aisle-min", 1524).value("x") == 2 * 1524
    assert twice.changed("x", 2000).changed("aisle-min", 1524).value("x") == 2000
    plus = rules_from(RULES + rule("row_m", at_most='{rule = "walk", plus = -5}'))
    assert plus.value("x") == 40


@pytest.mark.parametrize(
    ("value", "says"),
    [
        ('{rule = "x"}', r"line {n}: x follows itself"),
        ('{rule = "nope"}', r"line {n}: x follows nope, and there is no such rule"),
        ('{cabinet = "weight"}', r"line {n}: x follows the cabinet's weight; it has width_mm"),
        ("{times = 2}", r"line {n}: x: at_least is a number, or follows one rule or the cabinet"),
    ],
)
def test_p4_a_rule_that_follows_itself_or_nothing_is_refused_with_its_line(value, says):
    text = RULES + rule("aisle_mm", at_least=value)
    n = text.splitlines().index(f"at_least = {value}") + 1
    with pytest.raises(RuleError, match=says.format(n=n)):
        rules_from(text)


def test_p4_a_circle_of_rules_is_refused():
    two = rule("aisle_mm", at_least='{rule = "y"}') + rule(
        "aisle_mm", at_least='{rule = "x"}'
    ).replace('id = "x"', 'id = "y"')
    with pytest.raises(RuleError, match=r"line \d+: y follows itself, by way of x"):
        rules_from(RULES + two)


def test_p4_rules_that_use_none_of_it_keep_their_print():
    assert "recommended" not in RULES
    assert rules_from(RULES).digest == rules_from(RULES + "\n").digest == "2034dd5fe2638d83"


def test_p5_each_size_matches_a_hand_measurement(small):
    made = small[3][0]
    layout, study = made.layout, made.design.cabling.study()
    racks = layout.racks
    hot = [w for _, _, k, w, _ in layout.aisles() if k == "hot"]
    first = [p.box_mm for p in racks if p.group and p.group.name == "Row 1"]
    doors = [k for k in layout.floor.keepouts if k.kind == "door"]
    size = [max(max(x for x, _ in k.outline) - min(x for x, _ in k.outline),
                max(y for _, y in k.outline) - min(y for _, y in k.outline))
            for k in doors]  # fmt: skip
    left = min(p.box_mm[0] for p in racks) - layout.floor.bounds[0]
    long = (max(b[2] for b in first) - min(b[0] for b in first)) / 1000
    by_hand = {
        ("aisle_mm", '{kind = "hot"}'): min(hot),
        ("aisle_mm", '{stat = "max"}'): max(w for _, _, _, w, _ in layout.aisles()),
        ("corridor_mm", '{kind = "main"}'): 1830,
        ("corridor_mm", '{kind = "perimeter"}'): min(
            left, *(c.width_mm for c in corridors(layout) if c.kind == "perimeter")
        ),
        ("row_m", '{name = "Row 1"}'): long,
        ("door_mm", "{}"): min(size),
        ("ceiling_mm", "{}"): layout.floor.ceiling_mm,
    }
    for (measure, args), hand in by_hand.items():
        for side, off in (("at_least", 1), ("at_most", -1)):
            keeps = rules_from(rule_file(measure, args, **{side: hand}))
            got = keeps.judge(study)
            assert got.limits["x"] == pytest.approx(hand), measure
            assert got.ok, (measure, side)
            broken = rules_from(rule_file(measure, args, **{side: hand + off}))
            assert not broken.judge(study).ok, (measure, side)


def rule_file(measure, args, **side):
    head = 'format = "ictdesign.layout-rules"\nschema = 1\nname = "Test"\n'
    return head + rule(measure, args=args, **side)


def test_p5_cord_reach_and_tray_fill_have_a_recommended_value_too():
    for measure, most in (("cable_length_m", 100), ("tray_fill_pct", 50)):
        got = rules_from(rule_file(measure, "{}", at_most=most, recommended=most / 2)).limits[0]
        assert got.short(most * 0.75) and not got.short(most / 2) and got.met(most)


def test_p6_the_results_and_the_sheets_say_which_rules_win(small):
    hall, rules, found, made = small
    assert results(hall, rules, found, made)["notes"].count(CODE_WINS) == 1
    pages = handoff_pages(hall, made[0], rules)
    said = [" ".join(i.text for i in d.items if isinstance(i, Text)) for d in pages]
    assert any("authority having jurisdiction" in s and "that wins" in s for s in said)


# --- cabinets in line with their tray ---


def test_p9_every_cabinet_is_in_line_and_one_that_is_not_is_named(layout):
    assert check_fronts(layout) == []
    k = next(n for n, p in enumerate(layout.racks) if p.group and p.group.name == "Row 1")
    p = layout.racks[k]
    out = 150 if p.facing in ("north", "west") else -150

    def swap(new):
        return replace(layout, racks=[*layout.racks[:k], new, *layout.racks[k + 1 :]])

    moved = swap(replace(p, y_mm=p.y_mm + out))
    (said,) = check_fronts(moved)
    assert said.kind == "front-line" and said.severity == "warning"
    assert said.message.startswith(f"{p.rack.name} in Row 1 stands 150 mm behind its place")
    assert [x.message for x in review(moved).problems if x.kind == "front-line"] == [said.message]
    turned = swap(replace(p, facing="south" if p.facing == "north" else "north"))
    (said,) = check_fronts(turned)
    assert f"{p.rack.name} faces" in said.message
    # a whole row set back under its tray
    back = [replace(q, y_mm=q.y_mm + 2 * out) if q.group and q.group.name == "Row 1" else q
            for q in layout.racks]  # fmt: skip
    many = check_fronts(replace(layout, racks=back))
    assert len(many) == sum(1 for q in layout.racks if q.group and q.group.name == "Row 1")


# --- mains under a raised floor ---


def boxes_of(layout, names):
    return {r.name: (r.box_mm, r.elevation_mm, r.elevation_mm + r.height_mm)
            for r in layout.service_runs if r.name in names}  # fmt: skip


@pytest.fixture(scope="module")
def below():
    """The example hall with its pipes under a raised floor and its racking down to the slab."""
    hall = replace(
        example(),
        raised_floor=HallRaisedFloor(900, weight_kg={"GPU*": 1470, "*": 900}),
        underfloor=HallUnderfloor(cables=()),
        power=HallPower(it_kw={"GPU*": 60, "*": 10}, liquid_pct={"GPU*": 80}),
        service=(
            HallService("coolant-supply", 850, -500, "dn150"),
            HallService("coolant-return", 1050, -500, "dn150"),
        ),
    )
    rules = hall.ruleset()
    found = search(**{**hall.request(rules), "keep": 1})
    up = replace(hall, racking=HallRacking())
    return hall, rules, found, finish(hall, found.designs, rules)[0], up


def test_p7_mains_join_each_pods_rows_to_its_units_under_the_floor(below):
    _, _, _, made, _ = below
    served, layout = made.served, made.layout
    pods = {g.pod for g in served.gear if g.item.kind == "cdu"}
    assert {m.pod for m in served.mains} == pods and len(served.mains) == 2 * len(pods)
    runs = {r.name: r for r in layout.service_runs}
    for m in served.mains:
        main = runs[m.name]
        # every row whose cabinets take coolant, and every row a unit stands in
        rows = {g.row for g in served.gear if g.pod == m.pod}
        rows |= {f.row for f in served.flows()
                 if any(p.space and p.space.name == m.pod for p in served.rows[f.row])}  # fmt: skip
        assert {j.row for j in m.joins} == rows
        assert -900 <= main.elevation_mm < 0
        for j in m.joins:  # the pipe ends on the main, and a valve shuts it off
            assert j.at_mm in runs[j.pipe].points
            assert boxes_overlap(grow_box((*j.at_mm, *j.at_mm), 1), main.box_mm)
            there = [f for f in layout.service_fittings if (f.run, f.main) == (j.pipe, m.name)]
            assert sum(f.kind == "valve" for f in there) == 1
        # one size does for the flow of the whole pod, by hand: 60 kW x 80 % a cabinet
        gpus = sum(p.rack.name in served.kinds and served.kinds[p.rack.name].startswith("GPU")
                   and p.space.name == m.pod for p in layout.racks if p.space)  # fmt: skip
        kw = 60 * 0.8 * gpus
        rise = served.power.services.rise_c
        assert m.flow_lpm == pytest.approx(flow_lpm(kw, rise, fluid("pg25")), rel=1e-3)
    risers = Counter((f.main, f.box_mm) for f in layout.service_fittings if f.kind == "riser")
    assert set(risers.values()) == {1}
    assert len(risers) == len({(m.name, j.at_mm) for m in served.mains for j in m.joins})


def test_p7_they_are_clear_of_posts_trays_and_columns(below):
    _, rules, _, made, up = below
    gaps = search(**{**up.request(rules), "keep": 1})
    racked = finish(up, gaps.designs, rules)[0]
    assert racked.layout.racking and made.under.ok and racked.under.ok
    for m in (made, racked):
        layout, floor = m.layout, m.served.floor
        names = {x.name for x in m.served.mains}
        assert not [p for p in check_services(layout) if set(p.refs) & names]
        things = [(c, -900, 0) for c in column_boxes(layout)]
        things += [(s.box, -900, 0) for s in posts_to_clear(floor)]
        for r in layout.racking:
            half = tube(r.post).side_mm / 2
            things += [((x - half, y - half, x + half, y + half), -900, 0) for x, y in r.posts]
        pipes = boxes_of(layout, {r.name for r in layout.service_runs if r.elevation_mm < 0})
        for name, (box, low, high) in pipes.items():
            hit = [t for t in things if t[1] < high and low < t[2] and boxes_overlap(t[0], box)]
            assert not hit, (name, hit)


def test_p7_a_valve_under_a_tile_that_cannot_be_lifted_is_named(below):
    _, _, _, made, _ = below
    layout, served = made.layout, made.served
    assert not [p for p in served.missing if p.kind == "valve-tile"]
    valves = [f for f in layout.service_fittings if f.kind == "valve"]
    for f in valves:  # no cabinet stands on the panel over it
        x0, y0, x1, y1 = f.box_mm
        tile = served.floor.tile_at(((x0 + x1) / 2, (y0 + y1) / 2))
        assert not any(boxes_overlap(tile.box, p.box_mm) for p in layout.racks)
    # something put on every panel of a corridor
    main = next(r for r in layout.service_runs if r.name == served.mains[0].name)
    full = grow_box(main.box_mm, 2000)
    again, problems = with_joins(layout, served.mains, floor=served.floor, on=[("A crate", full)])
    shut = [p for p in problems if p.kind == "valve-tile"]
    assert shut and all("can't be lifted: A crate is on" in p.message for p in shut)
    assert {p.refs[0] for p in shut} >= {f"{j.pipe} valve" for j in served.mains[0].joins}
    assert len(again.service_fittings) == len(layout.service_fittings)


def test_p7_no_room_under_the_floor_is_told(below):
    hall, rules, found, _, _ = below
    low = replace(hall, raised_floor=HallRaisedFloor(550, weight_kg={"*": 900}), service=(
        HallService("coolant-supply", 850, -400, "dn150"),
        HallService("coolant-return", 1050, -400, "dn150")))  # fmt: skip
    d = found.designs[0]
    served = low.serve(d.plan, d.layout, d.cabling, rules=rules)
    gone = [p for p in served.missing if p.kind == "main-none"]
    assert gone and not served.mains
    assert "has no clear way under the floor" in gone[0].message


# --- what the air handlers draw ---


def test_p8_their_own_power_is_in_the_feed_once():
    with_air = HALL + POWER + "air_handler_kw = 50\n"
    hall, rules, found, (bare,) = planned(with_air + PIPES)
    _, _, _, (made,) = planned(with_air + "air_handler_power_kw = 4\n" + PIPES)
    many = len(made.served.air.units)
    assert many and len(bare.served.air.units) == many
    assert made.served.power.feed_kw == pytest.approx(bare.served.power.feed_kw + 4 * many)
    assert sum(p.feed_kw for p in made.served.power.pods) == pytest.approx(
        sum(p.feed_kw for p in bare.served.power.pods)
    )
    said = results(hall, rules, found, [bare])
    assert any("without the air handlers' own power" in n for n in said["notes"])
    assert "power_kw" not in said["power"]["air_handlers"]
    said = results(hall, rules, found, [made])
    assert said["power"]["air_handlers"]["power_kw"] == 4 * many
    assert any(f"{4 * many} kW of it for the air handlers" in n for n in said["notes"])
    assert "Air handlers" in to_svg(power_sheet(made.served, made.layout))
    # a feed that only the air handlers are too much for
    tight = bare.served.power.feed_kw + 1
    _, _, _, (full,) = planned(
        with_air + f"air_handler_power_kw = 4\nhall_feed_kw = {tight}\n" + PIPES
    )
    assert any(p.kind == "hall" for p in full.served.check(full.layout, joins=False))


def test_p8_it_needs_the_heat_one_takes_too():
    for given in ({"air_handler_power_kw": 4}, {"air_handler_power_kw": 0, "air_handler_kw": 50}):
        with pytest.raises(RuleError, match="air_handler_power_kw"):
            HallPower(it_kw={"*": 10}, **given)


# --- speed ---


def test_p10_a_way_into_a_cabinet_is_looked_for_once_for_all_alike(monkeypatch):
    seen = []
    find = connections_module._Way.find
    monkeypatch.setattr(connections_module._Way, "find", lambda way: seen.append(1) or find(way))
    made = planned(HALL + POWER + PIPES)[3][0]
    bundles = len({(c.rack, c.run) for c in made.layout.connections})
    assert 0 < len(seen) < bundles / 3
