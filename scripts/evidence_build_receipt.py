"""Offline receipt binding an Evidence build to the exact inputs it consumed.

`evidence-build-current` used to compare mtimes of whole source directories
against `evidence/build/index.html`; that misses content-only dataset changes
and cries wolf on unchanged touches. This script instead fingerprints the
dashboard's *direct* build inputs (pages, components, sources, static, the
npm/Evidence config files, fix_build_meta.py, and every DuckDB referenced by a
source connection) with streamed SHA-256, and records a versioned receipt next
to the build lock under `evidence/.evidence/build-receipt/` (git-ignored,
never served).

Lifecycle, driven by the Makefile under BUILD_LOCK:

  invalidate  drop any successful receipt before any build work can fail
  snapshot    write the pending input inventory just before npm runs
  finish      after npm + HTML postprocessing: refuse input drift, require
              index.html, bind the receipt to the built output, publish it
  check       read-only: recompute inputs+outputs and compare with the receipt

A leftover pending file never authorizes anything. Missing, malformed or
unsupported-version receipts make `check` fail with "run make evidence-build".
Stdlib only, Python 3.11+.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

VERSION = 1
CHUNK = 1024 * 1024

EVIDENCE_DIRS = ("pages", "components", "sources", "static")
EVIDENCE_FILES = ("package.json", "package-lock.json", "evidence.config.yaml")
REPO_FILES = ("scripts/fix_build_meta.py",)
BUILD_DIR = "evidence/build"
RECEIPT_DIR = "evidence/.evidence/build-receipt"
PENDING_NAME = "pending.json"
RECEIPT_NAME = "receipt.json"


class ReceiptError(Exception):
    """Actionable refusal: message names the relative paths to fix."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(root: Path, path: Path) -> str:
    """Lexical repo-relative POSIX path — never resolves symlinks away."""
    return os.path.relpath(path, root).replace(os.sep, "/")


def _assert_no_symlink_ancestors(root: Path, rel: str) -> None:
    """Fail closed if the root or any path component down to rel is a link."""
    if root.is_symlink():
        raise ReceiptError(f"repository root is a symlink: {root}")
    current = root
    for part in Path(rel).parts:
        current = current / part
        if current.is_symlink():
            raise ReceiptError(f"symlink on input/output path: {_rel(root, current)}")


def _regular(root: Path, rel: str) -> Path:
    _assert_no_symlink_ancestors(root, rel)
    path = root / rel
    if path.is_symlink() or not path.is_file():
        raise ReceiptError(f"missing expected build input: {rel}")
    return path


def _tree(root: Path, rel_dir: str, entries: dict[str, str]) -> None:
    _assert_no_symlink_ancestors(root, rel_dir)
    base = root / rel_dir
    if base.is_symlink() or not base.is_dir():
        raise ReceiptError(f"missing expected build input root: {rel_dir}/")

    def _on_error(error: OSError) -> None:
        raise ReceiptError(f"cannot scan {rel_dir}/: {error}") from error

    for dirpath, dirnames, filenames in os.walk(base, onerror=_on_error):
        dirnames.sort()
        for name in dirnames:
            if (Path(dirpath) / name).is_symlink():
                raise ReceiptError(
                    f"symlinked directory in build inputs: {_rel(root, Path(dirpath) / name)}"
                )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = _rel(root, path)
            if path.is_symlink():
                raise ReceiptError(f"symlink in build inputs: {rel}")
            if not path.is_file():
                raise ReceiptError(f"unsupported non-regular input: {rel}")
            entries[rel] = _sha256(path)


