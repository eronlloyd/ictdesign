import pytest

from ictdesign.cabling.connections import Cable, Termination
from ictdesign.cabling.patching import (
    CrossConnect,
    describe,
    describe_cable,
    describe_end,
    diagnose,
    parse,
)
from ictdesign.draw import Polyline
from ictdesign.lines import LineError

RACKS = """
cross-connect "Row A"
rack A, generic-wall-cabinet-12u
U11 FP-A1, fiber-enclosure-1u
U9 FP-A2, fiber-enclosure-1u
U5 PP-A1, patch-panel-24-1u
rack B, generic-wall-cabinet-12u
U11 FP-B1, fiber-enclosure-1u
U5 PP-B1, patch-panel-24-1u
"""
CABLES = """
FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
FP-A1 3 + 4 to FP-A2 3-4, cord 2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
FP-A1 rear MPO 1 to FP-B1 rear MPO 1, MPO12PF-MPO12PF-OM4-15M-B, status planned
PP-A1 2 to PP-B1 2, cat6a, 5 m, label "Uplink"
FP-A2 5-6 to FP-B1 5-6, 2 × LC/UPC → 2 × LC/UPC, OM4 + 2 × 16 AWG Cu, 30 m
"""


def first(extra: str) -> str:
    found = diagnose(RACKS + extra)
    assert found, extra
    return str(found[0])


def test_parse_builds_the_plant():
    xc = parse(RACKS + CABLES)
    assert isinstance(xc, CrossConnect) and xc.name == "Row A"
    assert [r.name for r in xc.racks] == ["A", "B"]
    cables = xc.plant.cables
    assert len(cables) == 5 and xc.plant.problems() == []
    assert cables[1].b_terminations == (Termination("FP-A2", "front", "3"),
                                        Termination("FP-A2", "front", "4"))  # fmt: skip
    assert cables[2].status == "planned" and cables[2].a_terminations[0].side == "rear"
    assert (cables[3].type, cables[3].length, cables[3].label) == ("cat6a", 5.0, "Uplink")
    assert cables[4].assembly.power[0].text == "2 × 16 AWG Cu"  # a hybrid cable


def test_unit_fiber_is_deprecated():
    old = CABLES.replace("5-6, 2 × LC/UPC", "5-6, unit fiber, 2 × LC/UPC")
    with pytest.warns(DeprecationWarning, match="unit fiber"):
        xc = parse(RACKS + old)
    assert xc.plant.cables == parse(RACKS + CABLES).plant.cables


def test_describe_reads_back():
    xc = parse(RACKS + CABLES)
    text = describe(xc)
    assert "FP-A1 3-4 to FP-A2 3-4, 2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B" in text
    assert 'cross-connect "Row A"' in text.splitlines()[0]
    again = parse(text)
    assert describe(again) == text
    assert again.plant.cables == xc.plant.cables


def test_ends_and_cables_as_text():
    a = (Termination("FP 1", "front", "1"), Termination("FP 1", "front", "2"),
         Termination("FP 1", "front", "5"))  # fmt: skip
    assert describe_end(a) == '"FP 1" 1-2 + 5'
    with pytest.raises(ValueError):
        describe_end((Termination("A", "front", "1"), Termination("B", "front", "1")))
    cable = Cable((Termination("A", "front", "1"),), (Termination("B", "front", "1"),),
                  type="cat6", status="decommissioning")  # fmt: skip
    assert describe_cable(cable) == "A 1 to B 1, cat6, status decommissioning"


def test_the_drawing_routes_the_cables():
    d = parse(RACKS + CABLES).drawing()
    runs = [it for it in d.items if isinstance(it, Polyline) and it.meta.kind == "cable"]
    assert len(runs) == 7 and d.title == "Row A"
    assert "FP-A1 rear MPO 1" in d.desc  # the rear trunk is not on the front face


