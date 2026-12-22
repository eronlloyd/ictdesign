import pytest

from ictdesign.cabling.splices import FiberCable, SplicePlan, Splitter, splice_diagram
from ictdesign.cabling.splicing import (
    describe,
    describe_item,
    describe_network,
    diagnose,
    diagnose_network,
    parse,
    parse_network,
)
from ictdesign.lines import LineError

TEXT = """
splice plan "SC-12 splice closure"
a F1, 24 fibers
a D1, 12 fibers
b F2, 24 fibers
b SP1, splitter 1×8
F1 1-12 to F2 1-12
F1 13 to SP1 in
D1 1-8 to SP1 out 1-8
"""


def built() -> SplicePlan:
    f1, d1 = FiberCable("F1", 24), FiberCable("D1", 12)
    f2, sp1 = FiberCable("F2", 24), Splitter("SP1", 8)
    plan = SplicePlan([f1, d1], [f2, sp1], name="SC-12 splice closure")
    plan.join(f1, 1, f2, 1, count=12)
    plan.join(f1, 13, sp1, sp1.input())
    plan.join(d1, 1, sp1, sp1.output(1), count=8)
    return plan


def test_parse_matches_the_plan_built_in_code():
    assert parse(TEXT) == built()
    assert describe(built()) == TEXT.strip()
    assert splice_diagram(parse(TEXT)).title


def test_options_read_back():
    text = """splice plan, trays of 6
a "Feeder 1", 48 fibers, 6 per tube
b SP2, splitter 2×32
b F2, 24 fibers
"Feeder 1" 1-2 to SP2 in 1-2
"Feeder 1" 3-10 to F2 3-10, mechanical
"Feeder 1" 11 to F2 11, tray 9"""
    plan = parse(text)
    assert plan.tray_capacity == 6 and plan.a[0].fibers_per_tube == 6
    assert [(s.tray, s.slot) for s in plan.splices][:4] == [(1, 1), (1, 2), (1, 3), (1, 4)]
    assert plan.splices[-1].tray == 9 and plan.splices[3].kind == "mechanical"
    assert describe(plan) == text
    assert parse(describe(plan)) == plan


def test_items_as_text():
    assert describe_item(FiberCable("F1", 24, 6), "a") == "a F1, 24 fibers, 6 per tube"
    assert describe_item(Splitter("S", 32, 2), "b") == "b S, splitter 2×32"


@pytest.mark.parametrize(
    ("line", "message", "caret"),
    [
        ("F2 13 to F1 14", "Write the A side first: F1 14 to F2 13", "F2 13"),
        ("F1 13 to F2 13", "F1 fiber 13 is spliced twice (line 7)", "F1 13"),
        ("D1 9 to SP1 out 1", "SP1 OUT 1 is spliced twice (line 8)", "SP1 out 1"),
        ("F1 14-30 to F2 14-30", "F1 has fibers 1–24", "14-30"),
        ("F1 16-14 to F2 14-16", "runs backwards", "16-14"),
        ("F1 14 to SP1", "Name SP1's ports", "SP1"),
        ("F1 14 to SP1 out 9", "SP1 has outputs 1–8, not 9", "9"),
        ("F1 14-15 to F2 14", "2 fibers on the A side meet 1", "F1 14-15 to F2 14"),
        ("F1 14 to F2 14, tray 1", "Tray 1 holds 12 splices", "tray 1"),
        ("F1 14 to F2 14, mechanicl", "Did you mean mechanical", "mechanicl"),
        ("F9 1 to F2 14", "No cable “F9”", "F9"),
        ("F1 to F2 14", "Give F1's fibers", ""),
        ("F1 14 F2 14", "“to”", "F1 14 F2 14"),
        ("a X, 12 fibers", "cables first", "a"),
        ("F1 14 to D1 9", "D1 is on the A side", "D1 9"),
    ],
)  # fmt: skip
def test_errors_point_at_the_words(line, message, caret):
    found = diagnose(TEXT + line)
    assert found, line
    text = str(found[0])
    assert message in text and found[0].line == 9
    if caret:
        body, marks = text.splitlines()[-2:]
        start = marks.index("^")
        assert body[start : start + len(caret)] == caret and marks.count("^") == len(caret)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("a F1, 24 fibrs\nb F2, 12 fibers", "not a fiber count"),
        ("a F1\nb F2, 12 fibers", "Give F1 its fiber count"),
        ("a F1, 24 fibers, 6 tubes\nb F2, 12 fibers", "not an option of a cable"),
        ("a F1, 24 fibers\nb SP, splitter 1×128", "2–64 outputs"),
        ("a F1, 24 fibers\nb F1, 12 fibers", "Two cables are named “F1”"),
        ("a F1, 24 fibers", "cables on both sides"),
        ("splice plan, trays of none\na F1, 2 fibers\nb F2, 2 fibers", "not a tray size"),
        ("a F1, 2 fibers\nb F2, 2 fibers\nsplice plan X", "first line only"),
        ("a F1, 2 fibers, 99 per tube\nb F2, 2 fibers", "more tubes or fibers per tube"),
    ],
)
def test_cable_lines(text, message):
    assert message in str(diagnose(text)[0])
    with pytest.raises(LineError):
        parse(text)


# --- networks of closures ---------------------------------------------------------------------
NETWORK = """
splice plan "SC-1"
a F1, 24 fibers
b F2, 24 fibers
F1 1-24 to F2 1-24
splice plan "SC-2", trays of 6
a F2, 24 fibers
b D1, 12 fibers
b D2, 12 fibers
F2 1-12 to D1 1-12
F2 13-24 to D2 1-12
"""


def test_network_reads_each_plan():
    plans = parse_network(NETWORK)
    assert [(p.name, p.tray_capacity, len(p.splices)) for p in plans] == [
        ("SC-1", 12, 24), ("SC-2", 6, 24)]  # fmt: skip


def test_network_of_one_is_the_plan():
    assert parse_network(TEXT) == [parse(TEXT)]


def test_network_round_trips():
    plans = parse_network(NETWORK)
    assert parse_network(describe_network(plans)) == plans


def test_network_names_unnamed_later_plans():
    one = parse("a F1, 12 fibers | b F2, 12 fibers | F1 1-12 to F2 1-12")
    text = describe_network([one, one])
    assert 'splice plan "Plan 2"' in text and len(parse_network(text)) == 2


def test_network_problems_count_lines_through_the_text():
    found = diagnose_network(NETWORK.replace("F2 13-24 to D2 1-12", "F2 13-24 to D2 1-13"))
    assert found[0].line == 10


def test_network_finds_a_fiber_spliced_twice_on_its_line():
    text = NETWORK.replace("F2 13-24 to D2 1-12", "F2 13-24 to D1 1-12")
    found = diagnose_network(text)
    assert found and found[0].line == 10


def test_empty_network():
    assert diagnose_network("")
