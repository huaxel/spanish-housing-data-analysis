"""Offline contracts for scripts/wasm_release.py and the Worker WASM routing."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import wasm_release as wr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

EH = "duckdb-eh.9ubY-jlA.wasm"
MVP = "duckdb-mvp.BP0pRkMH.wasm"
COI = "duckdb-coi.Qq1wE2rT.wasm"
VERSION = "1.32.0"


def make_repo(tmp_path: Path, blobs: dict[str, bytes] | None = None) -> Path:
    root = tmp_path / "repo"
    asset_dir = root / wr.ASSET_DIR
    asset_dir.mkdir(parents=True)
    for name, data in (blobs or {EH: b"eh-bytes", MVP: b"mvp-bytes"}).items():
        (asset_dir / name).write_bytes(data)
    lock = {"packages": {wr.LOCK_KEY: {"version": VERSION}}}
    (root / "evidence").mkdir(exist_ok=True)
    (root / wr.LOCKFILE).write_text(json.dumps(lock), encoding="utf-8")
    return root


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ mapping


def test_mapping_two_variants_exact_paths_and_digests(tmp_path):
    root = make_repo(tmp_path)
    records = wr.build_map(root)
    assert list(records) == [
        f"/_app/immutable/assets/{EH}",
        f"/_app/immutable/assets/{MVP}",
    ]
    assert records[f"/_app/immutable/assets/{EH}"] == {
        "kind": "eh",
        "sha256": sha(b"eh-bytes"),
        "bytes": str(len(b"eh-bytes")),
    }
    assert records[f"/_app/immutable/assets/{MVP}"]["kind"] == "mvp"


def test_mapping_optional_third_variant(tmp_path):
    root = make_repo(tmp_path, {EH: b"e", MVP: b"m", COI: b"c"})
    records = wr.build_map(root)
    assert records[f"/_app/immutable/assets/{COI}"]["kind"] == "coi"


def test_mapping_rejects_unknown_kind(tmp_path):
    root = make_repo(tmp_path, {EH: b"e", MVP: b"m", "duckdb-xyz.abc.wasm": b"x"})
    with pytest.raises(wr.ReleaseError, match="unknown wasm kind"):
        wr.build_map(root)


def test_mapping_rejects_duplicate_kind(tmp_path):
    root = make_repo(tmp_path, {EH: b"e", MVP: b"m", "duckdb-eh.other99.wasm": b"e2"})
    with pytest.raises(wr.ReleaseError, match="duplicate wasm kind"):
        wr.build_map(root)


def test_mapping_rejects_malformed_filename(tmp_path):
    root = make_repo(tmp_path, {EH: b"e", MVP: b"m", "duckdb-eh.wasm": b"x"})
    with pytest.raises(wr.ReleaseError, match="malformed"):
        wr.build_map(root)


def test_mapping_rejects_suffix_outside_vite_url_safe_charset(tmp_path):
    for bad in ("duckdb-eh.ab!cd.wasm", "duckdb-eh.ab+cd.wasm", "duckdb-eh.ab~cd.wasm"):
        root = make_repo(tmp_path / bad, {EH: b"e", MVP: b"m", bad: b"x"})
        with pytest.raises(wr.ReleaseError, match="URL-safe charset"):
            wr.build_map(root)


def test_mapping_accepts_full_vite_url_safe_suffix_charset(tmp_path):
    name = "duckdb-eh.aZ09_-x.wasm"
    root = make_repo(tmp_path, {name: b"e", MVP: b"m"})
    records = wr.build_map(root)
    assert records[f"/_app/immutable/assets/{name}"]["bytes"] == "1"


def test_mapping_rejects_missing_required_kind(tmp_path):
    root = make_repo(tmp_path, {EH: b"e"})
    with pytest.raises(wr.ReleaseError, match="missing required wasm kind 'mvp'"):
        wr.build_map(root)


def test_mapping_rejects_empty_blob(tmp_path):
    root = make_repo(tmp_path, {EH: b"", MVP: b"m"})
    with pytest.raises(wr.ReleaseError, match="empty wasm blob"):
        wr.build_map(root)


def test_mapping_rejects_missing_asset_dir(tmp_path):
    root = make_repo(tmp_path)
    shutil.rmtree(root / wr.ASSET_DIR)
    with pytest.raises(wr.ReleaseError, match="missing wasm asset dir"):
        wr.build_map(root)


def test_mapping_version_comes_solely_from_package_lock(tmp_path):
    root = make_repo(tmp_path)
    assert wr.dependency_version(root) == VERSION
    lock = json.loads((root / wr.LOCKFILE).read_text())
    lock["packages"][wr.LOCK_KEY]["version"] = "9.9.9"
    (root / wr.LOCKFILE).write_text(json.dumps(lock))
    assert wr.dependency_version(root) == "9.9.9"


def test_verify_failed_fetch_fails_closed(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)

    def boom(url):
        raise wr.ReleaseError("curl failed (exit 22)")

    with pytest.raises(wr.ReleaseError, match="curl failed"):
        wr.verify(root, byte_reader=boom)


def test_verify_byte_mismatch_fails_closed(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    with pytest.raises(wr.ReleaseError, match="wasm MISMATCH"):
        wr.verify(root, byte_reader=lambda url: b"tampered")


def test_verify_success_with_matching_bytes(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    bodies = {"eh": b"eh-bytes", "mvp": b"mvp-bytes"}
    seen = []

    def reader(url):
        seen.append(url)
        kind = url.rsplit("/", 1)[1].removesuffix(".wasm").removeprefix("duckdb-")
        return bodies[kind]

    records = wr.verify(root, byte_reader=reader)
    assert set(records) == {f"/_app/immutable/assets/{EH}", f"/_app/immutable/assets/{MVP}"}
    assert seen == [
        f"https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@{VERSION}/dist/duckdb-eh.wasm",
        f"https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@{VERSION}/dist/duckdb-mvp.wasm",
    ]


# ------------------------------------------------------- generate/check/verify


def test_generate_then_check_roundtrip(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    wr.check(root)
    module = (root / wr.MODULE_DIR / wr.MODULE_NAME).read_text(encoding="utf-8")
    assert f'export const WASM_VERSION = "{VERSION}";' in module
    assert EH in module and sha(b"eh-bytes") in module


def test_unchanged_inputs_produce_identical_module_bytes(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    first = (root / wr.MODULE_DIR / wr.MODULE_NAME).read_bytes()
    wr.generate(root)
    assert (root / wr.MODULE_DIR / wr.MODULE_NAME).read_bytes() == first


def test_two_consecutive_builds_different_suffixes_same_kinds(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    first = (root / wr.MODULE_DIR / wr.MODULE_NAME).read_text()
    asset_dir = root / wr.ASSET_DIR
    renames = [(EH, "duckdb-eh.N3wSuffix.wasm", b"eh-v2"), (MVP, "duckdb-mvp.N3w2.wasm", b"m")]
    for old, new, data in renames:
        (asset_dir / old).unlink()
        (asset_dir / new).write_bytes(data)
    wr.generate(root)
    second = (root / wr.MODULE_DIR / wr.MODULE_NAME).read_text()
    assert first != second
    assert "duckdb-eh.N3wSuffix.wasm" in second
    wr.check(root)


def test_check_refuses_absent_module(tmp_path):
    root = make_repo(tmp_path)
    with pytest.raises(wr.ReleaseError, match="missing generated module"):
        wr.check(root)


def test_check_refuses_stale_module(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    (root / wr.ASSET_DIR / EH).write_bytes(b"eh-changed")
    with pytest.raises(wr.ReleaseError, match="stale generated module"):
        wr.check(root)


def test_check_refuses_changed_local_blob(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    (root / wr.ASSET_DIR / MVP).write_bytes(b"mvp-tampered")
    with pytest.raises(wr.ReleaseError, match="stale"):
        wr.check(root)


def test_regenerated_valid_module_passes_check(tmp_path):
    root = make_repo(tmp_path)
    wr.generate(root)
    (root / wr.ASSET_DIR / EH).write_bytes(b"eh-v2")
    with pytest.raises(wr.ReleaseError):
        wr.check(root)
    wr.generate(root)
    wr.check(root)


def test_cli_exit_codes(tmp_path):
    root = make_repo(tmp_path)
    assert wr.main(["check", "--root", str(root)]) == 1
    assert wr.main(["generate", "--root", str(root)]) == 0
    assert wr.main(["check", "--root", str(root)]) == 0


# -------------------------------------------- entry-module integration (Node)

NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node not available")
def test_node_worker_suite_gate():
    """Automated gate: run the stubbed Node routing suite when Node exists."""
    result = subprocess.run(
        [NODE, "--test", str(ROOT / "evidence/test/worker-wasm.test.mjs")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(NODE is None, reason="node not available")
def test_actual_entry_module_with_generated_map(tmp_path):
    """Import the real evidence/worker.js in an isolated dir with a real map."""
    root = make_repo(tmp_path)
    records = wr.generate(root)
    app = tmp_path / "app"
    (app / ".evidence").mkdir(parents=True)
    for src in ("worker.js", "worker-wasm.js"):
        shutil.copy(ROOT / "evidence" / src, app / src)
    shutil.copy(root / wr.MODULE_DIR / wr.MODULE_NAME, app / ".evidence" / wr.MODULE_NAME)

    eh_url_path = f"/_app/immutable/assets/{EH}"
    eh_cdn = f"https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@{VERSION}/dist/duckdb-eh.wasm"
    stale_path = "/_app/immutable/assets/duckdb-eh.ZZZ.wasm"
    driver = f"""
