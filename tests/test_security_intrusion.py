import doctest
import math

import pytest

from ictdesign.security import intrusion
from ictdesign.security.doors import DoorError
from ictdesign.security.intrusion import Panel, Partition, Sensor, Zone, check, coverage
from ictdesign.spaces.floor import rect


def test_module_doctests():
    assert doctest.testmod(intrusion).failed == 0


def test_quarter_circle_by_hand():
    z = [Zone(1, "M", (Sensor("pir", at=(0, 0), facing_deg=-45),), kind="interior")]
    c = coverage(z, rect(0, 0, 16000, 12000), step_mm=250)
    assert c.covered_pct == pytest.approx(100 * math.pi * 12**2 / 4 / 192, abs=1.0)


def test_field_of_view_and_facing():
    s = Sensor("pir", at=(0, 0), facing_deg=0)  # east
    assert s.covers((5000, 0)) and not s.covers((-5000, 0))
    assert s.covers((5000, -4000)) and not s.covers((1000, -5000))  # 90 degrees wide
    assert Sensor("glass-break", at=(0, 0)).covers((-5000, 3000))
    assert not Sensor("door-contact", at=(0, 0)).covers((1, 1))


def test_checks():
    zones = [Zone(1, "A", (Sensor("dual-tech"),) * 20, "Main"), Zone(1, "B", (), "Back")]
    kinds = [p.kind for p in check(Panel("P", zones=8, aux_a=0.5), zones,
                                   [Partition("Main", exit_delay_s=300)])]  # fmt: skip
    assert kinds == ["zone-number", "partition", "delay", "aux-power"]
    two = [Partition("A"), Partition("B")]
    assert [p.kind for p in check(Panel("P", zones=8), [], two)] == ["partitions"]


def test_bad_values():
    with pytest.raises(DoorError, match="choose from"):
        Sensor("laser")
    with pytest.raises(DoorError, match="start at 1"):
        Zone(0, "x")
    with pytest.raises(DoorError, match="kind is one of"):
        Zone(1, "x", kind="fire")
    with pytest.raises(DoorError, match="step_mm"):
        coverage([], rect(0, 0, 1, 1), step_mm=0)
