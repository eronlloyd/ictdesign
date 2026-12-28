"""The local page of ``ictutils ui``: its forms, its checks on who asks, and whole runs."""

import argparse
import http.client
import io
import json
import re
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

import pytest

from ictdesign import cli
from ictdesign.ui import OFFERED, FormError, LocalPage, all_forms, arguments, form
from ictdesign.ui.forms import RESULTS
from ictdesign.ui.jobs import Job, safe_path

ROOT = Path(__file__).resolve().parent.parent
LINK = ROOT / "examples" / "channel" / "link.toml"
SUBS = next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction)).choices
# Commands the page does not offer yet: each needs its files described in ui.forms.OFFERED.
NOT_OFFERED = {
    "plan", "tray-study", "hall-plan", "hall-brief", "hall-check", "hall-ifc", "hall-netbox",
    "hall-bom", "hall-score", "pack", "unpack", "checkpoint", "issue",
    "versions", "diff", "restore",
    "design", "takeoff", "ui",
}  # fmt: skip


# --- the forms ---


def test_every_command_is_offered_or_known_not_to_be():
    assert set(OFFERED) | NOT_OFFERED == set(SUBS)
    assert not set(OFFERED) & NOT_OFFERED


@pytest.mark.parametrize("command", OFFERED)
def test_every_file_a_command_takes_is_described(command):
    """An option for a file that OFFERED leaves out would let the page name any path here."""
    files = OFFERED[command].files
    dests = {a.dest for a in SUBS[command]._actions}
    assert set(files) <= dests
    assert RESULTS not in dests  # a field's files are in a folder named after it
    for a in SUBS[command]._actions:
        said = f"{a.dest} {a.metavar} {a.help}".lower()
        words = r"\bpath\b(?! (atten|pen))|folder|\bfile|pdf\b|trace|database|toml"
        if a.nargs != 0 and a.dest not in files and re.search(words, said):
            assert a.dest in {"title", "exclude", "timeout", "max_mb", "jobs", "format",
                              "wavelength"}, a.dest  # fmt: skip


def test_a_form_comes_from_the_parser():
    fields = {f.dest: f for f in form("markups-scan").fields}
    assert fields["paths"].kind == "folder" and fields["paths"].required
    assert fields["jobs"].kind == "number" and fields["jobs"].default == "1"
    assert fields["exclude"].kind == "lines" and "repeatable" not in fields["exclude"].hint
    assert not {"json", "quiet", "help", "force", "fail_on_error"} & set(fields)
    assert form("grid").fields[0].choices == ("dwdm", "cwdm")
    assert not any(
        "--" in f.hint or "standard input" in f.hint for x in all_forms() for f in x.fields
    )


def test_answers_become_arguments():
    up = {"file": ["file/a.pdf"], "targets": ["targets/b.pdf", "targets/c.pdf"]}
    got = arguments("markups-clone", {"by": "page", "sheet": "T-101\n\nT-102", "open": True}, up)
    assert got == ["markups-clone", "file/a.pdf", "targets", "--out=results/marked", "--by=page",
                   "--sheet=T-101", "--sheet=T-102", "--open"]  # fmt: skip
    up = {"traces": ["traces/a.sor", "traces/b.sor"], "channel": ["channel/x.toml"]}
    got = arguments("otdr", {}, up | {"b_to_a": ["b_to_a/a.sor"]})
    args = cli.parser().parse_args(got)
    assert args.traces == ["traces/a.sor", "traces/b.sor"] and args.b_to_a == ["b_to_a/a.sor"]


def test_an_answer_can_not_add_an_option_or_name_a_path():
    up = {"file": ["file/a.pdf"]}
    got = arguments("markups", {"title": "--csv=/etc/x", "csv": "/etc/x", "nope": "1"}, up)
    args = cli.parser().parse_args(got)
    assert args.title == "--csv=/etc/x" and args.csv is None
    assert arguments("markups", {"csv": True}, up)[-1] == "--csv=results/punch-list.csv"


@pytest.mark.parametrize(
    ("command", "answers", "says"),
    [
        ("grid", {}, "Kind is needed"),
        ("grid", {"kind": "--help"}, "choose one of dwdm, cwdm"),
        ("grid", {"kind": "dwdm", "spacing": "wide"}, "not a number"),
        ("budget", {"preset": "a\nb"}, "one line"),
        ("markups", {}, "Marked-up PDF is needed"),
        ("unpack", {}, "can't run"),
        ("ui", {}, "can't run"),
    ],
)
def test_a_bad_answer_says_which(command, answers, says):
    with pytest.raises(FormError, match=says):
        arguments(command, answers)


