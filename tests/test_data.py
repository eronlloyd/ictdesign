import tomllib
from importlib import resources

import pytest

from ictdesign import data
from ictdesign.data import DataError, required, rows, value

FILES = ["cables", "nema_ve1", "depth", "duraline", "microtrench_cover", "micro_cables",
         "fiber_colors", "connectors", "assemblies", "plugs", "joins", "fibers",
         "components", "interfaces", "inspection", "clearances", "racks",
         "copper_cables", "copper_links", "poe", "conductors", "circuits", "ups", "ampacity", "fmp",
         "podl", "ocp",
         "copper_interfaces", "copper_components", "copper_testing",
         "copper_pinouts", "sor", "device_numbers", "bonding", "backbone", "network",
         "optics", "form_factors", "specifications", "superpods", "capacity", "planning", "hatches",
         "linetypes", "pathway_components",
         "rf_bands", "rf_cables", "rf_passives",
         "antennas", "rf_materials", "rf_propagation", "erces", "outlets", "devices",
         "access_points", "drops", "firestop", "entrance", "enclosures", "room_sizing"]  # fmt: skip
TABLES = [("cables", "cable"), ("depth", "requirement"), ("duraline", "microduct"),
          ("duraline", "round"), ("duraline", "flat"), ("duraline", "flex"),
          ("microtrench_cover", "cover"), ("micro_cables", "micro_cable"),
          ("connectors", "connector"), ("assemblies", "assembly"), ("plugs", "plug"),
          ("joins", "join"), ("fibers", "fiber"), ("fibers", "cabling"),
          ("components", "attenuation_grade"), ("components", "return_loss_grade"),
          ("components", "splitter"), ("interfaces", "interface"),
          ("inspection", "criteria"), ("fiber_colors", "jacket"),
          ("clearances", "clearance"), ("clearances", "working_space"),
          ("copper_cables", "twisted_pair"), ("copper_cables", "temperature"),
          ("copper_cables", "cord"), ("copper_cables", "coax"),
          ("copper_links", "link"), ("copper_components", "connector"),
          ("copper_components", "splitter"), ("copper_interfaces", "interface"),
          ("copper_testing", "accuracy_level"),
          ("copper_pinouts", "pair"), ("copper_pinouts", "scheme"),
          ("copper_pinouts", "signal"), ("copper_pinouts", "poe"),
          ("poe", "pse_type"), ("poe", "power_class"), ("conductors", "material"),
          ("conductors", "size"), ("circuits", "rating_set"),
          ("circuits", "rule"), ("circuits", "dc_window"), ("ups", "mode"),
          ("ups", "factor"), ("ampacity", "ampacity"), ("ampacity", "adjustment"),
          ("ampacity", "small_conductor"), ("ampacity", "rule"), ("fmp", "rule"),
          ("fmp", "edition"), ("fmp", "cable_type"), ("fmp", "transmitter"), ("fmp", "receiver"),
          ("podl", "class"), ("ocp", "bus_window"), ("ocp", "shelf"), ("ocp", "rule"),
          ("poe", "nec_ampacity"), ("poe", "bundle_capacity"), ("poe", "installation"),
          ("device_numbers", "device"), ("bonding", "tbb_size"),
          ("bonding", "minimum"), ("bonding", "rule"), ("backbone", "limit"),
          ("network", "tier"), ("optics", "optic"), ("form_factors", "form_factor"),
          ("specifications", "specification"),
          ("superpods", "superpod"),
          ("capacity", "fluid"), ("capacity", "rule"),
          ("planning", "availability_class"), ("planning", "system"),
          ("planning", "default"), ("hatches", "hatch"), ("linetypes", "linetype"),
          ("rf_bands", "band"), ("rf_cables", "cable"),
          ("rf_passives", "splitter"), ("rf_passives", "coupler"),
          ("rf_passives", "hybrid"), ("antennas", "antenna"),
          ("rf_materials", "material"), ("rf_materials", "element"),
          ("rf_propagation", "site_general"),
          ("rf_propagation", "floor_loss"), ("rf_propagation", "inh"),
          ("erces", "profile"), ("outlets", "faceplate"), ("outlets", "mounting"),
          ("outlets", "work_area"), ("outlets", "link_rule"), ("devices", "device_type"),
          ("access_points", "access_point"), ("access_points", "radio"),
          ("drops", "rule"), ("drops", "media_cable"),
          ("firestop", "construction"), ("firestop", "penetrant"),
          ("entrance", "rule"), ("entrance", "media"),
          ("enclosures", "enclosure"), ("enclosures", "rule"),
          ("room_sizing", "tr_size"), ("room_sizing", "rule")]  # fmt: skip


@pytest.mark.parametrize("name", FILES)
def test_every_file_parses_and_says_what_it_is(name):
    text = resources.files(data).joinpath(f"{name}.toml").read_text(encoding="utf-8")
    assert text.startswith("#")  # a header comment: what it holds, units, sources
    assert tomllib.loads(text)


@pytest.mark.parametrize(("name", "table"), TABLES)
def test_every_row_cites_a_source_and_slugs_are_unique(name, table):
    found = rows(name, table)
    assert all(row["source"].strip() for row in found)
    keys = [row.get("slug") or (row["ways"], row["microduct"]) for row in found]
    assert len(keys) == len(set(keys))


def test_numbers_are_positive():
    for name, table in TABLES:
        for row in rows(name, table):
            for key, v in row.items():
                if key.endswith(("_dbm", "_dbc", "_dbi")) or key.startswith("cd_min"):
                    continue  # powers, PIM, gains and dispersion limits may be negative
                if name == "rf_materials" and key in ("b", "d"):
                    continue  # ITU-R P.2040 frequency exponents, zero where constant
                if name == "outlets" and key == "height_mm":
                    continue  # a floor box sits at the finished floor
                if isinstance(v, int | float) and not isinstance(v, bool):
                    assert v > 0, (name, table, key)


def test_value_takes_one_unit_and_converts():
    assert value({"od_in": 1}, "od", data.LENGTH_MM) == 25.4
    assert value({"od_mm": 3}, "od", data.LENGTH_MM) == 3
    assert value({}, "od", data.LENGTH_MM) is None
    with pytest.raises(DataError):
        value({"od_in": 1, "od_mm": 25.4}, "od", data.LENGTH_MM)
    with pytest.raises(DataError):
        value({"od_in": "1"}, "od", data.LENGTH_MM)


def test_a_row_without_a_source_is_refused(monkeypatch):
    monkeypatch.setattr(data, "load", lambda name: {"x": [{"slug": "a"}]})
    with pytest.raises(DataError, match="no source"):
        rows("anything", "x")


def test_required_gives_the_quantity_in_its_metric_unit():
    assert required({"slug": "duct", "od_in": 2.0}, "od", {"mm": 1, "in": 25.4}) == 50.8


def test_required_names_the_row_and_quantity_when_missing():
    with pytest.raises(DataError, match=r"duct: give od \(in mm, in\)\."):
        required({"slug": "duct"}, "od", {"mm": 1, "in": 25.4})
