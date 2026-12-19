import doctest
import math

import pytest

from ictdesign.security import analysis
from ictdesign.security.analysis import (
    Element,
    Response,
    interruption,
    most_vulnerable,
    path_sheet,
)
from ictdesign.security.doors import DoorError


def test_module_doctests():
    assert doctest.testmod(analysis).failed == 0


def _phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def test_one_element_by_hand():
    # detected at the start of a 300 s delay (sd 90), response 200 s (sd 60)
    path = [Element("Door", "Door", detect_probability=0.8, delay_s=300, at="B")]
    r = interruption(path, Response(200, sd_s=60, communicate_probability=0.9))
    want = 0.8 * 0.9 * _phi(100 / math.hypot(90, 60))
    assert r.interrupt_probability == pytest.approx(want)
    assert r.critical == "Door"


def test_detection_at_the_end_leaves_only_later_delay():
    path = [Element("A", "A", detect_probability=1.0, delay_s=500, at="E"),
            Element("T", "T", detect_probability=0.0, delay_s=50)]  # fmt: skip
    r = interruption(path, Response(100, sd_s=0))
    assert r.steps[0].remaining_s == 50
    assert r.interrupt_probability < 0.01
    assert r.critical == ""


def test_no_spread_is_a_step():
    path = [Element("A", "A", detect_probability=1.0, delay_s=100, at="B", delay_sd_s=0)]
    assert interruption(path, Response(99, sd_s=0)).interrupt_probability == 1.0
    assert interruption(path, Response(101, sd_s=0)).interrupt_probability == 0.0


def test_earlier_detection_is_counted_first():
    path = [Element("A", "A", detect_probability=0.5, delay_s=100, at="B"),
            Element("B", "B", detect_probability=0.5, delay_s=100, at="B")]  # fmt: skip
    r = interruption(path, Response(1, sd_s=0))
    assert [round(s.first_probability, 3) for s in r.steps] == [0.5, 0.25]


def test_most_vulnerable_picks_the_lowest():
    layers = [[Element("L", "strong", detect_probability=0.9, delay_s=100, at="B"),
               Element("L", "weak", detect_probability=0.1, delay_s=100, at="B")]]  # fmt: skip
    assert most_vulnerable(layers, Response(50)).path[0].name == "weak"
    with pytest.raises(DoorError):
        most_vulnerable([[]], Response(50))


def test_bad_values_are_refused():
    with pytest.raises(DoorError):
        Element("L", "x", detect_probability=1.5, delay_s=1)
    with pytest.raises(DoorError):
        Element("L", "x", detect_probability=0.5, delay_s=-1)
    with pytest.raises(DoorError):
        Element("L", "x", detect_probability=0.5, delay_s=1, at="X")


def test_sheet_shows_each_step_and_the_result():
    path = [Element("Fence", "Climb fence", detect_probability=0.5, delay_s=10, at="B"),
            Element("Target", "Remove asset", detect_probability=0.0, delay_s=60)]  # fmt: skip
    d = path_sheet(interruption(path, Response(30)))
    texts = [s.text for s in d.items if hasattr(s, "text")]
    assert "Climb fence" in texts
    assert any(t.startswith("P(interruption)") for t in texts)
    assert any(t.startswith("Critical detection point: Climb fence") for t in texts)
