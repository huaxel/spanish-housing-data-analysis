"""Tests for scripts/data_archive.py and the --data-dir verifier path.

All archive creation, extraction and failure injection happens in pytest
tmp_path directories; live data/ and the user's backup dir are never touched.
"""

from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tarfile
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import data_archive  # noqa: E402
from spanish_housing import manifest  # noqa: E402


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_data(root: Path, files: dict[str, str]) -> Path:
    data = root / "data"
    for rel, content in files.items():
        p = data / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    return data


def _state_dir(data_dir: Path) -> Path:
    return data_archive._state_dir(data_dir)


def _manifest_for(data: Path, files: dict[str, str]) -> str:
    return json.dumps(
        {
            "snapshot_date": "2026-12-01",
            "sha256": {f"data/{rel}": _sha(data / rel) for rel in files},
            "sources": {},
        }
    )


def _make_archive(
    archive: Path, files: dict[str, str], *, manifest_json: str | None = None
) -> Path:
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("data")
        info.type = tarfile.DIRTYPE
        tar.addfile(info)
        if manifest_json is not None:
            payload = manifest_json.encode()
            info = tarfile.TarInfo("data/input_manifest.json")
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        for rel, content in files.items():
            payload = content.encode()
            info = tarfile.TarInfo(f"data/{rel}")
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return archive


# ---------------------------------------------------------------- backup


def test_backup_same_day_success(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1,2\n", "processed/b.txt": "x"})
    dest = tmp_path / "backups" / "spanish-housing-data-2026-12-01.tar.gz"
    result = data_archive.create_backup(data, dest)
    assert result == dest and dest.is_file()
    with tarfile.open(dest, "r:gz") as tar:
        names = tar.getnames()
    assert "data" in names and "data/raw/a.csv" in names


def test_backup_second_same_day_replacement_succeeds(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "first\n"})
    dest = tmp_path / "b.tar.gz"
    data_archive.create_backup(data, dest)
    (data / "raw" / "a.csv").write_text("second\n")
    data_archive.create_backup(data, dest)
    with tarfile.open(dest, "r:gz") as tar:
        assert tar.extractfile("data/raw/a.csv").read() == b"second\n"


