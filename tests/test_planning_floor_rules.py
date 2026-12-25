"""Rule files for hall layouts: reading them, changing them, and judging studies by them."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.planning.floor import rules as R
from ictdesign.routing.catalog import hall
from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, tray_study
from ictdesign.spaces.keys import rack_name

HEAD = 'format = "ictdesign.layout-rules"\nschema = 1\nname = "Test"\n'
AISLE = """
[[setting]]
id = "aisle-min"
name = "Narrowest aisle"
value = 1829
unit = "mm"
basis = "owner"
tied_to = "ADA 403.5.1, 36 in clear width: twice"
why = "6 ft between rows"
ask = "owner"
try = [1524, 1676]
"""
FILL = """
[[limit]]
id = "fill"
name = "Fullest tray"
measure = "tray_fill_pct"
at_most = 50
basis = "standard"
source = "TIA-569"
why = "Room to add cables"
ask = "nobody"
"""
CORD = """
[[goal]]
id = "cord"
name = "Average cable length"
measure = "cable_length_m"
args = {stat = "mean"}
want = "least"
"""


def study(near=100, far=100):
    return tray_study(
        hall(2, 3),
        [TrayAssembly("Cat 6A", CableLine.of("cat6a", 1))],
        [TrayRoute("Near", "R000", "R001"), TrayRoute("Far", "R000", "R102")],
        [Load("Cat 6A", "Near", near), Load("Cat 6A", "Far", far)],
    )


def limit(measure, side, args="{}"):
    return R.loads(
        f'{HEAD}[[limit]]\nid = "x"\nname = "X"\nmeasure = "{measure}"\n{side}\nargs = {args}\n'
        'basis = "owner"\ntied_to = "A code"\nwhy = "A test"\nask = "owner"\n'
    )


# --- files ---


def test_a_file_gives_its_rules():
    r = R.loads(HEAD + AISLE + FILL + CORD)
    assert r.value("aisle-min") == 1829
    assert r.settings[0].tries == (1524, 1676)
    assert r.value("fill") == 50
    assert [g.id for g in r.goals] == ["cord"]


def test_everything_wrong_is_listed_at_once():
    text = (AISLE.replace('basis = "owner"', 'basis = "rumor"') + FILL.replace("at_most", "atmost")
            + CORD.replace("cable_length_m", "beauty"))  # fmt: skip
    with pytest.raises(R.RuleError) as e:
        R.loads(text)
    said = str(e.value)
    for part in ("format must be", "schema must be", "give the rules a name",
                 "aisle-min: basis is one of", "fill: atmost is not a field",
                 "fill: give one number", "cord: no measure is called beauty"):  # fmt: skip
        assert part in said


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ('source = "TIA-569"\n', "", "needs a source"),
        ("at_most = 50", "at_most = 50\nat_least = 1", "give one number"),
        ("at_most = 50", 'at_most = "50"', "give one number"),
        ("at_most = 50", "at_most = true", "give one number"),
        ("at_most = 50", "at_most = 50\nargs = {tier = 1}", "takes no tier"),
        ('"tray_fill_pct"', '"gap_m"\nargs = {a = "R0*"}', "gap_m needs b"),
        ('basis = "standard"', 'basis = "owner"', "say what it is tied_to"),
        ('basis = "standard"', 'basis = "assumed"\ntied_to = " "', "say what it is tied_to"),
        ('id = "fill"', "", "limit 1: has no id"),
        ('why = "Room to add cables"', "", "has no why"),
    ],
)
def test_a_rule_that_cannot_be_used_says_why(old, new, said):
    with pytest.raises(R.RuleError, match=said):
        R.loads(HEAD + FILL.replace(old, new))


def test_an_id_is_used_once_and_a_fixed_setting_has_nothing_to_try():
    with pytest.raises(R.RuleError, match="aisle-min: used twice"):
        R.loads(HEAD + AISLE + AISLE)
    with pytest.raises(R.RuleError, match="nothing to try"):
        R.loads(HEAD + AISLE.replace('ask = "owner"', 'ask = "nobody"'))
    with pytest.raises(R.RuleError, match="under its own"):
        R.loads(HEAD + AISLE.replace("[[setting]]", "[setting]"))


def write(folder, **files):
    for name, text in files.items():
        (folder / f"{name}.toml").write_text(text)


def test_a_project_holds_only_what_differs(tmp_path):
    write(tmp_path, base=HEAD + AISLE + CORD,
          job=f'extends = "base.toml"\nname = "Job"\n{FILL}\n'
              '[[setting]]\nid = "aisle-min"\nvalue = 1676\nwhy = "Agreed"\n')  # fmt: skip
    r = R.load(tmp_path / "job.toml")
    assert (r.name, r.value("aisle-min"), r.settings[0].name) == ("Job", 1676, "Narrowest aisle")
    assert [x.id for x in (*r.limits, *r.goals)] == ["fill", "cord"]


def test_a_project_cannot_change_a_fixed_rule_but_may_repeat_it(tmp_path):
    write(tmp_path, base=HEAD + FILL,
          job='extends = "base.toml"\n[[limit]]\nid = "fill"\nat_most = 60\n',
          sly='extends = "base.toml"\n[[limit]]\nid = "fill"\nask = "me"\n',
          same='extends = "base.toml"\n[[limit]]\nid = "fill"\nat_most = 50\n')  # fmt: skip
    for name in ("job", "sly"):
        with pytest.raises(R.RuleError, match=r"fill is fixed in base\.toml"):
            R.load(tmp_path / f"{name}.toml")
    assert R.load(tmp_path / "same.toml") == R.load(tmp_path / "base.toml")


def test_a_limit_can_turn_from_at_most_to_at_least(tmp_path):
    base = FILL.replace('"nobody"', '"owner"')
    write(tmp_path, base=HEAD + base,
          job='extends = "base.toml"\n[[limit]]\nid = "fill"\nat_least = 10\n')  # fmt: skip
    x = R.load(tmp_path / "job.toml").limits[0]
    assert (x.at_most, x.at_least) == (None, 10)


def test_files_that_cannot_be_followed(tmp_path):
    write(tmp_path, a='extends = "b.toml"', b='extends = "a.toml"', c='extends = "gone.toml"',
          d="name = ")  # fmt: skip
    for name, said in (("a", "extends itself"), ("c", "can't be read"), ("d", "as TOML")):
        with pytest.raises(R.RuleError, match=said):
            R.load(tmp_path / f"{name}.toml")
    with pytest.raises(R.RuleError, match="read them with load"):
        R.loads('extends = "a.toml"')


# --- changing ---


def test_a_change_gives_new_rules_and_a_new_digest():
    r = R.loads(HEAD + AISLE + FILL.replace('"nobody"', '"owner"'))
    s = r.changed("aisle-min", 1676).changed("fill", 40)
    assert (r.value("aisle-min"), r.value("fill")) == (1829, 50)
    assert (s.value("aisle-min"), s.value("fill")) == (1676, 40)
    assert s.digest != r.digest
    assert s.changed("aisle-min", 1829).changed("fill", 50).digest == r.digest


def test_a_change_that_is_not_allowed():
    r = R.loads(HEAD + AISLE + FILL)
    with pytest.raises(R.RuleError, match="fill is fixed: Room to add cables"):
        r.changed("fill", 60)
    with pytest.raises(R.RuleError, match=r"no setting or limit called aisle; there are: aisle"):
        r.changed("aisle", 1)
    with pytest.raises(R.RuleError, match="not a number"):
        r.changed("aisle-min", "narrow")


# --- judging ---


@pytest.mark.parametrize(
    ("value", "most", "least"),
    [(49.99, True, False), (50.0, True, True), (50 + 1e-12, True, True), (50.01, False, True)],
)
def test_a_limit_is_met_at_the_limit(value, most, least):
    assert limit("racks", "at_most = 50").limits[0].met(value) is most
    assert limit("racks", "at_least = 50").limits[0].met(value) is least


def test_a_broken_limit_names_the_rule_its_source_and_who_can_change_it():
    fixed = R.loads(HEAD + FILL).judge(study(0, 400))
    assert not fixed.ok
    p = fixed.problems[0]
    assert (p.kind, p.severity, p.source) == ("fill", "error", "TIA-569")
    assert p.message == "Fullest tray is 60.8 %; the limit is at most 50 %. It is fixed."
    assert R.loads(HEAD + FILL).judge(study(0, 300)).ok


def test_a_rule_of_ours_says_what_it_is_tied_to():
    ours = FILL.replace('"standard"\nsource = ', '"owner"\ntied_to = ')
    p = R.loads(HEAD + ours).judge(study(0, 400)).problems[0]
    assert p.source == "owner, tied to TIA-569"


def test_cable_length_counts_each_cable_once():
    """By hand: 3 cables on the near route and 1 on the far one."""
    s = study(3, 1)
    near, far = (s.routes[r].length_mm / 1000 for r in ("Near", "Far"))
    got = {k: R.cable_length_m(s, stat=k) for k in ("max", "mean", "total")}
    assert got == pytest.approx({"max": far, "mean": (3 * near + far) / 4,
                                 "total": 3 * near + far})  # fmt: skip
    assert R.cable_length_m(s, assembly="Fiber*") == 0
    with pytest.raises(R.RuleError, match="x: cable_length_m: stat is max, mean or total"):
        limit("cable_length_m", "at_most = 1", '{stat = "median"}').judge(s)


def test_fill_can_be_asked_of_some_trays():
    s = study(0, 400)
    assert R.tray_fill_pct(s, pathway="Row *") == max(
        f.fill_pct for f in s.fills() if f.pathway.startswith("Row")
    )
    assert R.tray_fill_pct(s, pathway="Nowhere") == 0
    assert R.tray_fill_pct(s, tray_tier=2) == 0


def test_the_share_of_a_limit_is_the_fill_over_the_trays_own_limit():
    s = study(0, 400)
    assert R.limit_used_pct(s) == pytest.approx(
        100 * R.tray_fill_pct(s) / s.fills()[0].limit_pct, abs=0.02
    )
    assert R.limit_used_pct(s, tray_tier=2) == 0


def test_the_gap_is_between_the_nearest_racks():
    """By hand, from the footprints of the hall's racks."""
    s = study()
    box = {rack_name(s.layout, r): r.box_mm for r in s.layout.racks}
    a, b, c = box["R000"], box["R002"], box["R102"]
    assert R.gap_m(s, "R000", "R002") == pytest.approx((b[0] - a[2]) / 1000)
    dx, dy = c[0] - a[2], c[1] - a[3]
    assert R.gap_m(s, "R000", "R102") == pytest.approx((dx * dx + dy * dy) ** 0.5 / 1000)
    assert R.gap_m(s, "R0*", "R00*") == 0
    assert R.racks(s) == 6
    assert R.racks(s, name="R0*") == 3
    with pytest.raises(R.RuleError, match="x: gap_m: no rack is called 'MDA"):
        limit("gap_m", "at_least = 20", '{a = "MDA-A*", b = "R0*"}').judge(s)