globalThis.caches = {{ default: {{
  store: new Map(),
  async match(k) {{ return this.store.get(k.url) ?? null; }},
  async put(k, r) {{ this.store.set(k.url, r); }},
}} }};
const calls = [];
globalThis.fetch = async (url) => {{
  calls.push(url);
  const body = new TextEncoder().encode('eh-bytes');
  const headers = {{ 'content-length': String(body.byteLength) }};
  return new Response(body, {{ status: 200, headers }});
}};
const worker = (await import('./worker.js')).default;
const ctx = {{ waitUntil: (p) => p.catch(() => {{}}) }};
const env = {{ ASSETS: {{ fetch: async () => new Response('html') }} }};
const ok = await worker.fetch(new Request('https://x{eh_url_path}'), env, ctx);
if (ok.status !== 200 || calls[0] !== '{eh_cdn}') {{
  throw new Error('known path not pinned: ' + ok.status + ' ' + calls[0]);
}}
const stale = await worker.fetch(new Request('https://x{stale_path}'), env, ctx);
const noStore = stale.headers.get('cache-control');
if (stale.status !== 404 || noStore !== 'no-store' || calls.length !== 1) {{
  throw new Error('stale path leaked: ' + stale.status + ' calls=' + calls.length);
}}
console.log('entry-module integration OK');
"""
    (app / "driver.mjs").write_text(driver, encoding="utf-8")
    result = subprocess.run([NODE, "driver.mjs"], cwd=app, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "entry-module integration OK" in result.stdout
    assert len(records) == 2
