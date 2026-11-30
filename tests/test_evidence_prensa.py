"""Tests for the /prensa/ page, its exporter, and the external_claims sidecar.

The exporter is the only bridge between the audit's artifact and the public
page, so it inherits the audit's own rule: a verdict is a function of its
counts, and a record that says one thing and computes another must not
render. The page's queries run against the same sources SQL Evidence runs,
with the template variable substituted, so a query that only works in the
browser never reaches the page.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import export_external_claims as exporter  # noqa: E402

PAGE = ROOT / "evidence" / "pages" / "prensa.md"
SOURCES = ROOT / "evidence" / "sources" / "external_claims"


def _mock_artifact() -> dict:
    return {
        "records": [
            {
                "id": "demo-reproduces",
                "source": "Demo, 2026-01",
                "url": "https://example.invalid/one",
                "quote": "El alquiler cayó un 10%",
                "proposition": "Cayó un 10%.",
                "verdict": "SUPPORTED",
                "checks_passed": "2/2",
                "checks": [
                    {
                        "label": "nivel %",
                        "expected": -10.0,
                        "tol": 0.05,
                        "pinned": -10.02,
                        "ok": True,
                    },
                    {"label": "contratos", "expected": 100, "tol": 0, "pinned": 100.0, "ok": True},
                ],
                "context_checks": [
                    {"label": "contexto", "expected": 5, "tol": 0, "pinned": 5.0, "ok": True},
                ],
                "contrast_checks": [
                    {
                        "label": "contraste",
                        "expected": -3.0,
                        "tol": 0.05,
                        "pinned": -2.98,
                        "ok": True,
                    },
                ],
                "unverifiable_reason": None,
                "sources": ["incasol", "zmrt"],
                "caveats": [],
            },
            {
                "id": "demo-half",
                "source": "Demo, 2026-02",
                "url": "https://example.invalid/two",
                "quote": "Cayó un 10% y un 20%",
                "proposition": "Cayó un 10% y un 20%.",
                "verdict": "PARTIAL",
                "checks_passed": "1/2",
                "checks": [
                    {
                        "label": "primero %",
                        "expected": -10.0,
                        "tol": 0.05,
                        "pinned": -10.01,
                        "ok": True,
                    },
                    {
                        "label": "segundo %",
                        "expected": -20.0,
                        "tol": 0.05,
                        "pinned": -5.0,
                        "ok": False,
                    },
                ],
                "unverifiable_reason": None,
                "sources": ["incasol"],
                "caveats": [],
            },
            {
                "id": "demo-refuses",
                "source": "Demo, 2026-03",
                "url": "https://example.invalid/three",
                "quote": "Hay 500.000 viviendas",
                "proposition": "Hay 500.000 viviendas.",
                "verdict": "UNVERIFIABLE",
                "checks_passed": "0/0",
                "checks": [],
                "unverifiable_reason": "Un parque no lo publica ningún workbook clavado.",
                "missing": "stock",
                "sources": ["incasol_saldos"],
                "caveats": [],
            },
        ],
        "missing_inputs": {
            "stock": {
                "label": "a stock of tenancies in force",
                "claims": ["demo-refuses"],
            },
        },
        "coverage": {
            "incasol": {
                "settles": "new-deposit counts and rents",
                "cannot": "the stock in force",
                "source": "marts.duckdb",
                "claims": ["demo-reproduces", "demo-half"],
            },
            "incasol_saldos": {
                "settles": "net registry flows",
                "cannot": "a level of active tenancies",
                "source": "workbook",
                "claims": ["demo-refuses"],
            },
        },
    }


def test_export_builds_expected_tables():
    claims, checks, coverage, missing = exporter.build_tables(_mock_artifact())
    rows = {r["id"]: r for r in claims.to_pylist()}
    assert rows["demo-reproduces"]["verdict"] == "SUPPORTED"
    assert rows["demo-reproduces"]["checks_passed"] == "2/2"
    assert rows["demo-reproduces"]["series"] == "incasol, zmrt"
    assert rows["demo-reproduces"]["unverifiable_reason"] is None
    assert rows["demo-half"]["checks_passed"] == "1/2"
    assert rows["demo-refuses"]["unverifiable_reason"].startswith("Un parque")

    check_rows = checks.to_pylist()
    kinds = {(r["claim_id"], r["kind"]) for r in check_rows}
    assert kinds == {
        ("demo-reproduces", "verificacion"),
        ("demo-reproduces", "contexto"),
        ("demo-reproduces", "contraste"),
        ("demo-half", "verificacion"),
    }
    failing = [r for r in check_rows if r["ok"] is False]
    assert len(failing) == 1 and failing[0]["label"] == "segundo %"
    assert failing[0]["claimed"] == -20.0 and failing[0]["pinned"] == -5.0

    coverage_rows = {r["series"]: r for r in coverage.to_pylist()}
    assert coverage_rows["incasol"]["n_claims"] == 2
    assert coverage_rows["incasol_saldos"]["cannot"] == "a level of active tenancies"

    missing_rows = {r["input"]: r for r in missing.to_pylist()}
    assert missing_rows["stock"]["n_claims"] == 1
    assert missing_rows["stock"]["claims"] == "demo-refuses"
    assert rows["demo-refuses"]["missing"] == "stock"


def test_export_refuses_a_ledger_that_misses_an_unverifiable_claim():
    artifact = _mock_artifact()
    artifact["missing_inputs"]["stock"]["claims"] = []
    with pytest.raises(ValueError, match="refusal ledger covers 0 claims"):
        exporter.build_tables(artifact)


def test_export_refuses_a_verdict_its_counts_contradict():
    artifact = _mock_artifact()
    artifact["records"][0]["checks"][0]["ok"] = False
    artifact["records"][0]["checks_passed"] = "2/2"
    with pytest.raises(ValueError, match="contradicts its own counts"):
        exporter.build_tables(artifact)


def test_export_refuses_a_supported_record_with_a_reason():
    artifact = _mock_artifact()
    artifact["records"][1]["unverifiable_reason"] = "now it refuses"
    with pytest.raises(ValueError, match="contradicts its own counts"):
        exporter.build_tables(artifact)


def _sql_blocks(text: str) -> dict[str, str]:
    return {name: sql.strip() for name, sql in re.findall(r"```sql (\w+)\n(.*?)```", text, re.S)}


def _mock_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("create schema external_claims")
    con.execute("set schema 'external_claims'")
    con.execute(
        "create table external_claims.claims("
        "id varchar, outlet varchar, url varchar, quote varchar, proposition varchar, "
        "verdict varchar, checks_passed varchar, n_checks bigint, n_passed bigint, "
        "series varchar, unverifiable_reason varchar, accessed varchar)"
    )
    con.execute(
        "create table external_claims.checks("
        "claim_id varchar, kind varchar, label varchar, claimed double, tol double, "
        "pinned double, ok boolean)"
    )
    con.execute(
        "create table external_claims.coverage("
        "series varchar, settles varchar, cannot varchar, source varchar, n_claims bigint)"
    )
    con.execute(
        "create or replace table external_claims.claims as "
        f"select * from ({(SOURCES / 'claims.sql').read_text()})"
    )
    con.execute(
        "create or replace table external_claims.checks as "
        f"select * from ({(SOURCES / 'checks.sql').read_text()})"
    )
    con.execute(
        "create or replace table external_claims.coverage as "
        f"select * from ({(SOURCES / 'coverage.sql').read_text()})"
    )
    con.executemany(
        "insert into external_claims.claims values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "a",
                "Medio A",
                "https://example.invalid/a",
                "Cayó",
                "Cayó.",
                "SUPPORTED",
                "2/2",
                2,
                2,
                "incasol",
                None,
                "2026-11-29",
            ),
            (
                "b",
                "Medio B",
                "https://example.invalid/b",
                "Subió",
                "Subió.",
                "REFUTED",
                "0/1",
                1,
                0,
                "incasol",
                None,
                "2026-11-29",
            ),
            (
                "c",
                "Medio C",
                "https://example.invalid/c",
                "Hay",
                "Hay.",
                "UNVERIFIABLE",
                "0/0",
                0,
                0,
                "incasol_saldos",
                "no stock series",
                "2026-11-29",
            ),
        ],
    )
    con.executemany(
        "insert into external_claims.checks values (?, ?, ?, ?, ?, ?, ?)",
        [
            ("a", "verificacion", "nivel %", -10.0, 0.05, -10.02, True),
            ("a", "contraste", "real %", -4.0, 0.05, -3.99, True),
            ("b", "verificacion", "nivel %", 5.0, 0.05, -2.0, False),
        ],
    )
    con.executemany(
        "insert into external_claims.coverage values (?, ?, ?, ?, ?)",
        [
            ("incasol", "counts and rents", "the stock in force", "marts.duckdb", 2),
            ("incasol_saldos", "net flows", "a level of tenancies", "workbook", 1),
        ],
    )
    return con


def test_prensa_page_queries_execute_against_mock_sources():
    blocks = _sql_blocks(PAGE.read_text(encoding="utf-8"))
    assert {"resumen", "veredictos_filtro", "afirmaciones", "comprobaciones", "cobertura"} <= set(
        blocks
    )
    con = _mock_connection()

    for value in ("Todos", "REFUTED"):
        rendered = blocks["afirmaciones"].replace("${inputs.veredicto_prensa.value}", value)
        rows = con.execute(rendered).fetchall()
        if value == "Todos":
            assert len(rows) == 3
        else:
            assert [r[2] for r in rows] == ["REFUTED"]

        rendered = blocks["comprobaciones"].replace("${inputs.veredicto_prensa.value}", value)
        rows = con.execute(rendered).fetchall()
        if value == "Todos":
            assert len(rows) == 3
        else:
            assert [r[0] for r in rows] == ["b"]

    resumen = con.execute(blocks["resumen"]).fetchone()
    assert resumen[0] == 3 and resumen[2] == 1 and resumen[3] == 0
    cobertura = con.execute(blocks["cobertura"]).fetchall()
    assert cobertura[0][0] == "incasol" and cobertura[0][1] == 2


def test_prensa_is_wired_into_the_evidence_surface():
    alquiler = (ROOT / "evidence" / "pages" / "alquiler.md").read_text(encoding="utf-8")
    assert "/prensa/" in alquiler
    afirmaciones = (ROOT / "evidence" / "pages" / "afirmaciones.md").read_text(encoding="utf-8")
    assert "/prensa/" in afirmaciones
    page = PAGE.read_text(encoding="utf-8")
    assert "claim_audits.md" in page
