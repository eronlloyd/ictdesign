"""Illustrative prototype for the modules plan: a pod module stamped four times, with its roll-up.

Not library code. The module/stamp records here are a sketch of phase 1; the racks, floor plan,
capacity checks and redundancy counts all come from ictdesign as it is today.

    uv run python /tmp/modproto/stamp_pods.py OUTDIR
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path

from ictdesign.draw import Rect, Text
from ictdesign.draw.png import png_file
from ictdesign.draw.svg import svg_file
from ictdesign.spaces.capacity import (
    Basis,
    CapacityPlan,
    RackProfile,
    Row,
    report,
)
from ictdesign.spaces.capacity import (
    Space as CapSpace,
)
from ictdesign.spaces.capacity import modules as count_modules
from ictdesign.spaces.clearances import clearance
from ictdesign.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Structure,
    Layout,
    RackGroup,
    RackRole,
    floor_plan,
    rect,
)
from ictdesign.spaces.rack_views import frame
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

FLIP = {"north": "south", "south": "north", "east": "west", "west": "east"}


# ---- the sketch of a module (phase 1) ---------------------------------------------------


@dataclass(frozen=True)
class RackSlot:
    name: str
    x_mm: float  # north-west corner in the module's own frame
    y_mm: float
    facing: str
    make: object  # () -> Rack
    role: RackRole
    profile: str  # capacity RackProfile slug


@dataclass(frozen=True)
class Box:
    name: str
    x_mm: float
    y_mm: float
    w_mm: float
    h_mm: float
    kind: str  # Keepout kind


@dataclass(frozen=True)
class Module:
    """A named collection of placed elements, with what it declares."""

    slug: str
    name: str
    w_mm: float
    h_mm: float
    racks: tuple[RackSlot, ...]
    boxes: tuple[Box, ...]
    # declared supply (what the module brings with it)
    power_kw: float  # PDU capacity on each path
    air_cooling_kw: float
    liquid_cooling_kw: float
    uplinks: int  # ports to the spine
    uplink_gbps: int
    bom: tuple[tuple[str, int], ...] = field(default=())


@dataclass(frozen=True)
class Stamp:
    module: Module
    name: str
    x_mm: float
    y_mm: float
    mirror: bool = False  # flip north-south within the footprint


def _place(stamp: Stamp, x, y, w, h):
    m = stamp.module
    if stamp.mirror:
        y = m.h_mm - y - h
    return stamp.x_mm + x, stamp.y_mm + y


def stamp_into(layout: Layout, s: Stamp) -> None:
    m = s.module
    for r in m.racks:
        rack = r.make()
        rack = Rack(rack.rack_type, rack.devices, name=f"{s.name}-{r.name}")
        f = frame(rack.rack_type)
        fw, fd = f.width_mm, f.depth_mm
        w, h = (fw, fd) if r.facing in ("north", "south") else (fd, fw)
        x, y = _place(s, r.x_mm, r.y_mm, w, h)
        facing = FLIP[r.facing] if s.mirror and r.facing in ("north", "south") else r.facing
        row = r.name[0] if r.name[0] in "AB" else "A"
        group = RackGroup(f"{s.name.lower()}-{row.lower()}", f"{s.name} row {row}")
        layout.place(rack, x, y, facing=facing, group=group, role=r.role,
                     clearance=clearance("generic-cold-aisle"))  # fmt: skip
    keep = list(layout.floor.keepouts)
    for b in m.boxes:
        x, y = _place(s, b.x_mm, b.y_mm, b.w_mm, b.h_mm)
        keep.append(Keepout(f"{s.name} {b.name}", rect(x, y, b.w_mm, b.h_mm), b.kind))
    object.__setattr__(layout.floor, "keepouts", keep)


# ---- the pod ----------------------------------------------------------------------------

SRV = RackRole("compute", "Compute", "#6250d6")
NET = RackRole("network", "Network", "#1baf7a")


def compute_cabinet() -> Rack:
    return Rack(rack_type("generic-cabinet-42u-600x1070"), [
        Device(device_type("patch-panel-24-1u"), 42), Device(device_type("switch-48-1u"), 41),
        *(Device(device_type("server-2u"), u) for u in range(4, 40, 2)),
    ])  # fmt: skip


def network_cabinet() -> Rack:
    return Rack(rack_type("generic-cabinet-45u-800x1200"), [
        Device(device_type("fiber-enclosure-4u"), 41), Device(device_type("switch-48-1u"), 30),
        Device(device_type("switch-48-1u"), 28),
    ])  # fmt: skip


def pod() -> Module:
    # 600 half cold aisle | row A (front north) 1070 | hot aisle | row B (front south) | 600
    ya, yb = 600, 3130  # row B's front on a tile line: hot aisle 1.46 m
    racks = []
    for i in range(10):
        x = 1200 + 600 * i
        racks.append(RackSlot(f"A{i + 1:02d}", x, ya, "north", compute_cabinet, SRV, "pod-compute"))
        racks.append(RackSlot(f"B{i + 1:02d}", x, yb, "south", compute_cabinet, SRV, "pod-compute"))
    racks.append(RackSlot("N01", 7200, ya, "north", network_cabinet, NET, "pod-network"))
    boxes = (
        Box("CDU", 7200, yb, 800, 1070, "equipment"),
        Box("PDU-A", 8400, ya, 600, 1070, "electrical"),
        Box("PDU-B", 8400, yb, 600, 1070, "electrical"),
    )
    return Module(
        "pod-20", "Pod, 20 compute + 1 network, hot aisle contained", 9600, 4800,
        tuple(racks), boxes, power_kw=400, air_cooling_kw=120, liquid_cooling_kw=300,
        uplinks=16, uplink_gbps=400,
        bom=(("Compute cabinet 42U 600×1070", 20), ("Network cabinet 45U 800×1200", 1),
             ("CDU, 300 kW", 1), ("PDU, 400 kW", 2), ("Hot aisle containment kit", 1)),
    )  # fmt: skip


PROFILES = [
    RackProfile("pod-compute", it_kw=17.5, liquid_fraction=0.7, weight_kg=1100, width_mm=600,
                depth_mm=1070, feeds=2, fibers=24),
    RackProfile("pod-network", it_kw=6.0, liquid_fraction=0.0, weight_kg=700, width_mm=800,
                depth_mm=1200, feeds=2, fibers=96),
]  # fmt: skip


def module_space(m: Module, name: str) -> CapSpace:
    rows = {}
    for r in m.racks:
        rows.setdefault(r.profile, 0)
        rows[r.profile] += 1
    return CapSpace(name, power_kw=m.power_kw, air_cooling_kw=m.air_cooling_kw,
                    liquid_cooling_kw=m.liquid_cooling_kw, area_m2=m.w_mm * m.h_mm / 1e6,
                    rows=[Row(f"{name}/{p}", p, racks=n) for p, n in rows.items()])  # fmt: skip


def main(out: Path) -> None:
    m = pod()
    margin = 1200
    floor = Floor("Hall 2", rect(0, 0, 2 * m.w_mm + 2 * margin, 2 * m.h_mm + 2 * margin),
                  ceiling_mm=4200, grids=(Grid(),), code="2DC",
                  structure=Structure(24.0, concentrated_kn=8.9, rolling_kn=6.7, source="Example ratings for a slab-on-grade AI hall"))  # fmt: skip
    lay = Layout(floor, name="Hall 2 · four stamps of pod-20")
    stamps = [
        Stamp(m, "POD-1", margin, margin),
        Stamp(m, "POD-2", margin + m.w_mm, margin),
        Stamp(m, "POD-3", margin, margin + m.h_mm, mirror=True),
        Stamp(m, "POD-4", margin + m.w_mm, margin + m.h_mm, mirror=True),
    ]
    for s in stamps:
        stamp_into(lay, s)

    # roll-up: one capacity space per stamp, checked by spaces.capacity.report
    utility_kw = 1600
    plan = CapacityPlan("Hall 2", basis=Basis(utility_kw=utility_kw, pue=1.25, air_delta_t_k=11,
                                              liquid_delta_t_k=10, cdu_module_kw=300,
                                              cooling_redundancy="N+1"))  # fmt: skip
    plan.profiles += PROFILES
    plan.spaces += [module_space(m, s.name) for s in stamps]
    r = report(plan)
    one = report(CapacityPlan("one", basis=plan.basis, profiles=PROFILES,
                              spaces=[module_space(m, "POD-1")]))  # fmt: skip
    sp = one.spaces[0]

    d = floor_plan(lay, clearances=False, problems=False, labels="none",
                   title="Hall 2 · pod-20 stamped ×4 (POD-3, POD-4 mirrored)")  # fmt: skip
    for s in stamps:
        d.add(Rect(s.x_mm, s.y_mm, m.w_mm, m.h_mm, fill="none", stroke="#d6336c", width=40,
                   dash=True))  # fmt: skip
        d.add(Text(s.x_mm + m.w_mm - 150, s.y_mm + (m.h_mm - 250 if not s.mirror else 250),
                   s.name + (" (mirrored)" if s.mirror else ""), 220, color="#d6336c",
                   anchor="end"))  # fmt: skip

    checks = lay.check()
    # roll-up table under the plan
    x0, y0 = 0, floor.outline[2][1] + 3000
    lines = [
        ("", "One module", "×4 stamped", "Hall supply", "Check"),
        ("Footprint", f"{m.w_mm / 1000:g} × {m.h_mm / 1000:g} m = {m.w_mm * m.h_mm / 1e6:.1f} m²",
         f"{4 * m.w_mm * m.h_mm / 1e6:.1f} m²", f"{floor.area_m2:.0f} m² floor", "ok"),
        ("Racks", f"{sp.racks} (20 compute, 1 network)", f"{r.racks}", "", ""),
        ("IT load", f"{sp.it_kw:g} kW / {m.power_kw} kW PDU", f"{r.it_kw:g} kW",
         f"{utility_kw} kW utility", ""),
        ("Facility (PUE 1.25)", f"{one.facility_kw:g} kW", f"{r.facility_kw:g} kW",
         f"{utility_kw} kW", "over" if r.facility_kw > utility_kw else "ok"),
        ("Liquid heat", f"{sp.liquid_kw:g} / {m.liquid_cooling_kw} kW CDU",
         f"{r.liquid_kw:g} kW",
         f"CDUs N+1: {count_modules(r.liquid_kw, 300, redundancy='N+1')} hall-wide", "ok"),
        ("Air heat", f"{sp.air_kw:g} / {m.air_cooling_kw} kW", f"{r.air_kw:g} kW",
         f"{round(r.airflow_cfm):,} cfm", "ok"),
        ("Weight", f"{sp.weight_kg / 1000:g} t", f"{sum(s.weight_kg for s in r.spaces) / 1000:g} t",
         "", ""),
        ("Fibers to racks", f"{sp.fibers}", f"{sum(s.fibers for s in r.spaces)}", "", ""),
        ("Uplinks", f"{m.uplinks} × {m.uplink_gbps}G", f"{4 * m.uplinks} spine ports",
         "spine: 64 ports", "ok"),
        ("Power feeds", f"{sp.feeds}", f"{sum(s.feeds for s in r.spaces)}", "", ""),
        ("Layout checks", f"{len(checks) // 4} alignment (N01 1200 deep)", f"{len(checks)}",
         "spaces.floor", "warn"),
    ]  # fmt: skip
    cols = [0, 4200, 9800, 14600, 19400]
    rh = 520
    for i, row in enumerate(lines):
        y = y0 + i * rh
        if i == 0:
            d.add(Rect(x0, y - rh / 2, cols[-1] + 2400, rh, fill="#eef0f6", stroke="none"))
        d.add(Rect(x0, y + rh / 2, cols[-1] + 2400, 0, stroke="#c8ccd6", width=15))
        for c, text in zip(cols, row, strict=True):
            color = "#c92a2a" if text == "over" else ("#2b8a3e" if text == "ok" else
                                                   "#b35c00" if text == "warn" else "#222")
            d.add(Text(x0 + c + 100, y, text, 210 if i else 220, color=color, anchor="start"))
    y_end = y0 + len(lines) * rh
    d.add(Text(x0 + 100, y_end + 200, "BOM per module: " + "; ".join(
        f"{n} × {what}" for what, n in m.bom), 190, color="#444", anchor="start"))  # fmt: skip
    d.add(Text(x0 + 100, y_end + 520,
               "Problems from spaces.capacity.report on the stamped plan: "
               + ("; ".join(p.message for p in r.problems) or "none"), 190,
               color="#c92a2a" if r.problems else "#2b8a3e", anchor="start"))  # fmt: skip
    vx, vy, vw, vh = d.view
    object.__setattr__(d, "view", (vx, vy, max(vw, cols[-1] + 2600 - vx), y_end + 900 - vy))

    out.mkdir(parents=True, exist_ok=True)
    (out / "pod-stamped-x4.svg").write_bytes(svg_file(d))
    (out / "pod-stamped-x4.png").write_bytes(png_file(d, width_px=2400))
    for p in r.problems:
        print("PROBLEM", p.kind, p.message)
    import collections; print(collections.Counter(p.kind for p in lay.check()))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/modproto/out"))