def test_ranking_puts_limits_before_goals_and_keeps_ties_in_order():
    r = R.loads(HEAD + FILL + CORD)
    over, short, long, twin = study(400, 0), study(200, 10), study(10, 200), study(200, 10)
    got = [j.subject for j in R.rank(r, [over, long, short, twin])]
    assert [next(i for i, s in enumerate((over, long, short, twin)) if s is g) for g in got] == [
        2, 3, 1, 0]  # fmt: skip


def test_the_first_goal_decides_and_most_is_most():
    most = CORD.replace('"cord"', '"total"').replace('"mean"', '"total"').replace("least", "most")
    r = R.loads(HEAD + most + CORD)
    few, many = study(10, 0), study(10, 10)
    assert R.rank(r, [few, many])[0].subject is many


# --- measures ---


def test_a_new_measure_needs_no_change_to_the_rules(monkeypatch):
    monkeypatch.setattr(R, "_MEASURES", dict(R._MEASURES))

    @R.measure("cables")
    def cables(s, route="*"):
        return sum(x.quantity for x in s.loads if route in ("*", x.route))

    assert R.measures()["cables"].args == ("route",)
    r = limit("cables", "at_most = 99", '{route = "Far"}')
    assert [r.judge(study(500, n)).ok for n in (99, 100)] == [True, False]
    assert R.measure("cables")(cables) is cables  # run again, as a notebook does

    def racks(s):
        return 0

    with pytest.raises(R.RuleError, match="already a measure called racks"):
        R.measure("racks")(racks)
