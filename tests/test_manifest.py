"""Manifest snapshot_date contracts; all records use temporary manifests."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pyarrow as pa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spanish_housing import manifest  # noqa: E402


@pytest.fixture
def temp_manifest(tmp_path, monkeypatch):
    # record() resolves relative paths from the directory above manifest.py.
    monkeypatch.setattr(manifest, "__file__", str(tmp_path / "src/spanish_housing/manifest.py"))
    path = tmp_path / "data/input_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(manifest, "MANIFEST", path)
    return tmp_path, path


def test_derived_record_keeps_snapshot_date_and_updates_hash(temp_manifest):
    root, path = temp_manifest
    rel = "data/processed/derived.duckdb"
    path.write_text(
        json.dumps(
            {
                "snapshot_date": "2020-01-01",
                "sha256": {rel: "old-hash"},
                "sources": {rel: {"note": "old-source"}},
            }
        ),
        encoding="utf-8",
    )
    target = root / rel
    target.parent.mkdir(parents=True)
    target.write_bytes(b"rebuilt bytes")

    manifest.record(rel, {"note": "new-source"}, derived=True)

    man = manifest.load()
    assert man["snapshot_date"] == "2020-01-01"
    assert man["sha256"][rel] == hashlib.sha256(b"rebuilt bytes").hexdigest()
    assert man["sources"][rel] == {"note": "new-source"}


def test_fetched_record_moves_snapshot_date(temp_manifest):
    root, path = temp_manifest
    rel = "data/raw/fetched.csv"
    path.write_text(
        json.dumps({"snapshot_date": "2020-01-01", "sha256": {}, "sources": {}}),
        encoding="utf-8",
    )
    target = root / rel
    target.parent.mkdir(parents=True)
    target.write_bytes(b"publisher bytes")

    manifest.record(rel, {"note": "fetched"})

    man = manifest.load()
    assert man["snapshot_date"] == date.today().isoformat()
    assert man["sha256"][rel] == hashlib.sha256(b"publisher bytes").hexdigest()
    assert man["sources"][rel] == {"note": "fetched"}


def test_derived_record_does_not_invent_snapshot_date(temp_manifest):
    root, path = temp_manifest
    rel = "data/processed/derived.duckdb"
    target = root / rel
    target.parent.mkdir(parents=True)
    target.write_bytes(b"derived")

    manifest.record(rel, {"note": "derived"}, derived=True)
    assert manifest.load().get("snapshot_date") is None

    path.write_text(json.dumps({"sha256": {}, "sources": {}}), encoding="utf-8")
    manifest.record(rel, {"note": "derived"}, derived=True)
    assert "snapshot_date" not in manifest.load()


def test_build_rent_income_records_output_as_derived(temp_manifest, monkeypatch):
    root, path = temp_manifest
    rel = "data/processed/housing_access.duckdb"
    database = root / rel
    database.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "snapshot_date": "2020-01-01",
                "sha256": {rel: "old-hash"},
                "sources": {rel: {"note": "old-source"}},
            }
        ),
        encoding="utf-8",
    )
    spec = importlib.util.spec_from_file_location(
        "build_rent_income_manifest", ROOT / "scripts/build_rent_income.py"
    )
    assert spec and spec.loader
    br = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(br)
    table = pa.Table.from_pylist(
        [
            {
                "codigo": "28079",
                "municipio": "Madrid",
                "cpro": "28",
                "anyo": 2023,
                "alquiler_med": 600.0,
                "contratos": 100,
                "renta_neta_hogar": 30000,
                "ratio_pct": 24.0,
            }
        ],
        schema=br.SCHEMA,
    )
    monkeypatch.setattr(br, "ROOT", root)
    monkeypatch.setattr(br, "DATABASE", database)
    monkeypatch.setattr(br, "compute_rows", lambda: table)
    monkeypatch.setattr(br, "expected_years", lambda _table: None)

    def write_table(_table):
        database.write_bytes(b"rebuilt rent_income bytes")

    monkeypatch.setattr(br, "write_table", write_table)
    monkeypatch.setattr(sys, "argv", ["build_rent_income.py"])

    br.main()

    man = manifest.load()
    assert man["snapshot_date"] == "2020-01-01"
    assert man["sha256"][rel] == hashlib.sha256(b"rebuilt rent_income bytes").hexdigest()
    assert "build_rent_income.py" in man["sources"][rel]["note"]


def test_build_ecv_joint_save_records_outputs_as_derived(temp_manifest, monkeypatch):
    root, path = temp_manifest
    processed = root / "data/processed"
    processed.mkdir(parents=True)
    parquet = root / "data/raw/parquet/ecv_joint_burden.parquet"
    database = processed / "ecv_joint_burden.duckdb"
    rels = [
        str(parquet.relative_to(root)),
        str(database.relative_to(root)),
    ]
    path.write_text(
        json.dumps(
            {
                "snapshot_date": "2020-01-01",
                "sha256": {rel: "old-hash" for rel in rels},
                "sources": {rel: {"note": "old-source"} for rel in rels},
            }
        ),
        encoding="utf-8",
    )
    spec = importlib.util.spec_from_file_location(
        "build_ecv_joint_manifest", ROOT / "scripts/build_ecv_joint.py"
    )
    assert spec and spec.loader
    joint = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(joint)
    monkeypatch.setattr(joint, "ROOT", root)
    monkeypatch.setattr(joint, "PROCESSED", processed)
    monkeypatch.setattr(joint, "PARQUET", parquet)
    monkeypatch.setattr(joint, "DATABASE", database)

    joint.save([], {"test": "synthetic"})

    man = manifest.load()
    assert man["snapshot_date"] == "2020-01-01"
    for rel, target in [(rels[0], parquet), (rels[1], database)]:
        assert man["sha256"][rel] == hashlib.sha256(target.read_bytes()).hexdigest()
        assert man["sources"][rel]["publisher"] == "Own descriptive estimates from INE ECV 2025"