def test_a_missing_package_says_how_to_install_it(monkeypatch):
    monkeypatch.setattr("ictdesign.ui.forms.find_spec", lambda name: None)
    assert form("markups").missing == 'pip install "ictdesign[markups]"'
    pdf = next(f for f in form("markups").fields if f.dest == "pdf")
    assert pdf.missing == 'pip install "ictdesign[markups,pdf]"'
    assert form("budget").missing == ""


# --- a job's folder ---


@pytest.mark.parametrize(
    ("name", "path"),
    [("/etc/passwd", "etc/passwd"), ("a/../../b", "a/b"), ("..\\..\\x", "x"),
     ("NUL.pdf", "_NUL.pdf"),
     ("Bldg [1] é.pdf", "Bldg [1] é.pdf"), ("a\0b", "a_b"), ("-o.pdf", "-o.pdf")],
)  # fmt: skip
def test_file_names_stay_inside(name, path):
    assert safe_path(name) == path


def test_a_name_of_only_dots_is_refused():
    with pytest.raises(FormError):
        safe_path("../..")


def wait(job):
    until = time.monotonic() + 60
    while job.report()["state"] == "running":
        assert time.monotonic() < until
        time.sleep(0.05)
    return job.report()


def test_nothing_is_imported_from_the_picked_files(tmp_path):
    job = Job("channel", tmp_path)
    data = LINK.read_bytes()
    job.add_file("file", "link.toml", io.BytesIO(data), len(data))
    (job.work / "json.py").write_text("raise SystemExit(77)")
    job.start({})
    assert wait(job)["outcome"] == "pass" and job.code == 0


def test_a_job_takes_only_the_files_its_command_does(tmp_path):
    job = Job("channel", tmp_path)
    job.add_file("file", "a.toml", io.BytesIO(b"x"), 1)
    for dest, name in (("file", "b.toml"), ("preset", "c"), ("../x", "d")):
        with pytest.raises(FormError):
            job.add_file(dest, name, io.BytesIO(b"x"), 1)
    with pytest.raises(FormError, match="whole"):
        Job("channel", tmp_path).add_file("file", "a.toml", io.BytesIO(b"x"), 5)


def test_cancel_stops_the_command(tmp_path, monkeypatch):
    real = subprocess.Popen
    sleep = [sys.executable, "-c", "import time; time.sleep(60)"]
    monkeypatch.setattr(subprocess, "Popen", lambda args, **k: real(sleep, **k))
    job = Job("budget", tmp_path)
    job.start({})
    began = time.monotonic()
    job.cancel()
    assert time.monotonic() - began < 10 and job.report()["state"] == "canceled"
    assert job.results() == {}
    job.discard()
    assert not job.folder.exists()


# --- the server ---


