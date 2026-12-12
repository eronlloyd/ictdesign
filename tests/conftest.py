"""Shared pytest options: ``--netbox`` selects the live NetBox round trips (#303)."""

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--netbox",
        choices=("one", "all"),
        default=None,
        help="run the tests marked netbox against NETBOX_URL: 'one' runs the representative "
        "generation, 'all' runs every generation. Without it they are deselected.",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    scope = config.getoption("--netbox")
    keep, drop = [], []
    for item in items:
        mark = item.get_closest_marker("netbox")
        wanted = mark is None or scope == "all"
        wanted = wanted or (scope == "one" and mark is not None and mark.kwargs.get("one", False))
        (keep if wanted else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
