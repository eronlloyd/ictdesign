import pytest

from ictdesign.network.pon import (
    PonError,
    coexistence_element,
    coexistence_elements,
    wavelength_plan,
)
from ictdesign.network.pon.wavelengths import bands, services


def test_every_band_and_element_is_sourced_and_sane():
    for b in bands():
        assert b.low_nm <= b.high_nm and b.source.startswith("Recommendation ITU-T")
    for e in coexistence_elements():
        assert "Appendix I (informative)" in e.source
        assert all(0 < p.loss_db < 3 and p.bands for p in e.ports)
    assert set(services()) == {"gpon", "xgs-pon", "ng-pon2", "video", "otdr"}


def test_regular_gpon_upstream_clashes_with_xgs_pon():
    p = wavelength_plan(["gpon", "xgs-pon"])
    assert [(a.slug, b.slug) for a, b in p.clashes] == [("gpon-up-regular", "xgs-pon-up")]
    # Reduced or narrow clear it, and a G.9805 element then carries both.
    for option in ("reduced", "narrow"):
        q = wavelength_plan(["gpon", "xgs-pon"], gpon_upstream=option)
        assert q.passes, q.problems
    q = wavelength_plan(["gpon", "xgs-pon"], gpon_upstream="reduced")
    assert {e.slug for e in q.elements} == {
        "wdm1r", "wdm1r-otdr", "wdm1r-video-otdr", "cex-gpon-xgpon-ngpon2",
        "cex-gpon-xgpon-ngpon2-otdr",
    }  # fmt: skip
    assert q.loss_db("cex-gpon-xgpon-ngpon2") == {"gpon": 0.8, "xgs-pon": 1.1}


def test_three_pons_and_monitoring():
    p = wavelength_plan(["gpon", "xgs-pon", "ng-pon2", "otdr"], gpon_upstream="reduced")
    assert p.passes and [e.slug for e in p.elements] == ["cex-gpon-xgpon-ngpon2-otdr"]
    assert p.loss_db("cex-gpon-xgpon-ngpon2-otdr")["otdr"] == 1.4
    # An OTDR at 1625 nm is outside the 1640 to 1660 nm port of that CEx.
    q = wavelength_plan(["gpon", "xgs-pon", "ng-pon2", "otdr"], gpon_upstream="reduced",
                        monitoring_nm=1625)  # fmt: skip
    assert not q.elements and not q.passes


def test_video_and_guard_bands():
    p = wavelength_plan(["gpon", "video"], gpon_upstream="reduced")
    assert p.passes and "downstream only" in p.notes[1]
    # Elements with a video port, and the WDM1rs whose NGA port spans 1550 to 1560 nm.
    assert {e.slug for e in p.elements} == {"wdm1r", "wdm1r-otdr", "wdm1r-video-otdr",
                                            "cex-gpon-video-ngpon2",
                                            "cex-gpon-video-ngpon2-otdr"}  # fmt: skip
    # XGS-PON's downstream starts 15 nm above video's; a 20 nm guard flags it.
    assert wavelength_plan(["video", "xgs-pon"], guard_nm=10).passes
    tight = wavelength_plan(["video", "xgs-pon"], guard_nm=20)
    assert tight.clashes[0][0].slug == "xgs-pon-down" or tight.clashes[0][1].slug == "xgs-pon-down"


def test_one_service_needs_no_element():
    p = wavelength_plan(["xgs-pon"])
    assert p.passes and p.elements == () and p.notes == ()
    assert [b.slug for b in p.bands] == ["xgs-pon-down", "xgs-pon-up"]


def test_errors():
    with pytest.raises(PonError):
        wavelength_plan([])
    with pytest.raises(PonError):
        wavelength_plan(["gpon"], gpon_upstream="wide")
    with pytest.raises(PonError):
        wavelength_plan(["docsis"])
    with pytest.raises(PonError):
        wavelength_plan(["otdr"], monitoring_nm=1550)
    with pytest.raises(PonError):
        wavelength_plan(["gpon"], guard_nm=-1)
    with pytest.raises(PonError):
        coexistence_element("nope")
    with pytest.raises(PonError, match="no port for"):
        wavelength_plan(["gpon", "xgs-pon"], gpon_upstream="reduced").loss_db(
            "cex-gpon-video-ngpon2"
        )
