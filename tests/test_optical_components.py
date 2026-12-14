import pytest

from ictdesign.optical import components
from ictdesign.optical.components import ComponentError, grade, return_loss_grade, splitter


def test_grades_order_and_modes():
    single = [g.grade for g in components.grades("single")]
    assert single == ["B", "C", "D"]
    assert all(g.mean_db < g.max_db for g in components.grades())
    assert grade("b") is grade("B")
    with pytest.raises(ComponentError, match="not a defined attenuation grade"):
        grade("A")  # under study


def test_return_loss_grades():
    assert [return_loss_grade(g).min_db for g in "1234"] == [60, 45, 35, 26]
    assert return_loss_grade(1).unmated_min_db == 55
    assert return_loss_grade("2m").reflectance_db == -20
    with pytest.raises(ComponentError):
        return_loss_grade("5")


def test_splitter_limits_follow_g671():
    s = splitter(8)
    assert (s.min_il_db, s.max_il_db) == (8.1, 11.4)
    assert s.uniformity_db == pytest.approx(3.0)
    assert s.reflectance_db == -40 and s.directivity_db == 50
    # Every split's limits bracket the ideal even split.
    for s in components.splitters():
        assert s.min_il_db <= s.ideal_loss_db + 0.1 < s.max_il_db
    assert splitter(32, inputs=2).max_il_db == 18.9
    with pytest.raises(ComponentError, match="1x64"):
        splitter(64)


def test_combined_return_loss_adds_powers():
    assert components.combined_return_loss_db([40]) == pytest.approx(40)
    assert components.combined_return_loss_db([40, 40]) == pytest.approx(40 - 3.0103, abs=1e-3)
    with pytest.raises(ComponentError):
        components.combined_return_loss_db([])


def test_loss_allowances_have_distinct_names_and_one_source():
    from ictdesign.cabling import channels
    from ictdesign.optical import budget, interfaces

    assert components.loss_allowance("tia-568-3-max") == (0.75, 0.3)
    assert components.loss_allowance("planning") == (0.5, 0.1)
    assert (components.TIA_568_3_MAX_CONNECTION_DB, components.TIA_568_3_MAX_SPLICE_DB) == (
        0.75, 0.3)  # fmt: skip
    assert (components.PLANNING_CONNECTION_DB, components.PLANNING_SPLICE_DB) == (0.5, 0.1)
    # the old names stay, for one release, as aliases of the new ones
    assert (channels.CONNECTION_LOSS_DB, channels.SPLICE_LOSS_DB) == (0.75, 0.3)
    assert (interfaces.CONNECTION_LOSS_DB, interfaces.SPLICE_LOSS_DB) == (0.5, 0.1)
    with pytest.warns(DeprecationWarning, match="PLANNING_CONNECTION_DB"):
        assert (budget.CONNECTOR_LOSS, budget.SPLICE_LOSS) == (0.5, 0.1)
    with pytest.warns(DeprecationWarning, match="DEFAULT_MARGIN_DB"):
        assert budget.DEFAULT_MARGIN == budget.DEFAULT_MARGIN_DB == 3.0
    with pytest.raises(ComponentError, match="not a loss allowance"):
        components.loss_allowance("typical")


def test_pon_splitters_from_g671_clause_6_6():
    from ictdesign.optical.components import pon_splitter, pon_splitters

    # G.671 (11/2025) clause 6.6, 1x32: WR1 normal reach 13.3 to 17.5 dB; WR2 12.8 to 18.1 dB.
    s = pon_splitter(32)
    assert s.il_db(1310) == s.il_db(1577) == (13.3, 17.5)
    assert s.il_db(1650) == (12.8, 18.1)
    assert s.il_db(1577, reach="extended") == (13.6, 17.1)
    assert s.uniformity_db(1490) == 1.8 and s.pdl_max_db == 0.4
    assert (s.reflectance_db, s.directivity_db) == (-55, 55)
    assert pon_splitter(64, inputs=2).il_db(1490) == (15.2, 21.7)
    for p in pon_splitters():
        for reach in ("normal", "extended"):
            for wr in ("wr1", "wr2"):
                lo, hi = p.il[reach][wr]
                # every limit brackets the ideal even split
                assert lo < p.ideal_loss_db < hi, (p.slug, reach, wr)
    slugs = [p.slug for p in pon_splitters()]
    assert slugs and len(slugs) == len(set(slugs))  # every catalog splitter, each once


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda s: s.il_db(1400), "no PON splitter limits at 1400"),
        (lambda s: s.il_db(1490, reach="long"), "not a reach"),
    ],
)
def test_pon_splitter_errors(call, message):
    from ictdesign.optical.components import pon_splitter

    with pytest.raises(ComponentError, match=message):
        call(pon_splitter(8))
    with pytest.raises(ComponentError, match="no PON limits for a 1x128"):
        pon_splitter(128)
