"""Reference sheet: camera pixel density at a glance, how far a camera serves each observation
task (DORI), from ``security.video`` and ``data/security_video.toml``."""

from math import radians, tan

from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from ..security.video import DORI, Camera, task, tasks
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 4.0
RESOLUTIONS = (("2 MP", 1920, 1080), ("4 MP", 2560, 1440), ("8 MP", 3840, 2160))
FIELDS_DEG = (90, 60, 30)
COLORS = {"identify": "#b2182b", "recognize": "#ef8a62", "observe": "#fddbc7",
          "detect": "#d1e5f0"}  # fmt: skip
EXAMPLE = ("4 MP", 2560, 1440, 90)
SCALE_MM_PER_M = 3.2  # the example's ruler, on paper
SOURCE = "IEC 62676-4:2014, observation categories, by reference (data/security_video.toml)"


def task_rows() -> list[tuple[str, str]]:
    """Each observation task and its pixel density at the target, least demanding first.

    >>> task_rows()[:2]
    [('Monitor', '12.5'), ('Detect', '25')]
    """
    return [(t.name, f"{t.px_per_m:g}") for t in tasks()]


def _cameras() -> list[tuple[str, Camera]]:
    return [(f"{name} ({h} px), {fov}°", Camera(name, h_px=h, v_px=v, hfov_deg=fov))
            for name, h, v in RESOLUTIONS for fov in FIELDS_DEG]  # fmt: skip


def distance_rows() -> list[tuple[str, ...]]:
    """For common resolutions and fields of view, the farthest distance (m) at which the
    camera gives each DORI task's pixel density, most demanding task first.

    >>> distance_rows()[0]
    ('2 MP (1920 px), 90°', '3.8', '7.7', '15.4', '38.4')
    """
    return [(label, *(f"{cam.distance_m(t):.1f}" for t in DORI[::-1]))
            for label, cam in _cameras()]  # fmt: skip


def distance_table() -> DataTable:
    """The distances as data, one item per camera.

    >>> distance_table().rows[0]["identify_m"]
    3.8
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"{cam.name.lower().replace(' ', '-')}-{cam.hfov_deg:g}-deg", "camera": label,
         **{f"{t}_m": round(cam.distance_m(t), 1) for t in DORI}, "source": SOURCE}
        for label, cam in _cameras()
    )  # fmt: skip
    return DataTable("distances", "Farthest distance for each task", "camera",
                     (Field("camera", "Camera"),
                      *(Field(f"{t}_m", t.capitalize(), "m") for t in DORI[::-1])),
                     rows)  # fmt: skip


def ruler(x: float, y: float) -> list:
    """The example camera's bands along a line of sight, to scale, nearest task first."""
    name, h, v, fov = EXAMPLE
    cam = Camera(name, h_px=h, v_px=v, hfov_deg=fov)
    out: list = [Text(x, y + 4, f"{name}, {fov}° field: where it serves each task", FONT_MM,
                      color=INK, anchor="start", layer="notes")]  # fmt: skip
    top, bar = y + 9, 9.0
    start = 0.0
    for t in DORI[::-1]:
        end = cam.distance_m(t)
        x0, x1 = x + start * SCALE_MM_PER_M, x + end * SCALE_MM_PER_M
        out.append(Rect(x0, top, x1 - x0, bar, fill=COLORS[t], stroke=INK, width=0.2,
                        layer="notes"))  # fmt: skip
        out.append(Line(x1, top + bar, x1, top + bar + 2, stroke=INK, width=0.2, layer="notes"))
        out.append(Text(x1, top + bar + 6, f"{end:.1f} m", FONT_MM * 0.8, color=INK,
                        layer="notes"))  # fmt: skip
        start = end
    for k, t in enumerate(DORI[::-1]):
        lx = x + k * 42
        out.append(Rect(lx, top + bar + 10, 4, 4, fill=COLORS[t], stroke=INK, width=0.2,
                        layer="notes"))  # fmt: skip
        out.append(Text(lx + 6, top + bar + 13.5, t.capitalize(), FONT_MM * 0.8, color=INK,
                        anchor="start", layer="notes"))  # fmt: skip
    return out


def dori_drawing() -> Drawing:
    """The task densities, the distance table and the example ruler."""
    density = Table("Pixel density",
                    [Column("Task", 30), Column("Density", 26, "end", unit="px/m")],
                    task_rows(), size=3.6)  # fmt: skip
    distances = Table(
        "Farthest distance for each task (m)",
        [Column("Camera", 52), *(Column(t.capitalize(), 24, "end") for t in DORI[::-1])],
        distance_rows(),
        size=3.6,
    )
    gap = 12.0
    ruler_w = Camera("x", h_px=EXAMPLE[1], v_px=EXAMPLE[2], hfov_deg=EXAMPLE[3]).distance_m(
        "detect"
    ) * SCALE_MM_PER_M  # fmt: skip
    width = max(density.width + gap + distances.width, ruler_w + 20)
    top = max(density.height(), distances.height()) + gap
    d = Drawing(view=(0, 0, width, top + 40), units="mm", stroke=0.25, font=FONT_MM,
                title="Camera pixel density at a glance")  # fmt: skip
    d.add(*density.draw(0, 0))
    d.add(*distances.draw(density.width + gap, 0))
    d.add(*ruler(0, top))
    return d


def dori_at_a_glance() -> ReferenceSheet:
    """How many pixels a meter of target needs for each observation task, and how far common
    cameras give it.

    >>> s = dori_at_a_glance()
    >>> s.slug, s.category
    ('dori-at-a-glance', 'Physical security and A/V')
    """
    rows = distance_rows()
    alt = (
        "Table of pixel density at the target for each task: "
        + "; ".join(f"{n} {p} px/m" for n, p in task_rows())
        + ". Table of the farthest distance in meters for identify, recognize, observe and "
        "detect: "
        + "; ".join(f"{r[0]}: {', '.join(r[1:])}" for r in rows)
        + ". A ruler shows the 4 MP camera at 90 degrees serving identify, then recognize, "
        "observe and detect, farther out."
    )
    ex = task("identify").px_per_m
    return ReferenceSheet(
        slug="dori-at-a-glance",
        title="Camera pixel density at a glance: DORI distances",
        lede=(
            "A task needs a pixel density at the target; a camera spreads its horizontal "
            "pixels over a width that grows with distance, so each task has a farthest "
            "distance: pixels across divided by the density and by 2 tan(field / 2)."
        ),
        body=dori_drawing(),
        alt=alt,
        notes=(
            "Distances are along the line of sight to the target, across the horizontal field. "
            "A camera mounted high and tilted down misses a person standing below its view "
            "and, tilted far enough, one beyond it: security.video.task_range works out the "
            "stretch of floor it serves. "
            f"Identify at {ex:g} px/m at 90° needs about {ex * 2 * tan(radians(45)):g} pixels "
            "across for each meter of distance.",
            "Compression, lighting, lens sharpness and motion blur lower what a scene really "
            "gives; prove critical views on site.",
        ),
        sources=(SOURCE,),
        verify=("IEC 62676-4:2014 observation categories and pixel densities (#412)",),
        formats=("wide", "letter", "a4"),
        data=(distance_table(),),
        category="Physical security and A/V",
        revision=2,  # the ictdesign.dev logo in the footer
    )
