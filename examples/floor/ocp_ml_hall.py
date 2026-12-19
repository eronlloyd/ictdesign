"""An AI data hall laid out to the OCP Open Data Center ML profile and checked against it with
ictdesign.spaces.hall: four rows of OCP ML racks at the 24 ft aisle pitch, two busways and a
fiber tray over each row, the row densities in kW/ft, and a copy with a mistake for every
profile check (a narrow hot aisle, an overloaded row, a low ceiling and a light floor).

    python examples/floor/ocp_ml_hall.py [output folder]

writes ocp-ml-hall.svg (the hall in plan), ocp-ml-hall-checks.svg (the copy with its
problems outlined) and ocp-ml-checks.txt.
"""

import sys
from dataclasses import replace
from pathlib import Path

from ictdesign.draw import svg_file
from ictdesign.spaces.floor import (
    Floor,
    Layout,
    Pathway,
    RackGroup,
    Structure,
    floor_plan,
    rect,
)
from ictdesign.spaces.hall import aisle_profile, row_density
from ictdesign.spaces.racks import Rack, RackType

PROFILE = aisle_profile("ocp-ml")
ENVELOPE = PROFILE.rack
ML_RACK = RackType(
    "OCP ML rack",
    52,
    outer_width_mm=ENVELOPE.width_mm,
    outer_depth_mm=ENVELOPE.row_depth_mm,
    outer_height_mm=ENVELOPE.height_mm,
    weight_kg=ENVELOPE.load_kg,
    slug="ocp-ml-rack",
)
COLD_MM, HOT_MM = 2286, 1422  # 90 in and 56 in: the rows then repeat at 24 ft


def hall(ceiling_mm: float = 5486, kw: tuple = (50, 50, 50, 50), hot_mm: float = HOT_MM,
         floor_kn_m2: float = 48) -> Layout:  # fmt: skip
    """Four rows of eight racks, ``kw`` per rack in each row, two busways and a fiber tray
    over each row."""
    floor = Floor("ML hall 1", rect(0, 0, 14000, 19000), ceiling_mm=ceiling_mm,
                  structure=Structure(distributed_kn_m2=floor_kn_m2))  # fmt: skip
    layout = Layout(floor, name="ML hall 1", profile="ocp-ml")
    y = 1500.0
    for k, row_kw in enumerate(kw):
        facing = "south" if k % 2 == 0 else "north"
        group = RackGroup(f"row-{'abcd'[k]}", f"Row {'ABCD'[k]}")
        racks = [Rack(ML_RACK, name=f"{'ABCD'[k]}{n:02}", power_budget_w=row_kw * 1000)
                 for n in range(1, 9)]  # fmt: skip
        layout.row(racks, (4000, y), facing=facing, group=group)
        mid = y + ENVELOPE.row_depth_mm / 2
        span = ((3800, mid), (4000 + 8 * ENVELOPE.width_mm + 200, mid))
        for i, dy in enumerate((-450, 450)):
            pts = tuple((x, py + dy) for x, py in span)
            layout.pathways.append(Pathway(f"{group.name} busway {i + 1}", pts, 200, 3600,
                                           service="power", depth_mm=150))  # fmt: skip
        layout.pathways.append(Pathway(f"{group.name} fiber tray", span, 600, 3000))
        y += ENVELOPE.row_depth_mm + (COLD_MM if k % 2 == 0 else hot_mm)
    return layout


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    good = hall()
    (out / "ocp-ml-hall.svg").write_bytes(
        svg_file(floor_plan(good, title="ML hall 1, OCP ML profile"))
    )
    bad = hall(ceiling_mm=4500, kw=(50, 50, 50, 1000), hot_mm=1200, floor_kn_m2=35)
    bad = replace(bad, name="ML hall 1 with mistakes")
    (out / "ocp-ml-hall-checks.svg").write_bytes(
        svg_file(floor_plan(bad, title="ML hall 1 with mistakes"))
    )
    lines = [f"{r.group}: {r.racks} racks, {r.it_kw:g} kW, {r.kw_per_ft:.1f} kW/ft"
             for r in row_density(good)]  # fmt: skip
    lines += ["", f"{good.name}: {len(good.check())} problems", "", f"{bad.name}:"]
    lines += [str(p) for p in bad.check()]
    (out / "ocp-ml-checks.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "."))
