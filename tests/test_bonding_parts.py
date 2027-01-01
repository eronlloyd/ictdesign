"""What a room's bonding is made of (#519 phase 6)."""

from ictdesign.parts.assembly import explode
from ictdesign.spaces.bonding import Bond, Busbar
from ictdesign.spaces.bonding_parts import bom, check, lug_positions, lugs_on, occurrences
from ictdesign.spaces.floor import Floor, Grid, Layout, rect
from ictdesign.spaces.raised_floor import RaisedFloor
from ictdesign.spaces.raised_floor_bonding import bonding_grid


def _room(*bonding):
    lay = Layout(Floor("TR 1", rect(0, 0, 6000, 4000)))
    lay.bonding += bonding
    return lay


def _count(lay, grid=None):
    return {row[2].removeprefix("generic:"): row[0] for row in bom(lay, grid)}


def test_each_bond_ends_in_what_its_target_takes():
    lay = _room(
        Busbar("PBB", 0, 0, role="PBB"),
        Bond("T", "tbb", "PBB", "TBB-1", rise_m=1),
        Bond("S", "steel", "PBB", "Column", rise_m=1),
        Bond("P", "pathway", "PBB", "Runway", rise_m=1),
        Bond("C", "tbc", "PBB", "Service", size="3/0 AWG", rise_m=10),
    )
    n = _count(lay)
    # four lugs on the bar and one at the service; the others end in a tap and two clamps
    assert n["bonding-lug-two-hole"] == 5 and n["bonding-bolt-set"] == 10
    assert n["bonding-tap"] == n["bonding-clamp-steel"] == n["bonding-clamp-pathway"] == 1
    assert n["bonding-conductor-3-0-awg"] == 10 and n["bonding-conductor-6-awg"] == 3
    assert n["bonding-busbar-pbb-600"] == 1


def test_a_bond_between_two_busbars_takes_a_lug_on_each():
    a, b = Busbar("PBB", 0, 0, role="PBB"), Busbar("SBB", 3000, 0)
    lay = _room(a, b, Bond("B", "bbc", "PBB", "SBB", size="1/0 AWG"))
    assert (lugs_on(lay, a), lugs_on(lay, b)) == (1, 1)
    assert _count(lay)["bonding-conductor-1-0-awg"] == 3


def test_a_busbar_can_be_full():
    bar = Busbar("SBB", 0, 0, length_mm=80)
    bonds = [Bond(f"R{i}", "panel", "SBB", f"Panel {i}", rise_m=1) for i in range(3)]
    assert lug_positions(bar) == 2
    assert [p.kind for p in check(_room(bar, *bonds[:2]))] == []
    (p,) = check(_room(bar, *bonds))
    assert (p.kind, p.severity) == ("full", "error") and "3 lugs and has room for 2" in p.message


def test_a_bond_with_no_length_or_size_is_reported_and_still_counts_its_ends():
    lay = _room(Busbar("SBB", 0, 0), Bond("E", "equipment", "SBB", "Cabinet"))
    assert [(p.kind, p.severity) for p in check(lay)] == [
        ("length", "warning"),
        ("size", "warning"),
    ]
    assert _count(lay)["bonding-lug-two-hole"] == 2
    lay.bonding[1].rise_m = 2
    assert _count(lay)["bonding-conductor"] == 2


def test_the_grid_under_a_raised_floor_joins_the_bill():
    lay = _room(Busbar("SBB", 0, 0))
    floor = RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600), height_mm=600)
    grid = bonding_grid(floor)
    # a tie from the busbar to the grid, and a panel bonded to the grid and not to the busbar
    lay.bonding += [
        Bond("TIE", "grid", "SBB", points=((1000, 0),)),
        Bond("PNL", "panel", "TIE", "Panel", rise_m=1),
    ]
    n = _count(lay, grid)
    assert n["bonding-clamp-pedestal"] == len(grid.clamps)
    assert n["bonding-tap"] == 2 and n["bonding-lug-two-hole"] == 2
    assert lugs_on(lay, lay.bonding[0]) == 1


def test_keys_follow_the_layout_and_stay_unique():
    lay = _room(Busbar("SBB", 0, 0), *(Bond("X", "panel", "SBB", "P", rise_m=1),) * 2)
    made = occurrences(lay)
    assert made[0].key == "busbar:SBB" and made[1].key == "bond:X"
    every = [o.key for top in made for o in explode(top)]
    assert len(set(every)) == len(every)
