"""The check for wording copied from a document, on a made-up one (I5 and I6 of the test catalog of
#994)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("copied_text", ROOT / "scripts" / "copied_text.py")
copied = importlib.util.module_from_spec(spec)
spec.loader.exec_module(copied)

MADE_UP = "Every purple lantern shall hang nine paces from the nearest singing door, at all hours."


def found(text, document=MADE_UP):
    return copied.findings("ours.md", text, copied.runs(document))


def test_i5_eight_words_are_found_and_seven_are_not():
    assert found("One\ntwo purple lantern shall hang nine paces from the end") == [
        "ours.md:2: 8 words in a row are the same"]  # fmt: skip
    assert not found("One two purple lantern shall hang nine paces from an end")


@pytest.mark.parametrize("text", [
    "PURPLE Lantern shall hang nine paces from THE nearest",
    "purple lantern, shall 'hang' (nine) paces; from the",
    "# purple lantern shall\n# hang nine paces\n# from the nearest",
    '"purple lantern shall " \\\n    "hang nine paces from the"',
])  # fmt: skip
def test_i5_case_punctuation_and_line_breaks_hide_nothing(text):
    assert len(found(text)) == 1


def test_i5_a_word_cut_at_the_end_of_a_documents_line():
    cut = MADE_UP.replace("lantern", "lan-\ntern").replace("nine paces", "nine-\npaces")
    assert found("a purple lantern shall hang nine paces from the", MADE_UP.replace(
        "nine paces", "nine\npaces"))  # fmt: skip
    assert found("shall hang nine paces from the nearest singing", cut)
    assert found("every purple lantern shall hang ninepaces from the", cut)


def test_i5_a_list_of_sizes_is_no_wording():
    sizes = "mm 600 800 1000 1200 1400 1600 1800 2000 2200 mm"
    assert not copied.runs(sizes)


def test_i5_the_longest_run_is_one_find():
    (one,) = found(MADE_UP)
    assert one.endswith(": 15 words in a row are the same")


def test_i6_nothing_of_the_document_is_printed_or_kept(tmp_path, capsys):
    document, ours = tmp_path / "standard.txt", tmp_path / "body.md"
    document.write_text(MADE_UP)
    ours.write_text("We say that every purple lantern shall hang nine paces from the wall.")
    assert copied.main([str(document), "--text", str(ours)]) == 1
    said = capsys.readouterr().out
    assert said == f"{ours}:1: 9 words in a row are the same\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["body.md", "standard.txt"]
    ours.write_text("Lanterns hang well clear of doors.")
    assert copied.main([str(document), "--text", str(ours)]) == 0


def test_i6_a_document_inside_the_repository_is_refused(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(copied, "ROOT", tmp_path)
    (tmp_path / "standard.txt").write_text(MADE_UP)
    assert copied.main([str(tmp_path / "standard.txt")]) == 2
    assert "outside the repository" in capsys.readouterr().out


def test_i6_a_document_that_cannot_be_checked_says_so(tmp_path, capsys):
    for name, data in (("short.txt", b"Five words are too few"), ("pdf.txt", b"%PDF \xff\xfe")):
        (tmp_path / name).write_bytes(data)
        assert copied.main([str(tmp_path / name)]) == 2
    assert copied.main([str(tmp_path / "none.txt")]) == 2
    assert "no run of 8 words" in capsys.readouterr().out


def test_i5_the_repositorys_own_files_are_read(tmp_path, monkeypatch):
    document = tmp_path / "ours.txt"
    document.write_text("Never silence one: we will see that it is checked on every pull request")
    names = [ROOT / "AGENTS.md"]
    monkeypatch.setattr(copied, "tracked", lambda: iter(names))
    assert copied.main([str(document)]) == 0
    document.write_text("x applies to agents and people alike, and CI enforces its ruff rules")
    assert copied.main([str(document)]) == 1
