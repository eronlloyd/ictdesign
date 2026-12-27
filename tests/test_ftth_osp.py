"""A generated FTTH design carried over to the site model (#768)."""

import pytest

from ictdesign.network.pon.ftth import design
from ictdesign.network.pon.ftth_osp import to_site_pon
from ictdesign.network.pon.osp import budgets, check, ladder, runs


@pytest.fixture(scope="module")
def carried():
    from ictdesign.spaces.streets import neighborhood

    d = design(neighborhood(parcels=40, seed=3))
    site, pon = to_site_pon(d)
    return d, site, pon


def test_the_plant_is_built_and_checks_clean(carried):
    d, site, pon = carried
    assert check(site, pon) == [] and site.check() == []
    assert {s.name for s in site.spaces} == {h.name for h in d.fdhs}
    tags = {s.tag for s in site.structures}
    assert {f.name for f in d.fats} <= tags
    assert {c.tag for c in site.closures} >= {sc.name for sc in d.splice_cases}
    assert d.site.pathways == [] and len(site.pathways) > 0  # the design's site is untouched


def test_every_part_of_the_pon_carries_over(carried):
    d, _, pon = carried
    assert len(pon.olts) == d.olts and len(pon.onts) == len(d.onts)
    sp = {s.name: s for s in pon.splitters}
    for s in d.splitters:
        mine = sp[s.name.replace("/", "-")]
        assert (mine.at, mine.feed, mine.attenuator_db) == (s.fdh, s.olt_port, s.attenuator_db)
    fats = {f.name: f for f in d.fats}
    o = d.onts[0]
    mine = next(x for x in pon.onts if x.name == o.name)
    assert mine.at == fats[o.fat].name and mine.drop_m == o.drop_m
    assert mine.feed == f"{o.splitter.replace('/', '-')}/{o.output}"


def test_the_site_budgets_match_the_design(carried):
    d, site, pon = carried
    mine, theirs = budgets(site, pon), d.budgets()
    assert set(mine) == {o.name for o in d.onts}
    worst = max(abs(mine[n].max_loss_db - theirs[n].max_loss_db) for n in mine)
    assert worst < 0.05
    # F1 passes places on its way, so its slack is coiled there and counts; F2 has none
    # between its ends, so its slack waits at the hub and the run counts only its route
    from ictdesign.cabling.osp import length_m, marks

    feeder = next(r for r in runs(site, pon) if r.name == pon.splitters[0].name)
    f1 = next(c for c in d.cables if c.level == "F1")
    f2 = next(p for p in site.cables if p.name.startswith("F2"))
    ms = marks(site, f2)
    assert len(ms) == 2 and length_m(site, f2) > ms[-1].arrive_m
    assert feeder.length_m == pytest.approx(f1.length_m + ms[-1].arrive_m, abs=0.2)


def test_the_ladder_counts_the_attenuator(carried):
    _, site, pon = carried
    o = pon.onts[0]
    steps = ladder(site, pon, o.name)
    pad = [e for e in steps if e.kind == "attenuator"]
    assert [e.loss_db for e in pad] == [1.0]
    b = budgets(site, pon)[o.name]
    assert steps[-1].total_db == pytest.approx(b.downstream.max_loss_db)


@pytest.fixture(scope="module")
def aerial():
    from ictdesign.pathways.pole_lines import pole_lines
    from ictdesign.spaces.streets import neighborhood

    d = design(pole_lines(neighborhood(parcels=40, seed=3)), guide="aerial")
    site, pon = to_site_pon(d)
    return d, site, pon


def test_a_design_on_pole_lines_is_lashed_to_its_spans(aerial):
    from ictdesign.pathways import aerial as spans_check
    from ictdesign.pathways import pole_loading

    d, site, pon = aerial
    assert check(site, pon) == [] and site.check() == []
    assert spans_check.check(site) == [] and pole_loading.check(site) == []
    poles = {p.tag for p in site.poles}
    kinds = {w.name: getattr(w, "kind", "") for w in site.pathways}
    risers = [w for w in site.pathways if kinds[w.name] != "aerial"]
    assert [(w.a, w.b in poles) for w in risers] == [("CO", True)]  # the CO's lead to the line
    for p in site.cables:
        assert all(kinds[n] == "aerial" for n in p.path if n != risers[0].name)
        assert all(s.kind == "snowshoe" and s.at in poles for s in p.slack)
    # hubs, FATs and splice cases stand on poles; each lashed span carries what it bears
    assert {s.at for s in pon.splitters} | {o.at for o in pon.onts} <= poles
    assert {c.at for c in site.closures} <= poles
    assert {sc.name for sc in d.splice_cases} <= {c.tag for c in site.closures}
    carried = {c.label for w in site.pathways for c in getattr(w, "cables", ())}
    assert carried == {c.name for c in d.cables if c.level != "drop"}


def test_a_design_on_pole_lines_keeps_its_budgets(aerial):
    d, site, pon = aerial
    mine, theirs = budgets(site, pon), d.budgets()
    assert set(mine) == {o.name for o in d.onts}
    assert max(abs(mine[n].max_loss_db - theirs[n].max_loss_db) for n in mine) < 0.05
    by_name = {c.name: c for c in d.cables}
    for s in pon.splitters:  # each feeder runs all of F1 to the splice case, then F2
        run = next(r for r in runs(site, pon) if r.name == s.name)
        f1, f2 = (by_name[n] for n in s.cables)
        assert run.length_m <= f1.length_m + f2.length_m
        assert run.length_m > 0.9 * (f1.length_m + f2.length_m)
