"""The meet-me room space kind (#624, T4)."""

from ictdesign.spaces.floor import SERVED_BY, SPACE_KINDS, Floor, Layout, Space, rect


def test_a_meet_me_room_is_a_space_kind():
    assert SPACE_KINDS["meet-me-room"][:2] == ("MMR", "Meet-me room")
    mmr = Space("meet-me-room", "MMR-1", rect(0, 0, 6000, 4000))
    assert mmr.abbreviation == "MMR" and mmr.area_m2 == 24.0


def test_the_entrance_room_feeds_the_meet_me_room_which_feeds_the_mda():
    assert SERVED_BY["meet-me-room"] == ("entrance-room",)
    assert "meet-me-room" in SERVED_BY["mda"] and "meet-me-room" in SERVED_BY["equipment-room"]
    floor = Floor("Level 1", rect(0, 0, 30000, 20000))
    er = Space("entrance-room", "ER-1", rect(0, 0, 4000, 4000))
    mmr = Space("meet-me-room", "MMR-1", rect(4000, 0, 6000, 4000), served_by=er)
    mda = Space("mda", "MDA", rect(10000, 0, 6000, 4000), served_by=mmr)
    assert Layout(floor, [er, mmr, mda]).check() == []


def test_a_meet_me_room_is_not_fed_from_a_tr():
    floor = Floor("Level 1", rect(0, 0, 30000, 20000))
    tr = Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000))
    mmr = Space("meet-me-room", "MMR-1", rect(4000, 0, 6000, 4000), served_by=tr)
    messages = [p.message for p in Layout(floor, [tr, mmr]).check()]
    assert any("MMR-1 (MMR) is cabled from TR-1" in m for m in messages)