@pytest.fixture
def page():
    with LocalPage() as p:
        thread = threading.Thread(target=p.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        yield p
        p.shutdown()
        thread.join()
    assert not p.folder.exists()


def ask(page, method, path, body=None, *, key=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", page.server_port, timeout=60)
    own = f"127.0.0.1:{page.server_port}"
    headers = {"Host": own, "Origin": f"http://{own}"} | headers
    if isinstance(body, dict):
        body = json.dumps(body).encode()
    c.request(method, f"/{page.key if key is None else key}/{path}", body,
              {k: v for k, v in headers.items() if v})  # fmt: skip
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, r.headers, data


def do(page, method, path, body=None):
    status, _, data = ask(page, method, path, body)
    assert status == 200, data
    return json.loads(data)


def run(page, command, answers, files=()):
    job = do(page, "POST", "jobs", {"command": command})["id"]
    for dest, name, data in files:
        do(page, "PUT", f"jobs/{job}/files/{dest}?name={quote(name)}", data)
    do(page, "POST", f"jobs/{job}/run", answers)
    return job, wait(page.jobs[job])


def test_the_page_is_on_this_computer_only(page):
    assert page.server_address[0] == "127.0.0.1"
    status, headers, body = ask(page, "GET", "")
    assert status == 200 and b"page.js" in body
    policy = headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "unsafe" not in policy
    for name in ("page.js", "page.css", "logo.svg", "logo-dark.svg", "forms"):
        assert ask(page, "GET", name)[0] == 200


def test_another_page_is_refused(page):
    body = {"command": "grid"}
    assert ask(page, "GET", "", key="")[0] == 403
    assert ask(page, "GET", "forms", key="x" * 32)[0] == 403
    assert ask(page, "GET", "forms", Host="evil.example")[0] == 403  # a name pointed here
    assert ask(page, "POST", "jobs", body, Origin="https://evil.example")[0] == 403
    assert ask(page, "POST", "jobs", body, Origin="null")[0] == 403
    assert ask(page, "POST", "jobs", body, Origin="")[0] == 403
    assert ask(page, "POST", "quit", {}, Origin="https://evil.example")[0] == 403
    assert not page.jobs
    assert ask(page, "POST", "jobs", body)[0] == 200


def test_a_bad_request_says_so(page):
    assert ask(page, "POST", "jobs", {"command": "unpack"})[0] == 400
    assert ask(page, "POST", "jobs", b"[1]")[0] == 400
    assert ask(page, "GET", "jobs/none")[0] == 404
    assert ask(page, "GET", "../cli.py")[0] == 404
    job = do(page, "POST", "jobs", {"command": "channel"})["id"]
    big = b"x" * 3_000_000  # the reason arrives though the file was not taken
    status, _, data = ask(page, "PUT", f"jobs/{job}/files/preset?name=a", big)
    assert status == 400 and b"takes no file" in data


def test_a_run_from_the_form_to_the_answer(page):
    data = LINK.read_bytes()
    job, report = run(page, "channel", {"wavelength": "1310"}, [("file", "link.toml", data)])
    assert report["outcome"] == "pass" and "Total: 2.71 dB" in report["text"]
    assert not (page.jobs[job].work / "file").exists()  # the copy is gone
    assert ask(page, "POST", f"jobs/{job}/run", {})[0] == 400  # once only
    _, report = run(page, "budget", {"preset": "10gbase-lr", "loss": "9"})
    assert report["outcome"] == "fail" and "exceeds the power budget" in report["problems"]
    _, report = run(page, "budget", {"preset": "nonsense", "loss": "1"})
    assert report["outcome"] == "error" and not report["problems"].startswith("ictutils")


def test_results_are_downloaded_and_discarded(page):
    skus = (ROOT / "examples" / "catalog" / "skus.toml").read_bytes()
    job, report = run(page, "catalog", {"out": True, "no_pdf": True}, [("skus", "s.toml", skus)])
    names = [f["name"] for f in report["files"]]
    assert "catalog/index.html" in names and "results/catalog" in report["text"]
    status, headers, body = ask(page, "GET", f"jobs/{job}/files/catalog/index.html")
    assert status == 200 and body.startswith(b"<")
    # never shown as a page of this address
    assert headers["Content-Type"] == "application/octet-stream"
    assert headers["Content-Disposition"].startswith("attachment")
    _, _, body = ask(page, "GET", f"jobs/{job}/all.zip")
    assert sorted(zipfile.ZipFile(io.BytesIO(body)).namelist()) == sorted(names)
    for path in ("..%2F..%2Ferr.txt", "../../err.txt", "nope"):
        assert ask(page, "GET", f"jobs/{job}/files/{path}")[0] == 404
    folder = page.jobs[job].folder
    do(page, "POST", f"jobs/{job}/discard", {})
    assert not folder.exists() and ask(page, "GET", f"jobs/{job}")[0] == 404


def test_markups_from_a_folder_of_pdfs(page):
    pytest.importorskip("pypdf")
    pytest.importorskip("reportlab")
    from ictdesign.markups import sample_pdf

    pdf = sample_pdf()
    sets = [("paths", "Site [1]/A/set.pdf", pdf), ("paths", "Site [1]/B/set.pdf", pdf)]
    job, report = run(page, "markups-scan", {}, sets)
    assert report["outcome"] == "pass" and report["text"].startswith("2 PDFs found: 2 read")
    assert [f["name"] for f in report["files"]] == ["markups.sqlite"]
    _, _, db = ask(page, "GET", f"jobs/{job}/files/markups.sqlite")
    job, _ = run(page, "markups-export", {"csv": True}, [("db", "m.sqlite", db)])
    _, _, table = ask(page, "GET", f"jobs/{job}/files/punch-list.csv")
    assert b"Site [1]/A/set.pdf" in table.replace(b"\\", b"/")

    files = [("file", "set.pdf", pdf), ("targets", "b1/one.pdf", pdf), ("targets", "two.pdf", pdf)]
    _, report = run(page, "markups-clone", {}, files)
    assert [f["name"] for f in report["files"]] == ["marked/one.pdf", "marked/two.pdf"]


def test_quit_stops_the_command(monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    out, codes = io.StringIO(), []
    thread = threading.Thread(target=lambda: codes.append(cli.main(["ui", "--json"], out)))
    thread.start()
    until = time.monotonic() + 30
    while not opened and time.monotonic() < until:
        time.sleep(0.02)
    url = json.loads(out.getvalue())["url"]
    assert opened == [url]
    port, key = re.fullmatch(r"http://127\.0\.0\.1:(\d+)/([\w-]+)/", url).groups()
    c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=30)
    c.request("POST", f"/{key}/quit", b"{}", {"Origin": f"http://127.0.0.1:{port}"})
    assert c.getresponse().status == 200
    thread.join(30)
    assert codes == [cli.PASS]


def test_a_port_in_use_is_an_input_error(page):
    err = io.StringIO()
    code = cli.main(["ui", "--no-browser", "--port", str(page.server_port)], io.StringIO(), err)
    assert code == cli.USAGE and "cannot use port" in err.getvalue()
