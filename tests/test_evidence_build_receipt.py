"""Offline build-receipt contracts: input inventory, lifecycle, Makefile wiring."""

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evidence_build_receipt as ebr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "evidence_build_receipt.py"
MAKEFILE = ROOT / "Makefile"


def _write(root: Path, rel: str, content: str = "x") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _conn(name: str, db: str, db_type: str = "duckdb") -> str:
    return f"name: {name}\ntype: {db_type}\noptions:\n  filename: '../../../data/processed/{db}'\n"


def make_repo(tmp_path: Path) -> Path:
    """Minimal but structurally faithful dashboard checkout."""
    root = tmp_path / "repo"
    _write(root, "evidence/pages/index.md", "# home\n")
    _write(root, "evidence/pages/europa.md", "# europa\n")
    _write(root, "evidence/components/chartOptions.js", "// c\n")
    _write(root, "evidence/sources/europe/connection.yaml", _conn("europe", "europe.duckdb"))
    _write(root, "evidence/sources/housing/connection.yaml", _conn("housing", "marts.duckdb"))
    _write(root, "evidence/static/social/default.png", "png")
    _write(root, "evidence/package.json", "{}")
    _write(
        root,
        "evidence/package-lock.json",
        json.dumps({"packages": {"node_modules/@duckdb/duckdb-wasm": {"version": "1.32.0"}}}),
    )
    _write(root, "evidence/evidence.config.yaml", "title: t\n")
    _write(root, "scripts/fix_build_meta.py", "# post\n")
    _write(root, "data/processed/europe.duckdb", "db-europe")
    _write(root, "data/processed/marts.duckdb", "db-marts")
    _write(root, "evidence/build/index.html", "<html></html>\n")
    return root


def paths(entries):
    return {p for p, _ in entries}


# ---------------------------------------------------------------- inventory


def test_inventory_covers_two_connections(tmp_path):
    root = make_repo(tmp_path)
    entries = ebr.inventory_inputs(root)
    assert "data/processed/europe.duckdb" in paths(entries)
    assert "data/processed/marts.duckdb" in paths(entries)
    assert "evidence/sources/europe/connection.yaml" in paths(entries)
    assert "evidence/package-lock.json" in paths(entries)
    assert "scripts/fix_build_meta.py" in paths(entries)
    assert [p for p, _ in entries] == sorted(p for p, _ in entries)


def test_inventory_deduplicates_a_shared_database(tmp_path):
    root = make_repo(tmp_path)
    _write(root, "evidence/sources/copy/connection.yaml", _conn("copy", "europe.duckdb"))
    entries = ebr.inventory_inputs(root)
    dbs = [p for p, _ in entries if p.endswith("europe.duckdb")]
    assert dbs == ["data/processed/europe.duckdb"]


