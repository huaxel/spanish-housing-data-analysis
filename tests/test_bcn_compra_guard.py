"""Offline tests for the Barcelona registered-sales coverage guard."""

from __future__ import annotations

import ast
import inspect
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_marts  # noqa: E402
import verify_data  # noqa: E402

AREAS = ["BCN", *(f"D{i:02d}" for i in range(1, 11)), *(f"B{i:02d}" for i in range(1, 74))]
FULL_YEARS = (2018, 2019, 2021, 2022, 2023, 2024, 2025)
HELPERS = (build_marts.bcn_compra_coverage_error, verify_data.bcn_compra_coverage_error)


def sales_rows(q2026: int = 2):
    quarters = [(year, quarter) for year in FULL_YEARS for quarter in (1, 2, 3, 4)]
    quarters += [(2026, quarter) for quarter in range(1, q2026 + 1)]
    return [(area, year, quarter) for year, quarter in quarters for area in AREAS]


def test_coverage_guard_has_one_shared_definition():
    assert build_marts.bcn_compra_coverage_error is verify_data.bcn_compra_coverage_error


def test_shared_guard_import_is_side_effect_free_and_works_as_script(tmp_path):
    imported = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "import verify_data; print(verify_data.bcn_compra_coverage_error([]))",
            str(ROOT / "scripts"),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "year set changed" in imported.stdout
    assert list(tmp_path.iterdir()) == []

    script = subprocess.run(
        [sys.executable, str(ROOT / "scripts/build_marts.py")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert script.returncode != 0
    assert "ModuleNotFoundError" not in script.stderr
    assert "refusing to build" in script.stderr
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("helper", HELPERS)
def test_accepts_pinned_and_further_complete_quarter(helper):
    pinned = sales_rows(2)
    assert len(pinned) == 2520
    assert helper(pinned) is None
    further = sales_rows(3)
    assert len(further) == 2604
    assert helper(further) is None


@pytest.mark.parametrize("helper", HELPERS)
def test_rejects_missing_area_quarter(helper):
    rows = sales_rows(2)
    rows.remove(("B07", 2024, 2))
    assert helper(rows) == "2024 area-quarter coverage incomplete"


@pytest.mark.parametrize("helper", HELPERS)
def test_rejects_duplicate_area_quarter(helper):
    rows = sales_rows(2)
    rows.append(rows[0])
    assert helper(rows).startswith("duplicate area-quarter rows")


@pytest.mark.parametrize("helper", HELPERS)
def test_rejects_gap_in_2026_quarters(helper):
    rows = [r for r in sales_rows(3) if not (r[1] == 2026 and r[2] == 2)]
    assert helper(rows) == "2026 quarter set incomplete or has gaps: [1, 3]"


@pytest.mark.parametrize("helper", HELPERS)
def test_rejects_missing_full_year_quarter(helper):
    rows = [r for r in sales_rows(2) if not (r[1] == 2024 and r[2] == 4)]
    assert helper(rows) == "2024 quarter set incomplete or has gaps: [1, 2, 3]"


def _audit_bcn_rows_claim():
    tree = ast.parse((ROOT / "scripts/audit_claims.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", None) == "CLAIMS":
            for elt in node.value.elts:
                desc = elt.elts[1]
                if isinstance(desc, ast.Constant) and desc.value == "Barcelona compravendes rows":
                    return tuple(ast.literal_eval(value) for value in elt.elts)
    raise AssertionError("Barcelona compravendes rows claim not found")


def test_audit_bcn_rows_claim_counts_through_2026q2_only():
    _doc, _desc, sql, expected, _tol = _audit_bcn_rows_claim()
    con = duckdb.connect()
    con.execute("CREATE TABLE barrios_bcn_compraventes (codi VARCHAR, anyo INT, trimestre INT)")
    con.executemany("INSERT INTO barrios_bcn_compraventes VALUES (?, ?, ?)", sales_rows(3))
    got = con.execute(sql).fetchone()[0]
    assert expected == 2520
    assert got == expected


def _null_rows_con(null_q2: int, null_q3: int):
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE barrios_bcn_compraventes "
        "(codi VARCHAR, anyo INT, trimestre INT, eur_m2_total DOUBLE)"
    )
    rows = sales_rows(3)
    q2 = [r for r in rows if not (r[1] == 2026 and r[2] == 3)]
    q3 = [r for r in rows if r[1] == 2026 and r[2] == 3]
    nulls = set(q2[:null_q2]) | set(q3[:null_q3])
    con.executemany(
        "INSERT INTO barrios_bcn_compraventes VALUES (?, ?, ?, ?)",
        [(a, y, q, None if (a, y, q) in nulls else 1.0) for a, y, q in rows],
    )
    return con


def test_verify_data_counts_null_prices_through_2026q2_only():
    con = _null_rows_con(128, 84)
    verify_data.check_bcn_compra_q2_nulls(con)
    assert "check_bcn_compra_q2_nulls(con)" in inspect.getsource(verify_data.run)


def test_verify_data_rejects_changed_2026q2_null_count():
    con = _null_rows_con(129, 0)
    with pytest.raises(AssertionError, match="drifted: 129"):
        verify_data.check_bcn_compra_q2_nulls(con)
