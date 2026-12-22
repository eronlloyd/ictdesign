import doctest

from ictdesign.draw import Drawing
from ictdesign.draw.sheets import Heading
from ictdesign.security import sheets
from ictdesign.security.doors import Hardware, HardwareSet, Opening
from ictdesign.security.schedule import Schedule
from ictdesign.security.sheets import door_plan, door_schedule, hardware_schedule
from ictdesign.spaces.floor import rect
from ictdesign.spaces.walls import WallOpening, walls


def _schedule():
    return Schedule(
        openings=(
            Opening("104A", width_mm=915, height_mm=2134, handing="RHR", hardware_set="01",
                    from_space="Corridor", to_space="Office 104"),
            Opening("104B", width_mm=1830, height_mm=2134, leaves=2, handing="RH",
                    fire_rating_min=90, hardware_set="02"),
        ),
        sets=(
            HardwareSet("01", (Hardware("stop"), Hardware("hinge", quantity=3, grade=1))),
            HardwareSet("02", (Hardware("hinge", quantity=6, grade=1),
                               Hardware("electric-strike", fail="secure", note="12 V DC")),
                        note="Rods less bottom rod.", fire_alarm_release=True),
            HardwareSet("03", (Hardware("hinge", quantity=3),)),
        ),
    )  # fmt: skip


def test_module_doctests():
    assert doctest.testmod(sheets).failed == 0


def test_door_schedule_has_a_row_per_opening_and_blank_unrated():
    t = door_schedule(_schedule())
    assert [r[0] for r in t.rows] == ["104A", "104B"]
    a, b = t.rows
    assert a[1:3] == ("Corridor", "Office 104")
    assert a[11] == "" and b[11] == "90"
    assert b[3] == "2"


def test_hardware_schedule_groups_sets_in_dhi_order_with_notes():
    t = hardware_schedule(_schedule())
    heads = [r.text for r in t.rows if isinstance(r, Heading)]
    assert heads == ["Set 01: 104A", "Set 02: 104B", "Set 03: no openings"]
    items = [r[1] for r in t.rows if not isinstance(r, Heading)]
    assert items.index("Hinges") < items.index("Wall or floor stop")
    strike = next(r for r in t.rows if not isinstance(r, Heading) and "strike" in r[1].lower())
    assert strike[6] == "12 V DC; fail secure"
    assert list(t.notes) == [
        "Set 02: Rods less bottom rod.",
        "Set 02: the fire alarm releases its electrified locks.",
    ]


def test_tables_draw_and_split():
    t = hardware_schedule(_schedule())
    Drawing().add(*t.draw(0, 0))
    parts = t.split(t.height() / 2)
    assert len(parts) >= 2


def test_door_plan_tags_doors_and_sets_clear_of_swings():
    room = walls(rect(0, 0, 6000, 4500))
    ops = [
        WallOpening(4, 915, 2134, offset_mm=600, hinge="end", swing="in", tag="104A"),
        WallOpening(1, 1830, 2134, leaves=2, hinge="end", swing="out", tag="104B"),
        WallOpening(2, 1200, 1200, kind="window", sill_mm=900),
    ]
    d = door_plan(room, ops, _schedule())
    texts = sorted(t.text for t in d.items if type(t).__name__ == "Text")
    assert texts == ["01", "02", "104A", "104B"]
    layers = {s.layer for s in d.items}
    assert {"spaces/walls", "spaces/doors", "spaces/doors/labels"} <= layers
    # Without a schedule, only the door tags.
    d = door_plan(room, ops)
    assert sorted(t.text for t in d.items if type(t).__name__ == "Text") == ["104A", "104B"]


