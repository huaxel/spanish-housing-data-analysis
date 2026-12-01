"""Safe local backup and staged, verified restore of the data/ tree.

backup writes a private temporary archive beside the destination and
atomically replaces the previous one only after the finished archive
validates end to end — the complete gzip stream through its trailer plus
every member's contents — so a failed run leaves the last good backup
byte-identical. restore validates the same way, extracts into a private
staging directory, verifies the candidate with scripts/verify_data.py
--data-dir, and only then swaps it in, keeping the previous tree in a
named recovery directory. All operations assume a quiescent local data
tree; a cooperating flock on a reserved lock file refuses concurrent
backup/restore of the same data directory.

These are local, TRUSTED archives: staged verification (manifest hashes +
DuckDB mart checks) is a correctness check, not a security sandbox, and
the archives may contain sensitive publisher data, so temporary files,
staging and recovery directories are kept private (0600/0700).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import gzip
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT_NAME = "data"
VERIFY_SCRIPT = ROOT / "scripts" / "verify_data.py"
# In-repo data trees keep lock/staging/recovery under this git-ignored
# directory so they never show up as untracked (and never get committed);
# data trees outside the repo use a private sibling state directory.
IGNORED_STATE_ROOT = ROOT / "artifacts" / "data-archive"


class ArchiveError(RuntimeError):
    pass


def _state_dir(data_dir: Path) -> Path:
    """Private archive-state dir for lock/staging/recovery of data_dir.

    Derived from the *resolved* data path so aliases of the same tree (a
    symlinked parent, `x/../x`, ...) map to one state directory and therefore
    one lock file; the raw text of data_dir never reaches the filesystem.
    """
    resolved = data_dir.resolve()
    try:
        resolved.relative_to(ROOT)
    except ValueError:
        return resolved.parent / f".{resolved.name}.archive-state"
    return IGNORED_STATE_ROOT / resolved.name


def _refuse_symlinked_state_components(state: Path) -> None:
    """Refuse a state path that traverses a symlink or non-directory.

    The state chmod below and the lock file must never land in (or widen) a
    directory reached through a symlinked component.
    """
    current = Path(state.anchor)
    for part in state.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise ArchiveError(f"refusing: state path component {current} is a symlink")
        if current.exists() and not current.is_dir():
            raise ArchiveError(f"refusing: state path component {current} is not a directory")
        if not current.exists():
            return  # deeper components do not exist yet


def _require_same_filesystem(state: Path, live: Path) -> None:
    """The candidate install and the recovery swap are renames between the
    state directory and the live tree, so both must share a filesystem —
    an EXDEV at publish time would otherwise strand the live tree mid-swap.
    """
    state_dev = os.stat(state).st_dev
    probe = live if live.exists() else live.parent
    live_dev = os.stat(probe).st_dev
    if state_dev != live_dev:
        raise ArchiveError(
            f"refusing: archive state {state} and data directory {live} "
            "are on different filesystems"
        )


@contextlib.contextmanager
def _archive_lock(data_dir: Path) -> contextlib.AbstractContextManager[Path]:
    """Exclusive flock on the reserved lock file for this data directory.

    The lock file is opened without truncation and without following
    symlinks, so its inode (the lock identity) is stable across runs. The
    live target itself is vetted before the state directory is created,
    chmod-ed or staged into: a symlink (dangling links included), a
    non-directory, a mountpoint, the repository root or one of its
    ancestors, an archive state that would sit inside the live tree or
    behind a symlinked path component, and a state directory on a different
    filesystem from the live tree are all refused up front.
    """
    live = Path(data_dir)
    if live.is_symlink():
        raise ArchiveError(f"refusing: data directory {live} is a symlink")
    if live.exists() and not live.is_dir():
        raise ArchiveError(f"refusing: {live} exists and is not a directory")
    if live.is_dir() and os.path.ismount(live):
        raise ArchiveError(f"refusing: {live} is a mountpoint")
    resolved = live.resolve()
    if resolved == ROOT or resolved in ROOT.parents:
        raise ArchiveError(
            f"refusing: data directory {resolved} is the repository root or an ancestor of it"
        )
    parent = resolved.parent
    if parent.is_symlink() or not parent.is_dir():
        raise ArchiveError(f"refusing: {parent} is not a real local directory")
    state = _state_dir(live)
    if state == resolved or resolved in state.parents:
        raise ArchiveError(f"refusing: archive state {state} would sit inside the data directory")
    _refuse_symlinked_state_components(state)
    try:
        state.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ArchiveError(f"refusing: cannot create private state directory {state}: {e}") from e
    _require_same_filesystem(state, resolved)
    os.chmod(state, 0o700)
    lock_path = state / "lock"
    if lock_path.is_symlink():
        raise ArchiveError(f"refusing: existing lock path {lock_path} is a symlink")
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as e:
        os.close(fd)
        raise ArchiveError(f"refusing: another backup/restore holds {lock_path}") from e
    try:
        yield lock_path
    finally:
        os.close(fd)


def _check_data_tree(data_dir: Path) -> None:
    """Require a real local directory of regular files/directories only."""
    if data_dir.is_symlink() or not data_dir.is_dir():
        raise ArchiveError(f"{data_dir} is not a real local directory")
    for dirpath, dirnames, filenames in os.walk(data_dir, followlinks=False):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            if p.is_symlink():
                raise ArchiveError(f"refusing symlink in data tree: {p}")
            if p.is_dir():
                continue
            if not p.is_file():
                raise ArchiveError(f"refusing special file in data tree: {p}")


def _write_archive(data_dir: Path, dest: Path) -> None:
    # dereference=True stores hardlinked files as regular members instead of
    # link members, so archives stay readable on filesystems without links.
    with tarfile.open(dest, "w:gz", dereference=True) as tar:
        tar.add(data_dir, arcname=DATA_ROOT_NAME)


def _validate_archive(archive: Path) -> None:
    """Read the complete gzip stream through its trailer, then every member.

    The tar reader stops at the end-of-archive blocks and never sees the
    gzip trailer, so the stream is decompressed separately to EOF, which
    checks the CRC32/ISIZE trailer; member contents are then read in full.
    """
    with gzip.open(archive, "rb") as gz:
        while gz.read(1 << 20):
            pass
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if member.isreg():
                f = tar.extractfile(member)
                if f is not None:
                    while f.read(1 << 20):
                        pass


def create_backup(
    data_dir: Path,
    dest: Path,
    *,
    write_archive=_write_archive,
    validate_archive=_validate_archive,
) -> Path:
    """Write dest atomically; any failure leaves a previous dest untouched."""
    data_dir, dest = Path(data_dir), Path(dest)
    _check_data_tree(data_dir)
    resolved_data = data_dir.resolve()
    resolved_dest = dest.resolve()
    if resolved_dest.is_relative_to(resolved_data):
        raise ArchiveError(f"destination {dest} resolves inside the data tree")
    with _archive_lock(data_dir) as lock_path:
        if resolved_dest == lock_path.resolve():
            raise ArchiveError(f"destination {dest} is the reserved lock path")
        dest.parent.mkdir(parents=True, exist_ok=True)
        # mkstemp creates the temp archive private (0600); the archive may
        # contain sensitive publisher data.
        fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.tmp-", dir=dest.parent)
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            write_archive(data_dir, tmp)
            validate_archive(tmp)
            os.chmod(tmp, 0o600)
            os.replace(tmp, dest)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    return dest


def _member_name(member: tarfile.TarInfo) -> str:
    name = member.name.rstrip("/")
    norm = posixpath.normpath(name)
    if (
        not name
        or posixpath.isabs(name)
        or name.startswith("/")
        or norm != name
        or ".." in norm.split("/")
    ):
        raise ArchiveError(f"unsafe archive member name: {member.name!r}")
    if norm != DATA_ROOT_NAME and not norm.startswith(DATA_ROOT_NAME + "/"):
        raise ArchiveError(f"archive member outside {DATA_ROOT_NAME}/: {member.name!r}")
    return norm


def _check_ancestors_free_of_files(norm: str, seen_files: set[str]) -> None:
    """Reject implicit parent directories that an earlier file entry claimed."""
    parent = posixpath.dirname(norm)
    while parent and parent != DATA_ROOT_NAME:
        if parent in seen_files:
            raise ArchiveError(f"path conflict: {parent!r} is both file and directory")
        parent = posixpath.dirname(parent)


def _implied_dirs(norm: str) -> set[str]:
    """Ancestor directories a member implies below the archive root.

    A `data/a/b.txt` entry creates `data/a` implicitly even with no explicit
    `data/a/` entry before it; preflight records those implicit directories
    so a later entry claiming the same path as a file is rejected before
    extraction, whatever the entry order.
    """
    implied: set[str] = set()
    parent = posixpath.dirname(norm)
    while parent and parent != DATA_ROOT_NAME:
        implied.add(parent)
        parent = posixpath.dirname(parent)
    return implied


def preflight_members(archive: Path) -> list[tuple[str, tarfile.TarInfo]]:
    """Validate member types and paths before anything is written to disk."""
    members: list[tuple[str, tarfile.TarInfo]] = []
    seen_files: set[str] = set()
    seen_dirs: set[str] = set()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            norm = _member_name(member)
            if member.isdir():
                if norm in seen_files:
                    raise ArchiveError(f"path conflict: {norm!r} is both file and directory")
                _check_ancestors_free_of_files(norm, seen_files)
                seen_dirs.add(norm)
                seen_dirs |= _implied_dirs(norm)
            elif member.isreg():
                if norm in seen_files:
                    raise ArchiveError(f"duplicate file entry: {norm!r}")
                if norm in seen_dirs:
                    raise ArchiveError(f"path conflict: {norm!r} is both file and directory")
                _check_ancestors_free_of_files(norm, seen_files)
                seen_files.add(norm)
                seen_dirs |= _implied_dirs(norm)
            else:
                raise ArchiveError(
                    f"disallowed member type in archive: {member.name!r} "
                    f"(links and special files are not extracted)"
                )
            members.append((norm, member))
    if DATA_ROOT_NAME not in seen_dirs:
        raise ArchiveError(f"archive root {DATA_ROOT_NAME!r} must be a directory entry")
    return members


def _ensure_parents_private(target: Path) -> None:
    missing: list[Path] = []
    p = target.parent
    while not p.exists():
        missing.append(p)
        p = p.parent
    for p in reversed(missing):
        os.mkdir(p, 0o700)


def extract_archive(archive: Path, stage_root: Path) -> Path:
    """Preflight, then extract into a fresh staging dir; return the candidate.

    Archived permission bits are preserved (masked to 0o777, so no setuid/
    setgid/sticky is imported and a previously private 0600 file is not
    made world-readable); implicitly created parents stay private (0700).
    """
    members = preflight_members(archive)
    with tarfile.open(archive, "r:gz") as tar:
        by_name = {m.name.rstrip("/"): m for m in tar.getmembers()}
        for norm, member in members:
            target = stage_root / norm
            if member.isdir():
                _ensure_parents_private(target)
                target.mkdir(exist_ok=True)
            else:
                _ensure_parents_private(target)
                src = tar.extractfile(by_name[member.name.rstrip("/")])
                if src is None:
                    raise ArchiveError(f"cannot read archive member {member.name!r}")
                with src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                os.chmod(target, member.mode & 0o777)
        for norm, member in members:
            if member.isdir():
                # A directory always keeps owner rwx so the tree stays
                # traversable; archived group/other bits are preserved.
                os.chmod(stage_root / norm, (member.mode & 0o777) | 0o700)
    return stage_root / DATA_ROOT_NAME


def require_manifest(candidate: Path) -> None:
    manifest_path = candidate / "input_manifest.json"
    if not manifest_path.is_file():
        raise ArchiveError(f"candidate has no {DATA_ROOT_NAME}/input_manifest.json")
    try:
        man = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ArchiveError(f"candidate input_manifest.json unreadable: {e}") from e
    if not isinstance(man.get("sha256"), dict) or not man["sha256"]:
        raise ArchiveError("candidate input_manifest.json has an empty sha256 mapping")


def default_run_verifier(candidate: Path) -> int:
    return subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), "--data-dir", str(candidate)],
        cwd=ROOT,
    ).returncode


def publish(candidate: Path, live: Path, recovery_parent: Path, *, rename=os.rename) -> Path | None:
    """Swap the verified candidate in, keeping the previous tree for recovery.

    Returns the recovery directory (None if there was no previous data). On
    install failure the old directory is rolled back; if the rollback itself
    fails, the recovery directory is retained and named in the error.
    """
    recovery: Path | None = None
    if live.exists() or live.is_symlink():
        recovery = recovery_parent / (
            f"{live.name}.recovery-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
        )
        rename(live, recovery)
    try:
        rename(candidate, live)
    except OSError as install_error:
        if recovery is not None:
            try:
                rename(recovery, live)
            except OSError as rollback_error:
                raise ArchiveError(
                    f"install failed ({install_error}) and rollback failed "
                    f"({rollback_error}); previous data retained at {recovery}"
                ) from rollback_error
        raise
    return recovery


def restore(
    archive: Path,
    data_dir: Path,
    *,
    run_verifier=default_run_verifier,
    rename=os.rename,
) -> Path | None:
    """Validate, stage, verify and publish an archive; live data is never
    touched first.

    Returns the recovery directory holding the replaced tree (None when there
    was no previous data). The lock, staging and recovery all live in the
    private archive-state directory for this data tree, outside the live
    tree, and only serialize backup/restore of this data directory.
    """
    archive, data_dir = Path(archive), Path(data_dir)
    if not archive.is_file():
        raise ArchiveError(f"archive not found: {archive}")
    with _archive_lock(data_dir):
        _validate_archive(archive)
        state = _state_dir(data_dir)
        stage_root = Path(tempfile.mkdtemp(prefix="stage-", dir=state))
        try:
            candidate = extract_archive(archive, stage_root)
            require_manifest(candidate)
            rc = run_verifier(candidate)
            if rc != 0:
                raise ArchiveError(f"staged verification failed (exit {rc}); live data untouched")
            return publish(candidate, data_dir, state, rename=rename)
        finally:
            # Only the staging dir is removed; the recovery tree lives in the
            # state dir and is never deleted here.
            shutil.rmtree(stage_root, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_backup = sub.add_parser("backup", help="atomically write a data/ tarball")
    p_backup.add_argument("--data-dir", type=Path, required=True)
    p_backup.add_argument("--dest", type=Path, required=True)

    p_restore = sub.add_parser("restore", help="stage, verify and publish an archive")
    p_restore.add_argument("--archive", type=Path, required=True)
    p_restore.add_argument("--data-dir", type=Path, required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            dest = create_backup(args.data_dir, args.dest)
            print(f"wrote {dest}")
        else:
            recovery = restore(args.archive, args.data_dir)
            if recovery is not None:
                print(f"restored; previous data kept at {recovery} (delete manually when done)")
            else:
                print("restored; no previous data existed")
    except ArchiveError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