def parse_connection(root: Path, rel: str) -> str:
    """Strictly parse one simple DuckDB connection.yaml; return its DB repo path.

    Only the current simple form is supported (`name`, `type: duckdb`,
    `options.filename` as a single relative scalar). Anything else — remote or
    dynamic connections, extra keys, lists — is rejected, not skipped.
    """
    path = _regular(root, rel)
    conn_dir_rel = os.path.dirname(rel)
    name = None
    db_type = None
    filename = None
    section = None
    seen: set[str] = set()
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith((" ", "\t")):
            if section != "options" or not raw.strip().startswith("filename:"):
                raise ReceiptError(f"{rel}:{lineno}: unsupported connection form")
            key, _, value = raw.strip().partition(":")
            if key != "filename" or filename is not None:
                raise ReceiptError(f"{rel}:{lineno}: unsupported connection form")
            filename = _scalar(rel, lineno, value)
            continue
        section = None
        key, sep, value = raw.partition(":")
        if not sep:
            raise ReceiptError(f"{rel}:{lineno}: unsupported connection form")
        key = key.strip()
        if key in seen:
            raise ReceiptError(f"{rel}:{lineno}: duplicate top-level key {key!r}")
        seen.add(key)
        if key == "name":
            name = _scalar(rel, lineno, value)
        elif key == "type":
            db_type = _scalar(rel, lineno, value)
        elif key == "options":
            section = "options"
            if value.strip():
                raise ReceiptError(f"{rel}:{lineno}: unsupported connection form")
        else:
            raise ReceiptError(f"{rel}:{lineno}: unsupported connection key {key!r}")
    if db_type != "duckdb":
        raise ReceiptError(f"{rel}: only type: duckdb is supported, got {db_type!r}")
    if not name or not filename:
        raise ReceiptError(f"{rel}: connection must declare name and options.filename")
    if os.path.isabs(filename):
        raise ReceiptError(f"{rel}: absolute filename is ambiguous: {filename!r}")
    rel_db = os.path.normpath(os.path.join(conn_dir_rel, filename)).replace(os.sep, "/")
    if rel_db.startswith("../") or rel_db == ".." or os.path.isabs(rel_db):
        raise ReceiptError(f"{rel}: filename escapes the repository: {filename!r}")
    if not rel_db.startswith("data/processed/"):
        raise ReceiptError(f"{rel}: database must live under data/processed/, got {rel_db!r}")
    _assert_no_symlink_ancestors(root, rel_db)
    db = root / rel_db
    if db.is_symlink() or not db.is_file():
        raise ReceiptError(f"missing database referenced by {rel}: {rel_db}")
    return rel_db


