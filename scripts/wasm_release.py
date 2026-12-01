"""Exact DuckDB WASM release paths: generate, check, verify.

`evidence/worker.js` used to fetch `duckdb-<kind>.wasm` from the pinned npm
CDN for any hashed filename, so an edge-cache miss on a stale hashed URL could
serve the current version's bytes under the wrong name. This plan binds each
request path to the exact release asset instead:

  generate  enumerate evidence/build/_app/immutable/assets/duckdb-*.wasm,
            validate filenames (kinds eh/mvp, optional coi; eh+mvp required;
            one per kind; no unknowns, duplicates, empty or missing files),
            hash each blob (SHA-256 — the bundler suffix is NOT a digest),
            and atomically write a deterministic, git-ignored ES module to
            evidence/.evidence/wasm-paths.generated.mjs mapping exact URL
            path -> {kind, sha256, bytes}. The sole dependency version is
            derived
            from evidence/package-lock.json (@duckdb/duckdb-wasm).
  check     rederive the map from the build and require byte-exact agreement
            with the generated module. Local only, no network.
  verify    check + CDN byte-identity preflight: fetch each
            <cdn>/duckdb-<kind>.wasm (the provisioned npm dist filenames,
            NOT <kind>.wasm) with curl and require success AND SHA-256
            equality with the local blob. Fail closed on partial downloads
            (a nonzero curl exit is never accepted, even with output bytes).

`make evidence-build` runs `generate` after npm succeeds and before the build
receipt is finalized; `make wasm-verify` (deploy gate) runs `verify`;
`make wasm-paths-check` runs the network-free `check`. Stdlib only, 3.11+.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CHUNK = 1024 * 1024
ASSET_DIR = "evidence/build/_app/immutable/assets"
MODULE_DIR = "evidence/.evidence"
MODULE_NAME = "wasm-paths.generated.mjs"
LOCKFILE = "evidence/package-lock.json"
LOCK_KEY = "node_modules/@duckdb/duckdb-wasm"
SUPPORTED_KINDS = ("eh", "mvp", "coi")
REQUIRED_KINDS = ("eh", "mvp")
CDN_TEMPLATE = "https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@{version}/dist"
FILENAME_RE = re.compile(r"^duckdb-(?P<kind>[^.]+)\.(?P<suffix>.+)\.wasm$")
# Vite content-hash suffixes are URL-safe (base64url alphabet) only: letters,
# digits, underscore, hyphen. Anything else could produce a pathname that
# cannot be requested back, so reject it at generate time.
SUFFIX_RE = re.compile(r"[A-Za-z0-9_-]+")


class ReleaseError(Exception):
    """Actionable refusal: the message names what to fix."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dependency_version(root: Path) -> str:
    """The sole declared @duckdb/duckdb-wasm version, from the npm lockfile."""
    lock_path = root / LOCKFILE
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        version = lock["packages"][LOCK_KEY]["version"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ReleaseError(
            f"cannot derive @duckdb/duckdb-wasm version from {LOCKFILE}: {exc}"
        ) from exc
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ReleaseError(f"malformed @duckdb/duckdb-wasm version in {LOCKFILE}: {version!r}")
    return version


def build_map(root: Path) -> dict[str, dict[str, str]]:
    """Exact URL path -> {kind, sha256} for the build's DuckDB WASM blobs."""
    asset_dir = root / ASSET_DIR
    if asset_dir.is_symlink() or not asset_dir.is_dir():
        raise ReleaseError(f"missing wasm asset dir: {ASSET_DIR}/ — run make evidence-build")
    blobs = sorted(p for p in asset_dir.iterdir() if p.name.startswith("duckdb-"))
    wasm_blobs = [p for p in blobs if p.name.endswith(".wasm")]
    if not wasm_blobs:
        raise ReleaseError(f"no wasm blobs in {ASSET_DIR}/ — run make evidence-build")
    for path in blobs:
        if not path.name.endswith(".wasm"):
            raise ReleaseError(f"unknown duckdb asset (not .wasm): {path.name}")
    records: dict[str, dict[str, str]] = {}
    kinds: dict[str, str] = {}
    for path in wasm_blobs:
        if path.is_symlink() or not path.is_file():
            raise ReleaseError(f"unsupported wasm asset: {path.name}")
        match = FILENAME_RE.match(path.name)
        if not match:
            raise ReleaseError(f"malformed wasm filename: {path.name}")
        kind, suffix = match.group("kind"), match.group("suffix")
        if kind not in SUPPORTED_KINDS:
            raise ReleaseError(f"unknown wasm kind in filename: {path.name}")
        if not suffix or not SUFFIX_RE.fullmatch(suffix):
            raise ReleaseError(
                f"wasm filename suffix outside Vite URL-safe charset [A-Za-z0-9_-]: {path.name}"
            )
        if kind in kinds:
            raise ReleaseError(f"duplicate wasm kind {kind!r}: {kinds[kind]} and {path.name}")
        size = path.stat().st_size
        if size == 0:
            raise ReleaseError(f"empty wasm blob: {path.name}")
        kinds[kind] = path.name
        url_path = f"/_app/immutable/assets/{path.name}"
        records[url_path] = {"kind": kind, "sha256": _sha256_file(path), "bytes": str(size)}
    for kind in REQUIRED_KINDS:
        if kind not in kinds:
            raise ReleaseError(f"missing required wasm kind {kind!r} in {ASSET_DIR}/")
    return {path: records[path] for path in sorted(records)}


def render_module(records: dict[str, dict[str, str]], version: str) -> str:
    """Deterministic ES module bytes for the exact-path allowlist."""
    cdn = CDN_TEMPLATE.format(version=version)
    lines = [
        "// Generated by scripts/wasm_release.py — do not edit (git-ignored).",
        "// Regenerate with `make evidence-build`; verify with `make wasm-verify`.",
        f"export const WASM_VERSION = {json.dumps(version)};",
        f"export const WASM_CDN = {json.dumps(cdn)};",
        "export const WASM_PATHS = {",
    ]
    for path, record in records.items():
        lines.append(f"  {json.dumps(path)}: {{")
        lines.append(f"    kind: {json.dumps(record['kind'])},")
        lines.append(f"    sha256: {json.dumps(record['sha256'])},")
        lines.append(f"    bytes: {json.dumps(record['bytes'])},")
        lines.append("  },")
    lines.append("};")
    lines.append("")
    return "\n".join(lines)


def module_path(root: Path) -> Path:
    return root / MODULE_DIR / MODULE_NAME


def generate(root: Path) -> dict[str, dict[str, str]]:
    records = build_map(root)
    version = dependency_version(root)
    text = render_module(records, version)
    target = module_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{MODULE_NAME}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, target)
    except BaseException:
        os.unlink(tmp)
        raise
    return records


