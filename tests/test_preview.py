"""The live preview: runs on save, keeps the last good drawing, and answers this computer only."""

import http.client
import json
import threading

import pytest

from ictdesign.cli import main
from ictdesign.preview import Preview, PreviewError, serve

DRAWS = """from pathlib import Path
Path("plan.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><!-- {0} --></svg>')
Path("made.json").write_text("{0}")
print("run {0}")
"""


@pytest.fixture
def design(tmp_path):
    path = tmp_path / "library.py"
    path.write_text(DRAWS.format("one"))
    return path


def test_it_shows_what_the_file_wrote_and_printed(design):
    run = Preview(design).refresh()
    assert run.ok
    assert run.text == "run one\n"
    assert [name for name, _ in run.drawings] == ["plan.svg"]


def test_only_a_save_starts_another_run(design):
    preview = Preview(design)
    assert preview.changed()
    preview.refresh()
    assert not preview.changed()  # made.json, which the run wrote, is not news
    design.write_text(DRAWS.format("another"))
    assert preview.changed()


def test_a_second_python_file_and_a_new_model_count_too(design):
    preview = Preview(design)
    preview.refresh()
    for name in ("parts.py", "architect.ifc"):
        (design.parent / name).write_text("")
        assert preview.changed()
        preview.refresh()
        assert not preview.changed()


def test_an_error_keeps_the_last_good_drawing(design):
    preview = Preview(design)
    good = preview.refresh()
    design.write_text("level = Layout(")
    bad = preview.refresh()
    assert not bad.ok
    assert "SyntaxError" in bad.error
    assert bad.drawings == good.drawings


def test_a_run_that_never_ends_is_stopped(design):
    design.write_text("while True: pass")
    run = Preview(design, timeout_s=0.5).refresh()
    assert not run.ok
    assert "was stopped" in run.error


def test_a_file_that_is_no_design_is_refused(tmp_path):
    with pytest.raises(PreviewError, match="is not a Python file"):
        Preview(tmp_path / "plan.svg")


@pytest.fixture
def site(design):
    preview = Preview(design)
    preview.refresh()
    server = serve(preview, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def get(path, host=f"127.0.0.1:{port}"):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", path, headers={"Host": host})
        r = c.getresponse()
        return r, r.read()

    yield preview, get
    server.shutdown()
    server.server_close()


def test_the_page_hears_of_a_new_run(site, design):
    preview, get = site
    assert get("/")[0].status == 200
    assert json.loads(get("/run?after=0")[1])["text"] == "run one\n"
    design.write_text(DRAWS.format("two"))
    threading.Timer(0.2, preview.refresh).start()
    news = json.loads(get("/run?after=1")[1])  # waits for it
    assert (news["n"], news["text"]) == (2, "run two\n")
    assert b"two" in get("/drawing?i=0&n=2")[1]


def test_it_answers_this_computer_only_and_serves_no_other_file(site):
    _, get = site
    assert get("/", host="evil.example")[0].status == 403
    assert get("/library.py")[0].status == 404
    assert get("/drawing?i=9")[0].status == 404
    assert "sandbox" in get("/drawing?i=0")[0].getheader("Content-Security-Policy")


def test_once_from_the_command_line(design, capsys):
    assert main(["preview", str(design), "--once"]) == 0
    assert capsys.readouterr().out == "run one\nplan.svg\n"
    design.write_text("1 / 0")
    assert main(["preview", str(design), "--once"]) == 1
    assert "ZeroDivisionError" in capsys.readouterr().err
