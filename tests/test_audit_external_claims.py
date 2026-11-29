"""Tests for the external-claim audit (scripts/audit_external_claims.py).

The verdict logic is exercised against a throwaway in-memory DuckDB, so it
does not depend on a built pipeline; the integration checks over the real
records skip when the marts are absent, like every other data test here.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

MARTS = ROOT / "data" / "processed" / "marts.duckdb"


def _load():
    spec = importlib.util.spec_from_file_location(
        "audit_external_claims", ROOT / "scripts" / "audit_external_claims.py"
    )
    module = importlib.util.module_from_spec(spec)
    # dataclasses looks the defining module up in sys.modules while resolving
    # its annotated fields, so the module must be registered before exec.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


audit = _load()


@pytest.fixture()
def con():
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(":memory:")
    con.execute("create table t (k varchar, v double)")
    con.execute("insert into t values ('a', 10), ('b', 20)")
    yield con
    con.close()


def _record(checks, **kwargs):
    return audit.Record(
        id="synthetic",
        source="synthetic",
        url="https://example.invalid",
        quote="q",
        proposition="p",
        checks=checks,
        **kwargs,
    )


def test_all_checks_matching_is_supported(con):
    r = audit.evaluate(_record((audit.Check("sum", "select sum(v) from t", 30),)), con)
    assert r["verdict"] == "SUPPORTED"
    assert r["checks_passed"] == "1/1"
    assert r["checks"][0]["pinned"] == 30.0


def test_one_component_failing_is_partial_so_a_typo_names_itself(con):
    # The Forbes pattern: the level is wrong, the percentage is right.
    r = audit.evaluate(
        _record(
            (
                audit.Check("level", "select sum(v) from t", 40),
                audit.Check("share", "select 100.0 * max(v) / sum(v) from t", 66.67, 0.01),
            )
        ),
        con,
    )
    assert r["verdict"] == "PARTIAL"
    assert r["checks_passed"] == "1/2"
    assert [c["ok"] for c in r["checks"]] == [False, True]


def test_every_component_failing_is_refuted(con):
    r = audit.evaluate(_record((audit.Check("level", "select sum(v) from t", 40),)), con)
    assert r["verdict"] == "REFUTED"


def test_unverifiable_needs_a_reason_and_never_claims_a_verdict(con):
    r = audit.evaluate(
        _record(
            (audit.Check("level", "select sum(v) from t", 999),),
            unverifiable="requires the unfetched national register",
        ),
        con,
    )
    assert r["verdict"] == "UNVERIFIABLE"
    assert r["unverifiable_reason"] == "requires the unfetched national register"


def test_record_without_checks_is_unverifiable_not_supported(con):
    # An empty check list must not vacuously pass: that would let an
    # unaudited claim read as audited.
    assert audit.evaluate(_record(()), con)["verdict"] == "UNVERIFIABLE"


def test_unavailable_source_is_reported_not_scored(con):
    r = audit.evaluate(
        _record((audit.Check("level", "select sum(v) from no_such_table", 30),)), con
    )
    assert r["checks"][0]["pinned"] is None
    assert r["checks"][0]["ok"] is False
    assert r["checks"][0]["error"]
    # No readable value means no evidence either way, and no regression.
    assert r["verdict"] == "REFUTED" or r["verdict"] == "UNVERIFIABLE"


def test_tolerance_is_what_makes_a_rounded_share_checkable(con):
    exact = audit.Check("share", "select 100.0 * max(v) / sum(v) from t", 66.7)
    assert audit.evaluate(_record((exact,)), con)["verdict"] == "REFUTED"
    rounded = audit.Check("share", "select 100.0 * max(v) / sum(v) from t", 66.7, 0.1)
    assert audit.evaluate(_record((rounded,)), con)["verdict"] == "SUPPORTED"


def test_context_check_only_guards_the_pinned_data(con):
    # A context check documents what the repo can say about a claim's
    # building blocks; it must not change the verdict.
    r = audit.evaluate(
        _record(
            (),
            unverifiable="needs the national fetch",
            context_checks=(audit.Check("cells", "select count(*) from t", 2),),
        ),
        con,
    )
    assert r["verdict"] == "UNVERIFIABLE"
    assert r["context_checks"][0]["ok"] is True


def test_contrast_checks_print_beside_the_claim_without_moving_the_verdict(con):
    # The 94% pattern: the claim reproduces, and the paid-rent contrast is the
    # audit's output. A contrast can never rescue or sink a verdict.
    supported = _record(
        (audit.Check("claim", "select sum(v) from t", 30),),
        contrast_checks=(audit.Check("contrast off", "select sum(v) from t", 99),),
    )
    r = audit.evaluate(supported, con)
    assert r["verdict"] == "SUPPORTED"
    assert r["contrast_checks"][0]["ok"] is False
    assert r["contrast_checks"][0]["pinned"] == 30.0

    refuted = _record(
        (audit.Check("claim", "select sum(v) from t", 99),),
        contrast_checks=(audit.Check("contrast on", "select sum(v) from t", 30),),
    )
    assert audit.evaluate(refuted, con)["verdict"] == "REFUTED"


def test_every_record_carries_provenance():
    assert len(audit.RECORDS) >= 4
    ids = [r.id for r in audit.RECORDS]
    assert len(ids) == len(set(ids))
    for r in audit.RECORDS:
        assert r.quote and r.proposition and r.source
        assert r.url.startswith("http")
        assert r.checks or r.unverifiable
        if r.unverifiable:
            assert len(r.unverifiable) > 20


@pytest.mark.skipif(not MARTS.exists(), reason="marts not built (run make build)")
def test_real_records_evaluate_and_the_cgpj_series_reproduces():
    import duckdb

    con = duckdb.connect(str(MARTS), read_only=True)
    results = {rec.id: audit.evaluate(rec, con) for rec in audit.RECORDS}
    con.close()

    # The year the press reports; these are the numbers the verdicts rest on.
    assert results["cgpj-2025-breakdown"]["verdict"] == "SUPPORTED"
    assert results["cgpj-2025-per-day"]["verdict"] == "SUPPORTED"
    assert results["cgpj-2026q1-per-day"]["verdict"] == "SUPPORTED"
    # The misprinted headline, and the claim the register cannot settle yet.
    assert results["forbes-2025-headline"]["verdict"] == "PARTIAL"
    assert results["zmrt-national-scale"]["verdict"] == "UNVERIFIABLE"
    # The definitional pair: a portal's asking-price arithmetic reproduces,
    # the central bank's tax series is not pinnable here.
    assert results["fotocasa-94pct"]["verdict"] == "SUPPORTED"
    assert results["fotocasa-94pct"]["contrast_checks"]
    assert results["bde-rentas-2015-2022"]["verdict"] == "UNVERIFIABLE"
    # Both sides of the rent-cap argument, from the same pinned register: the
    # official balance reproduces, the portal's superlative does not.
    assert results["generalitat-2025-rent-balance"]["verdict"] == "SUPPORTED"
    assert results["idealista-contratos-1t2025"]["verdict"] == "PARTIAL"


@pytest.mark.skipif(not MARTS.exists(), reason="marts not built (run make build)")
def test_audit_gate_passes_even_when_a_third_party_is_wrong(monkeypatch, tmp_path):
    # A published error must not fail the build; only pinned-data regressions
    # do. Point the artifact at tmp so the test leaves no trace.
    monkeypatch.setattr(audit, "ARTIFACT", tmp_path / "external_claims.json")
    assert audit.main() == 0
    assert (tmp_path / "external_claims.json").exists()
