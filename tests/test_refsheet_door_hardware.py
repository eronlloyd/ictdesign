import doctest

from ictdesign.refsheets import door_hardware, sheet
from ictdesign.refsheets.door_hardware import PLAN, function_rows, function_table, hand_panel
from ictdesign.security.doors import HANDINGS, lock_functions


def test_module_doctests():
    assert doctest.testmod(door_hardware).failed == 0


def test_every_hand_is_drawn_from_the_swing_model():
    assert set(PLAN) == set(HANDINGS)
    for hand in HANDINGS:
        texts = [s.text for s in hand_panel(hand, 0, 0) if type(s).__name__ == "Text"]
        assert texts[0] == hand
        assert ("left" if hand.startswith("L") else "right") in texts[-1]
        assert ("toward" if hand.endswith("R") and len(hand) == 3 else "away") in texts[-1]


def test_every_lock_function_is_listed_with_its_standard():
    rows = function_rows()
    assert len(rows) == len(lock_functions())
    assert all(r[3].startswith("ANSI/BHMA A156.") for r in rows)
    table = function_table()
    assert [r["free_egress"] for r in table.rows] == [
        f.inside_free for f in lock_functions().values()
    ]


def test_the_sheet_names_the_functions_without_free_egress():
    s = sheet("door-hardware-at-a-glance")
    assert "Deadbolt, key both sides" in s.notes[0]
    assert s.category == "Physical security and A/V"
    assert all(not s.check(f) for f in s.formats)
