"""The export sidecar must state exactly which municipalities the CSV represents."""

import csv
import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import export_register as ex  # noqa: E402

ROWS = [
    {
        "codigo": "08002",
        "municipio": "Alella",
        "ccaa": "Cataluña",
        "trimestre": "2025Q1",
        "boe_id": "BOE-A-2025-8636",
    },
    {
        "codigo": "08001",
        "municipio": "Abrera",
        "ccaa": "Cataluña",
        # Later listing of the repeated code: unique quarter and BOE id, so the
        # metadata assertions can prove this dropped row leaves no trace.
        "trimestre": "2025Q2",
        "boe_id": "BOE-A-2025-99999",
    },
    {
        "codigo": "08001",
        "municipio": "Abrera",
        "ccaa": "Cataluña",
        "trimestre": "2024Q1",
        "boe_id": "BOE-A-2024-5214",
    },
    {
        "codigo": "08019",
        "municipio": "Barcelona",
        "ccaa": "Cataluña",
        "trimestre": "2024Q1",
        "boe_id": "BOE-A-2024-5214",
    },
    {
        "codigo": "25120",
        "municipio": "Lleida",
        "ccaa": "Cataluña",
        "trimestre": "2024Q4",
        "boe_id": "BOE-A-2024-20576",
    },
]


def _run_export(monkeypatch, tmp_path, rows, license="TEST-ONLY"):
    src = tmp_path / "zmrt_municipios.parquet"
    src.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), src)
    monkeypatch.setattr(ex, "SRC", src)
    out = tmp_path / "out" / "zmrt_register"
    argv = ["export_register.py", "--out", str(out)]
    if license is not None:
        argv += ["--license", license]
    monkeypatch.setattr(sys, "argv", argv)
    ex.main()
    return out.with_suffix(".csv"), out.with_suffix(".json")


def test_sidecar_describes_coverage_of_the_written_rows(monkeypatch, tmp_path):
    csv_path, meta_path = _run_export(monkeypatch, tmp_path, ROWS)
    with open(csv_path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == ["codigo", "municipio", "ccaa", "trimestre", "boe_id"]
        written = list(reader)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    # The later 2025Q2 listing of 08001 is omitted by the reduction.
    assert [r["codigo"] for r in written] == ["08001", "08002", "08019", "25120"]
    assert written[0]["codigo"] == "08001"  # leading zero preserved
    assert written[0]["trimestre"] == "2024Q1"
    assert meta["rows"] == len(written)
    assert meta["license"] == "TEST-ONLY"
    assert meta["register_role"] == "estimator_snapshot"
    assert meta["nationally_complete"] is False
    assert meta["coverage"] == {
        "regions": sorted({r["ccaa"] for r in written}),
        "boe_ids": sorted({r["boe_id"] for r in written}),
        "first_quarter": min(r["trimestre"] for r in written),
        "last_quarter": max(r["trimestre"] for r in written),
    }
    assert meta["coverage"]["first_quarter"] == "2024Q1"
    assert meta["coverage"]["last_quarter"] == "2025Q1"
    # The dropped later row's unique quarter and BOE id leave no trace.
    assert "2025Q2" not in json.dumps(meta)
    assert "BOE-A-2025-99999" not in meta["coverage"]["boe_ids"]
    caveats = " ".join(meta["caveats"])
    assert "not evidence that it was never designated" in caveats
    assert "not a census of all source declarations" in caveats


def test_metadata_is_stable_under_reordered_input(monkeypatch, tmp_path):
    # Full fixture, including the repeated 08001 code with its two listings.
    csv_a, meta_a = _run_export(monkeypatch, tmp_path / "a", list(reversed(ROWS)))
    csv_b, meta_b = _run_export(monkeypatch, tmp_path / "b", ROWS)
    assert csv_a.read_text(encoding="utf-8") == csv_b.read_text(encoding="utf-8")
    assert json.loads(meta_a.read_text(encoding="utf-8")) == json.loads(
        meta_b.read_text(encoding="utf-8")
    )


def test_empty_input_writes_neither_file(monkeypatch, tmp_path):
    with pytest.raises(SystemExit, match="zero rows"):
        _run_export(monkeypatch, tmp_path, [])
    out = tmp_path / "out" / "zmrt_register"
    assert not out.with_suffix(".csv").exists()
    assert not out.with_suffix(".json").exists()


def test_missing_license_writes_neither_file(monkeypatch, tmp_path):
    with pytest.raises(SystemExit, match="refusing to publish"):
        _run_export(monkeypatch, tmp_path, ROWS, license=None)
    out = tmp_path / "out" / "zmrt_register"
    assert not out.with_suffix(".csv").exists()
    assert not out.with_suffix(".json").exists()
