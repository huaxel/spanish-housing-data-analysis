"""Exercise the real replay and registry CLIs with synthetic bytes and child commands."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from spanish_housing import pipeline
from spanish_housing.europe import SERIES
from spanish_housing.europe_completions import SOURCES

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "data/input_manifest.json"
PILOT = "data/raw/eurostat/prc_hpi_a.json"
BUILD_RAW = "data/raw/parquet/parque_viviendas.parquet"
SOURCE = "data/raw/ine_ecv_2025.zip"
PROVENANCE = "evidence/components/provenance.generated.json"
ACCESS = "data/processed/housing_access.duckdb"
DERIVED = (
    ACCESS,
    "data/raw/parquet/ecv_joint_burden.parquet",
    "data/processed/ecv_joint_burden.duckdb",
)
SEEDS = {
    "data/processed/sevilla_2021.duckdb": ["analysis"],
    "data/processed/catalonia_rent_control.parquet": ["explorations/catalonia_rent_control.py"],
    "data/processed/zmrt_municipios.parquet": ["explorations/zmrt_national.py"],
    "data/raw/observed-by-rehearsal.csv": ["verify"],
}
EXPECTED = [
    "lint",
    "scripts/fetch_eurostat_nuts2.py --offline",
    "scripts/inventory_province.py --offline",
    "europe",
    "build",
    "analysis",
    "rental-registers",
    "proh-households",
    "audit",
    "verify",
    "test",
]


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(workspace, *args):
    return subprocess.check_output(["git", *args], cwd=workspace)


class Snapshot:
    def __init__(self, parent):
        self.workspace = parent / "disposable workspace"
        self.workspace.mkdir()
        self.reference = parent / "reference.json"
        self.seeds = parent / "seeds.json"
        self.log = parent / "stage.log"
        self.bin = parent / "bin"
        _git(self.workspace, "init", "-q")
        _write(self.workspace / ".gitignore", "data/raw/\ndata/processed/\nartifacts/\n")
        for rel in ("scripts/replay_snapshot.py", "scripts/pipeline.py"):
            (self.workspace / rel).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / rel, self.workspace / rel)
        shutil.copytree(
            ROOT / "src/spanish_housing",
            self.workspace / "src/spanish_housing",
            ignore=shutil.ignore_patterns("__pycache__"),
        )

        # Avoid materialising any generated output. The real declaration list
        # supplies the otherwise irrelevant file names for this tiny snapshot.
        selected = [step for step in pipeline.STEPS if step.phase != "fetch"]
        outputs = {p for step in selected for p in step.outputs}
        outputs.update(
            {
                "data/processed/europe.duckdb",
                "artifacts/external_claims.json",
                "data/processed/external_claims.duckdb",
            }
        )
        inputs = {p for step in selected for p in step.inputs} - outputs
        inputs.update(
            (
                *DERIVED,
                *(f"data/raw/europe/{spec.file_stem}.json" for spec in SERIES),
                *(
                    f"data/raw/europe/completions_{geo.lower()}.{ext}"
                    for geo, (_, _, ext) in SOURCES.items()
                ),
                "data/raw/europe/ecb_mir_mortgages.csv",
                "data/raw/mivau_iniciadas_terminadas.csv",
                "data/raw/mivau_calificaciones.csv",
            )
        )
        _write(self.workspace / PROVENANCE, "committed provenance\n")
        for rel in inputs | SEEDS.keys():
            path = self.workspace / rel
            if not path.exists():
                _write(path, f"synthetic input {rel}\n")
        pins = {
            rel: _digest(self.workspace / rel)
            for rel in inputs - SEEDS.keys()
            if rel.startswith("data/")
        }
        self.set_manifest(
            {
                "sha256": pins,
                "sources": {p: {"publisher": "test"} for p in pins},
                "snapshot_date": "2025-01-01",
                "release": "frozen",
            }
        )
        _write(
            self.seeds,
            json.dumps(
                {
                    rel: {"sha256": _digest(self.workspace / rel), "consumers": cs}
                    for rel, cs in SEEDS.items()
                }
            ),
        )

        # Both launchers use the same stub. The registry runner is real and
        # invokes the uv shim separately for each of its two selected commands.
        _write(self.bin / "make", f"#!{sys.executable}\n" + STUB)
        (self.bin / "make").chmod(0o755)
        shutil.copy2(self.bin / "make", self.bin / "uv")

    def set_manifest(self, data):
        _write(self.workspace / MANIFEST, json.dumps(data))
        self.commit()
        shutil.copyfile(self.workspace / MANIFEST, self.reference)

    def commit(self):
        _git(self.workspace, "add", "--all")
        _git(
            self.workspace,
            "-c",
            "user.name=Replay Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--quiet",
            "-m",
            "Synthetic snapshot",
        )

    def run(self, mode="--run", *, seeds=True, action="", workspace=None, reference=None):
        return subprocess.run(
            [
                sys.executable,
                "scripts/replay_snapshot.py",
                "--workspace",
                str(workspace or self.workspace),
                "--snapshot-manifest",
                str(reference or self.reference),
                mode,
                *(["--seed-manifest", str(self.seeds)] if seeds else []),
            ],
            cwd=self.workspace,
            capture_output=True,
            text=True,
            timeout=25,
            env={
                **os.environ,
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "ACTION": action,
                "STAGE_LOG": str(self.log),
                "REFERENCE": str(self.reference),
                "UV_OFFLINE": "0",
                "MAKEFLAGS": "-n",
            },
        )

    def stages(self):
        return self.log.read_text().splitlines() if self.log.exists() else []


STUB = f"""
import hashlib, json, os, sys
from pathlib import Path

