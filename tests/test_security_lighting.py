import doctest

import pytest

from ictdesign.security import lighting
from ictdesign.security.coverage import Placement
from ictdesign.security.lighting import LightingError, Sensitivity, check, mode
from ictdesign.security.video import Camera, Mount

C1 = Placement(Camera("C1", h_px=2560, v_px=1440, hfov_deg=90), Mount(height_m=3.0, tilt_deg=15),
               (0, 0))  # fmt: skip
DAY_NIGHT = Sensitivity(color_lux=0.5, mono_lux=0.05, ir_range_m=30)


def test_module_doctests():
    assert doctest.testmod(lighting).failed == 0


def test_mode_steps_down_with_the_light_and_the_margin():
    assert mode(DAY_NIGHT, lux=0.5) == "color"
    assert mode(DAY_NIGHT, lux=0.5, margin=10) == "monochrome"
    assert mode(DAY_NIGHT, lux=0.04) == "infrared"
    assert mode(Sensitivity(color_lux=0.5), lux=0.04) == "dark"


def test_infrared_must_reach_the_far_end_of_the_task_band():
    # Identify runs to 4.9 m and recognize to 10.14 m along the floor for this camera.
    short = Sensitivity(color_lux=0.5, ir_range_m=8)
    assert check(C1, short, lux=0, task="identify") == []
    (p,) = check(C1, short, lux=0, task="recognize")
    assert p.kind == "ir-range" and p.refs == ("C1", "recognize")
    assert "10.14 m" in p.message
    assert check(C1, short, lux=1, task="recognize") == []  # lit: infrared not needed


def test_dark_is_an_error_and_color_a_warning():
    (dark,) = check(C1, Sensitivity(color_lux=0.5, mono_lux=0.1), lux=0.05)
    assert dark.kind == "dark" and dark.is_error
    (c,) = check(C1, DAY_NIGHT, lux=0.1, color=True)
    assert c.kind == "color" and c.warning
    assert check(C1, DAY_NIGHT, lux=5, color=True) == []


def test_bad_values_are_refused():
    with pytest.raises(LightingError):
        Sensitivity(color_lux=0)
    with pytest.raises(LightingError):
        Sensitivity(color_lux=0.5, mono_lux=1)
    with pytest.raises(LightingError):
        Sensitivity(color_lux=0.5, ir_range_m=-1)
    with pytest.raises(LightingError):
        mode(DAY_NIGHT, lux=-1)
    with pytest.raises(LightingError):
        mode(DAY_NIGHT, lux=1, margin=0)
