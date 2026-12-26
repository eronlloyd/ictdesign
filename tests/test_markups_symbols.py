"""Symbols, numbered labels and the legend of counts on a design (#1031)."""

import pytest

from ictdesign import serialize
from ictdesign.draw import Drawing
from ictdesign.draw.svg import to_svg
from ictdesign.markups.design import DesignMarkup, DesignMarkupError, DesignMarkups, numbered
from ictdesign.markups.symbols import SYMBOLS, LegendRow, draw_symbol, legend, next_label


def count(number, n, **more):
    return DesignMarkup(number, "count", tuple((i * 1000.0, 0.0) for i in range(n)), **more)


def test_every_symbol_draws_inside_its_size():
    for symbol in SYMBOLS:
        shapes = draw_symbol(symbol, 50, 50, 20)
        x0, y0, x1, y1 = Drawing(items=shapes).bounds()
        assert (x0 >= 38, y0 >= 38, x1 <= 62, y1 <= 62) == (True,) * 4, symbol
        assert "<svg" in to_svg(Drawing(items=shapes))
    with pytest.raises(DesignMarkupError, match="not a symbol"):
        draw_symbol("teapot", 0, 0, 1)


def test_labels_count_up():
    assert numbered("301-9", 2) == ("301-9", "301-10")
    assert count(1, 2, label="CAM-099").labels == ("CAM-099", "CAM-100")
    assert count(1, 2).labels == ()
    for wrong in ({"label": "AP"}, {"symbol": "teapot"}):
        with pytest.raises(DesignMarkupError):
            count(1, 1, **wrong)
    with pytest.raises(DesignMarkupError, match="Only a count"):
        DesignMarkup(1, "dot", ((0, 0),), symbol="outlet")


def test_the_legend_adds_up_what_is_open():
    found = [
        count(1, 3, comment="Ceiling tiles to lift"),
        count(2, 2, symbol="camera", label="C-1"),
        count(3, 4, symbol="outlet"),
        count(4, 1, symbol="camera", label="C-3"),
        count(7, 1, symbol="camera", label="C-9"),
        count(5, 9, symbol="outlet", status="closed"),
        DesignMarkup(6, "dot", ((0, 0),), comment="Not a count"),
    ]
    assert legend(found) == [
        LegendRow("outlet", "Telecommunications outlet", 4),
        LegendRow("camera", "Camera", 4, "C-1 to C-3, C-9"),
        LegendRow("", "Ceiling tiles to lift", 3),
    ]


def test_a_sequence_goes_on_from_the_highest():
    used = [count(1, 2, label="AP-09"), count(2, 1, label="AP-02"), count(3, 1, label="C-50")]
    assert next_label(used, "AP-01") == "AP-11"
    assert next_label(used, "TO-01") == "TO-01"
    assert next_label(used, "AP-01", ["AP-20", "AP-", "TO-1"]) == "AP-21"


def test_they_are_kept():
    kept = DesignMarkups((count(1, 2, symbol="speaker", label="S-1"),))
    assert serialize.loads(serialize.dumps(kept)) == kept


def test_a_markup_names_its_photos():
    one = DesignMarkup(1, "dot", ((0, 0),), photos=("photos/1.jpg",))
    kept = DesignMarkups((one,))
    assert serialize.loads(serialize.dumps(kept)) == kept
    for path in ("", "/etc/x.jpg", "photos/../x.jpg"):
        with pytest.raises(DesignMarkupError, match="A photo is a path"):
            DesignMarkup(1, "dot", ((0, 0),), photos=(path,))