def test_backup_temp_file_is_private(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    dest = tmp_path / "b.tar.gz"
    modes = []

    def spy_write(_data, tmp):
        modes.append(stat.S_IMODE(os.stat(tmp).st_mode))
        data_archive._write_archive(_data, tmp)

    data_archive.create_backup(data, dest, write_archive=spy_write)
    assert modes == [0o600]
    assert stat.S_IMODE(os.stat(dest).st_mode) == 0o600


def test_backup_failure_keeps_previous_copy_byte_identical(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    dest = tmp_path / "b.tar.gz"
    data_archive.create_backup(data, dest)
    before = dest.read_bytes()

    def boom(_data, _tmp):
        raise OSError(28, "No space left on device")

    with pytest.raises(OSError):
        data_archive.create_backup(data, dest, write_archive=boom)
    assert dest.read_bytes() == before


def test_backup_validation_failure_without_previous_leaves_no_archive(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    dest = tmp_path / "b.tar.gz"

    def bad_validate(_archive):
        raise data_archive.ArchiveError("truncated")

    with pytest.raises(data_archive.ArchiveError):
        data_archive.create_backup(data, dest, validate_archive=bad_validate)
    assert not dest.exists()
    assert list(tmp_path.glob(".*tmp*")) == []


def test_backup_validation_rejects_missing_gzip_trailer(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    dest = tmp_path / "b.tar.gz"
    data_archive.create_backup(data, dest)
    raw = dest.read_bytes()
    dest.write_bytes(raw[:-8])  # drop CRC32 + ISIZE trailer
    with pytest.raises((OSError, EOFError)):
        data_archive._validate_archive(dest)


def test_backup_supports_spaces_in_paths(tmp_path):
    base = tmp_path / "back up dir"
    data = _make_data(tmp_path / "my data", {"raw/a.csv": "1\n"})
    dest = base / "my backup.tar.gz"
    data_archive.create_backup(data, dest)
    assert dest.is_file()


def test_backup_rejects_destination_inside_data(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    with pytest.raises(data_archive.ArchiveError):
        data_archive.create_backup(data, data / "b.tar.gz")


def test_backup_rejects_reserved_lock_path_as_destination(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    lock_path = _state_dir(data) / "lock"
    with pytest.raises(data_archive.ArchiveError, match="reserved lock path"):
        data_archive.create_backup(data, lock_path)


def test_backup_refuses_held_lock(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    dest = tmp_path / "b.tar.gz"
    with data_archive._archive_lock(data):
        with pytest.raises(data_archive.ArchiveError, match="another backup/restore"):
            data_archive.create_backup(data, dest)
    assert not dest.exists()


def test_backup_refuses_symlink_lock(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    state = _state_dir(data)
    state.mkdir(parents=True)
    (state / "lock").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(data_archive.ArchiveError, match="symlink"):
        data_archive.create_backup(data, tmp_path / "b.tar.gz")


def test_backup_rejects_symlink_in_data_tree(tmp_path):
    data = _make_data(tmp_path, {"raw/a.csv": "1\n"})
    (data / "raw" / "link.csv").symlink_to(data / "raw" / "a.csv")
    with pytest.raises(data_archive.ArchiveError):
        data_archive.create_backup(data, tmp_path / "b.tar.gz")


# ----------------------------------------------------------------- stage


def test_stage_check_data_root_reads_candidate_not_live(tmp_path):
    live = _make_data(tmp_path / "live", {"raw/x.csv": "live-bytes"})
    cand = _make_data(tmp_path / "cand", {"raw/x.csv": "cand-bytes"})
    pins = {"data/raw/x.csv": _sha(cand / "raw" / "x.csv")}
    missing, mismatched = manifest.check(pins, data_root=cand)
    assert missing == [] and mismatched == []
    missing, mismatched = manifest.check(pins, data_root=live)
    assert mismatched == ["data/raw/x.csv"]


def test_stage_check_rejects_unknown_outside_pin_absolute_and_escape(tmp_path):
    cand = _make_data(tmp_path, {"raw/x.csv": "v"})
    with pytest.raises(ValueError):
        manifest.check({"evidence/other.txt": "0" * 64}, data_root=cand)
    with pytest.raises(ValueError):
        manifest.check({"/etc/passwd": "0" * 64}, data_root=cand)
    with pytest.raises(ValueError):
        manifest.check({"data/../secret": "0" * 64}, data_root=cand)


def test_stage_verifier_data_dir_reads_candidate_manifest(tmp_path):
    cand = _make_data(tmp_path / "stage", {"raw/x.csv": "cand-bytes"})
    (cand / "input_manifest.json").write_text(_manifest_for(cand, {"raw/x.csv": "cand-bytes"}))
    r = subprocess.run(
        [sys.executable, "scripts/verify_data.py", "--data-dir", str(cand)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 1
    # 1 pinned file proves the candidate manifest (not the live one) was read;
    # the missing candidate mart then fails the run.
    assert "manifest OK: 1 pinned files" in r.stdout
    assert "marts.duckdb absent" in r.stdout


def test_stage_verifier_data_dir_rejects_bad_sha_mapping(tmp_path):
    cand = _make_data(tmp_path / "stage", {"raw/x.csv": "v"})
    for bad in ('{"sha256": {}}', '{"sha256": ["data/raw/x.csv"]}', '{"sources": {}}'):
        (cand / "input_manifest.json").write_text(bad)
        r = subprocess.run(
            [sys.executable, "scripts/verify_data.py", "--data-dir", str(cand)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        assert r.returncode == 1, bad
        assert "sha256 mapping missing, empty or not an object" in r.stdout


def test_stage_manifest_import_no_data_paths_mkdir():
    code = (
        "import sys; sys.path.insert(0, 'src'); import spanish_housing.manifest; "
        "assert 'spanish_housing.data_paths' not in sys.modules"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_stage_preflight_rejects_truncated_archive(tmp_path):
    archive = _make_archive(tmp_path / "a.tar.gz", {"raw/x.csv": "v"}, manifest_json="{}")
    raw = archive.read_bytes()
    archive.write_bytes(raw[: len(raw) // 2])
    with pytest.raises((tarfile.ReadError, EOFError)):
        data_archive.preflight_members(archive)


def test_stage_restore_rejects_missing_gzip_trailer_with_live_tree(tmp_path):
    root = tmp_path / "root"
    live = _make_data(root, {"input_manifest.json": "old", "raw/old.csv": "old"})
    archive = _make_archive(
        tmp_path / "a.tar.gz", {"raw/new.csv": "new"}, manifest_json='{"sha256": {"a": "b"}}'
    )
    raw = archive.read_bytes()
    archive.write_bytes(raw[:-8])
    before = (live / "raw" / "old.csv").read_bytes()
    with pytest.raises((OSError, EOFError)):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert (live / "raw" / "old.csv").read_bytes() == before
    assert not (live / "raw" / "new.csv").exists()


def test_stage_restore_rejects_corrupt_archive_without_live_tree(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    live = root / "data"
    archive = _make_archive(
        tmp_path / "a.tar.gz", {"raw/new.csv": "new"}, manifest_json='{"sha256": {"a": "b"}}'
    )
    raw = archive.read_bytes()
    archive.write_bytes(raw[: len(raw) // 2])
    with pytest.raises((tarfile.ReadError, EOFError, OSError)):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert not live.exists()


def test_stage_preflight_rejects_links_outside_duplicates(tmp_path):
    def build(name: str, mutate) -> Path:
        archive = tmp_path / name
        with tarfile.open(archive, "w:gz") as tar:
            mutate(tar)
        return archive

    def with_symlink(tar):
        d = tarfile.TarInfo("data")
        d.type = tarfile.DIRTYPE
        tar.addfile(d)
        s = tarfile.TarInfo("data/link")
        s.type = tarfile.SYMTYPE
        s.linkname = "/etc/passwd"
        tar.addfile(s)

    def outside(tar):
        d = tarfile.TarInfo("data")
        d.type = tarfile.DIRTYPE
        tar.addfile(d)
        f = tarfile.TarInfo("evil/x")
        f.size = 1
        import io

        tar.addfile(f, io.BytesIO(b"x"))

    def duplicate(tar):
        d = tarfile.TarInfo("data")
        d.type = tarfile.DIRTYPE
        tar.addfile(d)
        import io

        for _ in range(2):
            f = tarfile.TarInfo("data/x")
            f.size = 1
            tar.addfile(f, io.BytesIO(b"x"))

    cases = [("s.tar.gz", with_symlink), ("o.tar.gz", outside), ("d.tar.gz", duplicate)]
    for name, mutate in cases:
        with pytest.raises(data_archive.ArchiveError):
            data_archive.preflight_members(build(name, mutate))


def test_stage_preflight_rejects_path_conflicts_in_either_order(tmp_path):
    def build(name: str, entries) -> Path:
        archive = tmp_path / name
        with tarfile.open(archive, "w:gz") as tar:
            for member_name, kind in entries:
                info = tarfile.TarInfo(member_name)
                if kind == "dir":
                    info.type = tarfile.DIRTYPE
                    tar.addfile(info)
                else:
                    info.size = 1
                    tar.addfile(info, io.BytesIO(b"x"))
        return archive

    file_then_dir = [("data", "dir"), ("data/x", "file"), ("data/x/y", "dir")]
    dir_then_file = [("data", "dir"), ("data/x", "dir"), ("data/x", "file")]
    file_then_implicit_dir = [("data", "dir"), ("data/x", "file"), ("data/x/y", "file")]
    root_as_file = [("data", "file")]
    cases = [
        ("c1.tar.gz", file_then_dir),
        ("c2.tar.gz", dir_then_file),
        ("c3.tar.gz", file_then_implicit_dir),
        ("c4.tar.gz", root_as_file),
    ]
    for name, entries in cases:
        with pytest.raises(data_archive.ArchiveError):
            data_archive.preflight_members(build(name, entries))


def test_stage_preflight_rejects_child_file_then_parent_file(tmp_path):
    # The reverse orders are covered above; this exact order used to slip
    # through preflight: data/sub/child.csv only *implies* data/sub, which
    # was not recorded as a seen directory, so the later data/sub file
    # entry was accepted and only blew up at extraction time.
    archive = tmp_path / "a.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        d = tarfile.TarInfo("data")
        d.type = tarfile.DIRTYPE
        tar.addfile(d)
        for name in ("data/sub/child.csv", "data/sub"):
            info = tarfile.TarInfo(name)
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(data_archive.ArchiveError, match="path conflict"):
        data_archive.preflight_members(archive)


def test_stage_extract_keeps_private_modes_and_strips_privilege_bits(tmp_path):
    archive = tmp_path / "a.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        d = tarfile.TarInfo("data")
        d.type = tarfile.DIRTYPE
        d.mode = 0o700
        tar.addfile(d)
        f = tarfile.TarInfo("data/secret.csv")
        f.size = 3
        f.mode = 0o600
        tar.addfile(f, io.BytesIO(b"abc"))
        g = tarfile.TarInfo("data/setuid.bin")
        g.size = 3
        g.mode = 0o4755
        tar.addfile(g, io.BytesIO(b"abc"))
    stage = tmp_path / "stage"
    stage.mkdir()
    candidate = data_archive.extract_archive(archive, stage)
    assert stat.S_IMODE(os.stat(candidate).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(candidate / "secret.csv").st_mode) == 0o600
    assert stat.S_IMODE(os.stat(candidate / "setuid.bin").st_mode) == 0o755


def test_stage_requires_nonempty_manifest(tmp_path):
    archive = _make_archive(
        tmp_path / "a.tar.gz", {"raw/x.csv": "v"}, manifest_json='{"sha256": {}}'
    )
    with pytest.raises(data_archive.ArchiveError):
        data_archive.restore(archive, tmp_path / "data", run_verifier=lambda _c: 0)


def test_stage_verifier_failure_preserves_live_bytes(tmp_path):
    live = _make_data(tmp_path / "root", {"input_manifest.json": "old", "raw/old.csv": "old"})
    archive = _make_archive(
        tmp_path / "a.tar.gz",
        {"raw/new.csv": "new"},
        manifest_json=(
            '{"snapshot_date": "2026-12-01", "sha256": {"data/raw/new.csv": "x"}, "sources": {}}'
        ),
    )
    before = (live / "raw" / "old.csv").read_bytes()
    with pytest.raises(data_archive.ArchiveError):
        data_archive.restore(archive, live, run_verifier=lambda _c: 1)
    assert (live / "raw" / "old.csv").read_bytes() == before
    assert (live / "raw" / "new.csv").exists() is False


# --------------------------------------------------------------- restore


def _good_archive(tmp_path: Path) -> Path:
    files = {"raw/new.csv": "new-bytes"}
    manifest_json = json.dumps(
        {
            "snapshot_date": "2026-12-01",
            "sha256": {"data/raw/new.csv": hashlib.sha256(b"new-bytes").hexdigest()},
            "sources": {},
        }
    )
    return _make_archive(tmp_path / "a.tar.gz", files, manifest_json=manifest_json)


def test_restore_healthy_keeps_old_in_recovery(tmp_path):
    root = tmp_path / "root"
    live = _make_data(root, {"input_manifest.json": "old", "raw/old.csv": "old"})
    archive = _good_archive(tmp_path)
    recovery = data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert (live / "raw" / "new.csv").read_text() == "new-bytes"
    assert not (live / "raw" / "old.csv").exists()
    assert recovery is not None and (recovery / "raw" / "old.csv").read_text() == "old"
    assert list(_state_dir(live).glob("stage-*")) == []


def test_restore_without_prior_destination(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    live = root / "data"
    archive = _good_archive(tmp_path)
    recovery = data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert recovery is None
    assert (live / "raw" / "new.csv").exists()


def test_restore_refuses_concurrent_operation(tmp_path):
    root = tmp_path / "root"
    live = _make_data(root, {"raw/old.csv": "old"})
    archive = _good_archive(tmp_path)
    state = _state_dir(live)
    state.mkdir(parents=True)
    lock_path = state / "lock"
    with lock_path.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(data_archive.ArchiveError, match="another backup/restore"):
            data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert (live / "raw" / "old.csv").exists()


def test_restore_second_rename_failure_rolls_back(tmp_path):
    root = tmp_path / "root"
    live = _make_data(root, {"raw/old.csv": "old"})
    archive = _good_archive(tmp_path)
    real_rename = os.rename

    def flaky(src, dst):
        # Fail only the candidate -> live install rename; the rollback
        # (recovery -> live) must still succeed.
        if Path(dst) == live and ".recovery-" not in Path(src).name:
            raise OSError("simulated install failure")
        return real_rename(src, dst)

    with pytest.raises(OSError):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0, rename=flaky)
    assert (live / "raw" / "old.csv").read_text() == "old"
    assert not (live / "raw" / "new.csv").exists()
    assert list(_state_dir(live).glob("data.recovery-*")) == []


def test_restore_rollback_failure_retains_named_recovery(tmp_path):
    root = tmp_path / "root"
    live = _make_data(root, {"raw/old.csv": "old"})
    archive = _good_archive(tmp_path)
    real_rename = os.rename

    def always_fail_to_live(src, dst):
        if Path(dst) == live:
            raise OSError("simulated failure")
        return real_rename(src, dst)

    with pytest.raises(data_archive.ArchiveError, match="retained at"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0, rename=always_fail_to_live)
    recoveries = list(_state_dir(live).glob("data.recovery-*"))
    assert len(recoveries) == 1
    assert (recoveries[0] / "raw" / "old.csv").read_text() == "old"


# ------------------------------------------------------- lock refusals


def test_restore_refuses_dangling_symlink_data_dir(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    live = root / "data"
    live.symlink_to(root / "missing")
    archive = _good_archive(tmp_path)
    with pytest.raises(data_archive.ArchiveError, match="symlink"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert live.is_symlink() and not live.exists()


def test_restore_refuses_live_symlink_data_dir(tmp_path):
    root = tmp_path / "root"
    real = _make_data(root / "real", {"raw/x.csv": "x"})
    live = root / "data"
    live.symlink_to(real)
    archive = _good_archive(tmp_path)
    with pytest.raises(data_archive.ArchiveError, match="symlink"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert live.is_symlink()
    assert (real / "raw" / "x.csv").read_text() == "x"
    assert not (real / "raw" / "new.csv").exists()


def test_restore_refuses_non_directory_data_dir(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    live = root / "data"
    live.write_text("not a dir")
    archive = _good_archive(tmp_path)
    with pytest.raises(data_archive.ArchiveError, match="not a directory"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert live.read_text() == "not a dir"


def test_restore_refuses_mountpoint_data_dir_without_side_effects(tmp_path, monkeypatch):
    live = _make_data(tmp_path / "root", {"raw/old.csv": "old"})
    monkeypatch.setattr(os.path, "ismount", lambda p: Path(p) == live)
    archive = _good_archive(tmp_path)
    with pytest.raises(data_archive.ArchiveError, match="mountpoint"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert (live / "raw" / "old.csv").read_text() == "old"
    # Refused before any state was created, chmod-ed or locked.
    assert not _state_dir(live).exists()


def test_restore_refuses_repo_root_and_ancestors(tmp_path, monkeypatch):
    # Synthetic project layout under tmp_path with ROOT/IGNORED_STATE_ROOT
    # monkeypatched to it: even on a regression of the refusal check, any
    # staging or rename could only ever touch temp dirs, never the real repo.
    fake_root = tmp_path / "proj"
    fake_root.mkdir()
    sentinel = fake_root / "sentinel.txt"
    sentinel.write_text("do-not-touch")
    monkeypatch.setattr(data_archive, "ROOT", fake_root)
    monkeypatch.setattr(data_archive, "IGNORED_STATE_ROOT", tmp_path / "artifacts" / "data-archive")
    archive = _good_archive(tmp_path)

    def failing_verifier(_candidate):
        raise AssertionError("verifier must never run on a refused target")

    def inert_rename(src, dst):
        raise AssertionError(f"rename must never run on a refused target: {src} -> {dst}")

    for target in (fake_root, fake_root.parent):
        with pytest.raises(data_archive.ArchiveError, match="repository root or an ancestor"):
            data_archive.restore(
                archive, target, run_verifier=failing_verifier, rename=inert_rename
            )
    assert sentinel.read_text() == "do-not-touch"


def test_restore_refuses_state_inside_data_dir(tmp_path, monkeypatch):
    live = _make_data(tmp_path / "root", {"raw/old.csv": "old"})
    monkeypatch.setattr(data_archive, "_state_dir", lambda _d: live / "state")
    archive = _good_archive(tmp_path)
    with pytest.raises(data_archive.ArchiveError, match="inside the data directory"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert (live / "raw" / "old.csv").read_text() == "old"
    assert not (live / "state").exists()


def test_restore_refuses_symlinked_state_component(tmp_path, monkeypatch):
    root = tmp_path / "root"
    real = root / "real"
    real.mkdir(parents=True)
    link = root / "link"
    link.symlink_to(real)
    live = _make_data(root / "proj", {"raw/old.csv": "old"})
    monkeypatch.setattr(data_archive, "_state_dir", lambda _d: link / "state")
    archive = _good_archive(tmp_path)
    with pytest.raises(data_archive.ArchiveError, match="symlink"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert (live / "raw" / "old.csv").read_text() == "old"
    assert list(real.iterdir()) == []


def test_restore_refuses_cross_filesystem_state_without_collateral_chmod(tmp_path, monkeypatch):
    live = _make_data(tmp_path / "root", {"raw/old.csv": "old"})
    state = _state_dir(live)
    state.mkdir(parents=True)
    before_mode = stat.S_IMODE(os.stat(state).st_mode)
    real_stat = os.stat

    def fake_stat(p, *args, **kwargs):
        st = real_stat(p, *args, **kwargs)
        if Path(p) == state:
            vals = list(tuple(st))
            vals[2] += 1  # pretend st_dev differs from the live tree
            return os.stat_result(vals)
        return st

    monkeypatch.setattr(os, "stat", fake_stat)
    archive = _good_archive(tmp_path)
    with pytest.raises(data_archive.ArchiveError, match="different filesystems"):
        data_archive.restore(archive, live, run_verifier=lambda _c: 0)
    assert (live / "raw" / "old.csv").read_text() == "old"
    # Refused before the state chmod and before the lock file was created.
    assert stat.S_IMODE(os.stat(state).st_mode) == before_mode
    assert not (state / "lock").exists()


# --------------------------------------------------------------- Makefile


def test_make_backup_target_with_safe_temp_paths(tmp_path):
    data = _make_data(tmp_path / "proj", {"raw/x.csv": "1\n"})
    backup_dir = tmp_path / "back ups"
    r = subprocess.run(
        [
            "make",
            "-C",
            str(ROOT),
            "backup",
            f"DATA_DIR={data}",
            f"BACKUP_DIR={backup_dir}",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    archives = list(backup_dir.glob("spanish-housing-data-*.tar.gz"))
    assert len(archives) == 1


def test_make_backup_target_with_quotes_and_dollar_in_paths(tmp_path):
    # Benign names only: spaces, a single quote, a double quote and a literal
    # dollar sign. The override text must reach the script verbatim and the
    # archive must land at exactly the intended path — nowhere else.
    data = _make_data(tmp_path / "my data", {"raw/x.csv": "1\n"})
    backup_dir = tmp_path / "ba ck'u\"ote $HOME dir"
    r = subprocess.run(
        [
            "make",
            "-C",
            str(ROOT),
            "backup",
            f"DATA_DIR={data}",
            f"BACKUP_DIR={backup_dir}",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    archives = list(backup_dir.glob("spanish-housing-data-*.tar.gz"))
    assert len(archives) == 1
    # Nothing was created at an expanded/shifted path instead.
    assert not (tmp_path / "ba ck'u\"ote  dir").exists()
    assert list((tmp_path / "HOME").glob("**/spanish-housing-data-*.tar.gz")) == []


def test_make_restore_target_requires_file(tmp_path):
    r = subprocess.run(
        ["make", "-C", str(ROOT), "restore"],
        capture_output=True,
        text=True,
    )
    assert r.returncode != 0
    assert "usage: make restore FILE=<tarball>" in r.stdout


def test_make_backup_default_dated_destination_under_temporary_home(tmp_path):
    # No BACKUP_DIR override: the Make-expanded default must land the dated
    # archive under the temporary HOME, never under the real one.
    home = tmp_path / "home"
    home.mkdir()
    data = _make_data(tmp_path / "proj", {"raw/x.csv": "1\n"})
    env = dict(os.environ, HOME=str(home))
    # Isolate from inherited overrides: a BACKUP_FILE/BACKUP_DIR in the
    # environment, or variable assignments carried in MAKEFLAGS, would
    # redirect the default destination away from the temporary HOME.
    env.pop("BACKUP_FILE", None)
    env.pop("BACKUP_DIR", None)
    env.pop("MAKEFLAGS", None)
    r = subprocess.run(
        ["make", "-C", str(ROOT), "backup", f"DATA_DIR={data}"],
        capture_output=True,
        text=True,
        env=env,
    )
    assert r.returncode == 0, r.stderr
    dest_dir = home / "backups" / "spanish-housing"
    archives = list(dest_dir.glob("spanish-housing-data-*.tar.gz"))
    assert [a.name for a in archives] == [f"spanish-housing-data-{date.today().isoformat()}.tar.gz"]
