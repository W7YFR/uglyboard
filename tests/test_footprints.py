import io

import pytest
from conftest import fake_mod, fill_cache

from uglyboard import footprints
from uglyboard.footprints import BUILT_IN, FRIENDLY, KICAD_TAG, FootprintError, Library, cache_dir, resolve


def test_friendly_names_resolve():
    assert resolve("to92")[0] == "Package_TO_SOT_THT:TO-92_Inline"
    assert resolve("header-1x7")[0] == "Connector_PinHeader_2.54mm:PinHeader_1x07_P2.54mm_Vertical"
    assert resolve("socket-1x12")[0] == "Connector_PinSocket_2.54mm:PinSocket_1x12_P2.54mm_Vertical"
    assert resolve("xiao")[0] is None
    assert resolve("Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal")[0] == "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal"


@pytest.mark.parametrize("name", ["to93", "header-1x0", "header-1x99", "header-1xN", "no colon here", ""])
def test_unknown_names(name):
    assert resolve(name) is None


def test_every_friendly_name_is_built_in_or_a_kicad_id():
    for name, entry in FRIENDLY.items():
        assert (entry.kicad_id is None) == (name in BUILT_IN)


def test_xiao_is_built_in():
    fp = Library(offline=True).get("xiao")
    assert {"D0", "D10", "5V", "GND", "3V3"} <= fp.pad_names
    assert len(fp.pads) == 14
    d0 = next(p for p in fp.pads if p.name == "D0")
    five = next(p for p in fp.pads if p.name == "5V")
    assert (d0.y, five.y) == (0, 0)
    assert five.x - d0.x == pytest.approx(15.24)


def test_the_trrs_jack_opens_on_the_long_edge_by_pad_sleeve_at_the_far_end():
    """Seen from the top with the header on the left and pad "sleeve" at the top, the plug goes in at the top
    right. The pads run along x from pad "sleeve" at x = 0, and the board's long edge on that side is at x = -2.19."""
    fp = Library(offline=True).get("trrs-breakout")
    (jack,) = fp.marks
    xs = [x for x, _ in jack]
    ys = [y for _, y in jack]
    assert min(xs) == pytest.approx(-3.19)  # the opening, 1 mm past the long edge on the sleeve side
    assert max(xs) < 9.81  # the jack stops short of the other long edge
    assert min(ys) > 7 and max(ys) == pytest.approx(14.23)  # at the far end, 1.5 mm in from it at y = 15.73
    assert max(ys) - min(ys) == pytest.approx(6.0)  # the jack is 6 mm wide


def test_cache_holds_kicad_footprints_and_aliases_apply(library):
    fp = library.get("do35-0.3in")
    assert fp.pad_names == {"1", "2"}
    assert fp.has_pin("K") and fp.has_pin("A") and not fp.has_pin("3")
    assert fp.kicad_id == "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal"


def test_offline_with_an_empty_cache(tmp_path):
    with pytest.raises(FootprintError, match="not in the cache"):
        Library(cache=tmp_path, offline=True).get("to92")


def test_unreadable_cache_file_says_how_to_fix_it(tmp_path):
    f = tmp_path / "kicad-footprints" / KICAD_TAG / "Package_TO_SOT_THT.pretty" / "TO-92_Inline.kicad_mod"
    f.parent.mkdir(parents=True)
    f.write_text("(footprint")
    with pytest.raises(FootprintError, match="Delete"):
        Library(cache=tmp_path, offline=True).get("to92")


def test_cache_dir_follows_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("UGLYBOARD_CACHE", str(tmp_path / "a"))
    assert cache_dir() == tmp_path / "a"
    monkeypatch.delenv("UGLYBOARD_CACHE")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "b"))
    assert cache_dir() == tmp_path / "b" / "uglyboard"


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def test_download_saves_to_the_cache_once(tmp_path, monkeypatch):
    urls = []

    def urlopen(url, timeout):
        urls.append(url)
        return FakeResponse(fake_mod("TO-92_Inline", ["1", "2", "3"]).encode())

    monkeypatch.setattr(footprints.urllib.request, "urlopen", urlopen)
    lib = Library(cache=tmp_path)
    assert lib.get("to92").pad_names == {"1", "2", "3"}
    assert Library(cache=tmp_path).get("to92").pad_names == {"1", "2", "3"}
    assert urls == [
        f"https://gitlab.com/kicad/libraries/kicad-footprints/-/raw/{KICAD_TAG}/"
        "Package_TO_SOT_THT.pretty/TO-92_Inline.kicad_mod"
    ]


def test_download_refuses_a_file_over_1_mb(tmp_path, monkeypatch):
    big = b"(" + b" " * footprints.MAX_SIZE + b")"
    monkeypatch.setattr(footprints.urllib.request, "urlopen", lambda url, timeout: FakeResponse(big))
    with pytest.raises(FootprintError, match="larger than 1 MB"):
        Library(cache=tmp_path).get("to92")
    assert not list(tmp_path.rglob("*.kicad_mod"))


def test_download_failure_says_so(tmp_path, monkeypatch):
    def urlopen(url, timeout):
        raise footprints.urllib.error.URLError("no network")

    monkeypatch.setattr(footprints.urllib.request, "urlopen", urlopen)
    with pytest.raises(FootprintError, match="could not be downloaded"):
        Library(cache=tmp_path).get("to92")


@pytest.mark.parametrize("tag", ["../x", "10.0.8\nx", "10.0.8/", "10", "v10.0.8", "10.0.8 ", ""])
def test_a_bad_kicad_tag_is_refused(tmp_path, monkeypatch, tag):
    monkeypatch.setattr(footprints, "KICAD_TAG", tag)
    monkeypatch.setattr(footprints.urllib.request, "urlopen", lambda url, timeout: pytest.fail("downloaded"))
    with pytest.raises(FootprintError, match="KICAD_TAG must be a KiCad release number such as 10.0.8"):
        Library(cache=tmp_path).get("to92")
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("tag", ["10.0.8", "9.0", "10.0.8.1"])
def test_a_good_kicad_tag_is_used(tmp_path, monkeypatch, tag):
    monkeypatch.setattr(footprints, "KICAD_TAG", tag)
    fill_cache(tmp_path, {"Package_TO_SOT_THT:TO-92_Inline": ["1", "2", "3"]}, tag)
    assert Library(cache=tmp_path, offline=True).get("to92").pad_names == {"1", "2", "3"}
