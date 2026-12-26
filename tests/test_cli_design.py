"""``ictutils design`` and ``api.design_from_drawing``: the design a drawing carries."""

import base64
import io
import json

import pytest

from ictdesign import api, package, serialize
from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.design import Design, add_rack, connect, cross_connect, place
from ictdesign.draw import embed
from ictdesign.draw.dxf import read_parts, to_dxf
from ictdesign.draw.pdf import pdf_file
from ictdesign.draw.png import png_file
from ictdesign.draw.svg import svg_file


def design(name="Level 1"):
    d = add_rack(Design(name), "A", "generic-4-post-42u")
    d = place(d, "A", "fiber-enclosure-1u", 40, name="FP-A1")
    d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
    return connect(d, "FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")


D = design()
SHEET = cross_connect(D).drawing()
WRITERS = {
    "pdf": lambda **k: pdf_file(SHEET, **k),
    "svg": lambda **k: svg_file(SHEET, **k),
    "dxf": lambda **k: to_dxf(SHEET, **k),
    "png": lambda **k: png_file(SHEET, dpi=50, **k),
}


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["design", *map(str, argv)], out, err, io.StringIO())
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("kind", WRITERS)
def test_show_save_and_strip(kind, tmp_path):
    f, saved, bare = tmp_path / f"a.{kind}", tmp_path / "d.json", tmp_path / f"b.{kind}"
    f.write_bytes(WRITERS[kind](design=D))
    code, out, _ = run(f, "--fail-on-change")
    assert code == PASS and "design “Level 1”: 1 rack, 2 devices, 1 cable" in out
    assert run(f, "-o", saved, "--strip", bare)[0] == PASS
    assert serialize.load(saved) == D
    code, out, _ = run(bare)
    assert code == FAIL and "carries no design" in out
    assert run(bare, "--strip", tmp_path / "c")[0] == PASS  # nothing to take out


def test_json_and_an_edited_drawing(tmp_path):
    f = tmp_path / "a.svg"
    f.write_bytes(svg_file(SHEET, design=D).replace(b"FP-A1</text>", b"FP-B9</text>"))
    code, out, _ = run(f, "--json")
    (said,) = json.loads(out)["designs"]
    assert code == PASS and said["matches"] is False and said["id"] == embed.record_id(D)
    assert said["records"][0]["model"] == "design"
    assert run(f, "--fail-on-change")[0] == FAIL
    assert "changed since" in run(f)[1]
    assert json.loads(run(f, "-o", "-")[1])["name"] == "Level 1"


def test_parts_are_stripped_when_asked(tmp_path):
    f, bare = tmp_path / "a.dxf", tmp_path / "b.dxf"
    f.write_bytes(to_dxf(SHEET, design=D))
    run(f, "--strip", bare)
    assert read_parts(bare)
    run(f, "--strip", bare, "--parts")
    assert not read_parts(bare)
    code, _, err = run(f, "--parts")
    assert code == USAGE and "--strip" in err


def test_several_records_and_several_designs(tmp_path):
    f, ict = tmp_path / "a.png", tmp_path / "a.ict"
    rack = serialize.from_dict(serialize.to_dict(cross_connect(D).racks[0]))
    f.write_bytes(png_file(SHEET, dpi=50, design=[D, rack]))
    code, _, err = run(f, "-o", tmp_path / "a.json")
    assert code == USAGE and ".ict" in err
    assert run(f, "-o", ict)[0] == PASS and package.load(ict).only("design") == D
    f.write_bytes(embed.into_png(png_file(SHEET, dpi=50, design=D), design("Level 2")))
    code, _, err = run(f, "-o", tmp_path / "a.json")
    assert code == USAGE and "--id" in err
    wanted = embed.record_id(design("Level 2"))
    label = f"ict-{wanted[:4]}-{wanted[4:8]}-{wanted[8:]}"
    assert run(f, "-o", tmp_path / "a.json", "--id", label)[0] == PASS
    assert serialize.load(tmp_path / "a.json").name == "Level 2"
    assert run(f, "--id", "nope")[0] == USAGE


def test_input_it_cannot_use(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("hello")
    assert run(f)[0] == USAGE and "Not a PDF" in run(f)[2]
    assert run(tmp_path / "none.pdf")[0] == USAGE
    assert run(f, "-o", "-", "--json")[0] == USAGE


@pytest.mark.parametrize("kind", WRITERS)
def test_an_agent_gets_the_design_back(kind):
    data = WRITERS[kind](design=D)
    r = api.design_from_drawing(
        data.decode() if kind == "svg" else base64.encodebytes(data).decode()
    )
    assert r["ok"] and r["matches"] is True and r["id"] == embed.record_id(D)
    assert serialize.from_dict(r["design"]) == D
    assert api.design_check(r["design"])["ok"]
    json.dumps(r)


def test_what_an_agent_is_told(monkeypatch):
    edited = svg_file(SHEET, design=D).decode().replace("FP-A1</text>", "FP-B9</text>")
    r = api.design_from_drawing(edited)
    assert r["ok"] and [p["kind"] for p in r["problems"]] == ["drawing"]

    def message(data):
        r = api.design_from_drawing(data)
        assert not r["ok"]
        return r["problems"][0]["message"]

    assert "carries no design" in message(svg_file(SHEET).decode())
    assert "neither" in message("not base64!")
    assert "Not a PDF" in message(base64.b64encode(b"hello").decode())
    both = embed.into_png(png_file(SHEET, dpi=50, design=D), design("Level 2"))
    assert "2 designs" in message(base64.b64encode(both).decode())
    rack = cross_connect(D).racks[0]
    assert "no design document" in message(svg_file(SHEET, design=rack).decode())
    packed = svg_file(SHEET, design=D, packed=True).decode()
    monkeypatch.setattr(api, "MAX_FILE_CHARS", len(packed) - 1)
    with pytest.raises(api.ApiError, match="limit"):
        api.design_from_drawing(packed)


def test_a_design_that_unpacks_past_the_limit_is_refused():
    for data in (WRITERS[k](design=D) for k in ("pdf", "dxf", "png")):
        with pytest.raises(embed.EmbedError, match="more than 100 bytes"):
            embed.read_designs(data, max_bytes=100)
