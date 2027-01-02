"""One tray width through a run (the convention ``one-tray-width``, #969): changes at a change of
level, and trays left too narrow past a tee or a cross (``routing.tray_widths``)."""

import doctest
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.components import check_widths
from ictdesign.routing import tray_widths as module
from ictdesign.routing.tray_records import example, run
from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, tray_study
from ictdesign.routing.tray_widths import check_narrowed
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

CAT = TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))


def _hall(*trays) -> Layout:
    lay = Layout(Floor("Hall", rect(0, 0, 14000, 9000)))
    lay.pathways += trays
    return lay


def _study(*trays, cables: int = 400):
    lay = _hall(*trays)
    for name, x in (("MDA", 1000), ("A1", 11000)):
        cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
        lay.place(cabinet, x, 800, facing="south").facility_id = name
    return tray_study(lay, [CAT], [TrayRoute("Row", "MDA", "A1")], [Load("Cat 6A", "Row", cables)])


def _main(width_mm: float = 600, **kw) -> Pathway:
    return Pathway("Main", ((500, 1000), (6000, 1000)), width_mm, **kw)


def _on(width_mm: float = 300, y: float = 1000, **kw) -> Pathway:
    return Pathway("On", ((6000, y), (13000, y)), width_mm, **kw)


BRANCH = Pathway("Branch", ((6000, 1000), (6000, 8000)), 300)


def test_doctests():
    assert doctest.testmod(module).failed == 0


def test_a_change_of_width_at_a_change_of_level_is_a_warning():
    (p,) = check_widths(_hall(_main(elevation_mm=2600), _on(elevation_mm=3200)))
    assert (p.kind, p.warning, p.refs[1:]) == ("tray-reducer", True, ("Main", "On"))
    assert "from 600 to 300 mm where Main changes level to On" in p.message
    assert not check_widths(_hall(_main(elevation_mm=2600), _on(600, elevation_mm=3200)))
    # Up from the middle of a tray is a vertical tee, where the width may change
    up = Pathway("Up", ((3000, 1000), (3000, 6000)), 300, elevation_mm=3200)
    assert not check_widths(_hall(_main(elevation_mm=2600), up))


def test_a_tray_too_narrow_past_a_tee_is_a_warning():
    """400 cables fill 300 mm to 60.8 % and the 50 % limit is passed; 600 mm holds them at half."""
    study = _study(_main(), _on(), BRANCH)
    assert not check_widths(study.layout)  # a tee may change the width
    (p,) = check_narrowed(study)
    assert (p.kind, p.warning, p.refs) == ("tray-narrowed", True, ("On", "Main"))
    assert "60.8 % full against a limit of 50 %" in p.message
    assert p.message.endswith("at 600 mm it would be about 30.4 %.")


def test_what_it_would_be_is_what_the_wider_tray_has():
    fills = {f.pathway: f.fill_pct for f in _study(_main(), _on(600), BRANCH).fills()}
    assert fills["On"] == pytest.approx(30.4, abs=0.05)


@pytest.mark.parametrize(
    "trays",
    [
        (_main(), _on(600), BRANCH),  # one width
        (_main(300), _on(300), BRANCH),  # over, but no wider before
    ],
)
def test_a_tray_as_wide_as_the_one_before_it_is_not(trays):
    assert not check_narrowed(_study(*trays))


def test_a_narrow_tray_with_room_for_its_cables_is_not():
    assert not check_narrowed(_study(_main(), _on(), BRANCH, cables=200))


def test_a_narrow_branch_to_the_side_is_a_run_of_its_own():
    """The example's rows branch off at a tee and a cross; only what goes straight on counts."""
    turn = Pathway("Main", ((500, 1000), (6000, 1000)), 600)
    side = Pathway("On", ((6000, 1000), (6000, 8000)), 300)
    assert not module._goes_on(turn, side)
    assert module._goes_on(turn, _on()) and module._goes_on(_on(), turn)


def test_one_side_kept_straight_still_goes_on():
    assert module._goes_on(_main(), _on(y=1150))  # 150 mm is half of what it narrows
    assert not module._goes_on(_main(), _on(y=1160))


def test_still_over_at_the_wider_width_is_said():
    (p,) = check_narrowed(_study(_main(), _on(), BRANCH, cables=900))
    assert p.message.endswith("still over.")


def test_a_tray_study_lists_it_with_its_problems():
    """Row B of the example, which goes straight on from the MDA's feed, made 150 mm wide."""
    records = example()
    assert not any("narrows from" in p for p in run(records).problems)
    trays = tuple(replace(t, product="", width_mm=150) if t.name == "Row B" else t
                  for t in records.trays)  # fmt: skip
    (found,) = (
        p for p in run(replace(records, trays=trays, coils=())).problems if "narrows from" in p
    )
    assert found.startswith("Row B narrows from 609.6 to 150 mm where it goes on from MDA feed")


def test_every_tray_tier_is_looked_at_on_its_own():
    """Both trays have a second tray over them, and only the narrow one's is overfull."""
    study = _study(_main(upper=((600, 100),)), _on(600, upper=((300, 100),)), BRANCH)
    study = study.add_tier("Row").move("Cat 6A", 400, route="Row", to_tier=2)
    (p,) = check_narrowed(study)
    assert p.message.startswith("On, tray tier 2 narrows from 600 to 300 mm")
