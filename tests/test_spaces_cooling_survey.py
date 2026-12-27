"""Coolant and air for a rack (spaces.cooling) and the hall survey (spaces.survey)."""

import pytest

from ictdesign.spaces import cooling, survey
from ictdesign.spaces.cooling import CoolingError, Fluid
from ictdesign.spaces.survey import SurveyError, SurveyRack

RACK = SurveyRack(kw=120, weight_kg=1400, height_mm=2300, width_mm=600, depth_mm=1100,
                  liquid_fraction=0.85)  # fmt: skip
READY = {"door-width": 1200, "door-height": 2400, "path-load": 2000, "floor-load": 2200,
         "feed-a": 120, "feed-b": 120, "lockout": True, "coolant-flow": 150,
         "leak-detection": True, "air-cooling": 18, "intake": 27, "front-clear": 1200,
         "tray-headroom": 304.8, "tray-room": True, "bonding": True}  # fmt: skip


def test_water_flow_by_hand():
    # 1 kW at 10 °C: 1 / (997 × 4.18 × 10) m³/s = 0.02400 L/s = 1.44 L/min.
    assert cooling.flow_lpm(1, 10) == 1.4
    assert cooling.flow_lpm(1000, 10) == pytest.approx(1439.7, abs=0.1)
    assert cooling.flow_lpm(100, 5) == pytest.approx(2 * cooling.flow_lpm(100, 10), abs=0.2)
    assert cooling.flow_lpm(0, 10) == 0


def test_airflow_by_hand():
    # 1 kW at 10 °C: 1 / (1.2 × 1.006 × 10) m³/s = 298 m³/h.
    assert cooling.airflow_m3_per_h(1, 10) == 298


def test_a_coolant_that_holds_less_heat_needs_more_flow():
    thin = Fluid("mix", "Mix", 997, 2.09)
    assert cooling.flow_lpm(100, 10, thin) == pytest.approx(2 * cooling.flow_lpm(100, 10), abs=0.2)


def test_split_ends():
    dry, wet = cooling.split(15, 0), cooling.split(120, 1)
    assert (dry.liquid_kw, dry.flow_lpm, dry.room_air_enough) == (0, 0, True)
    assert (wet.air_kw, wet.airflow_m3_per_h, wet.room_air_enough) == (0, 0, True)
    assert not cooling.split(15.1, 0).room_air_enough


def test_cooling_errors():
    for call in (lambda: cooling.flow_lpm(-1, 10), lambda: cooling.flow_lpm(1, 0),
                 lambda: cooling.split(1, 1.1), lambda: cooling.fluid("oil")):  # fmt: skip
        with pytest.raises(CoolingError):
            call()


def test_a_ready_hall_has_no_problems():
    assert set(READY) == {q.slug for q in survey.survey(RACK)}
    assert survey.check(RACK, READY) == []


def test_limits_by_hand():
    limits = {q.slug: q.low for q in survey.survey(RACK)}
    assert limits["floor-load"] == 2121  # 1400 kg over 0.66 m²
    assert limits["tray-headroom"] == 304.8
    assert limits["air-cooling"] == 18


@pytest.mark.parametrize("slug", READY)
def test_each_answer_can_fail_alone(slug):
    value = READY[slug]
    worse = False if value is True else 40 if slug == "intake" else 1
    [p] = survey.check(RACK, READY | {slug: worse})
    assert (p.kind, p.refs) == ("short", (slug,))
    [p] = survey.check(RACK, {k: v for k, v in READY.items() if k != slug})
    assert (p.kind, p.refs) == ("unanswered", (slug,))


def test_the_intake_has_a_floor_too():
    assert survey.check(RACK, READY | {"intake": 17.9})[0].severity == "warning"


def test_an_air_cooled_rack_is_not_asked_about_coolant():
    dry = SurveyRack(kw=10, weight_kg=900, height_mm=2000, width_mm=600, depth_mm=1070)
    slugs = {q.slug for q in survey.survey(dry)}
    assert not slugs & {"coolant-flow", "leak-detection"}
    with pytest.raises(SurveyError, match="No question"):
        survey.check(dry, {"coolant-flow": 1})


def test_survey_errors():
    with pytest.raises(SurveyError, match="above 0"):
        SurveyRack(0, 1, 1, 1, 1)
    with pytest.raises(SurveyError, match="takes a number"):
        survey.check(RACK, {"feed-a": True})
    with pytest.raises(SurveyError, match="takes yes or no"):
        survey.check(RACK, {"lockout": 1})
