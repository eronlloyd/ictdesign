"""Measure and render bar charts under three bar-thickness rules."""
import builtins, sys, json, importlib.util
from pathlib import Path
REPO = Path("/home/user/ictdesign")
OUT = Path(sys.argv[1])
RECORD = []

def now(c, band, k, gap, vl):
    return min(c.bar_mm, (band * 0.75 - gap * (k - 1)) / k)
def fixed12(c, band, k, gap, vl):
    return min(12.0, (band * 0.75 - gap * (k - 1)) / k)
def auto(c, band, k, gap, vl):
    # fill 3/4 of the band (as today), but no bar thicker than a quarter of the value axis
    return min((band * 0.75 - gap * (k - 1)) / k, vl / 4)
RULES = {"now": now, "fixed12": fixed12, "auto": auto}

from ictdesign.draw.png import png_file
from ictdesign.draw.chart import Axis, BarChart, Series

def load(rel):
    spec = importlib.util.spec_from_file_location(rel.replace("/", "_")[:-3], REPO / "examples" / rel)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def cases():
    charts = load("charts/charts.py"); fab = load("schematic/ai_fabric.py")
    from ictdesign.planning import Requirement, compose, sweep
    from ictdesign.planning.review import capacity_stack, comparison
    F3 = Requirement("GB200", system="dgx-gb200", gpus=4608, availability="F3", utility_kw=20000)
    opts = sweep(Requirement("B200", system="dgx-b200", sus=2, utility_kw=2000), {"availability": ["F2", "F4"]})
    racks = BarChart(["MDA", "HDA", "EDA"], [Series("Racks", [4, 12, 96])], title="Racks by area", value_axis=Axis("Racks"))
    return {
        "charts-guide-racks-by-area": lambda: racks.drawing(),
        "charts-guide-switches-by-tier": lambda: charts.switches().drawing(),
        "charts-guide-fiber-per-gpu": lambda: charts.per_gpu().drawing(),
        "ai-fabric-fiber-per-gpu": lambda: fab.density(),
        "planning-capacity-stack": lambda: capacity_stack(compose(F3)),
        "planning-comparison": lambda: comparison(opts, ["floor_m2"])[0],
        "golden-charts": lambda: __import__("test_draw_visual").charts(),
    }

sys.path.insert(0, str(REPO / "tests"))
for name, make in cases().items():
    for rule, fn in RULES.items():
        seen = []
        def hook(c, band, k, gap, vl, fn=fn, seen=seen):
            t = fn(c, band, k, gap, vl); seen.append((len(c.categories), k, round(band, 1), round(t, 1), round(vl, 1), c.across)); return t
        builtins._BAR_HOOK = hook
        d = make()
        (OUT / f"{name}--{rule}.png").write_bytes(png_file(d, dpi=150))
        RECORD.append({"chart": name, "rule": rule, "bars": seen})
print(json.dumps(RECORD, indent=0))
