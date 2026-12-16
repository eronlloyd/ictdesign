"""Length-limited search and severity classes (#605, R10)."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.routing import RoutingError, build, explain, shortest
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import _loop, fixture
from ictdesign.routing.rules import Rules, rule_rows
from ictdesign.routing.verify import verify
from ictdesign.spaces.floor import Keepout, rect


def _s2():
    f = fixture("S2")
    return f, build(f.layout), f.make_rules()


def test_a_limit_takes_the_cheapest_route_within_it_not_the_cheapest_route():
    f, g, rules = _s2()
    cheapest = shortest(g, f.a, f.b, rules=rules)  # round the south, clear of the busway
    near = shortest(g, f.a, f.b)  # the north, beside the busway
    assert near.length_mm < cheapest.length_mm
    held = shortest(g, f.a, f.b, rules=rules, max_length_mm=near.length_mm)
    assert held.length_mm <= near.length_mm and held.nodes == near.nodes
    assert held.cost.cost_mm > cheapest.cost.cost_mm  # it pays the separation penalty
    assert {x.rule for x in held.findings} == {"power-separation"}
    assert verify(held, f.layout) == []


def test_a_limit_the_cheapest_route_meets_changes_nothing_but_the_stamp():
    f, g, rules = _s2()
    free = shortest(g, f.a, f.b, rules=rules)
    held = shortest(g, f.a, f.b, rules=rules, max_length_mm=free.length_mm)
    assert (held.nodes, held.cost) == (free.nodes, free.cost)
    assert held.stamp != free.stamp  # the limit is part of the request


def test_the_limit_counts_the_slack_and_says_when_nothing_fits():
    f, g, rules = _s2()
    near = shortest(g, f.a, f.b)
    with pytest.raises(RoutingError, match=r"9\.3 m or shorter"):
        shortest(g, f.a, f.b, rules=rules, slack_mm=1, max_length_mm=near.length_mm)
    with pytest.raises(RoutingError, match="or shorter"):
        shortest(g, f.a, f.b, max_length_mm=1000)


def test_the_limited_search_matches_every_route_it_could_take():
    # on the loop the only ways are north and south: each limit picks the cheapest that fits
    f, g, rules = _s2()
    routes = {shortest(g, f.a, f.b, rules=rules, avoid=frozenset({k})).nodes:
              shortest(g, f.a, f.b, rules=rules, avoid=frozenset({k}))
              for k in ("pathway:North:1", "pathway:South:1")}  # fmt: skip
    for limit in sorted({r.length_mm for r in routes.values()}):
        fits = [r for r in routes.values() if r.length_mm <= limit]
        best = min(fits, key=lambda r: (r.cost, r.nodes))
        assert shortest(g, f.a, f.b, rules=rules, max_length_mm=limit).nodes == best.nodes


def test_assign_keeps_each_cables_limit_and_names_it_when_it_blocks():
    f, g, rules = _s2()
    near = shortest(g, f.a, f.b)
    line = CableLine.of("cat6a", 1)
    reqs = [Request("free", f.a, f.b, line), Request("held", f.a, f.b, line,
                                                     max_length_mm=near.length_mm),
            Request("short", f.a, f.b, line, max_length_mm=1000)]  # fmt: skip
    done = assign(g, f.layout, reqs, rules=rules)
    assert done.route("held").length_mm <= near.length_mm
    assert done.route("free").length_mm > near.length_mm
    short = next(p for p in done.placed if p.request.name == "short")
    assert short.route is None and "length" in short.conflict


def test_exact_keeps_the_limit_too():
    pytest.importorskip("ortools")
    from ictdesign.routing.exact import solve

    f, g, rules = _s2()
    near = shortest(g, f.a, f.b)
    line = CableLine.of("cat6a", 1)
    got = solve(g, f.layout, [Request("held", f.a, f.b, line, max_length_mm=near.length_mm)],
                rules=rules)  # fmt: skip
    assert got.assignment.route("held").nodes == near.nodes


def _lit(kind: str, south_mm: float = 1600):
    """The loop with a fixture over the north tray, 100 mm above it; the south way is
    ``2 * (south_mm - 800)`` mm longer."""
    lay = _loop(south_mm)
    lay.floor.keepouts.append(Keepout(f"{kind.title()} 1", rect(4000, 600, 600, 300), kind,
                                      2500, 2600))  # fmt: skip
    return lay


def test_every_check_row_has_a_severity_and_minor_ones_a_penalty():
    rows = rule_rows()
    for slug, row in rows.items():
        if row["kind"] == "check":
            assert row["severity"] in ("major", "minor"), slug
            if row["severity"] == "minor":
                assert row["penalty_mm"] > 0, slug
    assert rows["lighting-clearance"]["severity"] == "minor"
    assert rows["sprinkler-clearance"]["severity"] == "major"


def _route(lay):
    return shortest(build(lay), "rack:A01", "rack:A02", rules=Rules(lay))


def test_a_minor_problem_costs_its_penalty_and_no_more():
    # 6.4 m farther round the south: more than the 3 m a minor problem costs, so it stays
    stays = _route(_lit("lighting", south_mm=4000))
    assert [(x.rule, x.severity) for x in stays.findings] == [("lighting-clearance", "minor")]
    assert stays.cost.violations == 0
    assert stays.cost.cost_mm == stays.cost.length_mm + 3000
    lay = _lit("lighting", south_mm=4000)
    said = explain(build(lay), "rack:A01", "rack:A02", rules=Rules(lay), alternatives=0)
    assert "Problem (minor)" in said.text()
    # 1.6 m farther round: less than 3 m, so it goes round
    goes = _route(_lit("lighting"))
    assert goes.findings == () and goes.length_mm == stays.length_mm + 1600


def test_a_major_problem_outranks_any_length():
    far = _route(_lit("sprinkler", south_mm=4000))
    assert far.findings == () and far.cost.violations == 0
    assert far.length_mm == _route(_lit("lighting", south_mm=4000)).length_mm + 6400


def test_an_unknown_severity_is_refused():
    from ictdesign.errors import ICTDesignError

    rows = rule_rows()
    rows["lighting-clearance"] = {**rows["lighting-clearance"], "severity": "mild"}
    lit = _lit("lighting")
    with pytest.raises(ICTDesignError, match="severity"):
        shortest(build(lit), "rack:A01", "rack:A02", rules=Rules(lit, rows=rows))
