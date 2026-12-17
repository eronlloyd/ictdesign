"""Reading many PDFs into one markup store: scan, the store and ictutils markups scan /
export (#725 phases 1 and 2)."""

import csv
import io
import json
import sqlite3

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("reportlab")

from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.markups import (
    MarkupError,
    Store,
    add_markup,
    find_pdfs,
    read_file,
    read_markups,
    sample_pdf,
    scan,
)
from ictdesign.markups.batch import _in_processes


def _marked(text: str, status: str = "") -> bytes:
    return add_markup(sample_pdf(), 0, kind="callout", box_mm=(150, 120, 50, 15), text=text,
                      author="A. Checker", status=status, status_by="E. Designer")  # fmt: skip


@pytest.fixture
def corpus(tmp_path):
    for i in range(6):
        folder = tmp_path / "sets" / f"proj{i % 2}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"T-101-{i}.pdf").write_bytes(_marked(f"Comment {i}", "Closed" if i % 3 else ""))
    (tmp_path / "sets" / "proj0" / "broken.pdf").write_bytes(b"%PDF-1.4 not really")
    (tmp_path / "sets" / "proj1" / "superseded").mkdir()
    (tmp_path / "sets" / "proj1" / "superseded" / "old.pdf").write_bytes(_marked("Old"))
    (tmp_path / "sets" / ".hidden").mkdir()
    (tmp_path / "sets" / ".hidden" / "x.pdf").write_bytes(_marked("Hidden"))
    (tmp_path / "sets" / "notes.txt").write_text("not a pdf")
    return tmp_path / "sets"


def test_find_pdfs_walks_folders_globs_and_excludes(corpus):
    found = find_pdfs([corpus])
    assert len(found) == 8 and all(p.suffix == ".pdf" for p in found)
    assert not any(".hidden" in p.parts for p in found)
    assert len(find_pdfs([corpus], exclude=["*superseded*", "broken.pdf"])) == 6
    assert len(find_pdfs([str(corpus / "proj0" / "*.pdf")])) == 4
    assert find_pdfs([corpus / "proj0" / "T-101-0.pdf", corpus / "proj0"])[0].name == "T-101-0.pdf"
    assert find_pdfs([corpus / "missing"]) == []


def test_read_file_returns_errors_instead_of_raising(corpus, tmp_path):
    ok = read_file(corpus / "proj0" / "T-101-0.pdf")
    assert ok.error == "" and ok.pages == 1 and len(ok.markups) == 2 and len(ok.sha256) == 64
    bad = read_file(corpus / "proj0" / "broken.pdf")
    assert bad.error.startswith("Not a PDF") and bad.markups == ()
    assert "larger than" in read_file(corpus / "proj0" / "T-101-0.pdf", max_mb=0.001).error
    assert read_file(tmp_path / "nope.pdf").error.startswith("cannot open")


def test_scan_reads_everything_then_only_what_changed(corpus, tmp_path):
    db = tmp_path / "m.sqlite"
    run = scan([corpus], db)
    assert (run.seen, run.read, run.failed, run.cached, run.markups) == (8, 8, 1, 0, 14)
    assert run.failures[0][0].endswith("broken.pdf")
    again = scan([corpus], db)
    assert (again.read, again.cached, again.failed) == (0, 7, 1)  # failed until it changes
    assert scan([corpus], db, retry_failed=True).read == 1
    changed = corpus / "proj1" / "T-101-1.pdf"
    changed.write_bytes(_marked("Changed"))
    third = scan([corpus], db)
    assert (third.read, third.cached, third.failed) == (1, 6, 1)
    with Store(db) as store:
        texts = [m.text for m in store.markups(path=str(changed))]
        assert "Changed" in texts and "Comment 1" not in texts  # replaced, not added
        assert store.count() == 14
        assert len(store.runs()) == 4 and store.runs()[0]["read"] == 8
        assert [f.status for f in store.files("failed")] == ["failed"]
    assert scan([corpus], db, force=True).read == 8


def test_store_round_trips_markups_with_replies(tmp_path):
    pdf = _marked("Label the tray.", "Accepted")
    ms = read_markups(pdf)
    with Store(tmp_path / "s.sqlite") as store:
        store.put_file("a.pdf", sha256="x", size_bytes=len(pdf), pages=1, markups=ms)
        back = store.markups()
        assert back == ms  # every field, replies and raw entries included
        assert store.markups(open=True) == [m for m in ms if m.open]
        assert store.markups(author="A. Checker") == [m for m in ms if m.author == "A. Checker"]
        assert store.markups(sheet="E-1") == []
    db = sqlite3.connect(tmp_path / "s.sqlite")  # a plain SQLite file any tool opens
    assert db.execute("SELECT COUNT(*) FROM replies").fetchone()[0] == sum(len(m.replies)
                                                                           for m in ms)  # fmt: skip


def test_store_refuses_a_file_that_is_not_one(tmp_path):
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"not a database at all, just text" * 10)
    with pytest.raises(MarkupError):
        Store(bad)


def test_exports(corpus, tmp_path):
    db = tmp_path / "m.sqlite"
    scan([corpus], db)
    with Store(db) as store:
        table = list(csv.DictReader(io.StringIO(store.to_csv())))
        assert len(table) == 14 and table[0]["file"].endswith(".pdf")
        assert {r["sheet"] for r in table} == {"T-101"}
        lines = store.to_jsonl(open=True).splitlines()
        assert lines and all(json.loads(x)["open"] for x in lines)


