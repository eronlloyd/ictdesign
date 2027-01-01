"""Work that a design of many racks would repeat is done once. Counted, not timed, so that a busy
machine can't fail it."""

import math
import random
from xml.sax.saxutils import quoteattr

import pytest

from ictdesign import design, lines
from ictdesign.cabling import patching
from ictdesign.draw.svg import _quoted
from ictdesign.geometry import plan
from ictdesign.spaces import racks

TEXT = """rack A, generic-2-post-45u
U45 PP-1, patch-panel-24-1u
U44 SW-1, switch-48-poe-1u
rack B, generic-2-post-45u
U45 PP-2, patch-panel-24-1u
PP-1 1 to SW-1 interface 1, cat6a, 2 m
PP-2 1 to SW-1 interface 2, cat6a, 2 m
"""


@pytest.mark.parametrize("read", [design.check, design.cross_connect])
def test_a_design_is_read_once(monkeypatch, read):
    d = design.from_text(TEXT)
    cables, devices = [], []
    cable, device = patching._cable, patching.rackbuild._device
    monkeypatch.setattr(patching, "_cable", lambda *a: cables.append(a) or cable(*a))
    monkeypatch.setattr(
        patching.rackbuild, "_device", lambda *a, **k: devices.append(a) or device(*a, **k)
    )
    read(d)
    assert len(cables) == 2
    assert len(devices) == 3


def test_port_names_are_the_callers_own():
    """They are kept, so a caller that changes its list must not change the next one's."""
    ports = racks.PortTemplate("lc", 2, "LC {n}")
    ports.names().append("LC 3")
    assert ports.names() == ["LC 1", "LC 2"]


def test_words_and_cuts_are_where_they_were():
    """Against the plain way to find them, one character at a time."""
    rng = random.Random(1)
    for _ in range(2000):
        text = "".join(rng.choices(' ,\t"a1é', k=rng.randint(0, 12)))
        start = rng.randint(0, len(text))
        end = rng.randint(start, len(text))
        s = text[start:end]
        lead = len(s) - len(s.lstrip())
        want = lines.Word(s.strip(), start + lead, start + lead + len(s.strip()))
        assert lines.strip(text, start, end) == want, (text, start, end)
        plain = text.replace('"', "")
        at, pieces = 0, []
        for i, ch in enumerate([*plain, ","]):
            if ch == ",":
                pieces.append(lines.strip(plain, at, i))
                at = i + 1
        assert lines.cut(plain, ",") == pieces


@pytest.mark.parametrize("text", ["", "PP-1", "a & b", "3' 6\"", '"', "<a>", "a\nb\tc\rd", "é·"])
def test_attributes_are_escaped_as_before(text):
    assert _quoted(text) == quoteattr(text)


def test_a_point_is_looked_at_along_one_ray(monkeypatch):
    """Not along a full turn of them, for each point of a floor."""
    walls = [((2000.0, 1000.0), (2000.0, 4000.0)), ((3000.0, 0.0), (3000.0, 2000.0))]
    rng, rays, hit = random.Random(2), [], plan._hit
    monkeypatch.setattr(plan, "_hit", lambda *a: rays.append(a) or hit(*a))
    for _ in range(300):
        at = (0.0, 2500.0)
        x, y = rng.uniform(1, 6000), rng.uniform(0, 5000)
        d, angle = math.hypot(x, y - 2500), math.degrees(math.atan2(2500 - y, x))
        fan = plan.visibility(at, walls, radius_mm=d + 1, start_deg=angle, end_deg=angle)
        rays.clear()
        assert plan._reach(at, angle, walls, d + 1) == fan[0][1]
        assert len(rays) == len(walls)