def test_inventory_hashes_a_shared_database_once(tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    _write(root, "evidence/sources/copy/connection.yaml", _conn("copy", "europe.duckdb"))
    calls = []
    real = ebr._sha256

    def counting(path):
        calls.append(str(path))
        return real(path)

    monkeypatch.setattr(ebr, "_sha256", counting)
    ebr.inventory_inputs(root)
    assert calls.count(str(root / "data/processed/europe.duckdb")) == 1


def test_inventory_hashes_content_not_mtime(tmp_path):
    root = make_repo(tmp_path)
    db = root / "data/processed/europe.duckdb"
    before = dict(ebr.inventory_inputs(root))
    stat = db.stat()
    db.write_bytes(b"db-europe-changed")
    os.utime(db, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    after = dict(ebr.inventory_inputs(root))
    assert before["data/processed/europe.duckdb"] != after["data/processed/europe.duckdb"]


def test_inventory_tracks_page_add_and_remove(tmp_path):
    root = make_repo(tmp_path)
    before = paths(ebr.inventory_inputs(root))
    page = _write(root, "evidence/pages/nueva.md", "# nueva\n")
    assert "evidence/pages/nueva.md" in paths(ebr.inventory_inputs(root))
    page.unlink()
    assert paths(ebr.inventory_inputs(root)) == before


def test_inventory_ignores_an_unchanged_touch(tmp_path):
    root = make_repo(tmp_path)
    before = ebr.inventory_inputs(root)
    page = root / "evidence/pages/index.md"
    stat = page.stat()
    os.utime(page, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
    assert ebr.inventory_inputs(root) == before


def test_inventory_rejects_unsupported_connection(tmp_path):
    root = make_repo(tmp_path)
    _write(
        root,
        "evidence/sources/remote/connection.yaml",
        _conn("remote", "europe.duckdb", db_type="postgres"),
    )
    with pytest.raises(ebr.ReceiptError, match="duckdb"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_missing_database(tmp_path):
    root = make_repo(tmp_path)
    (root / "data/processed/marts.duckdb").unlink()
    with pytest.raises(ebr.ReceiptError, match="marts.duckdb"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_duplicate_top_level_yaml_key(tmp_path):
    root = make_repo(tmp_path)
    _write(
        root,
        "evidence/sources/housing/connection.yaml",
        "name: housing\ntype: duckdb\nname: housing2\noptions:\n"
        "  filename: '../../../data/processed/marts.duckdb'\n",
    )
    with pytest.raises(ebr.ReceiptError, match="duplicate"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_source_dir_without_connection(tmp_path):
    root = make_repo(tmp_path)
    (root / "evidence/sources/orphan").mkdir()
    with pytest.raises(ebr.ReceiptError, match="connection.yaml"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_malformed_connection_instead_of_skipping(tmp_path):
    root = make_repo(tmp_path)
    _write(root, "evidence/sources/broken/connection.yaml", "name: broken\n  bad indent\n")
    with pytest.raises(ebr.ReceiptError):
        ebr.inventory_inputs(root)


def test_inventory_rejects_database_outside_data_processed(tmp_path):
    root = make_repo(tmp_path)
    _write(
        root,
        "evidence/sources/raw/connection.yaml",
        "name: raw\ntype: duckdb\noptions:\n  filename: '../../../data/raw/marts.duckdb'\n",
    )
    _write(root, "data/raw/marts.duckdb", "db")
    with pytest.raises(ebr.ReceiptError, match="data/processed"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_database_escaping_repo(tmp_path):
    root = make_repo(tmp_path)
    _write(
        root,
        "evidence/sources/esc/connection.yaml",
        "name: esc\ntype: duckdb\noptions:\n  filename: '../../../../etc/hostname'\n",
    )
    with pytest.raises(ebr.ReceiptError, match="escapes"):
        ebr.inventory_inputs(root)


# ------------------------------------------------------- fail-closed paths


def test_inventory_rejects_symlinked_input_file(tmp_path):
    root = make_repo(tmp_path)
    (root / "evidence/pages/evil.md").symlink_to(root / "evidence/pages/index.md")
    with pytest.raises(ebr.ReceiptError, match="symlink"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_symlinked_input_dir(tmp_path):
    root = make_repo(tmp_path)
    (root / "evidence/pages/extra").symlink_to(root / "evidence/components")
    with pytest.raises(ebr.ReceiptError, match="symlink"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_external_symlinked_explicit_file(tmp_path):
    root = make_repo(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("# outside\n")
    (root / "scripts/fix_build_meta.py").unlink()
    (root / "scripts/fix_build_meta.py").symlink_to(outside)
    with pytest.raises(ebr.ReceiptError, match="symlink"):
        ebr.inventory_inputs(root)


def test_inventory_rejects_symlinked_database(tmp_path):
    root = make_repo(tmp_path)
    (root / "data/processed/marts.duckdb").unlink()
    (root / "data/processed/marts.duckdb").symlink_to(root / "data/processed/europe.duckdb")
    with pytest.raises(ebr.ReceiptError, match="symlink"):
        ebr.inventory_inputs(root)


def test_outputs_reject_symlinked_build_file(tmp_path):
    root = make_repo(tmp_path)
    (root / "evidence/build/link.html").symlink_to(root / "evidence/build/index.html")
    with pytest.raises(ebr.ReceiptError, match="symlink"):
        ebr.inventory_outputs(root)


def test_cli_rejects_symlinked_root(tmp_path):
    root = make_repo(tmp_path)
    link = tmp_path / "repo-link"
    link.symlink_to(root)
    assert ebr.main(["check", "--root", str(link)]) == 1


# ---------------------------------------------------------------- lifecycle


def test_lifecycle_success_then_check_passes(tmp_path):
    root = make_repo(tmp_path)
    ebr.invalidate(root)
    ebr.snapshot(root)
    ebr.finish(root)
    ebr.check(root)
    receipt = json.loads((root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME).read_text())
    assert receipt["version"] == ebr.VERSION
    assert any(p == "evidence/build/index.html" for p, _ in receipt["outputs"])


def test_lifecycle_missing_receipt_fails_check(tmp_path):
    root = make_repo(tmp_path)
    with pytest.raises(ebr.ReceiptError, match="make evidence-build"):
        ebr.check(root)


def test_lifecycle_invalidate_revokes_an_old_build(tmp_path):
    root = make_repo(tmp_path)
    ebr.snapshot(root)
    ebr.finish(root)
    ebr.check(root)
    ebr.invalidate(root)  # a rebuild started; the old build must not stay authorized
    with pytest.raises(ebr.ReceiptError):
        ebr.check(root)


def test_lifecycle_input_change_between_snapshot_and_finish_refused(tmp_path):
    root = make_repo(tmp_path)
    ebr.snapshot(root)
    _write(root, "evidence/pages/index.md", "# edited mid-build\n")
    with pytest.raises(ebr.ReceiptError, match="changed"):
        ebr.finish(root)
    assert not (root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME).exists()


def test_lifecycle_deleted_or_changed_output_fails_check(tmp_path):
    root = make_repo(tmp_path)
    ebr.snapshot(root)
    ebr.finish(root)
    (root / "evidence/build/index.html").unlink()
    with pytest.raises(ebr.ReceiptError, match="index.html"):
        ebr.check(root)


def test_lifecycle_malformed_receipt_means_rebuild(tmp_path):
    root = make_repo(tmp_path)
    ebr.snapshot(root)
    ebr.finish(root)
    (root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME).write_text("{not json")
    with pytest.raises(ebr.ReceiptError, match="make evidence-build"):
        ebr.check(root)


@pytest.mark.parametrize(
    "payload",
    [
        {"version": 1, "inputs": [["evidence/package.json", "x"]]},  # bad digest
        {"version": 1, "inputs": "nope"},  # wrong type
        {"version": 1, "inputs": [["a", "0" * 64], ["a", "1" * 64]]},  # duplicate path
        {"version": 1, "inputs": [["../escape", "0" * 64]]},  # escaping path
        {"version": 1, "inputs": [["a", "0" * 64], "junk"]},  # bad entry type
    ],
)
def test_lifecycle_valid_json_but_malformed_receipt_fails_gracefully(tmp_path, payload):
    root = make_repo(tmp_path)
    ebr.snapshot(root)
    ebr.finish(root)
    (root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME).write_text(json.dumps(payload))
    with pytest.raises(ebr.ReceiptError, match="make evidence-build"):
        ebr.check(root)


def test_lifecycle_receipt_without_outputs_fails_check(tmp_path):
    root = make_repo(tmp_path)
    ebr.snapshot(root)
    ebr.finish(root)
    receipt = json.loads((root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME).read_text())
    del receipt["outputs"]
    (root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME).write_text(json.dumps(receipt))
    with pytest.raises(ebr.ReceiptError, match="outputs"):
        ebr.check(root)


def test_lifecycle_equal_content_rebuild_stays_valid(tmp_path):
    root = make_repo(tmp_path)
    ebr.snapshot(root)
    ebr.finish(root)
    ebr.invalidate(root)
    ebr.snapshot(root)
    ebr.finish(root)
    ebr.check(root)


def test_cli_check_exit_codes(tmp_path):
    root = make_repo(tmp_path)
    assert ebr.main(["check", "--root", str(root)]) == 1
    ebr.main(["invalidate", "--root", str(root)])
    ebr.main(["snapshot", "--root", str(root)])
    ebr.main(["finish", "--root", str(root)])
    assert ebr.main(["check", "--root", str(root)]) == 0


# ------------------------------------------------------------- make wiring
#
# The wiring tests copy the production Makefile and receipt script into a
# fixture repo and put stub uv/npm/curl/cp binaries on PATH plus a local
# evidence/node_modules/.bin/wrangler stub. No real
# network, credential check, npm install, build or publication happens.

UV_STUB = """#!/bin/sh
echo "uv $*" >> "$STUB_LOG"
[ "$1" = "run" ] && shift
[ "$1" = "python" ] && shift
case " $* " in
  *evidence_build_receipt.py*|*wasm_release.py*) exec python3 "$@" ;;
esac
if [ -n "$FAIL_UV" ]; then
  case " $* " in
    *"$FAIL_UV"*) echo "stub uv refusing: $*" >&2; exit 1 ;;
  esac
fi
exit 0
"""

NPM_STUB = """#!/bin/sh
echo "npm $*" >> "$STUB_LOG"
if [ "$1" = "run" ] && [ "$2" = "build" ]; then
  if [ -n "$FAIL_NPM" ]; then echo "stub npm build failing" >&2; exit 1; fi
  mkdir -p build/_app/immutable/assets
  echo '<html lang="en"></html>' > build/index.html
  printf 'wasm-eh-bytes' > build/_app/immutable/assets/duckdb-eh.9ubY-jlA.wasm
  printf 'wasm-mvp-bytes' > build/_app/immutable/assets/duckdb-mvp.BP0pRkMH.wasm
fi
exit 0
"""

WRANGLER_STUB = """#!/bin/sh
echo "wrangler $*" >> "$STUB_LOG"
if [ "$1" = "whoami" ]; then
  if [ -n "$NO_SCOPE" ]; then
    echo "Account: token without the Workers Scripts scope"
  else
    echo "Permissions: workers_scripts:Edit"
  fi
  exit 0
fi
if [ "$1" = "deploy" ]; then
  if [ -n "$FAIL_DEPLOY" ]; then echo "stub deploy failing" >&2; exit 1; fi
  touch deploy-ran.marker
fi
exit 0
"""

CURL_STUB = """#!/bin/sh
echo "curl $*" >> "$STUB_LOG"
for last; do :; done
# Fixture CDN: explicit exact-URL -> local-blob map (provisioned npm dist
# filenames are duckdb-<kind>.wasm, independent of the local hashed name).
case "$last" in
  https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.32.0/dist/duckdb-eh.wasm)
    blob=evidence/build/_app/immutable/assets/duckdb-eh.9ubY-jlA.wasm ;;
  https://cdn.jsdelivr.net/npm/@duckdb/duckdb-wasm@1.32.0/dist/duckdb-mvp.wasm)
    blob=evidence/build/_app/immutable/assets/duckdb-mvp.BP0pRkMH.wasm ;;
  *)
    echo "stub curl: unexpected URL $last" >&2; exit 22 ;;
esac
if [ -n "$WASM_MISMATCH" ]; then
  echo "tampered-cdn-bytes"
else
  cat "$blob"
fi
"""

REAL_CP = shutil.which("cp") or "/bin/cp"
CP_STUB = f"""#!/bin/sh
echo "cp $*" >> "$STUB_LOG"
exec {REAL_CP} "$@"
"""


def make_wiring_repo(tmp_path: Path) -> Path:
    """Fixture repo running the production Makefile against stubbed tools."""
    root = make_repo(tmp_path)
    shutil.copy(MAKEFILE, root / "Makefile")
    shutil.copy(SCRIPT, root / "scripts" / "evidence_build_receipt.py")
    shutil.copy(ROOT / "scripts" / "wasm_release.py", root / "scripts" / "wasm_release.py")
    _write(root, "evidence/worker.js", 'const WASM_VERSION = "1.0.0";\n')
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in [
        ("uv", UV_STUB),
        ("npm", NPM_STUB),
        ("curl", CURL_STUB),
        ("cp", CP_STUB),
    ]:
        stub = bin_dir / name
        stub.write_text(body)
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    wrangler = root / "evidence/node_modules/.bin/wrangler"
    wrangler.parent.mkdir(parents=True)
    wrangler.write_text(WRANGLER_STUB)
    wrangler.chmod(wrangler.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return root


def _run_make(root: Path, *targets: str, env: dict | None = None) -> subprocess.CompletedProcess:
    full_env = {
        **os.environ,
        "PATH": f"{root.parent / 'bin'}:{os.environ['PATH']}",
        "STUB_LOG": str(root / "stub.log"),
        **(env or {}),
    }
    return subprocess.run(
        ["make", "--no-print-directory", *targets],
        cwd=root,
        env=full_env,
        capture_output=True,
        text=True,
    )


def _stub_log(root: Path) -> list[str]:
    log = root / "stub.log"
    return log.read_text().splitlines() if log.exists() else []


def test_make_build_then_deploy_sequential_under_lock(tmp_path):
    root = make_wiring_repo(tmp_path)
    build = _run_make(root, "evidence-build")
    assert build.returncode == 0, build.stderr
    assert (root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME).exists()

    deploy = _run_make(root, "-j4", "evidence-deploy")
    assert deploy.returncode == 0, deploy.stderr

    log = _stub_log(root)

    def _step(predicate):
        return next(i for i, line in enumerate(log) if predicate(line))

    order = [
        _step(lambda line: "evidence_build_receipt.py check" in line),
        _step(lambda line: line.startswith("curl ")),
        _step(lambda line: "wrangler whoami" in line),
        _step(lambda line: line.startswith("cp -r evidence/build evidence/build-cf")),
        _step(lambda line: "wrangler deploy" in line),
    ]
    assert order == sorted(order), f"deploy steps out of order: {log}"

    assert (root / "evidence/.evidence/template.lock").exists()
    assert (root / "evidence/deploy-ran.marker").exists()
    staging = root / "evidence/build-cf"
    assert (staging / "index.html").is_file()
    assert not list(staging.glob("_app/immutable/assets/*.wasm"))


def test_make_deploy_missing_wrangler_refused_with_install_message(tmp_path):
    root = make_wiring_repo(tmp_path)
    assert _run_make(root, "evidence-build").returncode == 0
    sentinel = _write(root, "evidence/build-cf/sentinel.txt", "do not touch\n")
    (root / "evidence/node_modules/.bin/wrangler").unlink()

    result = _run_make(root, "evidence-deploy")
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "make evidence-install" in output
    assert "workers_scripts" not in output
    assert "CLOUDFLARE_API_TOKEN" not in output
    # The install check runs before staging: the sentinel is preserved and no
    # deploy command ran.
    assert sentinel.is_file()
    assert not (root / "evidence/deploy-ran.marker").exists()
    log = _stub_log(root)
    assert not any("wrangler whoami" in line for line in log)
    assert not any(line.startswith("cp -r evidence/build") for line in log)
    assert not any("wrangler deploy" in line for line in log)


def test_make_deploy_credential_failure_preserves_staging(tmp_path):
    root = make_wiring_repo(tmp_path)
    assert _run_make(root, "evidence-build").returncode == 0
    sentinel = _write(root, "evidence/build-cf/sentinel.txt", "do not touch\n")

    result = _run_make(root, "evidence-deploy", env={"NO_SCOPE": "1"})
    assert result.returncode != 0
    assert "workers_scripts" in result.stdout
    # Preflight runs before staging: the sentinel build-cf is preserved and
    # no deploy command ran.
    assert sentinel.is_file()
    assert not (root / "evidence/deploy-ran.marker").exists()
    log = _stub_log(root)
    assert any("wrangler whoami" in line for line in log)
    assert not any(line.startswith("cp -r evidence/build") for line in log)
    assert not any("wrangler deploy" in line for line in log)


def test_make_build_early_failure_revokes_existing_receipt(tmp_path):
    root = make_wiring_repo(tmp_path)
    assert _run_make(root, "evidence-build").returncode == 0
    receipt = root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME
    assert receipt.exists()

    failed = _run_make(root, "evidence-build", env={"FAIL_UV": "build_europe"})
    assert failed.returncode != 0
    # The Makefile's own invalidate step (before any build work) dropped the
    # old receipt; the test never unlinks it.
    assert not receipt.exists()
    assert _run_make(root, "evidence-build-current").returncode != 0


@pytest.mark.parametrize(
    "failure_env",
    [
        {"FAIL_NPM": "1"},  # npm build fails
        {"FAIL_UV": "fix_build_meta"},  # postprocessing fails after npm succeeds
    ],
)
def test_make_build_late_failure_revokes_existing_receipt(tmp_path, failure_env):
    root = make_wiring_repo(tmp_path)
    assert _run_make(root, "evidence-build").returncode == 0
    receipt = root / ebr.RECEIPT_DIR / ebr.RECEIPT_NAME
    assert receipt.exists()

    failed = _run_make(root, "evidence-build", env=failure_env)
    assert failed.returncode != 0
    assert not receipt.exists()
    assert _run_make(root, "evidence-build-current").returncode != 0


def test_make_deploy_stale_input_refused_before_wasm_and_staging(tmp_path):
    root = make_wiring_repo(tmp_path)
    assert _run_make(root, "evidence-build").returncode == 0
    _write(root, "data/processed/europe.duckdb", "db-europe-v2")

    result = _run_make(root, "evidence-deploy")
    assert result.returncode != 0
    assert "data/processed/europe.duckdb" in result.stderr
    # The &&/|| precedence bug would print credential advice here; it must
    # be scoped to the whoami pipeline only.
    assert "workers_scripts" not in result.stdout + result.stderr
    assert "CLOUDFLARE_API_TOKEN" not in result.stdout + result.stderr
    log = _stub_log(root)
    assert not any(line.startswith("curl ") for line in log)
    assert not any("wrangler" in line for line in log)
    assert not (root / "evidence/build-cf").exists()
    assert not (root / "evidence/deploy-ran.marker").exists()


def test_make_deploy_wasm_mismatch_refused_without_credential_advice_or_staging(tmp_path):
    root = make_wiring_repo(tmp_path)
    assert _run_make(root, "evidence-build").returncode == 0

    result = _run_make(root, "evidence-deploy", env={"WASM_MISMATCH": "1"})
    assert result.returncode != 0
    assert "wasm MISMATCH" in result.stdout + result.stderr
    # Same precedence guard: a wasm failure is not a credential failure.
    assert "workers_scripts" not in result.stdout + result.stderr
    assert "CLOUDFLARE_API_TOKEN" not in result.stdout + result.stderr
    log = _stub_log(root)
    assert any(line.startswith("curl ") for line in log)
    assert not any("wrangler" in line for line in log)
    assert not (root / "evidence/build-cf").exists()
    assert not (root / "evidence/deploy-ran.marker").exists()


@pytest.mark.parametrize("mode", ["missing", "stale"])
def test_make_deploy_missing_or_stale_wasm_map_refused_before_curl_auth_copy(tmp_path, mode):
    """A missing/stale generated map fails the local check before any CDN
    curl, credential preflight, or staging copy."""
    root = make_wiring_repo(tmp_path)
    assert _run_make(root, "evidence-build").returncode == 0
    module = root / "evidence/.evidence/wasm-paths.generated.mjs"
    assert module.exists()
    if mode == "missing":
        module.unlink()
    else:
        module.write_text("// stale\n", encoding="utf-8")

    result = _run_make(root, "evidence-deploy")
    assert result.returncode != 0
    assert "wasm" in (result.stdout + result.stderr).lower()
    assert "workers_scripts" not in result.stdout + result.stderr
    assert "CLOUDFLARE_API_TOKEN" not in result.stdout + result.stderr
    log = _stub_log(root)
    assert not any(line.startswith("curl ") for line in log)
    assert not any("wrangler" in line for line in log)
    assert not any(line.startswith("cp -r evidence/build") for line in log)
    assert not (root / "evidence/build-cf").exists()
    assert not (root / "evidence/deploy-ran.marker").exists()


# ------------------------------------------- real repo read-only smoke test


def test_real_repo_inventory_read_only_smoke():
    """Pure inventory over main's actual dashboard inputs; writes nothing."""
    if not (ROOT / "evidence/sources").is_dir():
        pytest.skip("dashboard inputs not present")
    started = time.monotonic()
    try:
        entries = ebr.inventory_inputs(ROOT)
    except ebr.ReceiptError as exc:
        if "missing database" in str(exc):
            pytest.skip("data/processed databases not present in this checkout")
        raise
    elapsed = time.monotonic() - started
    assert entries == sorted(entries)
    assert all(len(digest) == 64 for _, digest in entries)
    print(f"real inventory: {len(entries)} inputs in {elapsed:.2f}s")