assert os.environ['UV_OFFLINE'] == os.environ['UV_LOCKED'] == os.environ['UV_NO_SYNC'] == '1'
assert 'MAKEFLAGS' not in os.environ
args = sys.argv[1:]
if Path(sys.argv[0]).name == 'uv':
    assert args[:2] == ['run', 'python']
    args = args[2:]
stage = ' '.join(args)
with Path(os.environ['STAGE_LOG']).open('a') as out:
    out.write(stage + '\\n')
action = os.environ['ACTION']
if action == 'exit-37' and stage.startswith('scripts/fetch_eurostat'):
    sys.exit(37)
if stage == 'build':
    manifest = Path({MANIFEST!r})
    m = json.loads(manifest.read_bytes())
    m['snapshot_date'] = '2026-01-01'
    for derived in {DERIVED!r}:
        p = Path(derived)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'new container bytes')
        m['sha256'][derived] = hashlib.sha256(p.read_bytes()).hexdigest()
        m['sources'][derived] = {{'publisher': 'derived'}}
    if action in ('source-repin', 'source-bytes'):
        src = Path({SOURCE!r})
        src.write_bytes(b'changed source bytes')
        if action == 'source-repin':
            m['sha256'][{SOURCE!r}] = hashlib.sha256(src.read_bytes()).hexdigest()
    if action == 'source-metadata':
        m['sources'][{SOURCE!r}]['accessed'] = '2026-01-01'
    if action == 'derived-hash':
        m['sha256'][{ACCESS!r}] = 'e' * 64
    if action == 'delete-derived':
        del m['sources'][{ACCESS!r}]
    if action == 'delete-date':
        del m['snapshot_date']
    if action == 'extra-metadata':
        m['release'] = 'changed'
    manifest.write_text(json.dumps(m))
    Path({PROVENANCE!r}).write_text('rebuilt tracked output')
if stage == 'lint' and action == 'early-date':
    manifest = Path({MANIFEST!r})
    m = json.loads(manifest.read_bytes())
    m['snapshot_date'] = '2026-01-01'
    manifest.write_text(json.dumps(m))
if stage == 'audit':
    Path('artifacts').mkdir(exist_ok=True)
    Path('artifacts/external_claims.json').write_text('fresh external claims')
    Path('data/processed/external_claims.duckdb').write_text('fresh sidecar')
if stage == 'verify':
    assert Path('artifacts/external_claims.json').read_text() == 'fresh external claims'
    assert Path('data/processed/external_claims.duckdb').read_text() == 'fresh sidecar'
if stage == 'test':
    if action == 'late-code':
        with Path('scripts/pipeline.py').open('a') as f:
            f.write('# changed tracked code')
    if action == 'late-source':
        Path({SOURCE!r}).write_bytes(b'late change')
    if action == 'late-reference':
        Path(os.environ['REFERENCE']).write_text('changed reference')
    if action == 'late-seed':
        Path('data/raw/observed-by-rehearsal.csv').write_text('changed seed')
