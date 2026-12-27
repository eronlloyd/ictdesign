"""One clash test for pathways overhead and under a raised floor."""

import pytest

from ictdesign.pathways.clashes import Solid, check_crossings, joined, solids, touching
from ictdesign.spaces.floor import Pathway


def way(name, *points, z=2600, service="telecom", kind="overhead"):
    return Pathway(name, points, 300, z, kind, service, depth_mm=100)


A = way("A", (0, 0), (5000, 0))


@pytest.mark.parametrize(
    ("low", "slack", "hit"), [(2700, 0, False), (2699, 0, True), (2699, 1, False), (2500, 0, True)]
)
def test_heights_that_only_touch_are_clear(low, slack, hit):
    post = Solid("P", (1000, -10, 1020, 10), low, low + 150)
    assert touching([post], solids(A), slack_mm=slack) == (["P"] if hit else [])


def test_each_solid_is_named_once_in_order():
    bent = way("B", (0, 0), (3000, 0), (3000, 3000))
    at = {"far": (3000, 2000), "corner": (3000, 0), "off": (900, 900)}
    posts = [Solid(n, (x, y, x + 20, y + 20), 0, 3000) for n, (x, y) in at.items()]
    assert touching(posts, solids(bent)) == ["far", "corner"]


@pytest.mark.parametrize(
    ("z", "service", "clear"),
    [
        (2600, "telecom", True),
        (2600, "shared", True),
        (2600, "power", False),
        (2650, "telecom", False),
        (2700, "power", True),
        (-300, "power", True),
    ],
)
def test_crossings(z, service, clear):
    b = way("B", (2000, -900), (2000, 900), z=z, service=service)
    assert (check_crossings([A, b]) == []) is clear
    assert joined(A, b) is (z == 2600 and service != "power")
