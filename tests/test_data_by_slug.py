"""data.by_slug: rows keyed by slug, refusing missing and repeated slugs."""

import pytest

from ictdesign import data
from ictdesign.data import DataError, by_slug


def test_by_slug_keys_rows_in_file_order():
    found = by_slug("ups", "factor")
    assert list(found) == [r["slug"] for r in data.rows("ups", "factor")]
    assert found["aging"] is data.rows("ups", "factor")[0]


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ([{"source": "s"}], "row 1 has no slug"),
        ([{"slug": "a", "source": "s"}, {"slug": "a", "source": "s"}], "two rows with slug 'a'"),
    ],
)
def test_by_slug_refuses_bad_slugs(monkeypatch, table, message):
    monkeypatch.setattr(data, "load", lambda name: {"t": table})
    with pytest.raises(DataError, match=message):
        by_slug("x", "t")
