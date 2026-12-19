"""scripts/check_schema_ids.py, with the network replaced by a dictionary."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "check_schema_ids", ROOT / "scripts/check_schema_ids.py"
)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def test_every_schema_has_an_id_on_ictdesign_dev():
    found = check.schemas()
    assert found
    for url in found:
        assert url.startswith("https://ictdesign.dev/schemas/") and url.endswith(".schema.json")


def test_docs_copies_match_the_package():
    assert check.schemas(ROOT / "docs/schemas") == check.schemas()


def test_schema_problems():
    found = check.schemas()
    urls = list(found)
    served = {u: (200, u, json.dumps(s)) for u, s in found.items()}
    assert check.schema_problems(found, served.__getitem__) == []
    served[urls[0]] = (404, urls[0], "")
    served[urls[1]] = (200, urls[1], "<html>")
    served[urls[2]] = (200, urls[2], "{}")
    problems = check.schema_problems(found, served.__getitem__)
    assert problems == [
        f"{urls[0]}: HTTP 404",
        f"{urls[1]}: not JSON",
        f"{urls[2]}: serves a different schema than the package's",
    ]


def test_old_domain_redirect():
    assert check.old_domain_problem(lambda u: (200, "https://www.ictdesign.dev/", "")) == ""
    assert "unreachable" in check.old_domain_problem(lambda u: (0, u, ""))
