"""Developer Certificate of Origin sign-offs (``scripts/dco.py``)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("dco", ROOT / "scripts/dco.py")
dco = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dco)


def test_a_sign_off_with_the_authors_email_passes():
    message = "Fix the loss\n\nSigned-off-by: A. Person <a@example.com>\n"
    assert dco.signed_off(message, "a@example.com")
    assert dco.signed_off(message, "A@Example.com")


def test_a_missing_or_someone_elses_sign_off_fails():
    assert not dco.signed_off("Fix the loss\n", "a@example.com")
    assert not dco.signed_off("Fix\n\nSigned-off-by: B <b@example.com>\n", "a@example.com")
    inline = "Fix\n\nsee Signed-off-by: A <a@example.com> below\n"
    assert not dco.signed_off(inline, "a@example.com")