@pytest.mark.parametrize(
    ("line", "message", "caret"),
    [
        ("FP-A9 1 to FP-A2 1, lc-lc-duplex-om4-2m", "No device “FP-A9”", "FP-A9"),
        ("FP-A1 60 to FP-A2 1, lc-lc-duplex-om4-2m", "Its front ports are 1–48.", "60"),
        ("FP-A1 rear MPO 9 to FP-B1 rear MPO 1, MPO12PF-MPO12PF-OM4-15M-B", "Did you mean MPO 4",
         "MPO 9"),
        ("FP-A1 4-3 to FP-A2 3-4, lc-lc-duplex-om4-2m", "runs backwards", "4-3"),
        ("FP-A1 1-2 FP-A2 1-2, lc-lc-duplex-om4-2m", "“to”", "FP-A1 1-2 FP-A2 1-2"),
        ("FP-A1 1-2 to FP-A2 1-2", "Say what the cable is", ""),
        ("FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m, status planed", "Did you mean planned",
         "planed"),
        ("PP-A1 1 to PP-B1 1, cat6a, 5 parsecs", "not a length or a label", "5 parsecs"),
        ("FP-A1 1-2 to FP-A2 1-2, 2 × LC/APC → 2 × LC/UPC, OM4, 2 m", "APC is for single-mode",
         "2 × LC/APC"),
        ("FP-A1 1 to FP-A2 1, lc-lc-duplex-om4-2m", "has 2 plugs on end A", "FP-A1 1"),
        ("FP-A1 1-2 to PP-A1 1-2, lc-lc-duplex-om4-2m", "does not fit PP-A1 front 1",
         "PP-A1 1-2"),
        ("FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m | FP-A1 2-3 to FP-B1 2-3, "
         "lc-lc-duplex-om4-2m", "FP-A1 front 2 is cabled twice (line 9)", "FP-A1 2-3"),
        ("PP-A1 1 to PP-B1 1, cat6a | rack C, generic-wall-cabinet-12u", "racks first", "rack"),
    ],
)  # fmt: skip
def test_errors_point_at_the_words(line, message, caret):
    text = first(line)
    assert message in text
    if caret:
        body, marks = text.splitlines()[-2:]
        start = marks.index("^")
        assert body[start : start + len(caret)] == caret and marks.count("^") == len(caret)


def test_errors_in_the_racks_keep_their_line_numbers():
    found = diagnose(RACKS.replace("U9 FP-A2", "U11 FP-A2"))
    assert found[0].line == 4 and "overlaps" in found[0].message
    found = diagnose(RACKS.replace("FP-B1, fiber", "FP-A1, fiber"))
    assert found[0].line == 7 and "Two devices are named “FP-A1” (line 3)" in found[0].message
    assert "needs its racks" in str(diagnose("FP-A1 1 to FP-A2 1, cat6a")[0])
    assert "under its rack" in str(diagnose("U4 server-1u")[0])
    with pytest.raises(LineError):
        parse(RACKS + "FP-A1 1 to FP-A2 1, lc-lc-duplex-om4-2m")


# --- as a TRACE record, and its detail sheets ----------------------------------------------------

DETAILED = """cross-connect "TR-2"
rack A, generic-wall-cabinet-12u
U10 FP-A1, fiber-enclosure-1u
U8 FP-A2, fiber-enclosure-1u
U6 SW-1, switch-48-1u
rack B, generic-wall-cabinet-12u
U10 FP-B1, fiber-enclosure-1u
U8 FP-B2, fiber-enclosure-1u
FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
FP-A1 3-4 to FP-B1 1-2, 2LCU-2LCU-OM4-3M-B, status planned
FP-A1 rear MPO 1 to FP-B1 rear MPO 1, MPO12PF-MPO12PF-OM4-15M-B
SW-1 1 to FP-A2 3, cat6a, 2 m"""


def test_trace_record_carries_racks_and_connections():
    xc = parse(DETAILED)
    doc = xc.trace()
    assert doc.title == "TR-2"
    assert [(r.id, r.rack_type) for r in doc.racks] == [
        ("A", "generic-wall-cabinet-12u"), ("B", "generic-wall-cabinet-12u")]  # fmt: skip
    assert doc.connections[2].a == ("FP-A1 rear MPO 1",)
    assert doc.connections[1].status == "planned"
    assert doc.connections[3].a == ("SW-1 front 1",)  # interfaces become front ports (E-7)
    assert doc.connections[3].type == "cat6a" and doc.connections[3].length_m == 2.0
    assert "switch-48-1u" in doc.device_types  # the record's own, with front ports
    assert len(doc.plant().cables) == len(xc.plant.cables)


def test_trace_record_round_trips_as_json():
    from ictdesign.cabling import trace

    doc = parse(DETAILED).trace()
    assert trace.loads(trace.dumps(doc)).connections == doc.connections


def test_trace_identifiers_fall_back_for_racks_not_named_by_tia_606():
    doc = parse(DETAILED).trace()
    assert doc.identifier("FP-A1 front 1") == "FP-A1 1"
    assert any(p.kind == "ID-3" for p in doc.problems())


def test_details_cover_cabled_panels_only():
    titles = [(t, d.desc) for t, d in parse(DETAILED).details()]
    assert titles == [
        ("Ports of FP-A1", "48 ports, 12 cabled."),
        ("Ports of FP-A2", "48 ports, 3 cabled."),
        ("Ports of FP-B1", "48 ports, 12 cabled."),
    ]  # FP-B2 has no cable; SW-1 is equipment


def test_details_of_a_cross_connect_with_no_panels():
    xc = parse("rack A, generic-4-post-42u | U40 SW-1, switch-48-1u | U38 SW-2, switch-48-1u"
               " | SW-1 1 to SW-2 1, cat6a, 2 m")  # fmt: skip
    assert xc.details() == []