def test_camera_schedule_rows_bands_and_streams():
    from ictdesign.security.coverage import Placement
    from ictdesign.security.recording import Stream
    from ictdesign.security.sheets import camera_schedule
    from ictdesign.security.video import Camera, Mount

    m = Mount(height_m=3.0, tilt_deg=15)
    c1 = Placement(Camera("C1", h_px=2560, v_px=1440, hfov_deg=90), m, (0, 0))
    c2 = Placement(Camera("C2", h_px=640, v_px=480, hfov_deg=90), m, (0, 0))
    t = camera_schedule([c1, c2], streams=[Stream("C1", mbps=6)])
    rows = [r.split(",") for r in t.csv().splitlines()]
    assert [r[0] for r in rows[1:]] == ["C1", "C2"]
    # C2 serves no identify band; it has no stream, so its bit rate and storage are blank.
    assert rows[2][6] == ""
    assert rows[2][-2:] == ["", ""]
    assert rows[1][-1] == "1.94"


def test_camera_elevation_draws_bands_to_scale_and_labels_the_cut_one():
    from ictdesign.draw import Rect, Text
    from ictdesign.draw.legibility import check
    from ictdesign.security.coverage import COLORS
    from ictdesign.security.sheets import camera_elevation
    from ictdesign.security.video import Camera, Mount

    cam = Camera("C1", h_px=2560, v_px=1440, hfov_deg=90)
    d = camera_elevation(cam, Mount(height_m=3.0, tilt_deg=15))
    # Identify by hand: 2560 px / (250 px/m x 2 tan 45°) = 5.12 m slant to the face at 1.6 m,
    # so sqrt(5.12² - 1.4²) = 4.92 m along the floor.
    (identify,) = [r for r in d.items if isinstance(r, Rect) and r.fill == COLORS["identify"]]
    assert abs(identify.x + identify.w - 4925) < 5
    texts = [t.text for t in d.items if isinstance(t, Text)]
    assert "20.4-51.2 m, past the edge" in texts
    assert any(t.startswith("Head in view from 1.2 m") for t in texts)
    assert check(d) == []


def test_camera_elevation_steep_mount_stops_at_the_view_and_skips_the_figure():
    from ictdesign.draw import Text
    from ictdesign.security.sheets import camera_elevation
    from ictdesign.security.video import Camera, Mount

    cam = Camera("C1", h_px=2560, v_px=1440, hfov_deg=90)
    d = camera_elevation(cam, Mount(height_m=6.0, tilt_deg=60))
    texts = [t.text for t in d.items if isinstance(t, Text)]
    assert "9.2-10.1 m" in texts  # observe ends where the feet leave the top of the view
    assert not any("past the edge" in t for t in texts)


def test_set_hexagon_sits_beyond_the_door_tag_clear_of_its_leader():
    from ictdesign.draw.shapes import Line, Polygon

    room = walls(rect(0, 0, 6000, 4500))
    plan = [
        WallOpening(4, 915, 2134, offset_mm=600, hinge="end", swing="in", tag="104A"),
        WallOpening(1, 1830, 2134, leaves=2, hinge="end", swing="out", tag="104B"),
    ]
    d = door_plan(room, plan, _schedule())
    hexes = [it for it in d.items if isinstance(it, Polygon)]
    leaders = [it for it in d.items if isinstance(it, Line)]
    assert hexes and leaders
    for h in hexes:
        xs, ys = [p[0] for p in h.points], [p[1] for p in h.points]
        for ln in leaders:
            for t in (i / 20 for i in range(21)):
                x, y = ln.x1 + (ln.x2 - ln.x1) * t, ln.y1 + (ln.y2 - ln.y1) * t
                assert not (min(xs) < x < max(xs) and min(ys) < y < max(ys))


def test_door_schedule_gives_nominal_feet_and_inches():
    from ictdesign.security.sheets import _inches

    assert [_inches(mm) for mm in (915, 2134, 44.5, 1067, 2438, 1830)] == [
        "3'-0\"", "7'-0\"", '1-3/4"', "3'-6\"", "8'-0\"", "6'-0\"",
    ]  # fmt: skip
    assert _inches(3) == '1/8"' and _inches(0) == '0"'


def test_door_schedule_can_leave_inches_out():
    labels = [c.label for c in door_schedule(_schedule(), inches=False).columns]
    assert "Size (ft-in)" not in labels and "Width (mm)" in labels
