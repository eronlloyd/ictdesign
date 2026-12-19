"""Callouts anchored to OTDR events (#417): text named by event, placed clear of the others."""

import pytest

from ictdesign.draw import Line, Text
from ictdesign.optical.otdr.draw import OtdrDrawError, trace_drawing
from ictdesign.refsheets import otdr as sheet_otdr


def _trace():
    return sheet_otdr.traces()[1310]


def _labels(d):
    return [t for t in d.items if isinstance(t, Text) and t.title.startswith("Event ")]


def test_each_callout_is_written_and_joined_to_its_event():
    t = _trace()
    d = trace_drawing(t, callouts=sheet_otdr.callouts(t), table=False)
    texts = {t.text for t in _labels(d)}
    assert texts == set(sheet_otdr.callouts(t).values())
    leaders = [i for i in d.items if isinstance(i, Line) and i.meta.id.startswith("callout-")]
    assert sorted(int(i.meta.id.split("-")[1]) for i in leaders) == [e.index for e in t.events]


def test_no_callout_overlaps_another_or_covers_another_events_line():
    from ictdesign.draw.text import text_width

    t = _trace()
    d = trace_drawing(t, callouts=sheet_otdr.callouts(t), table=False)
    boxes = [(lb.x, lb.x + text_width(lb.text, lb.size), lb.y) for lb in _labels(d)]
    for i, (a0, a1, ay) in enumerate(boxes):
        for b0, b1, by in boxes[i + 1 :]:
            assert abs(ay - by) > 1.0 or a1 < b0 or b1 < a0
    xs = sorted({i.x1 for i in d.items if isinstance(i, Line) and i.meta.id.startswith("callout")})
    for a0, a1, _ in boxes:
        inside = [x for x in xs if a0 - 0.5 <= x <= a1 + 0.5]
        assert len(inside) <= 1  # only its own leader


def test_a_callout_for_an_event_the_trace_lacks_is_refused():
    with pytest.raises(OtdrDrawError):
        trace_drawing(_trace(), callouts={99: "Nowhere"})


def test_without_callouts_nothing_is_added():
    d = trace_drawing(_trace())
    assert not _labels(d)