def check(root: Path) -> dict[str, dict[str, str]]:
    """Local, network-free: the generated module must match a fresh map exactly."""
    records = build_map(root)
    version = dependency_version(root)
    expected = render_module(records, version)
    target = module_path(root)
    try:
        actual = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseError(
            f"missing generated module {MODULE_DIR}/{MODULE_NAME}: {exc} — run make evidence-build"
        ) from exc
    if actual != expected:
        raise ReleaseError(
            f"stale generated module {MODULE_DIR}/{MODULE_NAME} — rerun make evidence-build"
        )
    return records


def curl_byte_reader(url: str) -> bytes:
    """Fetch CDN bytes with curl; a nonzero exit is never accepted as bytes."""
    result = subprocess.run(
        ["curl", "-fsSL", "--max-time", "300", url],
        capture_output=True,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ReleaseError(f"curl failed (exit {result.returncode}) for {url}: {detail}")
    return result.stdout


def verify(root: Path, byte_reader=curl_byte_reader) -> dict[str, dict[str, str]]:
    """check + CDN byte-identity: upstream success AND digest equality."""
    records = check(root)
    version = dependency_version(root)
    cdn = CDN_TEMPLATE.format(version=version)
    for path, record in records.items():
        url = f"{cdn}/duckdb-{record['kind']}.wasm"
        try:
            data = byte_reader(url)
        except ReleaseError:
            raise
        except Exception as exc:
            raise ReleaseError(f"cannot fetch {url}: {exc}") from exc
        digest = _sha256_bytes(data)
        if digest != record["sha256"]:
            raise ReleaseError(
                f"wasm MISMATCH: {path} differs from CDN {url} "
                f"(local {record['sha256']}, cdn {digest}) — bump @duckdb/duckdb-wasm"
            )
        print(f"wasm OK: {record['kind']} matches CDN {version} ({path})")
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("generate", "check", "verify"))
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    root = Path(os.path.abspath(os.path.normpath(args.root)))
    for ancestor in [root, *root.parents]:
        if ancestor.is_symlink():
            print(f"Refusing: symlinked path component: {ancestor}", file=sys.stderr)
            return 1
    try:
        {"generate": generate, "check": check, "verify": verify}[args.command](root)
    except ReleaseError as exc:
        print(f"Refusing: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
