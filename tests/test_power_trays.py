"""Where a row's power tray runs: below the telecom tray, over the rear of the cabinets."""

from dataclasses import replace

import pytest

from ictdesign.pathways.components import ComponentError, check_power_trays, components
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, rect
from ictdesign.spaces.racks import Rack, rack_type


def pod(power_y=2820.0, power_mm=2600.0, facing="north"):
    """A row of four cabinets, y 2000 to 3070; facing north, their rears are at y = 3070."""
    row = RackGroup("row-1", "Row 1")
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    racks = [
        PlacedRack(Rack(cabinet, name=f"R1-{i + 1}"), 2000 + 600 * i, 2000, facing, row)
        for i in range(4)
    ]
    lay = Layout(Floor("Pod", rect(0, 0, 7000, 6000), ceiling_mm=4000), racks=racks)
    for name, y, z, size, service in (
        ("Data", 2405, 3000, "24x4", "telecom"),
        ("Power", power_y, power_mm, "12x4", "power"),
    ):
        ends = ((1800, y), (4600, y))
        lay.pathways.append(Pathway(name, ends, elevation_mm=z, service=service,
                                    product=f"generic:ladder-{size}"))  # fmt: skip
    return lay


def test_power_runs_below_telecom_at_the_rear():
    assert check_power_trays(pod()) == []
    (above,) = check_power_trays(pod(power_mm=3400))
    assert above.kind == "power-tray-tier" and above.refs == ("Power", "Data")
    assert above.severity == "warning" and above.source
    (front,) = check_power_trays(pod(power_y=2235))
    assert front.kind == "power-tray-side"
    assert "at least 300 mm toward the rear" in front.message  # to the middle, y = 2535
    assert front.refs[1:] == tuple(f"rack:R1-{i}" for i in range(1, 5))
    turned = check_power_trays(pod(facing="south"))  # the same tray, now over the fronts
    assert [p.kind for p in turned] == ["power-tray-side"]


def test_the_design_says_where_power_runs():
    over_front = pod(power_y=2235, power_mm=3400)
    assert check_power_trays(over_front, tier="above", side="front") == []
    assert check_power_trays(over_front, tier="any", side="any") == []
    assert [p.kind for p in check_power_trays(over_front, side="any")] == ["power-tray-tier"]
    tier, side = check_power_trays(pod(), tier="above", side="front")
    assert "put the power tray above the telecom tray" in tier.message
    assert "over the rear half" in side.message and "285 mm toward the front" in side.message
    level = pod(power_mm=3000)  # beside each other is neither below nor above
    assert check_power_trays(level) and check_power_trays(level, tier="above", side="rear")
    with pytest.raises(ComponentError, match="tier is one of below, above, any"):
        check_power_trays(level, tier="under")


def test_a_power_tray_has_no_waterfalls():
    falls = [c for c in components(pod()) if c.kind == "waterfall"]
    assert len(falls) == 4 and {c.pathway for c in falls} == {"Data"}


@pytest.mark.parametrize("change", [
    {"points": ((3000, 500), (3000, 5500))},  # it crosses the row
    {"points": ((1800, 5000), (4600, 5000))},  # it runs elsewhere
    {"product": "", "carrier": ""},  # a busway, or a pathway nobody has chosen a tray for
    {"carrier": "conduit", "product": ""},
])  # fmt: skip
def test_what_is_left_alone(change):
    lay = pod(power_y=2235, power_mm=3400)
    lay.pathways[1] = replace(lay.pathways[1], **change)
    assert check_power_trays(lay) == []
