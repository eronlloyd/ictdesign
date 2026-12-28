"""A whole conduit route, and a run of J-hooks, reviewed by the same call as a tray's."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.ifc.model import ifc_model
from ictdesign.pathways.components import components, material_key
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.drops import PullBox
from ictdesign.pathways.review import Carried, ConduitRoute, HookRoute, RouteError, mark, route
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect

DUCT = Keepout("Duct", rect(7000, 0, 700, 2600), "duct", 2600, 3000)


def hall(*ways, keepouts=()):
    lay = Layout(Floor("Hall", rect(0, 0, 18000, 9000), ceiling_mm=3300, keepouts=list(keepouts)))
    lay.pathways += ways
    return lay


def conduit(*points, kind="emt-53", name="C"):
    return Pathway(name, points, 55.8, 2800, product=f"conduit:{kind}")


def hooks(*points, size=2, name="H", z=2700):
    return Pathway(name, points, size * 25.4, z, product=f"generic:jhook-{size}")


def found(lay, name, **kw):
    return {i.problem.kind: i for i in route(lay, name).review(Carried(**kw))}


def test_a_good_conduit_has_no_issues():
    lay = hall(conduit((500, 1000), (9000, 1000), (9000, 5000)))
    r = route(lay, "C")
    assert isinstance(r, ConduitRoute)
    assert r.review(Carried(cables={"C": [CableLine.of("cat6a", 10)]})) == []


def test_a_conduits_issues_are_in_their_places():
    lay = hall(conduit((500, 1500), (16000, 1500), (16000, 4500), kind="pvc40-53"), keepouts=[DUCT])
    got = found(lay, "C", cables={"C": [CableLine.of("cat6a", 30)]}, high_c=40)
    assert set(got) == {"conduit-obstructed", "conduit-fill", "expansion"}
    assert got["conduit-obstructed"].shape == "area"
    assert got["conduit-obstructed"].at[0] == pytest.approx(7350)
    assert "PVC40 78" in got["conduit-fill"].problem.message
    assert mark(pathway_plan(lay), list(got.values())).items


def test_a_pull_box_ends_a_pull():
    lay = hall(conduit((500, 1000), (6000, 1000), (6000, 4000), (12000, 4000), (12000, 8000)))
    assert set(found(lay, "C")) == {"pull"}
    lay.pathway_items.append(PullBox("PB-1", 9000, 4000, "C"))
    assert found(lay, "C") == {}


def test_hooks_are_reviewed_by_their_count_and_what_is_in_the_way():
    lay = hall(hooks((500, 2000), (15000, 2000)), keepouts=[DUCT])
    assert isinstance(route(lay, "H"), HookRoute)
    got = found(lay, "H", cables={"H": [CableLine.of("cat6a", 60)]})
    assert set(got) == {"hook-count", "hook-obstructed"}


def test_a_shared_bracket_counts_the_other_systems_cables():
    lay = hall(hooks((500, 2000), (9000, 2000), size=4, name="Data"),
               hooks((500, 2000), (9000, 2000), size=4, name="Security", z=2500))  # fmt: skip
    cables = {n: [CableLine.of("cat6a", 95)] for n in ("Data", "Security")}
    alone = found(lay, "Data", cables={"Data": cables["Data"]}, held_by="rod-clip", maker="eaton")
    both = found(lay, "Data", cables=cables, held_by="rod-clip", maker="eaton")
    assert "fastener-load" not in alone and "fastener-load" in both


def test_two_kinds_of_pathway_are_not_one_route():
    lay = hall(conduit((500, 1000), (6000, 1000)), hooks((500, 2000), (6000, 2000)))
    with pytest.raises(RouteError, match="tray, raceway, conduit, hook"):
        route(lay, ["C", "H"])


def test_a_hook_is_drawn_as_wide_as_it_is():
    lay = hall(hooks((500, 2000), (1600, 2000), size=4))
    model = ifc_model(lay, detail="fine")
    [first, *_] = [e for e in model.elements if e.key.startswith("pathway:H:hook")]
    hook, rod = first.geometry
    across = [y for _, y, _ in hook.points]
    assert max(across) - min(across) == pytest.approx(101.6 + 14, abs=4)  # its seat, sheet and lip
    assert min(z for _, _, z in hook.points) == pytest.approx(0, abs=0.1)
    assert rod.path[-1][2] == 600  # up to the ceiling


def test_hooks_and_elbows_are_on_the_plan():
    lay = hall(conduit((500, 1000), (6000, 1000), (6000, 4000), kind="pvc40-53"),
               hooks((500, 6000), (3000, 6000)))  # fmt: skip
    titles = [getattr(i, "title", "") or "" for i in pathway_plan(lay).items]
    hooked = sum(c.kind == "jhook" for c in components(lay))
    assert sum("J-hook" in t for t in titles) == 2 * hooked
    assert any("elbow" in t for t in titles)
    assert {material_key(c.product) for c in components(lay) if c.pathway == "C"} == {"pvc"}
