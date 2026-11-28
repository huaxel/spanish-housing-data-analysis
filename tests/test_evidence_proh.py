"""Tests for the PROH household projection DuckDB exporter and /deficit/ wiring."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import export_proh_households as ep  # noqa: E402

PAGE = ROOT / "evidence/pages/deficit.md"


def test_build_tables_matches_artifact_and_rejects_mismatch(tmp_path):
    if not ep.PROH_ARTIFACT.is_file() or not ep.PROH_PARQUET.is_file():
        pytest.skip("local PROH artifact/parquet not present")
    artifact = json.loads(ep.PROH_ARTIFACT.read_text())
    nacional, ccaa = ep.build_tables(artifact, ep.PROH_PARQUET)
    assert nacional.num_rows == 15
    assert ccaa.num_rows == 17
    assert nacional.column("anyo").to_pylist()[0] == 2026
    assert nacional.column("anyo").to_pylist()[-1] == 2040

    tampered = json.loads(ep.PROH_ARTIFACT.read_text())
    tampered["national"]["households_last"] += 5000.0
    with pytest.raises(ValueError, match="disagrees"):
        ep.build_tables(tampered, ep.PROH_PARQUET)


def test_ccaa_roster_rejects_a_dropped_or_repeated_region():
    # Data-free: the region sum band (0.98–1.0) is too wide to notice La Rioja
    # (~0.7% of national households) disappearing, so the roster is pinned apart.
    rows = [{"ccaa": f"region-{index}"} for index in range(17)]
    ep.check_ccaa_roster(rows)
    with pytest.raises(ValueError, match="17 distinct"):
        ep.check_ccaa_roster(rows[:-1])
    with pytest.raises(ValueError, match="17 distinct"):
        ep.check_ccaa_roster([*rows[:16], rows[0]])


def test_proh_duckdb_verified():
    if not ep.DATABASE.is_file():
        pytest.skip("local proh_households.duckdb not built")
    with duckdb.connect(str(ep.DATABASE), read_only=True) as con:
        assert con.execute("select count(*) from proh_nacional_serie").fetchone()[0] == 15
        assert con.execute("select count(*) from proh_ccaa_resumen").fetchone()[0] == 17


def test_deficit_page_queries_the_proh_tables():
    # Kept data-free on purpose: the assertions above skip in CI, and the page
    # wiring is what a rename breaks first.
    text = PAGE.read_text()
    assert "from proh.proh_nacional_serie" in text
    assert "from proh.proh_ccaa_resumen" in text
    assert 'chart="deficit-proh-nacional"' in text
    assert 'chart="deficit-proh-ccaa"' in text
