"""Where an owner lets structures stand: ``underlay.placement``, the review's
``ductbank: placement`` test and ``follow(placement=...)``."""

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from ictdesign import provisions
from ictdesign.audit import checklist
from ictdesign.pathways import structures
from ictdesign.pathways.structures import Structure
from ictdesign.underlay import calibrate, linework, synth
from ictdesign.underlay.ductbank import read_ductbank
from ictdesign.underlay.features import read_civil
from ictdesign.underlay.follow import FollowError, follow
from ictdesign.underlay.placement import PlacementError, placement, placements, rated_type
from ictdesign.underlay.review import ReviewError, parse_test, review, revise

START, END = (20_000.0, 106_000.0), (194_000.0, 160_000.0)
MH = Structure("MH-1", 0, 0, "mh-4x6x7-h20")
HH = Structure("HH-1", 0, 0, "handhole-30x48x36-t22")


def _owner(slug: str):
    doc = provisions.dumps(checklist("osp-ductbank"))
    return provisions.loads(doc.replace("placement behind-curb", f"placement {slug}"))


@pytest.fixture(scope="module")
def sheet():
    s = synth(4)  # MH-4 planted in the roadway
    cal = calibrate.from_scale(calibrate.read_scale(linework.read_words(s.pdf)),
                               s.to_page((0, 0)), (0, 0))  # fmt: skip
    civil = read_civil(s.pdf, cal)
    return s, civil, read_ductbank(civil).site


@pytest.mark.parametrize(
    ("slug", "mh", "hh"),
    [("behind-curb", False, False), ("vaults-in-roadway", True, False),
     ("rated-in-roadway", True, False)],
)  # fmt: skip
def test_who_may_stand_in_the_roadway(slug, mh, hh):
    p = placement(slug)
    assert p.allows(MH, in_roadway=True)[0] is mh
    assert p.allows(HH, in_roadway=True)[0] is hh  # Tier 22 is not a roadway rating
    assert p.allows(HH, in_roadway=False)[0]


def test_every_placement_needs_at_least_the_roadway_setting_rating():
    road = structures.rating(structures.setting("roadway").min_rating).rank
    for p in placements():
        assert structures.rating(p.roadway_rating).rank >= road
        assert set(p.roadway_kinds) <= set(structures.BELOW_GRADE)
        assert p.source


def test_a_rated_type_is_the_smallest_that_holds_as_much():
    assert rated_type(HH, placement("behind-curb")) is None
    t = rated_type(HH, placement("vaults-in-roadway"))
    old = HH.structure_type
    assert t.kind == "maintenance-hole" and t.rating == "h20"
    assert t.inside_length_mm >= old.inside_length_mm and t.inside_depth_mm >= old.inside_depth_mm
    assert rated_type(MH, placement("vaults-in-roadway")).slug == "mh-4x6x7-h20"


def test_unknown_placements_are_refused():
    with pytest.raises(PlacementError, match="behind-curb"):
        placement("in-the-river")
    with pytest.raises(ReviewError, match="Unknown placement"):
        parse_test("ductbank: placement in-the-river")
    with pytest.raises(ReviewError):
        parse_test("ductbank: routed extra")
    assert parse_test("ductbank: placement rated-in-roadway").arg == "rated-in-roadway"
    assert provisions.resolves("ductbank: placement vaults-in-roadway")


def test_the_owner_placement_decides_the_roadway_finding(sheet):
    _, civil, site = sheet
    out = review(site, _owner("behind-curb"), civil=civil)
    road = [f for f in out.findings if f.point == "ductbank/roadway" and f.outcome == "missed"]
    assert [f.refs for f in road] == [("MH-4",)]
    city = review(site, _owner("vaults-in-roadway"), civil=civil)
    assert not [f for f in city.issues if f.point == "ductbank/roadway"]


def test_out_of_roadway_reads_as_behind_the_curb(sheet):
    _, civil, site = sheet
    doc = provisions.dumps(checklist("osp-ductbank"))
    old = provisions.loads(doc.replace("placement behind-curb", "out_of_roadway"))
    a = review(site, old, civil=civil)
    b = review(site, _owner("behind-curb"), civil=civil)
    assert [(f.outcome, f.message) for f in a.findings if f.point == "ductbank/roadway"] == [
        (f.outcome, f.message) for f in b.findings if f.point == "ductbank/roadway"
    ]


def test_revise_swaps_in_a_rated_vault_where_the_owner_allows_one(sheet):
    _, civil, site = sheet
    import copy

    hh_site = copy.deepcopy(site)
    i = next(i for i, s in enumerate(hh_site.structures) if s.tag == "MH-4")
    old = hh_site.structures[i]
    hh_site.structures[i] = Structure("MH-4", old.x_mm, old.y_mm, "handhole-30x48x36-t22")
    city = review(hh_site, _owner("vaults-in-roadway"), civil=civil)
    fixed = revise(city)
    change = next(c for c in fixed.changes if c.refs == ("MH-4",))
    assert "rated for the roadway" in change.message
    mh4 = next(s for s in fixed.site.structures if s.tag == "MH-4")
    assert mh4.point == hh_site.structures[i].point  # not moved
    assert mh4.setting == "roadway" and mh4.structure_type.rating == "h20"
    # Behind the curb only: moved out instead.
    moved = revise(review(hh_site, _owner("behind-curb"), civil=civil))
    assert "Moved MH-4" in next(c for c in moved.changes if c.refs == ("MH-4",)).message


def test_follow_under_the_street_by_placement(sheet):
    _, civil, _ = sheet
    kw = {"side": "road", "offset_mm": 3000, "structure": "handhole-30x48x36-t22"}
    strict = follow(civil, START, END, **kw)
    assert {p.kind for p in strict.problems} >= {"roadway"}
    city = follow(civil, START, END, placement="vaults-in-roadway", **kw)
    assert "roadway" not in {p.kind for p in city.problems}
    assert all(civil.in_roadway(s.point) for s in city.site.structures)
    assert {s.type for s in city.site.structures} == {"mh-3x5x4-h20"}
    assert {s.setting for s in city.site.structures} == {"roadway"}
    assert not structures.check(city.site)  # each cover holds its setting's load
    with pytest.raises(FollowError, match="Unknown placement"):
        follow(civil, START, END, placement="anywhere")