def _scalar(rel: str, lineno: int, value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    if not value or value != value.strip():
        raise ReceiptError(f"{rel}:{lineno}: unsupported scalar value")
    return value


def inventory_inputs(root: Path) -> list[list[str]]:
    """Sorted [repo-relative path, sha256] entries for the direct build inputs."""
    entries: dict[str, str] = {}
    for rel_dir in EVIDENCE_DIRS:
        _tree(root, f"evidence/{rel_dir}", entries)
    for rel in EVIDENCE_FILES:
        entries[f"evidence/{rel}"] = _sha256(_regular(root, f"evidence/{rel}"))
    for rel in REPO_FILES:
        entries[rel] = _sha256(_regular(root, rel))
    sources = root / "evidence/sources"
    source_dirs = sorted(p for p in sources.iterdir() if p.is_dir() and not p.is_symlink())
    if not source_dirs:
        raise ReceiptError("empty connection inventory: evidence/sources/*/connection.yaml")
    for source_dir in source_dirs:
        if (source_dir / "connection.yaml").is_symlink() or not (
            source_dir / "connection.yaml"
        ).is_file():
            raise ReceiptError(f"missing connection file: {_rel(root, source_dir)}/connection.yaml")
    for source_dir in source_dirs:
        rel_db = parse_connection(root, f"{_rel(root, source_dir)}/connection.yaml")
        if rel_db not in entries:
            entries[rel_db] = _sha256(root / rel_db)
    return [[rel, entries[rel]] for rel in sorted(entries)]


def inventory_outputs(root: Path) -> list[list[str]]:
    entries: dict[str, str] = {}
    _tree(root, BUILD_DIR, entries)
    return [[rel, entries[rel]] for rel in sorted(entries)]


def _paths(entries: list[list[str]]) -> dict[str, str]:
    return {path: digest for path, digest in entries}


def _diff(expected: dict[str, str], actual: dict[str, str]) -> list[str]:
    lines = []
    for rel in sorted(set(expected) - set(actual)):
        lines.append(f"  missing: {rel}")
    for rel in sorted(set(actual) - set(expected)):
        lines.append(f"  added:   {rel}")
    for rel in sorted(set(expected) & set(actual)):
        if expected[rel] != actual[rel]:
            lines.append(f"  changed: {rel}")
    return lines


def _receipt_dir(root: Path) -> Path:
    return root / RECEIPT_DIR


def _write_json(root: Path, name: str, payload: dict) -> None:
    directory = _receipt_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=f".{name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, directory / name)
    except BaseException:
        os.unlink(tmp)
        raise


def _validate_entries(name: str, key: str, entries: object) -> list[list[str]]:
    """Validate receipt entries: [posix-rel path, sha256 hex] pairs, no dupes."""
    if not isinstance(entries, list):
        raise ReceiptError(f"malformed {key} in {RECEIPT_DIR}/{name}")
    seen: set[str] = set()
    for entry in entries:
        if (
            not isinstance(entry, list)
            or len(entry) != 2
            or not isinstance(entry[0], str)
            or not isinstance(entry[1], str)
        ):
            raise ReceiptError(f"malformed {key} entry in {RECEIPT_DIR}/{name}: {entry!r}")
        rel, digest = entry
        if (
            not rel
            or os.path.isabs(rel)
            or ".." in Path(rel).parts
            or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
        ):
            raise ReceiptError(f"malformed {key} entry in {RECEIPT_DIR}/{name}: {entry!r}")
        if rel in seen:
            raise ReceiptError(f"duplicate path in {key} of {RECEIPT_DIR}/{name}: {rel}")
        seen.add(rel)
    return entries


def _load(root: Path, name: str) -> dict:
    path = _receipt_dir(root) / name
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReceiptError(f"missing or malformed {RECEIPT_DIR}/{name}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("version") != VERSION:
        raise ReceiptError(f"unsupported receipt version in {RECEIPT_DIR}/{name}")
    payload["inputs"] = _validate_entries(name, "inputs", payload.get("inputs"))
    if "outputs" in payload:
        payload["outputs"] = _validate_entries(name, "outputs", payload.get("outputs"))
    return payload


def invalidate(root: Path) -> None:
    """Drop the successful receipt; called under the lock before any build work."""
    path = _receipt_dir(root) / RECEIPT_NAME
    path.unlink(missing_ok=True)


def snapshot(root: Path) -> None:
    """Record the pending input inventory just before npm consumes it."""
    _write_json(root, PENDING_NAME, {"version": VERSION, "inputs": inventory_inputs(root)})


def finish(root: Path) -> None:
    """Certify the finished build: refuse drift, require index.html, publish."""
    pending = _load(root, PENDING_NAME)
    drift = _diff(_paths(pending["inputs"]), _paths(inventory_inputs(root)))
    if drift:
        raise ReceiptError("inputs changed between snapshot and finish:\n" + "\n".join(drift))
    index = root / BUILD_DIR / "index.html"
    if not index.is_file():
        raise ReceiptError(f"build produced no {BUILD_DIR}/index.html")
    outputs = inventory_outputs(root)
    if not any(rel == f"{BUILD_DIR}/index.html" for rel, _ in outputs):
        raise ReceiptError(f"build output inventory lacks {BUILD_DIR}/index.html")
    _write_json(
        root, RECEIPT_NAME, {"version": VERSION, "inputs": pending["inputs"], "outputs": outputs}
    )
    (_receipt_dir(root) / PENDING_NAME).unlink(missing_ok=True)


def check(root: Path) -> None:
    """Read-only: the built output must match the receipt's inputs and outputs."""
    try:
        receipt = _load(root, RECEIPT_NAME)
    except ReceiptError as exc:
        raise ReceiptError(f"{exc} — run make evidence-build") from exc
    problems = _diff(_paths(receipt["inputs"]), _paths(inventory_inputs(root)))
    outputs = receipt.get("outputs")
    if not isinstance(outputs, list):
        problems.append(f"  malformed: {RECEIPT_DIR}/{RECEIPT_NAME} outputs")
    else:
        if not any(rel == f"{BUILD_DIR}/index.html" for rel, _ in outputs):
            problems.append(f"  malformed: {RECEIPT_DIR}/{RECEIPT_NAME} lacks index.html")
        problems += _diff(_paths(outputs), _paths(inventory_outputs(root)))
    if problems:
        raise ReceiptError(
            "evidence/build does not match its recorded inputs/outputs "
            "— run make evidence-build:\n" + "\n".join(problems)
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("invalidate", "snapshot", "finish", "check"))
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    root = Path(os.path.abspath(os.path.normpath(args.root)))
    for ancestor in [root, *root.parents]:
        if ancestor.is_symlink():
            print(f"Refusing: symlinked path component: {ancestor}", file=sys.stderr)
            return 1
    try:
        {"invalidate": invalidate, "snapshot": snapshot, "finish": finish, "check": check}[
            args.command
        ](root)
    except ReceiptError as exc:
        print(f"Refusing: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
