"""Offline tests for the cadastre capital fetchers."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "explorations"))

import cadastre_all_capitals as cac  # noqa: E402

import fetch_cadastre_all_capitals as all_caps  # noqa: E402
import fetch_cadastre_capitals as caps  # noqa: E402
from spanish_housing import manifest  # noqa: E402


@pytest.fixture
def temp_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(manifest, "__file__", str(tmp_path / "src/spanish_housing/manifest.py"))
    path = tmp_path / "data/input_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(manifest, "MANIFEST", path)
    return tmp_path, path


def atom_feed(cc: str, cat: str, name: str = "SEVILLA") -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom">\n'
        "  <entry>\n"
        f"    <title>{cat}-{name} buildings</title>\n"
        "    <updated>2026-08-21T00:00:00Z</updated>\n"
        f'    <link rel="enclosure" href="https://example.test/{cc}/{cat}.zip"/>\n'
        "  </entry>\n"
        "</feed>\n"
    ).encode()


def zip_bytes(member: str = "x.building.gml", payload: bytes = b"<gml/>") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(member, payload)
    return buf.getvalue()


def write_manifest_pins(man_path: Path, digests: dict[str, str]) -> None:
    man_path.write_text(
        json.dumps(
            {
                "snapshot_date": "2026-08-21",
                "sha256": digests,
                "sources": {rel: {"url": "pinned"} for rel in digests},
            },
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def setup_all_caps(tmp_path, monkeypatch):
    raw = tmp_path / "data/raw"
    feed_dir = raw / "cadastre_feeds"
    zip_dir = raw / "cadastre_capitals"
    feed_dir.mkdir(parents=True)
    zip_dir.mkdir(parents=True)
    monkeypatch.setattr(all_caps, "ROOT", tmp_path)
    monkeypatch.setattr(all_caps, "RAW", raw)
    monkeypatch.setattr(all_caps, "FEED_DIR", feed_dir)
    monkeypatch.setattr(all_caps, "ZIP_DIR", zip_dir)
    monkeypatch.setattr(all_caps, "OUT", raw / "parquet" / "cadastre_all_capitals.parquet")
    monkeypatch.setattr(all_caps.cap, "feed_url", lambda cc: f"https://example.test/{cc}/feed.xml")
    monkeypatch.setattr(
        all_caps.cap,
        "parse_archive",
        lambda archive, snapshot, cat, ine: [{"ine_municipality": ine, "cat": cat}],
    )
    return raw, feed_dir, zip_dir


def test_fetch_province_records_repo_relative_pins(temp_manifest, monkeypatch):
    tmp, man_path = temp_manifest
    _raw, _feed_dir, _zip_dir = setup_all_caps(tmp, monkeypatch)

    def fake_download(url, dest, validator):
        if dest.name.endswith(".xml"):
            dest.write_bytes(atom_feed("41", "41900"))
        else:
            dest.write_bytes(zip_bytes())
        validator(dest)

    monkeypatch.setattr(all_caps, "download", fake_download)

    rows, snapshot = all_caps.fetch_province("41", "41091", offline=False)

    assert rows[0]["ine_municipality"] == "41091"
    assert snapshot == "2026-08-21"
    man = json.loads(man_path.read_text(encoding="utf-8"))
    feed_rel = "data/raw/cadastre_feeds/ES.SDGC.bu.atom_41.xml"
    zip_rel = "data/raw/cadastre_capitals/41900_buildings.zip"
    assert man["sha256"][feed_rel] == hashlib.sha256(atom_feed("41", "41900")).hexdigest()
    assert man["sha256"][zip_rel] == hashlib.sha256(zip_bytes()).hexdigest()
    assert man["sources"][feed_rel]["url"] == "https://example.test/41/feed.xml"
    assert man["sources"][zip_rel]["url"] == "https://example.test/41/41900.zip"


def test_fetch_province_replaces_invalid_existing_feed(temp_manifest, monkeypatch):
    tmp, _man_path = temp_manifest
    _raw, feed_dir, _zip_dir = setup_all_caps(tmp, monkeypatch)
    feed = feed_dir / "ES.SDGC.bu.atom_41.xml"
    feed.write_text("<html><body>not the feed</body></html>", encoding="utf-8")
    calls = []

    def fake_download(url, dest, validator):
        calls.append(dest.name)
        if dest.name.endswith(".xml"):
            dest.write_bytes(atom_feed("41", "41900"))
        else:
            dest.write_bytes(zip_bytes())
        validator(dest)

    monkeypatch.setattr(all_caps, "download", fake_download)

    all_caps.fetch_province("41", "41091", offline=False)

    assert "ES.SDGC.bu.atom_41.xml" in calls
    assert feed.read_bytes().startswith(b"<?xml")


def test_fetch_province_replaces_invalid_existing_archive(temp_manifest, monkeypatch):
    tmp, _man_path = temp_manifest
    _raw, feed_dir, zip_dir = setup_all_caps(tmp, monkeypatch)
    (feed_dir / "ES.SDGC.bu.atom_41.xml").write_bytes(atom_feed("41", "41900"))
    archive = zip_dir / "41900_buildings.zip"
    archive.write_bytes(b"not a zip archive")
    calls = []

    def fake_download(url, dest, validator):
        calls.append(dest.name)
        if dest.name.endswith(".xml"):
            dest.write_bytes(atom_feed("41", "41900"))
        else:
            dest.write_bytes(zip_bytes())
        validator(dest)

    monkeypatch.setattr(all_caps, "download", fake_download)

    all_caps.fetch_province("41", "41091", offline=False)

    assert "41900_buildings.zip" in calls
    assert zipfile.is_zipfile(archive)


def test_fetch_province_redownloads_valid_unpinned_files(temp_manifest, monkeypatch):
    tmp, man_path = temp_manifest
    _raw, feed_dir, zip_dir = setup_all_caps(tmp, monkeypatch)
    feed = feed_dir / "ES.SDGC.bu.atom_41.xml"
    feed.write_bytes(atom_feed("41", "41900"))
    archive = zip_dir / "41900_buildings.zip"
    archive.write_bytes(zip_bytes())
    calls = []

    def fake_download(url, dest, validator):
        calls.append(dest.name)
        if dest.name.endswith(".xml"):
            dest.write_bytes(atom_feed("41", "41900"))
        else:
            dest.write_bytes(zip_bytes())
        validator(dest)

    monkeypatch.setattr(all_caps, "download", fake_download)

    all_caps.fetch_province("41", "41091", offline=False)

    assert calls == ["ES.SDGC.bu.atom_41.xml", "41900_buildings.zip"]
    man = json.loads(man_path.read_text(encoding="utf-8"))
    assert "data/raw/cadastre_feeds/ES.SDGC.bu.atom_41.xml" in man["sha256"]
    assert "data/raw/cadastre_capitals/41900_buildings.zip" in man["sha256"]


def test_fetch_province_redownloads_valid_pin_mismatch(temp_manifest, monkeypatch):
    tmp, man_path = temp_manifest
    _raw, feed_dir, zip_dir = setup_all_caps(tmp, monkeypatch)
    feed = feed_dir / "ES.SDGC.bu.atom_41.xml"
    feed.write_bytes(atom_feed("41", "41900"))
    archive = zip_dir / "41900_buildings.zip"
    archive.write_bytes(zip_bytes())
    feed_rel = "data/raw/cadastre_feeds/ES.SDGC.bu.atom_41.xml"
    zip_rel = "data/raw/cadastre_capitals/41900_buildings.zip"
    write_manifest_pins(man_path, {feed_rel: "0" * 64, zip_rel: "0" * 64})
    calls = []

    def fake_download(url, dest, validator):
        calls.append(dest.name)
        if dest.name.endswith(".xml"):
            dest.write_bytes(atom_feed("41", "41900"))
        else:
            dest.write_bytes(zip_bytes())
        validator(dest)

    monkeypatch.setattr(all_caps, "download", fake_download)

    all_caps.fetch_province("41", "41091", offline=False)

    assert calls == ["ES.SDGC.bu.atom_41.xml", "41900_buildings.zip"]
    man = json.loads(man_path.read_text(encoding="utf-8"))
    assert man["sha256"][feed_rel] == hashlib.sha256(atom_feed("41", "41900")).hexdigest()
    assert man["sha256"][zip_rel] == hashlib.sha256(zip_bytes()).hexdigest()


def test_fetch_province_trusts_valid_pinned_files_without_download(temp_manifest, monkeypatch):
    tmp, man_path = temp_manifest
    _raw, feed_dir, zip_dir = setup_all_caps(tmp, monkeypatch)
    feed = feed_dir / "ES.SDGC.bu.atom_41.xml"
    feed.write_bytes(atom_feed("41", "41900"))
    archive = zip_dir / "41900_buildings.zip"
    archive.write_bytes(zip_bytes())
    feed_rel = "data/raw/cadastre_feeds/ES.SDGC.bu.atom_41.xml"
    zip_rel = "data/raw/cadastre_capitals/41900_buildings.zip"
    write_manifest_pins(
        man_path,
        {
            feed_rel: hashlib.sha256(feed.read_bytes()).hexdigest(),
            zip_rel: hashlib.sha256(archive.read_bytes()).hexdigest(),
        },
    )

    def fail_download(url, dest, validator):
        raise AssertionError("valid pinned file was downloaded again")

    monkeypatch.setattr(all_caps, "download", fail_download)

    rows, _snapshot = all_caps.fetch_province("41", "41091", offline=False)

    assert rows[0]["ine_municipality"] == "41091"


def test_fetch_province_failed_redownload_keeps_old_file(temp_manifest, monkeypatch):
    tmp, _man_path = temp_manifest
    _raw, feed_dir, _zip_dir = setup_all_caps(tmp, monkeypatch)
    feed = feed_dir / "ES.SDGC.bu.atom_41.xml"
    original = atom_feed("41", "41900")
    feed.write_bytes(original)

    def fail_download(url, dest, validator):
        raise OSError("network down")

    monkeypatch.setattr(all_caps, "download", fail_download)

    with pytest.raises(OSError, match="network down"):
        all_caps.fetch_province("41", "41091", offline=False)

    assert feed.read_bytes() == original


def test_fetch_province_failed_archive_redownload_keeps_old_file(temp_manifest, monkeypatch):
    tmp, man_path = temp_manifest
    _raw, feed_dir, zip_dir = setup_all_caps(tmp, monkeypatch)
    feed = feed_dir / "ES.SDGC.bu.atom_41.xml"
    feed.write_bytes(atom_feed("41", "41900"))
    archive = zip_dir / "41900_buildings.zip"
    original = zip_bytes()
    archive.write_bytes(original)
    feed_rel = "data/raw/cadastre_feeds/ES.SDGC.bu.atom_41.xml"
    zip_rel = "data/raw/cadastre_capitals/41900_buildings.zip"
    write_manifest_pins(
        man_path,
        {
            feed_rel: hashlib.sha256(feed.read_bytes()).hexdigest(),
            zip_rel: "0" * 64,
        },
    )

    def fail_download(url, dest, validator):
        raise OSError("network down")

    monkeypatch.setattr(all_caps, "download", fail_download)

    with pytest.raises(OSError, match="network down"):
        all_caps.fetch_province("41", "41091", offline=False)

    assert archive.read_bytes() == original


def test_verified_capital_cat_codes_are_used(temp_manifest, monkeypatch):
    tmp, _man_path = temp_manifest
    _raw, _feed_dir, zip_dir = setup_all_caps(tmp, monkeypatch)
    assert all_caps.CAPITAL_CAT_CODES == {
        "07": "07040",
        "17": "17085",
        "22": "22901",
        "30": "30030",
        "35": "35017",
    }

    def fake_download(url, dest, validator):
        if dest.name.endswith(".xml"):
            dest.write_bytes(atom_feed("07", "07040", "PALMA"))
        else:
            dest.write_bytes(zip_bytes())
        validator(dest)

    monkeypatch.setattr(all_caps, "download", fake_download)

    rows, _snapshot = all_caps.fetch_province("07", "07040", offline=False)

    assert rows[0]["cat"] == "07040"
    assert (zip_dir / "07040_buildings.zip").exists()


def test_download_rejects_non_zip_without_replacing_existing(tmp_path, monkeypatch):
    dest = tmp_path / "archive.zip"
    dest.write_bytes(zip_bytes())
    original = dest.read_bytes()

    class Response:
        def __init__(self, data):
            self.stream = io.BytesIO(data)

        def read(self, size=-1):
            return self.stream.read(size)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        all_caps.urllib.request,
        "urlopen",
        lambda req, timeout=600: Response(b"<html>not a zip</html>"),
    )

    with pytest.raises(ValueError, match="not a zip archive"):
        all_caps.download("https://example.test/a.zip", dest, all_caps._validate_zip)

    assert dest.read_bytes() == original
    assert not dest.with_name(dest.name + ".tmp").exists()


def test_not_covered_provinces_are_explicit_and_documented():
    assert set(all_caps.NOT_COVERED) == {"01", "20", "31", "48"}
    assert set(all_caps.NOT_COVERED) <= set(all_caps.PROVINCE_CAPITALS)
    doc = (ROOT / "docs/explorations/cadastre_all_capitals.md").read_text(encoding="utf-8")
    for token in (
        "not covered",
        "01",
        "20",
        "31",
        "48",
        "País Vasco",
        "Navarra",
        "Ceuta",
        "Melilla",
        "07040",
        "17085",
        "22901",
        "30030",
        "35017",
    ):
        assert token in doc
    notes = cac.summarise([])["notes"]
    assert any("Not covered" in note and "Navarra" in note for note in notes)
    assert any("Ceuta and Melilla" in note for note in notes)


def test_main_excludes_not_covered_from_failure_denominator(temp_manifest, monkeypatch, capsys):
    tmp, _man_path = temp_manifest
    setup_all_caps(tmp, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["fetch_cadastre_all_capitals.py", "--check"])
    monkeypatch.setattr(
        all_caps,
        "capital_ine_codes",
        lambda: {cc: f"{cc}001" for cc in all_caps.PROVINCE_CAPITALS},
    )
    called = []

    def fake_fetch(cc, ine, offline):
        called.append(cc)
        if cc in all_caps.NOT_COVERED:
            raise AssertionError("not-covered province was fetched")
        if cc == "02":
            raise ValueError("boom")
        return [{"ine_municipality": ine}], "2026-08-21"

    monkeypatch.setattr(all_caps, "fetch_province", fake_fetch)

    all_caps.main()

    out = capsys.readouterr().out
    assert set(called) == set(all_caps.PROVINCE_CAPITALS) - set(all_caps.NOT_COVERED)
    assert len(called) == 48
    assert "NOT COVERED" in out
    assert "coverage: 47/48 attempted capitals OK, failure rate 2%" in out


@pytest.fixture
def caps_env(temp_manifest, tmp_path, monkeypatch):
    root, man_path = temp_manifest
    raw = root / "data/raw"
    raw.mkdir(parents=True, exist_ok=True)
    archive = raw / "cadastre_granada_distritos_20230101.zip"
    monkeypatch.setattr(caps, "ROOT", root)
    monkeypatch.setattr(caps, "GRA_DISTRITOS", archive)
    monkeypatch.setattr(caps, "GRA_DISTRITOS_URL", "https://example.test/granada.zip")
    return root, archive, man_path


def seed_manifest(man_path: Path, rel: str, digest: str, source: dict) -> None:
    man_path.write_text(
        json.dumps(
            {
                "snapshot_date": "2026-08-21",
                "sha256": {rel: digest},
                "sources": {rel: source},
            },
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


class FakeResponse:
    def __init__(self, data: bytes):
        self.stream = io.BytesIO(data)

    def read(self, size=-1):
        return self.stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def raise_404(req, timeout=180):
    raise HTTPError(req.full_url, 404, "Not Found", {}, None)


def test_granada_failed_download_keeps_pinned_local_file(caps_env, monkeypatch, capsys):
    root, archive, man_path = caps_env
    data = zip_bytes()
    archive.write_bytes(data)
    rel = str(archive.relative_to(root))
    source = {"url": "old-url", "publisher": "old", "accessed": "2026-08-21", "note": "old"}
    seed_manifest(man_path, rel, hashlib.sha256(data).hexdigest(), source)
    before = man_path.read_bytes()
    monkeypatch.setattr(caps.urllib.request, "urlopen", raise_404)

    assert caps.fetch_granada_districts() == "kept"

    assert archive.read_bytes() == data
    assert man_path.read_bytes() == before
    out = capsys.readouterr().out
    assert "keeping pinned local file" in out
    assert "restore it from backup" not in out


def test_granada_failed_download_with_missing_file_fails(caps_env, monkeypatch):
    root, archive, man_path = caps_env
    rel = str(archive.relative_to(root))
    seed_manifest(man_path, rel, "0" * 64, {"url": "old-url"})
    monkeypatch.setattr(caps.urllib.request, "urlopen", raise_404)

    with pytest.raises(ValueError, match="restore it from backup"):
        caps.fetch_granada_districts()

    assert not archive.exists()


def test_granada_failed_download_with_altered_file_fails_without_changes(caps_env, monkeypatch):
    root, archive, man_path = caps_env
    archive.write_bytes(b"altered bytes")
    rel = str(archive.relative_to(root))
    seed_manifest(man_path, rel, hashlib.sha256(zip_bytes()).hexdigest(), {"url": "old-url"})
    monkeypatch.setattr(caps.urllib.request, "urlopen", raise_404)

    with pytest.raises(ValueError, match="restore it from backup"):
        caps.fetch_granada_districts()

    assert archive.read_bytes() == b"altered bytes"


def test_granada_changed_download_is_not_adopted(caps_env, monkeypatch, capsys):
    root, archive, man_path = caps_env
    local = zip_bytes()
    archive.write_bytes(local)
    rel = str(archive.relative_to(root))
    pin = hashlib.sha256(local).hexdigest()
    seed_manifest(man_path, rel, pin, {"url": "old-url"})
    before = man_path.read_bytes()
    changed = zip_bytes(payload=b"<gml>changed</gml>")
    monkeypatch.setattr(
        caps.urllib.request,
        "urlopen",
        lambda req, timeout=180: FakeResponse(changed),
    )

    assert caps.fetch_granada_districts() == "kept"

    assert archive.read_bytes() == local
    assert man_path.read_bytes() == before
    out = capsys.readouterr().out
    assert "differs from manifest pin" in out
    assert "not adopting" in out


def test_granada_identical_download_is_adopted(caps_env, monkeypatch):
    root, archive, man_path = caps_env
    data = zip_bytes()
    rel = str(archive.relative_to(root))
    digest = hashlib.sha256(data).hexdigest()
    seed_manifest(man_path, rel, digest, {"url": "old-url"})
    monkeypatch.setattr(
        caps.urllib.request,
        "urlopen",
        lambda req, timeout=180: FakeResponse(data),
    )

    assert caps.fetch_granada_districts() == "adopted"

    assert archive.read_bytes() == data
    man = manifest.load()
    assert man["sha256"][rel] == digest
    assert man["sources"][rel]["url"] == "https://example.test/granada.zip"
