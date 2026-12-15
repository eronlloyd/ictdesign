import json

import pytest

from ictdesign import serialize
from ictdesign.lines import LineError
from ictdesign.network import pon
from ictdesign.network.pon import Odn, describe_odn, diagnose_odn, parse_odn
from ictdesign.serialize import SerializationError

PLAN = """
odn "Elm Street", olt OLT-1 at "CO 1"
fdh-1, 1:32, from OLT-1, 3 km, fdh at "FDH 1"
tap-1, 10/90, from fdh-1, 400 m, excess 0.5 dB, closure
t1, 1:4, from tap-1 port 0, 0 m, terminal
t2, 1:8, from tap-1 port 1, 250 m, extended, terminal at "Pole 7"
u1, 30/70, from fdh-1, 100 m, losses 5.6/1.9 dB, cabinet
ont-1, ont, from t1, 60 m
ont-2, ont, from t2 port 3, 1000 ft, telecom-room at "TR 2"
ont-3, ont, from u1 port 1, 20 m
"""


def a_plan() -> Odn:
    return parse_odn(PLAN)


def test_text_builds_the_plan():
    odn = a_plan()
    g = odn.graph
    assert (odn.name, odn.olt, odn.site) == ("Elm Street", "OLT-1", "CO 1")
    assert g.nodes["fdh-1"]["site"] == "FDH 1" and g.nodes["fdh-1"]["split"] == "1:32"
    assert g.nodes["tap-1"]["kind"] == "closure"
    assert g.nodes["t2"]["reach"] == "extended" and g.nodes["t2"]["site"] == "Pole 7"
    assert g.nodes["u1"]["port_loss_db"] == [5.6, 1.9]
    assert g.nodes["ont-2"]["kind"] == "telecom-room"
    edge = {(e.u, e.v): e.attrs for e in g.edges}
    assert edge["t2", "ont-2"]["port"] == 3
    assert edge["OLT-1", "fdh-1"]["length_m"] == 3000
    assert edge["t2", "ont-2"]["length_m"] == pytest.approx(304.8)
    assert odn.spare_legs() == {"fdh-1": 30, "t1": 3, "t2": 7, "u1": 1}
    assert pon.ont_budgets(g, root="OLT-1", write=False)["ont-1"].downstream.max_loss_db > 30


def test_text_round_trips():
    odn = a_plan()
    text = describe_odn(odn)
    assert parse_odn(text) == odn
    assert describe_odn(parse_odn(text)) == text
    assert "from tap-1 port 0" in text and "from t2 port 3" in text
    assert "from t1," in text  # a balanced parent filled in order needs no port


def test_json_round_trips_and_meets_its_schema():
    odn = a_plan()
    data = odn.to_dict()
    assert data["format"] == "ictdesign.odn" and data["schema"] == 1
    back = Odn.from_dict(json.loads(json.dumps(data)))
    assert back == odn and serialize.to_dict(back) == data
    assert serialize.from_dict(data) == odn
    shipped = json.loads(serialize.schema_file("odn").read_text(encoding="utf-8"))
    assert shipped == serialize.json_schema("odn")
    assert json.loads(odn.to_json()) == data


@pytest.mark.parametrize(
    ("change", "path"),
    [
        (lambda d: d.update(shade=1), "^unknown field"),
        (lambda d: d.update(olt=3), "^olt"),
        (lambda d: d.update(kind="hut"), "^kind"),
        (lambda d: d.update(legs={}), "^legs"),
        (lambda d: d["legs"].append(3), r"^legs\[8\]"),
        (lambda d: d["legs"][0].update(role="pole"), r"^legs\[0\]\.role"),
        (lambda d: d["legs"][0].update(color="red"), r"^legs\[0\]: unknown"),
        (lambda d: d["legs"][0].pop("length_m"), r"^legs\[0\]: a splitter needs"),
        (lambda d: d["legs"][1].update(parent="nowhere"), r"^legs\[1\]"),
    ],
)
def test_from_dict_names_what_is_wrong(change, path):
    data = a_plan().to_dict()
    change(data)
    with pytest.raises(SerializationError, match=path):
        Odn.from_dict(data)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("fdh-1, 1:32, from olt", "names the part"),
        ("fdh-1, 1:32, to olt, 3 km", "not where the part hangs from"),
        ("fdh-1, 1:32, from olt, three km", "not a length"),
        ("fdh-1, 1:32, from olt, 3 km, shiny", "not an option"),
        ("fdh-1, 1:32, from olt, 3 km, hut at X", "not a kind of site"),
        ("fdh-1, 1:32, from olt, 3 km, excess 0.5 dB", "balanced splitter"),
        ("tap-1, 10/90, from olt, 3 km, extended, excess 0.5 dB", "Extended reach"),
        ("fdh-1, 3 way, from olt, 3 km", "not a part"),
        ("ont-1, ont, from olt, 3 km, extended", "only a kind of site"),
        ("fdh-1, 1:128, from olt, 3 km", "G.671 sets no PON"),
        ('odn "x", olt', "not the OLT"),
        ('fdh-1, 1:8, from olt, 1 km | odn "x"', "first line only"),
        ("", "at least one"),
    ],
)
def test_diagnose(text, message):
    found = diagnose_odn(text)
    assert found and message in str(found[0])
    with pytest.raises(LineError):
        parse_odn(text)


def test_a_failed_parent_is_reported_once():
    found = diagnose_odn(
        "s1, 1:3, from olt, 1 km\nont-1, ont, from s1, 10 m\nont-2, ont, from s1, 10 m"
    )
    assert len(found) == 1 and found[0].line == 1
    assert diagnose_odn(PLAN) == []
