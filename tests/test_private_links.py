"""No private claude.ai link or session trailer in the repository (``scripts/private_links.py``)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("private_links", ROOT / "scripts/private_links.py")
private_links = importlib.util.module_from_spec(spec)
spec.loader.exec_module(private_links)


def test_no_tracked_file_holds_a_private_link():
    assert private_links.main([]) == 0


def test_private_links_and_trailers_are_found():
    session = "https://claude.ai/code/" + "session_01ABC"
    text = f"Fine: https://www.ictdesign.dev\nSee {session}\nClaude" + "-Session: x\n"
    assert [f.split(":")[1] for f in private_links.findings("t", text)] == ["2", "3"]
    assert private_links.findings("t", "Leave out the `Claude-Session:` trailer.") == []