def test_files_in_processes_with_a_time_limit(corpus, tmp_path):
    todo = [(p, "") for p in find_pdfs([corpus / "proj0"])]
    got = {r.path: r for r in _in_processes(todo, 2, 60.0, 200.0)}
    assert len(got) == len(todo)
    assert sum(bool(r.error) for r in got.values()) == 1
    run = scan([corpus], tmp_path / "p.sqlite", jobs=3, timeout_s=60)
    assert (run.read, run.failed, run.markups) == (8, 1, 14)


def test_cli_scan_and_export(corpus, tmp_path):
    db = str(tmp_path / "m.sqlite")
    out, err = io.StringIO(), io.StringIO()
    assert main(["markups", "scan", str(corpus), "--db", db, "--exclude", "*superseded*",
                 "--quiet"], out, err) == PASS  # fmt: skip
    assert "7 PDFs found: 6 read, 0 unchanged, 1 failed; 12 markups" in out.getvalue()
    assert "broken.pdf" in out.getvalue() and err.getvalue() == ""
    out = io.StringIO()
    assert main(["markups", "scan", str(corpus), "--db", db, "--json", "--fail-on-error",
                 "--quiet"], out, io.StringIO()) == FAIL  # fmt: skip
    data = json.loads(out.getvalue())
    assert (data["cached"], data["read"], data["failed"]) == (6, 1, 1)  # superseded now in
    target = tmp_path / "open.csv"
    out = io.StringIO()
    assert main(["markups", "export", "--db", db, "--csv", str(target), "--open"], out,
                io.StringIO()) == PASS  # fmt: skip
    assert "1 file could not be read" in out.getvalue()
    rows = list(csv.DictReader(target.open(encoding="utf-8")))
    assert rows and all(r["open"] == "True" for r in rows)
    err = io.StringIO()
    assert main(["markups", "export", "--db", str(tmp_path / "none.sqlite")], io.StringIO(),
                err) == USAGE  # fmt: skip
    assert "run ictutils markups scan first" in err.getvalue()


def test_the_single_file_command_still_reads_a_file_named_like_a_subcommand(tmp_path):
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(sample_pdf())
    out = io.StringIO()
    assert main(["markups", str(pdf)], out, io.StringIO()) == PASS
    assert "T-101" in out.getvalue()


def _half_flattened() -> bytes:
    from ictdesign.markups import flatten

    burned = flatten(add_markup(sample_pdf(marked=False), 0, kind="cloud",
                                box_mm=(60, 60, 40, 30), color="red"))  # fmt: skip
    return add_markup(burned, 0, kind="callout", box_mm=(150, 120, 50, 15), text="Live one")


def test_scan_marks_each_markup_flattened_or_live(tmp_path):
    pytest.importorskip("pypdfium2")
    (tmp_path / "a.pdf").write_bytes(_half_flattened())
    db = tmp_path / "m.sqlite"
    scan([tmp_path / "a.pdf"], db)
    with Store(db) as store:
        assert [m.flattened for m in store.markups()] == [False]
        assert not store.file(str(tmp_path / "a.pdf")).flattened
    run = scan([tmp_path / "a.pdf"], db, flattened=True)  # read again, now looking
    assert (run.read, run.cached) == (1, 0)
    assert scan([tmp_path / "a.pdf"], db, flattened=True).cached == 1
    with Store(db) as store:
        ms = store.markups()
        got = [(m.kind, m.flattened, m.number) for m in ms]
        assert got == [("callout", False, 1), ("flattened", True, 2)]
        assert [m.kind for m in store.markups(flattened=True)] == ["flattened"]
        assert [m.kind for m in store.markups(flattened=False)] == ["callout"]
        assert [r["flattened"] for r in csv.DictReader(io.StringIO(store.to_csv()))] == [
            "False", "True"]  # fmt: skip
    out = tmp_path / "flat.csv"
    assert main(["markups", "export", "--db", str(db), "--csv", str(out), "--state",
                 "flattened"], io.StringIO(), io.StringIO()) == PASS  # fmt: skip
    assert [r["kind"] for r in csv.DictReader(out.open(encoding="utf-8"))] == ["flattened"]


def test_a_schema_1_store_gains_the_flattened_column(tmp_path):
    db = tmp_path / "old.sqlite"
    with Store(db) as store:
        store.put_file("a.pdf", sha256="x", size_bytes=1, markups=read_markups(_marked("Hi")))
    con = sqlite3.connect(db)  # make it look like a store written before the column
    con.execute("DROP INDEX markups_flattened")
    for table in ("markups", "files"):
        con.execute(f"ALTER TABLE {table} DROP COLUMN flattened")
    con.execute("UPDATE meta SET value = '1' WHERE key = 'schema'")
    con.commit()
    con.close()
    with Store(db) as store:
        assert len(store.markups(flattened=False)) == store.count() > 0
        assert store.db.execute("SELECT value FROM meta").fetchone() == ("2",)


def test_the_single_file_command_keeps_only_live_or_flattened(tmp_path):
    pytest.importorskip("pypdfium2")
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(_half_flattened())
    out = io.StringIO()
    assert main(["markups", str(pdf), "--flattened", "--state", "live", "--json"], out,
                io.StringIO()) == PASS  # fmt: skip
    assert [m["kind"] for m in json.loads(out.getvalue())["markups"]] == ["callout"]
