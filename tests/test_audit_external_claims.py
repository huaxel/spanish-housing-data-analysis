"""Tests for the external-claim audit (scripts/audit_external_claims.py).

The verdict logic is exercised against a throwaway in-memory DuckDB, so it
does not depend on a built pipeline; the integration checks over the real
records skip when the marts are absent, like every other data test here.
"""

from __future__ import annotations

import importlib.util
import json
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
            missing="stock",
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
    # Three-state: None is "could not be evaluated", not "mismatch". A missing
    # table is not evidence that the claim is wrong, and it is not a regression
    # either - only a pinned measurement that moved is.
    assert r["checks"][0]["ok"] is None
    assert r["checks"][0]["error"]
    # No readable value means no evidence either way, and no regression. The
    # verdict has to say that: `REFUTED` is "none of this reproduces", which is
    # a finding about the outlet, and a missing table is not one.
    assert r["verdict"] == "UNVERIFIABLE"
    assert r["unverifiable_reason"] is None
    assert r["missing"] is None, "unreadable data is not a missing input"
    assert r["unreadable_checks"] == [{"label": "level", "error": r["checks"][0]["error"]}]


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
            missing="zmrt_national",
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
    # The published fall reproduces and our own counterfactual sits beside it.
    # The contrast must not have leaked into the verdict: a DiD estimate is not
    # one of the claim's asserted numbers, and a claim is SUPPORTED on its own
    # arithmetic or not at all.
    assert results["generalitat-2025-rent-balance"]["checks_passed"] == "3/3"
    register = {
        c["label"]: c
        for c in results["generalitat-2025-rent-balance"]["contrast_checks"]
        if c["label"].startswith("DiD del registro")
    }
    assert register, "the register DiD contrast disappeared from the record"
    assert all(c["ok"] for c in register.values()), register
    assert results["generalitat-2025-rent-balance"]["verdict"] == "SUPPORTED"

    # The claims read off the register forward to 2026, and the wire piece that
    # the seasonal-let argument descends from. Each verdict is pinned with the
    # component that decides it, so a data vintage that flips one fails here and
    # names the record rather than quietly changing the mix.
    assert results["elliberal-contratos-36-2026"]["verdict"] == "SUPPORTED"
    assert results["elliberal-contratos-36-2026"]["checks_passed"] == "5/5"
    assert results["efe-precios-contratos-1t2025"]["verdict"] == "SUPPORTED"
    assert results["efe-precios-contratos-1t2025"]["checks_passed"] == "2/2"

    repunte = results["elliberal-repunte-1t2026"]
    assert repunte["verdict"] == "PARTIAL"
    # Exactly one component fails, and it is the superlative: the quarter the
    # piece calls the second-worst since 2011 is the best since 2024Q2.
    failed = [c["label"] for c in repunte["checks"] if c["ok"] is False]
    assert failed == ["trimestres desde 2011 por debajo de 1T2026 (la noticia afirma 1)"], failed
    assert [c["pinned"] for c in repunte["checks"] if c["ok"] is False] == [7.0]
    # And the seasonal column, which only this record touches.
    seasonal = [c for c in results["efe-precios-contratos-1t2025"]["contrast_checks"]]
    assert sum(1 for c in seasonal if c["label"].startswith("temporada")) == 3
    assert all(c["ok"] for c in seasonal if c["label"].startswith("temporada"))

    # The whole-article pass: four records from one November 2026 piece. The
    # rent claim's window is pinned by the level in its own next sentence, the
    # tensioned split is half right, the stock levels are undecidable, and the
    # counter-argument's flows reproduce exactly.
    renta = results["xataka-bcn-renta-44"]
    assert renta["verdict"] == "SUPPORTED"
    assert renta["checks_passed"] == "2/2"
    assert all(c["ok"] is True for c in renta["contrast_checks"])

    zones = results["xataka-zones-tensionades"]
    assert zones["verdict"] == "PARTIAL"
    assert [c["label"] for c in zones["checks"] if c["ok"] is False] == [
        "municipios no tensionados %"
    ]
    assert [c["pinned"] for c in zones["checks"] if c["ok"] is False] == [13.8087]

    assert results["xataka-bcn-parque-activo"]["verdict"] == "UNVERIFIABLE"
    assert results["xataka-bcn-parque-activo"]["unverifiable_reason"]
    assert all(c["ok"] is True for c in results["xataka-bcn-parque-activo"]["contrast_checks"])

    saldo = results["xataka-govern-saldo"]
    assert saldo["verdict"] == "SUPPORTED"
    assert saldo["checks_passed"] == "3/3"

    # The April 2026 piece: the register's own headline finding reproduces
    # exactly (first negative seasonal quarter, -1233), the habitual saldo and
    # its tensioned share too, the rent split is two-thirds right with the same
    # "sin tope" shortfall as Xataka's, and two numbers the pinned series
    # cannot give back are named as such rather than graded.
    assert results["economista-temporada-primer-descenso"]["verdict"] == "SUPPORTED"
    assert results["economista-temporada-primer-descenso"]["checks_passed"] == "2/2"
    assert results["economista-saldo-habitual-tensio"]["verdict"] == "SUPPORTED"
    assert results["economista-saldo-habitual-tensio"]["checks_passed"] == "2/2"

    preus = results["economista-preus-27-16-94"]
    assert preus["verdict"] == "PARTIAL"
    assert [c["label"] for c in preus["checks"] if c["ok"] is False] == ["municipios sin tope %"]
    assert [c["pinned"] for c in preus["checks"] if c["ok"] is False] == [12.4496]

    assert results["economista-nivel-884"]["verdict"] == "UNVERIFIABLE"
    assert results["economista-nivel-884"]["unverifiable_reason"]
    assert all(c["ok"] is True for c in results["economista-nivel-884"]["contrast_checks"])

    # The June 2025 one-year piece: the same Generalitat release EFE covered.
    # Barcelona reproduces whole, the tensioned level truncates instead of
    # rounding, the 56% is a scope problem (it is the tensioned subset's
    # growth, not Catalonia's +52,4%), the seasonal shares reproduce, and the
    # closing stock figure is the same undecidable number EFE printed.
    detall = results["elpais-bcn-detall"]
    assert detall["verdict"] == "SUPPORTED"
    assert detall["checks_passed"] == "3/3"

    tensionats = results["elpais-tensionats-140"]
    assert tensionats["verdict"] == "PARTIAL"
    assert [c["label"] for c in tensionats["checks"] if c["ok"] is False] == [
        "nivel 1T2025 redondeado al euro (€/mes)"
    ]
    assert [c["pinned"] for c in tensionats["checks"] if c["ok"] is False] == [867.0]

    temporada = results["elpais-temporada-56"]
    assert temporada["verdict"] == "PARTIAL"
    assert [c["label"] for c in temporada["checks"] if c["ok"] is False] == [
        "Cataluña entera 1T2024→1T2025 %"
    ]
    assert [c["pinned"] for c in temporada["checks"] if c["ok"] is False] == [52.4086]

    assert results["elpais-temporada-cuota"]["verdict"] == "SUPPORTED"
    assert results["elpais-temporada-cuota"]["checks_passed"] == "2/2"
    assert results["elpais-3112-vigents"]["verdict"] == "UNVERIFIABLE"
    assert results["elpais-3112-vigents"]["unverifiable_reason"]

    # The March 2026 retrospective: the 28,1% exists only as Barcelona 3T2025
    # (the piece's own vintage), the 3% of 2023 reproduces nowhere, and the
    # "casi 1.100 euros" is the audit's first REFUTED - a level carried forward
    # from the previous year's coverage against the vintage the piece declares.
    cuota = results["elpais-cuota-temporada-3-281"]
    assert cuota["verdict"] == "PARTIAL"
    assert cuota["checks_passed"] == "1/4"
    assert [c["pinned"] for c in cuota["checks"] if c["ok"] is True] == [28.0546]
    assert sorted(c["pinned"] for c in cuota["checks"] if c["ok"] is False) == [
        6.5557,
        10.8507,
        13.3698,
    ]

    casi = results["elpais-bcn-casi-1100"]
    assert casi["verdict"] == "REFUTED"
    assert casi["checks_passed"] == "0/1"
    assert casi["checks"][0]["pinned"] == 1153.0

    topes = results["elpais-topes-08"]
    assert topes["verdict"] == "SUPPORTED"
    assert topes["checks_passed"] == "1/1"

    # The Xataka article closes: the Cigna estimate the El Pais "3%" descends
    # from fails both endpoints from the register, the Fedea listings are
    # unprintable but the register answers in its own window, and the surface
    # claim names the column the register lacks.
    cigna = results["xataka-cigna-temporada"]
    assert cigna["verdict"] == "REFUTED"
    assert cigna["checks_passed"] == "0/2"
    assert sorted(c["pinned"] for c in cigna["checks"]) == [13.3698, 25.8752]
    assert all(c["ok"] is True for c in cigna["contrast_checks"])

    assert results["xataka-fedea-anuncios"]["verdict"] == "UNVERIFIABLE"
    assert results["xataka-fedea-anuncios"]["unverifiable_reason"]
    assert all(c["ok"] is True for c in results["xataka-fedea-anuncios"]["contrast_checks"])
    assert results["xataka-superficie-711"]["verdict"] == "UNVERIFIABLE"
    assert results["xataka-superficie-711"]["unverifiable_reason"]

    # The eldiario piece of the same Incasòl release, whole: thirteen records,
    # no PARTIAL. The seasonal fall fails at the printed decimals while the
    # headline passes at its own precision, the 963 is the saldo the EFE wire
    # convention already set, and the interanual frame holds for the
    # tensioned zones and Barcelona but not for the uncapped 11%.
    caiguda = results["eldiario-temporada-caiguda"]
    assert caiguda["verdict"] == "REFUTED"
    assert caiguda["checks_passed"] == "0/2"
    assert sorted(c["pinned"] for c in caiguda["checks"]) == [-40.4784, -32.6895]
    assert all(c["ok"] is True for c in caiguda["context_checks"])

    titol = results["eldiario-temporada-titol"]
    assert titol["verdict"] == "SUPPORTED"
    assert titol["checks_passed"] == "1/1"

    saldo963 = results["eldiario-temporada-saldo-963"]
    assert saldo963["verdict"] == "SUPPORTED"
    assert saldo963["checks_passed"] == "1/1"
    assert all(c["pinned"] == -963 for c in saldo963["checks"])

    assert results["eldiario-tensio-interanual"]["verdict"] == "SUPPORTED"
    assert results["eldiario-bcn-interanual"]["verdict"] == "SUPPORTED"

    sintope = results["eldiario-sin-tope-11"]
    assert sintope["verdict"] == "REFUTED"
    assert sintope["checks_passed"] == "0/1"
    assert sintope["checks"][0]["pinned"] == 5.3491
    assert sorted(c["pinned"] for c in sintope["contrast_checks"]) == [12.4496, 13.8087]

    nivel = results["eldiario-nivel-bcn-1140"]
    assert nivel["verdict"] == "REFUTED"
    assert nivel["checks_passed"] == "0/1"
    assert nivel["checks"][0]["pinned"] == 1140.89

    assert results["eldiario-nivel-cat-877"]["verdict"] == "UNVERIFIABLE"
    assert results["eldiario-contrafactual-89-106"]["verdict"] == "UNVERIFIABLE"
    assert all(c["ok"] is True for c in results["eldiario-contrafactual-89-106"]["contrast_checks"])
    assert results["eldiario-metro-quadrat"]["verdict"] == "UNVERIFIABLE"
    assert results["eldiario-vivendes-2000"]["verdict"] == "UNVERIFIABLE"
    assert all(c["ok"] is True for c in results["eldiario-vivendes-2000"]["contrast_checks"])

    dos_anys = results["eldiario-saldo-dos-anys"]
    assert dos_anys["verdict"] == "REFUTED"
    assert dos_anys["checks_passed"] == "0/1"
    assert dos_anys["checks"][0]["pinned"] == 23503

    # The Público piece of the same presentation: the careful levels
    # reproduce, the 877,81 closes the eldiario truncation, and the sin-tope
    # 11% resolves as the Govern's unsuppressed aggregate (584 -> 648,2),
    # unprintable here, with the published-only series at +13,81%.
    assert results["publico-nivel-cat-877-81"]["verdict"] == "UNVERIFIABLE"
    assert all(c["ok"] is True for c in results["publico-nivel-cat-877-81"]["contrast_checks"])

    bcn = results["publico-bcn-44-11409"]
    assert bcn["verdict"] == "SUPPORTED"
    assert bcn["checks_passed"] == "2/2"
    assert sorted(c["pinned"] for c in bcn["checks"]) == [-4.4086, 1140.9]

    tensio = results["publico-tensio-07-894"]
    assert tensio["verdict"] == "SUPPORTED"
    assert tensio["checks_passed"] == "2/2"
    assert sorted(c["pinned"] for c in tensio["checks"]) == [0.7055, 894.0]

    assert results["publico-sin-tope-584-648"]["verdict"] == "UNVERIFIABLE"
    assert sorted(c["pinned"] for c in results["publico-sin-tope-584-648"]["contrast_checks"]) == [
        13.8087,
        577.17,
        656.87,
    ]

    saldo = results["publico-saldo-23512"]
    assert saldo["verdict"] == "REFUTED"
    assert saldo["checks_passed"] == "0/1"
    assert saldo["checks"][0]["pinned"] == 23503

    assert results["publico-parque-800"]["verdict"] == "UNVERIFIABLE"
    assert all(c["ok"] is True for c in results["publico-parque-800"]["contrast_checks"])

    assert results["publico-saldo-2t-2512"]["verdict"] == "SUPPORTED"
    assert results["publico-saldo-2t-2512"]["checks"][0]["pinned"] == 2512

    semestre = results["publico-temporada-semestre-405"]
    assert semestre["verdict"] == "REFUTED"
    assert semestre["checks_passed"] == "0/1"
    assert semestre["checks"][0]["pinned"] == -36.4422
    assert all(c["ok"] is True for c in semestre["context_checks"])

    tercer = results["publico-temporada-963-tercer"]
    assert tercer["verdict"] == "SUPPORTED"
    assert tercer["checks_passed"] == "2/2"
    assert sorted(c["pinned"] for c in tercer["checks"]) == [-963, 3]

    assert results["publico-expedients"]["verdict"] == "UNVERIFIABLE"
    assert results["publico-esforc-hipoteca"]["verdict"] == "UNVERIFIABLE"
    assert results["publico-compraventa-m2"]["verdict"] == "UNVERIFIABLE"
    assert all(c["ok"] is True for c in results["publico-compraventa-m2"]["contrast_checks"])
    assert results["publico-pisos-venda-18"]["verdict"] == "UNVERIFIABLE"

    # The ABC piece closes the release at five outlets: the Barcelona
    # arithmetic is exact, the superlative under-reaches (2T2020 was -2,452),
    # and the Govern's own interanuals (2,62 / 4,14) close the +11% case.
    saldo88 = results["abc-saldo-88"]
    assert saldo88["verdict"] == "PARTIAL"
    assert saldo88["checks_passed"] == "3/4"
    assert [c["pinned"] for c in saldo88["checks"]] == [7845, 7757, 88, -2452]
    assert [c["ok"] for c in saldo88["checks"]] == [True, True, True, False]

    ters = results["abc-tercers-negatius"]
    assert ters["verdict"] == "SUPPORTED"
    assert ters["checks_passed"] == "3/3"
    assert sorted(c["pinned"] for c in ters["checks"]) == [-244, -58, 2]

    interanual = results["abc-interanual-govern"]
    assert interanual["verdict"] == "UNVERIFIABLE"
    assert sorted(c["pinned"] for c in interanual["contrast_checks"]) == [2.6042, 5.3491]

    # The Europa Press graphs piece: the cause splits and the first
    # geography claims the audit has graded, all from the province mart via
    # dim_territorio; the INE's separate foreclosure statistic is the one
    # refusal, with the CGPJ's falling series pinned beside it.
    causas = results["europapress-causas-1t2026"]
    assert causas["verdict"] == "SUPPORTED"
    assert causas["checks_passed"] == "5/5"
    assert sorted(c["pinned"] for c in causas["checks"]) == [
        -53.9334,
        -18.3347,
        24.2447,
        64.9189,
        2600.0,
    ]

    totales = results["europapress-ccaa-totales"]
    assert totales["verdict"] == "SUPPORTED"
    assert totales["checks_passed"] == "6/6"
    assert sorted(c["pinned"] for c in totales["checks"]) == [
        0,
        22.9963,
        582,
        616,
        741,
        921,
    ]

    lau = results["europapress-ccaa-lau"]
    assert lau["verdict"] == "SUPPORTED"
    assert lau["checks_passed"] == "5/5"
    assert sorted(c["pinned"] for c in lau["checks"]) == [0, 355, 454, 489, 513]

    ine = results["europapress-ine-ejecuciones"]
    assert ine["verdict"] == "UNVERIFIABLE"
    assert all(c["ok"] is True for c in ine["contrast_checks"])

    # The idealista two-year piece: the 261 fails against the register's 271
    # municipios, the Tarragona arithmetic fails against its own levels, and
    # the asking-price claims get contract-rent contrasts per city — four of
    # the nine cities fell in the register while the index said all rose.
    municipis = results["idealista261-municipis"]
    assert municipis["verdict"] == "PARTIAL"
    assert municipis["checks_passed"] == "1/2"
    assert [c["pinned"] for c in municipis["checks"]] == [140, 271]
    assert [c["ok"] for c in municipis["checks"]] == [True, False]

    assert results["idealista-oferta-temporal"]["verdict"] == "UNVERIFIABLE"
    assert sorted(c["pinned"] for c in results["idealista-oferta-temporal"]["contrast_checks"]) == [
        12.8526,
        22.2186,
    ]

    preu = results["idealista-preu-bcn-febrer"]
    assert preu["verdict"] == "UNVERIFIABLE"
    assert sorted(c["pinned"] for c in preu["contrast_checks"]) == [-4.7051, 4.6107]

    tarragona = results["idealista-tarragona-159"]
    assert tarragona["verdict"] == "REFUTED"
    assert tarragona["checks_passed"] == "0/1"
    assert tarragona["checks"][0]["pinned"] == 15.8416
    assert all(c["ok"] is True for c in tarragona["contrast_checks"])

    ciutats = results["idealista-dos-anys-ciutats"]
    assert ciutats["verdict"] == "UNVERIFIABLE"
    assert sorted(c["pinned"] for c in ciutats["contrast_checks"]) == [
        -6.2908,
        -4.7051,
        2.2169,
        11.4478,
    ]
    assert all(c["ok"] is True for c in ciutats["contrast_checks"])

    assert results["idealista-esforc"]["verdict"] == "UNVERIFIABLE"
    assert results["idealista-demanda"]["verdict"] == "UNVERIFIABLE"

    # The Moncloa piece reports the 2T2026 quarter the mart does not have:
    # every level awaits make fetch, but the piece is consistent with every
    # pinned base — and both its shares truncate, the "866" mode again.
    assert results["moncloa-lanzaments-2t2026"]["verdict"] == "UNVERIFIABLE"
    assert all(c["ok"] is True for c in results["moncloa-lanzaments-2t2026"]["contrast_checks"])
    assert sorted(c["pinned"] for c in results["moncloa-lanzaments-2t2026"]["contrast_checks"]) == [
        4005,
        6960,
    ]

    composicio = results["moncloa-composicio-2t2026"]
    assert composicio["verdict"] == "PARTIAL"
    assert composicio["checks_passed"] == "1/3"
    assert [c["pinned"] for c in composicio["checks"]] == [4474, 50.1565, 24.7877]
    assert [c["ok"] for c in composicio["checks"]] == [True, False, False]

    interanuals = results["moncloa-interanuals-2t2026"]
    assert interanuals["verdict"] == "UNVERIFIABLE"
    assert sorted(c["pinned"] for c in interanuals["contrast_checks"]) == [1217, 5299]

    caa = results["moncloa-caa-2t2026"]
    assert caa["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in caa["contrast_checks"]] == [921]

    ejecucions = results["moncloa-ejecucions-2t2026"]
    assert ejecucions["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in ejecucions["contrast_checks"]] == [9640]

    # The "zona record" piece audits the release's volume story: the counts
    # reproduce exactly, the saldo and the interanual round to the print — and
    # the −16%/10% pair fails under the sentence's own scope, decoding to the
    # second wave only in the contrasts.
    volum = results["moncloa-record-volum-cat"]
    assert volum["verdict"] == "SUPPORTED"
    assert volum["checks_passed"] == "5/5"
    assert [c["pinned"] for c in volum["checks"]] == [26449, 29311, -2862, -9.7643, -9.7643]

    descomposicio = results["moncloa-record-descomposicio"]
    assert descomposicio["verdict"] == "PARTIAL"
    assert descomposicio["checks_passed"] == "2/4"
    assert [c["ok"] for c in descomposicio["checks"]] == [True, True, False, False]
    assert [c["pinned"] for c in descomposicio["checks"]] == [
        -9.3139,
        -1.1716,
        -12.6626,
        63.734,
    ]
    assert sorted(c["pinned"] for c in descomposicio["contrast_checks"]) == [
        -15.8636,
        -15.6853,
        9.1895,
    ]

    saldo = results["publico-saldo-2t-2512"]
    assert saldo["verdict"] == "SUPPORTED"
    # The Moncloa piece repeats the same 2.512 — one claim, one record — but
    # the sentence it sits in adds the interanual the saldo record never had.

    interanual = results["moncloa-record-bcn-interanual"]
    assert interanual["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in interanual["checks"]] == [7411, 7845, 5.8562]

    euros_m2 = results["moncloa-record-euros-m2"]
    assert euros_m2["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in euros_m2["contrast_checks"]] == [1140.89]

    escala = results["moncloa-record-zmrt-escala"]
    assert escala["verdict"] == "UNVERIFIABLE"
    assert sorted(c["pinned"] for c in escala["contrast_checks"]) == [131, 140, 271]

    assert results["moncloa-record-cbre-btr"]["verdict"] == "UNVERIFIABLE"

    # The El Mundo piece closes the 40,5% case file: the interanual frame with
    # the right number, after eldiario printed the frame with a wrong number
    # and Público the number in a wrong frame.
    temporada = results["elmundo-temporada-interanual"]
    assert temporada["verdict"] == "SUPPORTED"
    assert temporada["checks_passed"] == "4/4"
    assert [c["pinned"] for c in temporada["checks"]] == [
        -40.4784,
        -65.2641,
        -32.6895,
        3,
    ]
    assert [c["pinned"] for c in temporada["contrast_checks"]] == [14.5956]

    euros_m2 = results["elmundo-euros-m2-interanual"]
    assert euros_m2["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in euros_m2["contrast_checks"]] == [0.4708]

    idealista = results["elmundo-idealista-preexistencia"]
    assert idealista["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in idealista["contrast_checks"]] == [12.8526, 22.2186]

    # The seventh outlet prints the same extract one digit further: the published
    # levels and the suppression counts beside it are what the verdict rests on.
    extracte = results["catalunyapress-nivells-extracte"]
    assert extracte["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in extracte["contrast_checks"]] == [
        884.84,
        894.46,
        656.87,
        607,
        21,
    ]

    # The rotation claim carries no number and the flows still decide its sign:
    # entries fell while the stock grew, so the turnover must have fallen.
    rotacio = results["metropoli-rotacio"]
    assert rotacio["verdict"] == "SUPPORTED"
    assert rotacio["checks_passed"] == "3/3"
    assert [c["pinned"] for c in rotacio["checks"]] == [-9.7643, 23503, 2512]

    # The purchase side, decided quarterly: the release's national figures
    # reproduce, the wire truncates Baleares, and the five-quarter streak is
    # three quarters of increments plus two of acceleration.
    nivell = results["ejeprime-tasat-4t2025-nivell"]
    assert nivell["verdict"] == "SUPPORTED"
    assert nivell["checks_passed"] == "6/6"
    assert [c["pinned"] for c in nivell["checks"]] == [
        2230,
        2153.4,
        2101.4,
        13.0774,
        3.5572,
        2230,
    ]

    protegida = results["ejeprime-tasat-4t2025-protegida"]
    assert protegida["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in protegida["checks"]] == [1201.1, 2.7108]

    ccaa = results["ejeprime-tasat-4t2025-ccaa"]
    assert ccaa["verdict"] == "PARTIAL"
    assert [c["ok"] for c in ccaa["checks"]] == [True, True, False, True, True, True, True, True]
    assert [c["pinned"] for c in ccaa["checks"]] == [
        0,
        3902.3,
        3809.9,
        2967.1,
        -0.3418,
        4.5492,
        4.0927,
        4.1409,
    ]

    tipologies = results["ejeprime-tasat-tipologies"]
    assert tipologies["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in tipologies["contrast_checks"]] == [2230]

    ratxa = results["elboletin-tasat-ratxa"]
    assert ratxa["verdict"] == "REFUTED"
    assert [c["pinned"] for c in ratxa["checks"]] == [3]
    assert [c["pinned"] for c in ratxa["contrast_checks"]] == [7.0455, 8.9827]

    # The 2T2026 release: every national figure reproduces, the H1 average does
    # under both constructions, the age split and capital rates are unpinnable,
    # and the appraisal count is the audit's first sample-size claim.
    t2 = results["elindependiente-tasat-2t2026"]
    assert t2["verdict"] == "SUPPORTED"
    assert t2["checks_passed"] == "4/4"
    assert [c["pinned"] for c in t2["checks"]] == [2355, 12.491, 1.6971, 2355]

    ratxa_t2 = results["elindependiente-tasat-2t2026-ratxa"]
    assert ratxa_t2["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in ratxa_t2["checks"]] == [6]

    semestre = results["elindependiente-tasat-2t2026-semestre"]
    assert semestre["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in semestre["checks"]] == [13.1871]

    protegida_t2 = results["expansion-tasat-2t2026-protegida"]
    assert protegida_t2["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in protegida_t2["checks"]] == [1247, 4.9663, 2.0208]

    antiguitat = results["elindependiente-tasat-2t2026-antiguitat"]
    assert antiguitat["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in antiguitat["contrast_checks"]] == [2355, 12.491]

    capitals = results["expansion-tasat-2t2026-capitals"]
    assert capitals["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in capitals["contrast_checks"]] == [
        7.692,
        9.8816,
        9.6991,
        11.9465,
        10.8436,
        12.8029,
        6.7575,
    ]

    assert results["expansion-tasat-2t2026-tasacions"]["verdict"] == "UNVERIFIABLE"

    # The 1T2026 release completes the stat's 2026 arc: the record exists but is
    # dated (2T2026 supersedes it), and a blog glues the national level to
    # Andalucía.
    deia = results["deia-tasat-1t2026"]
    assert deia["verdict"] == "SUPPORTED"
    assert deia["checks_passed"] == "4/4"
    assert [c["pinned"] for c in deia["checks"]] == [2315.7, 13.8832, 3.843, 2315.7]
    assert [c["pinned"] for c in deia["contrast_checks"]] == [2230]

    assert results["deia-tasat-1t2026-ratxa"]["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in results["deia-tasat-1t2026-ratxa"]["checks"]] == [5]

    antiguitat_1t = results["deia-tasat-1t2026-antiguitat"]
    assert antiguitat_1t["verdict"] == "UNVERIFIABLE"
    assert [c["pinned"] for c in antiguitat_1t["contrast_checks"]] == [2315.7]

    istac = results["istac-canarias-1t2026"]
    assert istac["verdict"] == "SUPPORTED"
    assert istac["checks_passed"] == "4/4"
    assert [c["pinned"] for c in istac["checks"]] == [2233.7, 13.6338, 2315.7, 13.8832]

    ccaa_1t = results["aquimicasa-tasat-1t2026-ccaa"]
    assert ccaa_1t["verdict"] == "PARTIAL"
    assert ccaa_1t["checks_passed"] == "10/11"
    failed_1t = [c for c in ccaa_1t["checks"] if c["ok"] is False]
    assert [c["label"] for c in failed_1t] == ["nivel Andalucía (la afirmación: 2.315,7)"]
    assert [c["pinned"] for c in failed_1t] == [1924.9]

    # The IRAV is the index that *is* the rent-update cap: the surface decides
    # the index itself and, one pass later, the monthly CPI beside it.
    irav_oct = results["idealista-irav-octubre-2026"]
    assert irav_oct["verdict"] == "SUPPORTED"
    assert irav_oct["checks_passed"] == "4/4"
    assert [c["pinned"] for c in irav_oct["checks"]] == [2.57, 2.54, 2.57, 2.2]

    irav_ratxa = results["idealista-irav-ratxa"]
    assert irav_ratxa["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in irav_ratxa["checks"]] == [17]
    assert [c["pinned"] for c in irav_ratxa["context_checks"]] == [1.99, 1.98]

    # The monthly CPI: the parquet held the month all along and the mart threw
    # it away, so three refusals become arithmetic.
    ipc_oct = results["idealista-ipc-octubre-4-9"]
    assert ipc_oct["verdict"] == "SUPPORTED"
    assert ipc_oct["checks_passed"] == "2/2"
    assert [c["pinned"] for c in ipc_oct["checks"]] == [4.8666, 4.9161]
    assert [c["pinned"] for c in ipc_oct["contrast_checks"]] == [-0.0495, 3.314]

    # The sentence's second half, decided in real terms with the monthly index.
    senda = results["economista-senda-continguda"]
    assert senda["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in senda["checks"]] == [1.9514, 4.1068, -2.0704]
    assert [c["pinned"] for c in senda["contrast_checks"]] == [-2.4012, 8.0137, -6.5623, -2.4917]

    inflacio_41 = results["economista-inflacio-41"]
    assert inflacio_41["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in inflacio_41["checks"]] == [4.1068]
    # The basis, not the figure, is what the caveat prints: 4,1 or 5,4.
    assert [c["pinned"] for c in inflacio_41["contrast_checks"]] == [4.5566, 5.4379, 2.4443]

    inflacio_32 = results["eldiario-inflacio-32"]
    assert inflacio_32["verdict"] == "PARTIAL"
    assert inflacio_32["checks_passed"] == "1/2"
    assert [c["pinned"] for c in inflacio_32["checks"]] == [3.1603, 3.0713]
    assert [c["pinned"] for c in inflacio_32["contrast_checks"]] == [4.549, 2.6042]

    # A claim that cannot fail: the IRAV is the minimum of three CPI measures.
    alquigest = results["alquigest-irav-bajo-ipc-2026"]
    assert alquigest["verdict"] == "SUPPORTED"
    assert alquigest["checks_passed"] == "6/6"
    assert [c["pinned"] for c in alquigest["checks"]] == [10, 0, 0.1495, 2.3761, 0.148, 0.9158]

    # A consumer organisation: right in the prose, wrong in its chart.
    ocu_ipc = results["ocu-ipc-octubre-4-9"]
    assert ocu_ipc["verdict"] == "PARTIAL"
    assert ocu_ipc["checks_passed"] == "1/2"
    # One decimal holds, two do not: 4,8666 prints 4,9 and 4,87, never 4,90.
    assert [c["pinned"] for c in ocu_ipc["checks"]] == [4.8666, 4.8666]
    assert [c["ok"] for c in ocu_ipc["checks"]] == [True, False]

    ocu_irav = results["ocu-irav-octubre-2-57"]
    assert ocu_irav["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in ocu_irav["checks"]] == [2.57]

    # The chart: one bar matches its own month, seven are the pair from two
    # months earlier, and April's matches neither.
    grafic = results["ocu-grafico-dos-meses"]
    assert grafic["verdict"] == "REFUTED"
    assert [c["pinned"] for c in grafic["checks"]] == [1, 7]
    assert [c["pinned"] for c in grafic["contrast_checks"]] == [2.57, 2.4]

    # The first euro-level claims: what a household actually pays.
    gibobs = results["gibobs-ejemplo-900-euros"]
    assert gibobs["verdict"] == "SUPPORTED"
    # The money first, then the two rates it multiplies by — the pinned October
    # IRAV and the pinned October CPI — which used to be delegated to "other
    # records or the law" instead of decided here.
    assert gibobs["checks_passed"] == "6/6"
    assert [c["pinned"] for c in gibobs["checks"]] == [44.1, 23.13, 923.13, 18.0, 2.57, 4.8666]
    # Rounded rate, real money: the printed 4,9 gives 44,10, the published gives 43,80.
    assert [c["pinned"] for c in gibobs["contrast_checks"]] == [43.7994]

    # The effort rate: refused on asking prices, measured on the register.
    esforc = results["idealista-esforc"]
    assert esforc["verdict"] == "UNVERIFIABLE"
    assert esforc["missing"] == "asking_index"
    assert [c["pinned"] for c in esforc["contrast_checks"]] == [
        23.1372,
        27.4281,
        31.598,
        25.8621,
        1.0481,
    ]
    assert all(c["ok"] is True for c in esforc["contrast_checks"])

    # The mortgage claim: two legs pinned, the assumptions still missing.
    hipoteca = results["publico-esforc-hipoteca"]
    assert hipoteca["verdict"] == "UNVERIFIABLE"
    assert hipoteca["missing"] == "mortgage_effort"
    assert [c["pinned"] for c in hipoteca["contrast_checks"]] == [49915]

    # The threshold claim: a refusal that protects the source from a bad match.
    llindar = results["lavanguardia-esforc-30"]
    assert llindar["verdict"] == "UNVERIFIABLE"
    assert llindar["missing"] == "survey_microdata"
    assert [c["pinned"] for c in llindar["contrast_checks"]] == [
        2.618,
        0.0,
        97.1599,
        100.0,
        40.6031,
    ]

    # A stability claim, decided by asking what it would require.
    estable = results["publico-esforc-hipoteca-estable"]
    assert estable["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in estable["checks"]] == [11.4646, -3.6437, 1.6973]
    # The term is not cosmetic: 7,40 -> 2,36 (20y) .. 1,08 (30y).
    assert [c["pinned"] for c in estable["contrast_checks"]] == [
        7.4032,
        1.0759,
        2.3647,
        5.6106,
    ]

    # Two effort rates, one city: the denominator is the whole difference.
    fotocasa = results["fotocasa-esforc-50"]
    assert fotocasa["verdict"] == "UNVERIFIABLE"
    assert fotocasa["missing"] == "wage_gross"
    assert [c["pinned"] for c in fotocasa["contrast_checks"]] == [
        46.9072,
        23.2791,
        49.7498,
        24.8908,
        2.0571,
    ]

    calculalo = results["calculalo-datos-septiembre"]
    assert calculalo["verdict"] == "SUPPORTED"
    assert [c["pinned"] for c in calculalo["checks"]] == [4.9161, 2.54]
    assert [c["pinned"] for c in calculalo["contrast_checks"]] == [4.8666, 2.57]


@pytest.mark.skipif(not MARTS.exists(), reason="marts not built (run make build)")
def test_audit_gate_passes_even_when_a_third_party_is_wrong(monkeypatch, tmp_path):
    # A published error must not fail the build; only pinned-data regressions
    # do. Point the artifact at tmp so the test leaves no trace.
    monkeypatch.setattr(audit, "ARTIFACT", tmp_path / "external_claims.json")
    monkeypatch.setattr(audit, "SUMMARY", tmp_path / "summary.json")
    assert audit.main() == 0
    assert (tmp_path / "external_claims.json").exists()


def test_an_artifact_contrast_reads_its_artifact_and_refuses_to_guess(tmp_path, monkeypatch):
    """The contrast protocol has to survive a missing or malformed artifact.

    A contrast that cannot be read is reported with its reason, not treated as a
    pass: an estimate nobody could load is not evidence the source was wrong, and
    it is certainly not evidence it was right.
    """
    payload = {"register_quarterly": {"att_pct": -6.83, "balanced": {"att": -0.0756}}}
    (tmp_path / "zmrt_national.json").write_text(json.dumps(payload))
    monkeypatch.setattr(audit, "ARTIFACT", tmp_path / "external_claims.json")
    monkeypatch.setattr(audit, "SUMMARY", tmp_path / "summary.json")

    def check(path: tuple[str, ...]) -> tuple[float | None, bool, str | None]:
        return audit.ArtifactCheck("probe", "zmrt_national.json", path, -6.83, 0.005).run(None)

    got, ok, error = check(("register_quarterly", "att_pct"))
    assert error is None and ok and got == -6.83

    # A scale converts the artifact's own units into the claim's: the artifact
    # stores -0.0756 as a fraction, the contrast is stated in percentage points.
    scaled = audit.ArtifactCheck(
        "probe",
        "zmrt_national.json",
        ("register_quarterly", "balanced", "att"),
        -7.56,
        0.005,
        scale=100.0,
    )
    got, ok, error = scaled.run(None)
    assert ok and error is None and round(got, 4) == -7.56

    # A value that moved is a regression, and the reason names the path.
    drifted = audit.ArtifactCheck(
        "probe", "zmrt_national.json", ("register_quarterly", "att_pct"), -3.7
    )
    got, ok, error = drifted.run(None)
    assert not ok and error is None and got == -6.83

    # A present artifact that lost the key is drift: False, so the gate fails.
    # An absent artifact was simply never built: None, the n/a it is.
    _, ok, error = check(("register_quarterly", "absent"))
    assert ok is False and "artifact has no register_quarterly.absent" in error
    _, ok, error = audit.ArtifactCheck("probe", "nope.json", ("a",), 1.0).run(None)
    assert ok is None and error.startswith("artifact unavailable")
    (tmp_path / "strings.json").write_text(json.dumps({"a": "text"}))
    _, ok, error = audit.ArtifactCheck("probe", "strings.json", ("a",), 1.0).run(None)
    assert ok is False and error == "a is not a number"
    (tmp_path / "broken.json").write_text("{not json")
    _, ok, error = audit.ArtifactCheck("probe", "broken.json", ("a",), 1.0).run(None)
    assert ok is False and error.startswith("artifact is not JSON")


@pytest.mark.skipif(not MARTS.exists(), reason="marts not built (run make build)")
def test_a_drifted_artifact_key_fails_the_gate(monkeypatch, tmp_path):
    """A renamed key is drift, and drift is a gate failure.

    The contrast cannot be "n/a" here: the artifact exists, so a path that no
    longer resolves means this repo's own estimate moved under a record it is
    printed beside. Treating that as unreadable would let a refactor silently
    detach the contrast from its artifact.
    """
    (tmp_path / "zmrt_national.json").write_text(json.dumps({"register": {}}))
    monkeypatch.setattr(audit, "ARTIFACT", tmp_path / "external_claims.json")
    monkeypatch.setattr(audit, "SUMMARY", tmp_path / "summary.json")
    probe = audit.Record(
        id="probe",
        source="probe",
        url="about:blank",
        quote="probe",
        proposition="probe",
        contrast_checks=(
            audit.ArtifactCheck(
                "ATT", "zmrt_national.json", ("register_quarterly", "att_pct"), -6.83
            ),
        ),
    )
    monkeypatch.setattr(audit, "RECORDS", (probe,))
    assert audit.main() == 1


@pytest.mark.skipif(not MARTS.exists(), reason="marts not built (run make build)")
def test_an_unbuilt_artifact_does_not_fail_the_gate(monkeypatch, tmp_path):
    """No artifact is not a regression: nothing was measured to drift."""
    monkeypatch.setattr(audit, "ARTIFACT", tmp_path / "external_claims.json")
    monkeypatch.setattr(audit, "SUMMARY", tmp_path / "summary.json")
    probe = audit.Record(
        id="probe",
        source="probe",
        url="about:blank",
        quote="probe",
        proposition="probe",
        contrast_checks=(
            audit.ArtifactCheck(
                "ATT", "zmrt_national.json", ("register_quarterly", "att_pct"), -6.83
            ),
        ),
    )
    monkeypatch.setattr(audit, "RECORDS", (probe,))
    assert audit.main() == 0


def test_an_unreadable_required_check_leaves_the_claim_undecided(con):
    """A missing column must not become a REFUTED verdict about an outlet.

    `Check.run` is three-state — matches, mismatches, cannot read — and
    `UNVERIFIABLE` exists for the third. Counting "cannot read" as a failure
    would silently convert a renamed mart column, or an absent `artifacts/`
    file, into "none of this reproduces", and the committed summary would carry
    that verdict to every table in the document.
    """
    record = _record((audit.Check("only check", "select v from no_such_table", 10.0, 0.0),))
    result = audit.evaluate(record, con)
    assert result["verdict"] == "UNVERIFIABLE"
    assert result["unreadable_checks"][0]["label"] == "only check"
    assert "no_such_table" in result["unreadable_checks"][0]["error"]


def test_a_required_check_reading_no_value_is_unreadable_too(con):
    """The distinction is "did the data answer", not "did the query parse"."""
    record = _record((audit.Check("empty", "select v from t where k = 'absent'", 10.0, 0.0),))
    result = audit.evaluate(record, con)
    assert result["verdict"] == "UNVERIFIABLE"
    assert result["unreadable_checks"][0]["error"] == "query returned no value"


def test_one_unreadable_check_undecides_an_otherwise_matching_claim(con):
    """Two readable matches do not outvote a check nobody could evaluate."""
    record = _record(
        (
            audit.Check("a", "select v from t where k = 'a'", 10.0, 0.0),
            audit.Check("b", "select v from t where k = 'b'", 20.0, 0.0),
            audit.Check("c", "select v from t where k = 'c'", 30.0, 0.0),
        )
    )
    result = audit.evaluate(record, con)
    assert result["verdict"] == "UNVERIFIABLE"
    assert [row["label"] for row in result["unreadable_checks"]] == ["c"]


def test_an_artifact_that_lost_its_key_fails_the_gate(tmp_path, monkeypatch):
    """An artifact that answers nothing is a repo regression, not a verdict.

    Unlike an absent file — which is a fresh checkout, and undecided — a file
    that is present and no longer holds the record's path means the audit has
    detached from its own measurement, and must say so loudly.
    """
    monkeypatch.setattr(audit, "ARTIFACT", tmp_path / "external_claims.json")
    (tmp_path / "estimate.json").write_text(json.dumps({"kept": 1.0}))
    record = _record(
        (audit.ArtifactCheck("gone", "estimate.json", ("renamed", "att_pct"), -6.83, 0.005),)
    )
    with pytest.raises(SystemExit) as excinfo:
        # An ArtifactCheck reads a file, not the connection.
        audit.evaluate(record, con=None)
    message = str(excinfo.value)
    assert "no longer finds what it points at" in message
    assert "artifact has no renamed.att_pct" in message


def test_a_readable_required_check_still_produces_a_verdict(con):
    """The guard must not swallow the ordinary case it sits in front of."""
    supported = _record((audit.Check("a", "select v from t where k = 'a'", 10.0, 0.0),))
    assert audit.evaluate(supported, con)["verdict"] == "SUPPORTED"
    refuted = _record((audit.Check("a", "select v from t where k = 'a'", 11.0, 0.0),))
    assert audit.evaluate(refuted, con)["verdict"] == "REFUTED"


@pytest.mark.skipif(
    not MARTS.exists() or not (ROOT / "artifacts" / "external_claims.json").exists(),
    reason="marts or artifact not built (run make build && make audit)",
)
def test_every_record_still_reaches_the_verdict_the_artifact_pins():
    """The corpus is only as good as the re-run that checks it.

    Editing one expected cell in one record is invisible to the summary, which
    is regenerated from the artifact rather than from the marts, and to the
    tests above, which name a handful of records. A whole-corpus comparison is
    the only thing that keeps a verdict from moving quietly: the mix, the
    deciding component and the recorded access mode all have to survive it.
    """
    import duckdb

    pinned = json.loads((ROOT / "artifacts" / "external_claims.json").read_text(encoding="utf-8"))
    con = duckdb.connect(str(MARTS), read_only=True)
    try:
        fresh = {rec.id: audit.evaluate(rec, con) for rec in audit.RECORDS}
    finally:
        con.close()

    def signature(result):
        return (
            result["verdict"],
            result["checks_passed"],
            result["access"],
            tuple(sorted(c["label"] for c in result["checks"] if c["ok"] is False)),
        )

    recorded = {r["id"]: r for r in pinned["records"]}
    assert set(fresh) == set(recorded), "the artifact and the record list disagree on ids"
    drift = {
        record_id: (signature(recorded[record_id]), signature(fresh[record_id]))
        for record_id in recorded
        if signature(recorded[record_id]) != signature(fresh[record_id])
    }
    assert not drift, f"records no longer reach their pinned verdict: {drift}"


@pytest.mark.skipif(
    not MARTS.exists() or not (ROOT / "artifacts" / "external_claims.json").exists(),
    reason="marts or artifact not built (run make build && make audit)",
)
def test_the_summary_measures_the_records_that_exist_now():
    """The prose and quote counts are measurements, so something has to take them.

    Regenerating the summary from the artifact cannot notice a record that
    changed shape without the audit being re-run — a declared input dropped, a
    check removed — which is how a stale count would outlive the change that
    made it stale. These two measures are recomputed here from the records.
    """
    import duckdb

    summary = json.loads(
        (ROOT / "data" / "external_claims_summary.json").read_text(encoding="utf-8")
    )
    con = duckdb.connect(str(MARTS), read_only=True)
    try:
        fresh = [audit.evaluate(record, con) for record in audit.RECORDS]
    finally:
        con.close()

    assert audit.prose_coverage(fresh) == summary["prose"]
    assert audit.quoted_coverage(fresh) == summary["quoted"]
