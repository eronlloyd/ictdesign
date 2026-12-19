import doctest
import importlib
from itertools import pairwise

from ictdesign.av.acoustics import BANDS_HZ, materials, mid_rt60_s, sti, target
from ictdesign.av.display import Image, farthest_viewer_mm, panels
from ictdesign.av.loads import Load, Zone, line_loss_db
from ictdesign.av.seating import (
    assistive_listening_required,
    layouts,
    row_clearance_required_mm,
    wheelchair_spaces_required,
)
from ictdesign.av.signal import transports
from ictdesign.precision import EPS
from ictdesign.refsheets import acoustics, displays, seating, sheet
from ictdesign.refsheets.acoustics import (
    example_room,
    example_rows,
    material_rows,
    sti_rows,
    target_rows,
)
from ictdesign.refsheets.displays import category_rows, panel_rows, panel_table
from ictdesign.refsheets.seating import access_rows, clearance_rows, layout_rows
from ictdesign.refsheets.speaker_lines import loading_rows, longest_run_m, run_rows, tap_rows
from ictdesign.refsheets.transports import example_label, transport_rows, transport_table


def test_module_doctests():
    assert doctest.testmod(displays).failed == 0
    assert doctest.testmod(seating).failed == 0
    assert doctest.testmod(acoustics).failed == 0
    assert doctest.testmod(importlib.import_module("ictdesign.refsheets.speaker_lines")).failed == 0
    assert doctest.testmod(importlib.import_module("ictdesign.refsheets.transports")).failed == 0


def test_panel_rows_match_discas_by_hand():
    rows = panel_rows()
    assert len(rows) == len(panels())
    # A 65 in 16:9 panel is 809 mm high: 3 % text reads to 200 x 0.03 x 809 mm = 4.85 m, and
    # 1080 rows at one arcminute each reach 809 / 1080 x 3438 mm = 2.58 m.
    row = next(r for r in rows if r[0] == "65")
    assert row[1] == "809"
    assert row[3] == "4.9"
    assert row[5] == "2.6"
    img = Image.from_diagonal(diagonal_in=65)
    assert float(row[4]) == round(farthest_viewer_mm(img.height_mm, element_height_pct=4) / 1e3, 1)
    # Bigger panels reach farther, by every method.
    assert all(float(a) < float(b) for r1, r2 in pairwise(rows)
               for a, b in zip(r1, r2, strict=True))  # fmt: skip
    assert len({r["id"] for r in panel_table().rows}) == len(rows)
    assert [r[2] for r in category_rows()] == ["7:1", "15:1", "50:1", "80:1"]


def test_seating_rows_come_from_the_library():
    assert [r[0] for r in layout_rows()] == [lay.name for lay in layouts()]
    rows = clearance_rows()
    assert rows[3] == ("20", f"{row_clearance_required_mm(20, 2):.0f}", "–")
    # 12 in plus 0.3 in for each seat over 14: a 30 seat row needs 16.8 in, 427 mm.
    assert rows[4][1] == "427"
    access = {r[0]: r for r in access_rows()}
    assert access["300"] == ("300", "5", "12", "3")
    assert int(access["2,000"][1]) == wheelchair_spaces_required(2000)
    assert int(access["2,000"][2]) == assistive_listening_required(2000)[0]


def test_the_sheets_fit_every_format():
    for slug in (
        "display-size",
        "seating-and-access",
        "room-acoustics",
        "speaker-lines",
        "av-transports",
    ):
        s = sheet(slug)
        assert s.category == "Physical security and A/V"
        assert all(not s.check(f) for f in s.formats)


def test_acoustics_rows_come_from_the_library():
    assert len(material_rows()) == len(materials()) + 1
    assert target_rows()[1] == ("Conference room", "0.3 to 0.6", "NC 30")
    # Sabine by hand: the bare 6 x 4.5 x 2.7 m room is 72.9 m3. At 500 Hz its absorption is
    # 27 m2 carpet x 0.14 + 27 m2 gypsum ceiling x 0.05 + 56.7 m2 gypsum walls x 0.05 = 7.97 m2,
    # so RT60 = 0.161 x 72.9 / 7.97 = 1.47 s.
    room = example_room("gypsum-ceiling", "gypsum-board")
    assert round(0.161 * 72.9 / (27 * 0.14 + 27 * 0.05 + 56.7 * 0.05), 2) == 1.47
    assert example_rows()[0][1] == mid_rt60_s(room)
    # Treating the room lowers it; panels on every wall take it under the target.
    times = [t for _, t in example_rows()]
    assert times == sorted(times, reverse=True)
    assert times[-1] < target("conference").min_rt60_s
    # More reverberation or more noise lowers the STI.
    first = sti_rows()[0]
    assert first[2].startswith(f"{sti([0.3] * len(BANDS_HZ), snr_db=15):.2f}")
    values = [[float(c.split()[0]) for c in r[1:]] for r in sti_rows()]
    assert all(a > b for r1, r2 in pairwise(values) for a, b in zip(r1, r2, strict=True))
    assert all(a < b for r in values for a, b in pairwise(r))


def test_speaker_line_rows_come_from_the_library():
    # A 4 W tap on 70.7 V: 70.7 squared over 4 is 1,250 ohms.
    assert tap_rows()[3][2] == "1,250"
    # At the longest run the zone loses exactly the 0.5 dB limit, by av.loads itself.
    run = longest_run_m(60, "16 AWG Cu")
    zone = Zone("Z", [Load(f"S{k}", tap_w=4) for k in range(15)], line="70v",
                cable="16 AWG Cu", length_m=run)  # fmt: skip
    assert abs(line_loss_db(zone) - 0.5) < EPS
    # Twice the load halves the run; 100 V runs twice as far as 70.7 V (100 / 70.7 squared).
    rows70, rows100 = run_rows("70v"), run_rows("100v")
    assert rows70[1][1:3] == ("375", "187")
    assert abs(longest_run_m(60, "16 AWG Cu", "100v") / run - (100 / 70.7) ** 2) < EPS
    assert len(rows100) == len(rows70)
    assert loading_rows()[1] == ("120", "96", "48", "24", "12")


def test_transport_rows_come_from_the_library():
    rows = transport_rows()
    assert len(rows) == len(transports()) == len(transport_table().rows)
    by_name = {r[1]: r for r in rows}
    hdbaset = next(t for t in transports() if t.slug == "hdbaset")
    assert by_name[hdbaset.name][3] == f"{hdbaset.max_length_m:g}"
    # Within a signal the rows run from the shortest reach to the longest.
    hdmi = [float(r[3]) for r in rows if r[0] == "HDMI"]
    assert hdmi == sorted(hdmi)
    c = example_label()
    assert c.source_end.startswith(c.number) and c.destination_end.startswith(c.number)