"""


@pytest.fixture
def snapshot(tmp_path):
    return Snapshot(tmp_path)


def test_clean_replay_starts_all_stages_only_in_run_mode(snapshot):
    reference = _digest(snapshot.reference)
    revision = _git(snapshot.workspace, "rev-parse", "HEAD").decode().strip()
    check = snapshot.run("--check-only")
    assert check.returncode == 0, check.stderr
    assert snapshot.stages() == []
    assert not (snapshot.workspace / "artifacts").exists()
    assert not list((snapshot.workspace / "src").rglob("__pycache__"))
    run = snapshot.run()
    assert run.returncode == 0, run.stderr
    assert snapshot.stages() == EXPECTED
    assert reference in run.stdout and revision in run.stdout
    assert "pytest==" in run.stdout and "Seeds: " in run.stdout
    assert _digest(snapshot.reference) == reference
    assert _digest(snapshot.workspace / MANIFEST) != reference
    assert "Verified derived pin delta" in run.stdout
    assert all(path in run.stdout for path in DERIVED)


def test_failure_from_registry_stops_before_second_pilot(snapshot):
    result = snapshot.run(action="exit-37")
    assert result.returncode == 37, result.stderr
    assert "replay-inputs: failed (exit 37)" in result.stderr
    assert snapshot.stages() == EXPECTED[:2]


def test_a_later_producer_does_not_cover_an_early_reader(snapshot):
    path = "data/processed/rental_registers.duckdb"
    _write(snapshot.workspace / path, "stale file in the checkout")
    registry = snapshot.workspace / "src/spanish_housing/pipeline.py"
    with registry.open("a") as f:
        f.write(f'\nSTEPS += (Step("analysis", "synthetic_reader.py", inputs=({path!r},)),)\n')
    snapshot.commit()
    result = snapshot.run()
    assert result.returncode == 1
    assert f"{path} (present; consumer: synthetic_reader.py)" in result.stderr
    assert snapshot.stages() == []


@pytest.mark.parametrize(
    ("rel", "defect", "message", "consumer"),
    [
        (PILOT, "missing", "missing snapshot input", "scripts/fetch_eurostat_nuts2.py --offline"),
        (ACCESS, "changed", "altered snapshot input", "scripts/build_rent_income.py"),
        (PILOT, "unpinned", "present; consumer:", "scripts/fetch_eurostat_nuts2.py --offline"),
        (BUILD_RAW, "unpinned", "unpinned required snapshot pin", "scripts/build_marts.py"),
        ("data/raw/observed-by-rehearsal.csv", "changed", "altered seed input", "verify"),
        ("data/raw/observed-by-rehearsal.csv", "missing", "missing seed input", "verify"),
    ],
)
def test_invalid_input_starts_no_stage(snapshot, rel, defect, message, consumer):
    path = snapshot.workspace / rel
    if defect == "missing":
        path.unlink()
    elif defect == "changed":
        path.write_bytes(b"wrong bytes")
    else:
        m = json.loads(snapshot.reference.read_text())
        for key in ("sha256", "sources"):
            del m[key][rel]
        snapshot.set_manifest(m)
    result = snapshot.run()
    assert result.returncode == 1, result.stdout
    assert all(word in result.stderr for word in (rel, message, consumer)), result.stderr
    assert snapshot.stages() == []


def test_seed_is_explicit_and_cannot_substitute_for_a_mandatory_pin(snapshot):
    result = snapshot.run(seeds=False)
    assert result.returncode == 1
    assert (
        "unpinned required input (pin or seed): data/processed/zmrt_municipios.parquet"
        in result.stderr
    )
    m = json.loads(snapshot.reference.read_text())
    pin = m["sha256"].pop(PILOT)
    del m["sources"][PILOT]
    snapshot.set_manifest(m)
    seeds = json.loads(snapshot.seeds.read_text())
    seeds[PILOT] = {"sha256": pin, "consumers": ["replay-inputs"]}
    snapshot.seeds.write_text(json.dumps(seeds))
    result = snapshot.run()
    assert result.returncode == 1 and f"unpinned required snapshot pin: {PILOT}" in result.stderr
    assert snapshot.stages() == []


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("../escape", "unsafe repository-relative path"),
        ("data//raw/canonical-alias", "unsafe repository-relative path"),
        (PILOT, "seed overlaps"),
        (PROVENANCE, "seed overlaps"),
        ("data/processed/external_claims.duckdb", "seed overlaps"),
    ],
)
def test_invalid_seed_paths(snapshot, path, message):
    snapshot.seeds.write_text(json.dumps({path: {"sha256": "0" * 64, "consumers": ["audit"]}}))
    result = snapshot.run()
    assert result.returncode == 1 and message in result.stderr
    assert snapshot.stages() == []


@pytest.mark.parametrize(
    ("which", "alias", "message"),
    [
        ("data", "symlink", "symlink is not allowed"),
        ("artifacts", "symlink", "symlink is not allowed"),
        ("data/processed/unpinned.tmp", "symlink", "symlink is not allowed"),
        ("artifacts/nested/wal", "hardlink", "no hard links"),
        (PROVENANCE, "hardlink", "no hard links"),
    ],
)
def test_replay_refuses_mutable_aliases(snapshot, which, alias, message):
    live = snapshot.workspace.parent / "live"
    victim = snapshot.workspace / which
    if which == "data":
        victim.rename(live)
    else:
        if victim.exists():
            victim.unlink()
        _write(live, "outside workspace")
    victim.parent.mkdir(parents=True, exist_ok=True)
    if alias == "symlink":
        victim.symlink_to(live)
    else:
        victim.hardlink_to(live)
    result = snapshot.run()
    assert result.returncode == 1 and message in result.stderr and which in result.stderr
    assert snapshot.stages() == []


@pytest.mark.parametrize(
    ("action", "last_stage", "message"),
    [
        ("early-date", "lint", "changed top-level key snapshot_date"),
        ("source-repin", "build", f"changed sha256 entry {SOURCE}"),
        ("source-bytes", "build", f"altered replay input/output: {SOURCE}"),
        ("source-metadata", "build", f"changed sources entry {SOURCE}"),
        ("extra-metadata", "build", "changed top-level key release"),
        ("delete-date", "build", "deleted snapshot_date"),
        ("delete-derived", "build", f"deleted sources entry {ACCESS}"),
        ("derived-hash", "build", f"altered replay input/output: {ACCESS}"),
        ("late-source", "test", f"altered replay input/output: {SOURCE}"),
        ("late-reference", "test", "reference manifest bytes changed"),
        ("late-seed", "test", "altered seed input: data/raw/observed-by-rehearsal.csv"),
        ("late-code", "test", "unexpected tracked changes during replay: ['scripts/pipeline.py']"),
    ],
)
def test_write_boundary_refuses_unapproved_changes(snapshot, action, last_stage, message):
    result = snapshot.run(action=action)
    assert result.returncode == 1, result.stdout
    assert f"after stage {last_stage}:" in result.stderr and message in result.stderr
    assert snapshot.stages() == EXPECTED[: EXPECTED.index(last_stage) + 1]


def test_reference_must_match_head_and_working_bytes(snapshot):
    wrong_ref = snapshot.reference.with_name("other.json")
    _write(wrong_ref, snapshot.reference.read_text() + "\n")
    result = snapshot.run(reference=wrong_ref)
    assert result.returncode == 1 and "reference bytes differ from HEAD" in result.stderr
    shutil.copyfile(wrong_ref, snapshot.workspace / MANIFEST)
    result = snapshot.run()
    assert result.returncode == 1 and "reference bytes differ from working" in result.stderr
    assert snapshot.stages() == []


def test_preflight_does_not_recreate_missing_data_root(snapshot):
    shutil.rmtree(snapshot.workspace / "data")
    result = snapshot.run("--check-only")
    assert result.returncode == 1 and "reference bytes differ from working" in result.stderr
    assert not (snapshot.workspace / "data").exists()
    assert snapshot.stages() == []


def test_workspace_reference_and_revision_boundaries(snapshot):
    result = snapshot.run(workspace=snapshot.workspace.parent)
    assert result.returncode == 1 and "--workspace must name the checkout" in result.stderr
    result = snapshot.run(reference=snapshot.workspace / MANIFEST)
    assert result.returncode == 1 and "outside workspace" in result.stderr
    script = snapshot.workspace / "scripts/pipeline.py"
    script.write_text(script.read_text() + "\n# dirty tracked code\n")
    result = snapshot.run()
    assert result.returncode == 1 and "clean checkout" in result.stderr
    assert snapshot.stages() == []
