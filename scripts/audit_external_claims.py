"""Audit third-party housing claims against the pinned marts.

`audit_claims.py` checks *our* documents against *our* data. This script
turns the same machinery outward: a claim published elsewhere is quoted
verbatim, restated as a testable proposition, and recomputed from pinned
data. The output is a verdict per claim and the checks behind it.

Verdicts:

- `SUPPORTED`  — every component reproduces from the pinned data
- `PARTIAL`    — some components reproduce, at least one does not
- `REFUTED`    — no component reproduces; the pinned value differs
- `UNVERIFIABLE` — the claim needs data this repo has not pinned yet; the
  reason names the missing input

Two rules make this a service rather than an opinion column:

1. **A third party being wrong never breaks the build.** A `REFUTED` claim
   exits 0. Only a pinned-data regression does — a record's `checks` are
   facts about the marts, and if one stops holding the gate fails.
2. **A claim is never upgraded.** The verdict covers what the claim says,
   not what it implies: reproducing "24.540 lanzamientos" says nothing
   about whether evictions are high, only that the number is right.
   Causal or evaluative phrasing is reproduced in `proposition` and left
   untested unless a check actually addresses it.

A record may also carry `contrast_checks`: pinned measurements that the
source does *not* assert, but that a reader needs next to it — the paid-rent
series behind a portal's asking-price headline, the real growth behind a
nominal one. They never change a verdict; they are this repo's own
statements, so a mismatch is a regression like any other.

To add a claim: copy a record, quote the sentence verbatim, keep the URL
and the access date, write the proposition in the source's own terms, and
give one check per number the sentence asserts. A check whose tolerance
you cannot justify is a claim you have not yet made testable.

Run: make audit (also `uv run python scripts/audit_external_claims.py`).
"""

from __future__ import annotations

import difflib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import duckdb  # noqa: E402

from spanish_housing.data_paths import PROCESSED  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "artifacts" / "external_claims.json"
# The artifact is git-ignored and rebuilt from the marts, so the tests that
# hold the docs to the audit skip on a clean checkout. This summary is small,
# deterministic and committed for exactly that reason: the doc's per-piece
# table, ledger and verdict counts can be checked anywhere, and a machine
# with the marts regenerates both in one run.
SUMMARY = ROOT / "data" / "external_claims_summary.json"
ACCESSED = "2026-11-29"

LANZ = "desahucios_provincia"
ZMRT = (PROCESSED / "zmrt_municipios.parquet").as_posix()

# SERPAVI contract rents (EUR/m2, mean) and the national CPI, as the repo
# already reads them (explorations/serpavi_analysis.py, ipva_rent_index.py).
RENT = "serpavi_provincial"
CONTRACT_RENT = "ALQM2_LV_M_VC"
MEDIAN_RENT = (
    "select median(valor) from " + RENT + " where anyo={year} and medida='" + CONTRACT_RENT + "'"
)
CPI = "select ipc from ipc_anual where territorio='Nacional' and anyo={year}"


def _nominal(y0: int, y1: int) -> str:
    return (
        f"select 100.0 * ({MEDIAN_RENT.format(year=y1)}) / ({MEDIAN_RENT.format(year=y0)}) - 100.0"
    )


def _real(y0: int, y1: int) -> str:
    return (
        f"select 100.0 * (({MEDIAN_RENT.format(year=y1)}) / ({MEDIAN_RENT.format(year=y0)}))"
        f" / (({CPI.format(year=y1)}) / ({CPI.format(year=y0)})) - 100.0"
    )


# The Incasòl deposit register: quarterly mean contractual rent and contract
# counts per Catalan municipality (scripts/fetch_catalonia_rent_control.py).
CAT = (PROCESSED / "catalonia_rent_control.parquet").as_posix()
# Scopes reused by several records; named so the SQL helpers stay one-liners.
BCN = "codi = '08019'"
WAVE1 = "wave = 1"
TENSIONED = "wave in (1, 2)"
REST_AFFECTED = "wave in (1, 2) and codi <> '08019'"
WAVE2 = "wave = 2"
# Contract-weighted mean rent for a set of municipios in one quarter.
_CAT_W = (
    "(select sum(lloguer_eur * contractes) / sum(contractes) from '" + CAT + "' "
    "where {where} and quarter_label='{q}' and lloguer_eur is not null and contractes > 0)"
)


def _cat_rent(where: str, q0: str, q1: str) -> str:
    return (
        f"select 100.0 * {_CAT_W.format(where=where, q=q1)}"
        f" / {_CAT_W.format(where=where, q=q0)} - 100.0"
    )


def _cat_real(where: str, q0: str, q1: str, a0: int, m0: int, a1: int, m1: int) -> str:
    """The rent change deflated by the Catalan CPI over the same window.

    Real change is a quotient of two ratios, never a subtraction of two
    percentages: (1+r)/(1+cpi) - 1. Subtracting would report -2,16% where the
    deflated series says -2,07%.
    """
    rents = f"({_CAT_W.format(where=where, q=q1)}) / ({_CAT_W.format(where=where, q=q0)})"
    prices = f"({_ipc_idx('Cataluña', a1, m1)}) / ({_ipc_idx('Cataluña', a0, m0)})"
    return f"select 100.0 * ({rents}) / ({prices}) - 100.0"


def _cat_level(where: str, q: str, digits: int = 0) -> str:
    """Contract-weighted mean rent in one quarter, rounded as the claim prints it."""
    return (
        f"(select round(sum(lloguer_eur * contractes) / sum(contractes), {digits}) "
        f"from '{CAT}' where {where} and quarter_label='{q}' "
        "and lloguer_eur is not null and contractes > 0)"
    )


def _cat_contracts(q: str) -> str:
    return f"(select sum(contractes) from '{CAT}' where quarter_label='{q}')"


def _cat_muni_contracts(where: str, q: str) -> str:
    return f"(select sum(contractes) from '{CAT}' where {where} and quarter_label='{q}')"


def _cat_temporada(q: str) -> str:
    return f"(select sum(temporada_contractes) from '{CAT}' where quarter_label='{q}')"


def _cat_temporada_share(q: str) -> str:
    """Seasonal deposits as a share of all contracts signed that quarter."""
    return f"select 100.0 * {_cat_temporada(q)} / ({_cat_contracts(q)} + {_cat_temporada(q)})"


def _cat_temporada_share_scope(where: str, period: str) -> str:
    """Seasonal share of all contracts signed, for a scope and a period filter.

    `period` is a raw SQL condition on the same table (e.g. `anyo=2023` or
    `quarter_label='2025Q3'`), so a record can quote an annual or a quarterly
    share without a second helper family.
    """
    t = f"(select sum(temporada_contractes) from '{CAT}' where {where} and {period})"
    h = f"(select sum(contractes) from '{CAT}' where {where} and {period})"
    return f"select 100.0 * {t} / ({h} + {t})"


def _cat_prov_contracts(prov: str, q: str) -> str:
    return f"(select sum(contractes) from '{CAT}' where provincia='{prov}' and quarter_label='{q}')"


def _cat_seasonal(q: str) -> str:
    return f"(select sum(temporada_contractes) from '{CAT}' where quarter_label='{q}')"


def _cat_year(year: int, column: str = "contractes") -> str:
    return f"(select sum({column}) from '{CAT}' where anyo={year})"


def _cat_contracts_change(q0: str, q1: str) -> str:
    return f"select 100.0 * {_cat_contracts(q1)} / {_cat_contracts(q0)} - 100.0"


# Lanzamientos summed to a CCAA: the mart is provincial, dim_territorio holds
# the provincia -> ccaa map (e.g. 'Cataluña', 'Comunitat Valenciana',
# 'Andalucía', 'Madrid, Comunidad de').
def _lanz_ccaa(column: str, ccaa: str, anyo: int, trimestre: int) -> str:
    return (
        f"(select sum(l.{column}) from {LANZ} l "
        f"join dim_territorio d on d.provincia = l.provincia "
        f"where d.ccaa = '{ccaa}' and l.anyo = {anyo} and l.trimestre = {trimestre})"
    )


def _lanz_national(column: str, anyo: int, trimestre: int) -> str:
    return f"(select sum({column}) from {LANZ} where anyo = {anyo} and trimestre = {trimestre})"


# Quarterly MIVAU bank valuations (scripts/build_marts.py: quarterly_valor).
TASADO = "valor_tasado_trimestral"


def _tasa(key: str, anyo: int, trimestre: int, regimen: str = "Libre") -> str:
    return (
        f"(select eur_m2 from {TASADO} where terr_key='{key}' and anyo={anyo}"
        f" and trimestre={trimestre} and regimen='{regimen}')"
    )


def _tasa_pct(key: str, a0: int, t0: int, a1: int, t1: int, regimen: str = "Libre") -> str:
    """The change as a bare expression, for use inside a larger SELECT."""
    return f"100.0 * {_tasa(key, a1, t1, regimen)} / {_tasa(key, a0, t0, regimen)} - 100.0"


def _tasa_ratio(key: str, a0: int, t0: int, a1: int, t1: int, regimen: str = "Libre") -> str:
    return f"select {_tasa_pct(key, a0, t0, a1, t1, regimen)}"


# The statutory rent-update reference (INE table 72975), monthly and national.
IRAV = (Path("data/raw/parquet") / "irav.parquet").as_posix()


def _irav(anyo: int, mes: int) -> str:
    return f"(select irav_pct from '{IRAV}' where anyo={anyo} and mes={mes})"


# Monthly CPI index levels (INE IPC), national and by CCAA, 2002 -> 2026-10.
# build_marts.py collapses this parquet into annual means for `ipc_anual`; the
# month survives only here, which is what a point-to-point rate needs.
IPC_MONTHLY = (Path("data/raw/parquet") / "ipc_ccaa.parquet").as_posix()


def _ipc_idx(territorio: str, anyo: int, mes: int) -> str:
    return (
        f"(select ipc from '{IPC_MONTHLY}' where territorio='{territorio}'"
        f" and anyo={anyo} and mes={mes})"
    )


def _ipc_rate(territorio: str, anyo: int, mes: int) -> str:
    """One month's annual variation, as a bare expression."""
    now, before = _ipc_idx(territorio, anyo, mes), _ipc_idx(territorio, anyo - 1, mes)
    return f"100.0 * {now} / {before} - 100.0"


def _ipc_change(territorio: str, a0: int, m0: int, a1: int, m1: int) -> str:
    """Accumulated change between two months, as a bare expression."""
    return f"100.0 * {_ipc_idx(territorio, a1, m1)} / {_ipc_idx(territorio, a0, m0)} - 100.0"


def _ipc_month_sql(territorio: str, anyo: int, mes: int) -> str:
    return f"select {_ipc_rate(territorio, anyo, mes)}"


def _ipc_change_sql(territorio: str, a0: int, m0: int, a1: int, m1: int) -> str:
    return f"select {_ipc_change(territorio, a0, m0, a1, m1)}"


def _ipc_quarter_mean(territorio: str, anyo: int, trimestre: int) -> str:
    """A quarter's mean index level, as a bare expression."""
    first = 3 * trimestre - 2
    months = [f"({_ipc_idx(territorio, anyo, m)})" for m in range(first, first + 3)]
    return f"(({months[0]} + {months[1]} + {months[2]}) / 3.0)"


def _ipc_quarter_mean_sql(territorio: str, anyo: int, trimestre: int) -> str:
    """Mean annual variation over a quarter's three months."""
    first = 3 * trimestre - 2
    total = " + ".join(f"({_ipc_rate(territorio, anyo, m)})" for m in range(first, first + 3))
    return f"select ({total}) / 3.0"


def _ipc_quarter_change_sql(territorio: str, a0: int, t0: int, a1: int, t1: int) -> str:
    """Accumulated change between two quarter means."""
    return (
        f"select 100.0 * {_ipc_quarter_mean(territorio, a1, t1)}"
        f" / {_ipc_quarter_mean(territorio, a0, t0)} - 100.0"
    )


def _irav_vs_ipc(anyo: int = 2026) -> str:
    """The IRAV against that month's annual CPI, national, month by month."""
    return (
        "select i.mes as mes, i.irav_pct as irav_pct,"
        " 100.0 * a.ipc / b.ipc - 100.0 as ipc_pct"
        f" from '{IRAV}' i"
        f" join '{IPC_MONTHLY}' a on a.territorio='Nacional'"
        " and a.anyo=i.anyo and a.mes=i.mes"
        f" join '{IPC_MONTHLY}' b on b.territorio='Nacional'"
        " and b.anyo=i.anyo-1 and b.mes=i.mes"
        f" where i.anyo={anyo}"
    )


# OCU's bar chart of the two indices, February to October 2026, read off the
# page's own text alternative: each bar is given as (year, month, IRAV, IPC).
# The chart carries no table, so these are the source's numbers as printed.
OCU_CHART = (
    (2026, 2, 2.32, 2.90),
    (2026, 3, 2.14, 2.30),
    (2026, 4, 2.00, 2.00),
    (2026, 5, 2.47, 3.40),
    (2026, 6, 2.40, 3.20),
    (2026, 7, 2.48, 3.20),
    (2026, 8, 2.44, 3.20),
    (2026, 9, 2.49, 3.60),
    (2026, 10, 2.57, 4.90),
)


# Net household income by municipality (INE Atlas de distribución de renta de
# los hogares), the denominator of every effort ratio in the press. Pinned to
# 2024, which is the awkward part: the rents it divides are 2026.
RENTA_HOGAR = (Path("data/raw/parquet") / "adrh_renta_municipal.parquet").as_posix()


def _esforc_lloguer_sql(
    where: str, q: str, anyo_renta: int = 2024, indicador: str = "neta_hogar"
) -> str:
    """Contract-weighted rent effort: a year of contract rent over income.

    The denominator is the argument, and it is the whole dispute: the portals
    divide by one earner's gross pay (`bruta_persona`), which roughly doubles
    the ratio against a household's net income (`neta_hogar`). Weighted by
    contracts, so it answers "what does a new tenant in this set of municipios
    pay" rather than "what does the mean municipio pay".
    """
    return (
        "select 100.0 * sum(x.contractes * (x.lloguer_eur * 12.0 / r.renta_eur))"
        " / sum(x.contractes)"
        f" from '{CAT}' x join '{RENTA_HOGAR}' r on r.codigo = x.codi"
        f" and r.indicador = '{indicador}' and r.anyo = {anyo_renta}"
        f" where x.quarter_label = '{q}' and ({where})"
        " and x.lloguer_eur is not null and x.contractes > 0"
    )


def _esforc_share_sql(
    where: str, q: str, indicador: str = "neta_hogar", thr: float = 0.30, anyo_renta: int = 2024
) -> str:
    """Share of contracts whose rent passes a share of income, contract-weighted."""
    return (
        "select 100.0 * sum(case when x.lloguer_eur * 12.0 / r.renta_eur > "
        f"{thr} then x.contractes else 0 end) / sum(x.contractes)"
        f" from '{CAT}' x join '{RENTA_HOGAR}' r on r.codigo = x.codi"
        f" and r.indicador = '{indicador}' and r.anyo = {anyo_renta}"
        f" where x.quarter_label = '{q}' and ({where})"
        " and x.lloguer_eur is not null and x.contractes > 0"
    )


def _ocu_chart_pairs() -> str:
    """The chart beside the pinned series, as a CTE over both."""
    values = ", ".join(f"({a}, {m}, {i}, {c})" for a, m, i, c in OCU_CHART)
    return (
        f"with chart(anyo, mes, irav, ipc) as (values {values}),"
        " pinned as (select i.anyo as anyo, i.mes as mes, i.irav_pct as irav_pct,"
        " 100.0 * a.ipc / b.ipc - 100.0 as ipc_pct"
        f" from '{IRAV}' i"
        f" join '{IPC_MONTHLY}' a on a.territorio='Nacional'"
        " and a.anyo=i.anyo and a.mes=i.mes"
        f" join '{IPC_MONTHLY}' b on b.territorio='Nacional'"
        " and b.anyo=i.anyo-1 and b.mes=i.mes)"
    )


_NUMBER_TOKEN = re.compile(r"\d[\d.]*(?:,\d+)?")


def quoted_values(text: str) -> frozenset[float]:
    """Every number the source's own characters contain, as absolute values.

    Spanish prose writes 24.540 for a count and 74,6 for a share, so a token is
    read the Spanish way — dots as thousands, comma as the decimal mark — and
    compared as an absolute value, because «descendió un 45,4%» quotes 45,4
    against an assertion of -45,4.
    """
    flat = text.replace("\u2212", "-").replace("\u00a0", "")
    out = set()
    for token in _NUMBER_TOKEN.findall(flat):
        try:
            out.add(abs(float(token.replace(".", "").replace(",", "."))))
        except ValueError:
            continue
    return frozenset(out)


def _printed_number(check: Check, record_id: str) -> float:
    """The value as the page printed it, or a refusal.

    Spanish tables separate decimals with a comma and write 2,40 rather than
    2.4; the audit reads what is on the page, so the string is the source and
    the float is derived from it rather than the other way round.
    """
    text = check.printed.strip().replace("\u00a0", "")
    if not text:
        raise SystemExit(
            f"{record_id} / {check.label}: a `direct` record must carry the page's own "
            "characters in `printed`"
        )
    try:
        value = float(text.replace("%", "").replace(".", "").replace(",", "."))
    except ValueError as exc:
        raise SystemExit(
            f"{record_id} / {check.label}: printed {check.printed!r} is not a number"
        ) from exc
    if abs(value - check.expected) > 1e-12:
        raise SystemExit(
            f"{record_id} / {check.label}: printed {check.printed!r} is {value}, "
            f"but the check asserts {check.expected} — the page and the assertion disagree"
        )
    return value


@dataclass(frozen=True)
class Check:
    """One numeric assertion inside a claim, recomputed from pinned data."""

    label: str
    sql: str
    expected: float
    tol: float = 0.0
    # The page's own characters, when the value was read off a page rather than
    # taken from the series being audited. A `direct` record has to carry it for
    # every required check, because otherwise `expected` is indistinguishable
    # from the pinned value retyped — which would make the check circular.
    printed: str = ""

    def run(self, con: duckdb.DuckDBPyConnection) -> tuple[float | None, bool | None, str | None]:
        """Return (pinned value, match, why it is unavailable).

        The middle value is three-state: `True` matches, `False` is a mismatch,
        `None` means the check could not be evaluated. Missing data is not
        evidence that a claim is wrong, so an unreadable source is `None` - the
        same distinction the verdict's `UNVERIFIABLE` makes.
        """
        try:
            row = con.execute(self.sql).fetchone()
        except Exception as exc:  # unreadable source (e.g. register not fetched)
            return None, None, str(exc).splitlines()[0]
        got = None if row is None or row[0] is None else float(row[0])
        if got is None:
            return None, None, "query returned no value"
        return got, abs(got - self.expected) <= self.tol, None


@dataclass(frozen=True)
class Series:
    """One pinned source, and the shape of proposition it can settle.

    The protocol's claim is that a housing claim is usually arithmetic on a
    series this repo already pins. That is only useful to a stranger if they can
    see *which* series decides *what*, before they bring a claim: a level, a
    change, a per-day rate, a comparison between places, and which of those a
    given series refuses. `caveat` is the limit that applies to every claim
    resting on it, so a record does not have to rediscover it.
    """

    name: str
    settles: str
    cannot: str
    source: str


SOURCES: dict[str, Series] = {
    "desahucios": Series(
        name="desahucios",
        settles=(
            "levels, shares and like-period changes of CGPJ lanzamientos by province "
            "and period, and aggregations to CCAA via dim_territorio (totals, cause "
            "splits and rankings)"
        ),
        cannot=(
            "housing-tenure composition (a lanzamiento counts every kind of "
            "property), court activity days as a denominator, why they rose, or the "
            "INE's separate statistic of foreclosure proceedings started"
        ),
        source="marts.duckdb:desahucios_provincia",
    ),
    "serpavi": Series(
        name="serpavi",
        settles=(
            "mean contractual rent per m2 for provincial aggregates, nominal and "
            "after IPC, as levels and as rates of change"
        ),
        cannot=(
            "asking prices, tenancy stock in force, or a municipality below the "
            "provincial aggregate"
        ),
        source="marts.duckdb:serpavi_provincial (ALQM2_LV_M_VC)",
    ),
    "ipc": Series(
        name="ipc",
        settles=(
            "annual CPI, national and per CCAA: deflating a nominal series, and "
            "inflation between calendar years"
        ),
        cannot=(
            "a rate inside a year (the mart keeps only annual means — `ipc_mensual` "
            "keeps the month), and any sub-CCAA deflator"
        ),
        source="marts.duckdb:ipc_anual (all territories)",
    ),
    "ipc_mensual": Series(
        name="ipc_mensual",
        settles=(
            "monthly CPI index levels for the nation and every CCAA, 2002 -> 2026-10: "
            "one month's annual rate, the accumulated change between two months, and "
            "a quarter's mean rate"
        ),
        cannot=(
            "core inflation or the adjusted mean the IRAV is built from (the index "
            "pins the general one), anything below CCAA level, or a month the INE "
            "has not published"
        ),
        source="data/raw/parquet/ipc_ccaa.parquet (INE IPC, monthly index levels)",
    ),
    "renta_hogar": Series(
        name="renta_hogar",
        settles=(
            "net household income and gross personal income by municipality, "
            "2015 -> 2024 (INE ADRH): either denominator of a rent-effort ratio, "
            "and municipal income gaps"
        ),
        cannot=(
            "income for 2025 or 2026 (the atlas lags the register by two years), "
            "household counts per municipality, or anything about wealth"
        ),
        source="data/raw/parquet/adrh_renta_municipal.parquet (INE ADRH)",
    ),
    "incasol": Series(
        name="incasol",
        settles=(
            "counts of new deposits and contract-weighted mean rent per Catalan "
            "municipality and quarter, as levels, rates and place comparisons"
        ),
        cannot=(
            "the stock of tenancies in force (only new contracts are deposited), "
            "or a causal attribution: the counterfactual is the DiD, not this series"
        ),
        source="catalonia_rent_control.parquet (deposit register)",
    ),
    "incasol_saldos": Series(
        name="incasol_saldos",
        settles=(
            "net registry flows of Incasòl deposits — entries and cancellations — "
            "for Barcelona city and Catalonia, by quarter and over cumulative windows"
        ),
        cannot=(
            "a stock of tenancies in force (the workbooks publish flows, never a "
            "level), or linking a deposit filing to the contract behind it"
        ),
        source="artifacts/occupancy_catalonia.json (saldos workbooks)",
    ),
    "zmrt": Series(
        name="zmrt",
        settles="which Catalan municipality was a tourist-rental zone in which quarter",
        cannot=(
            "national totals until the seven BOE resolutions are fetched, and "
            "anything about a municipality outside Cataluña"
        ),
        source="zmrt_municipios.parquet (ZMRT register)",
    ),
    "did": Series(
        name="did",
        settles=(
            "this repo's own counterfactual for the Catalan rent cap: ATT under "
            "three specifications, with its calibration beside it"
        ),
        cannot=(
            "a verdict of causal significance while one CCAA is treated - the rule "
            "returns DIRECTIONAL_ONLY - so it is a contrast, never a claim's verdict"
        ),
        source="artifacts/zmrt_national.json",
    ),
    "tasaciones": Series(
        name="tasaciones",
        settles=(
            "mean bank-valuation euros per m2 by province, CCAA and year (libre and "
            "protegida regimes), as levels and as rates of change - the purchase-side "
            "series the marts pin"
        ),
        cannot=(
            "sale prices as transacted (a valuation is an appraisal, not a deal), "
            "asking prices or listings, mortgage effort (it holds no incomes and no "
            "rates), or a province of Madrid (the pinned tasacion has no P28 rows)"
        ),
        source="marts.duckdb:valor_tasado_anual",
    ),
    "tasado": Series(
        name="tasado",
        settles=(
            "quarterly mean bank-valuation euros per m2 of free and protected "
            "housing by province, CCAA and nationally (MIVAU VDP006_01), as "
            "levels, year-on-year and quarter-on-quarter rates, and series maxima"
        ),
        cannot=(
            "transacted prices, the age split of the free regime or municipal "
            "values (separate VDP006 tables), Madrid as a province (the publisher "
            "emits no P28 rows), or any quarter the Ministry left unpublished"
        ),
        source="marts.duckdb:valor_tasado_trimestral",
    ),
    "irav": Series(
        name="irav",
        settles=(
            "the monthly national IRAV (INE table 72975, Ley 12/2023) — the "
            "statutory ceiling for the annual update of an existing lease — as a "
            "month's rate, series maxima and minima, and consecutive-run counts"
        ),
        cannot=(
            "sub-national values (the index is national only), projections, the "
            "Serpavi reference price it is applied against, or the legal update "
            "cap itself — that is a policy instrument, not data"
        ),
        source="data/raw/parquet/irav.parquet (INE 72975, national monthly)",
    ),
}


# The refusal ledger's vocabulary: one key per missing input a claim can name.
# An UNVERIFIABLE record names exactly one, so the ledger's counts are derived
# from the records (and pinned by test) instead of being prose that can drift.
@dataclass(frozen=True)
class Gap:
    """A missing input, and enough about it for someone else to close it.

    The ledger's job is to be an agenda, and an agenda is only actionable if a
    row says what the thing is, who publishes it and where it lives. Naming the
    gap alone ("the unsuppressed aggregate") tells a reader what the audit
    cannot do without telling them who could fix it.
    """

    label: str
    publisher: str
    where: str


MISSING: dict[str, Gap] = {
    "unsuppressed": Gap(
        "the Govern's unsuppressed aggregate (the registers suppress the rents "
        "of municipios with few contracts)",
        "Generalitat de Catalunya, Departament de Territori (Incasòl)",
        "the unsuppressed totals it publishes beside the quarterly deposit workbook; "
        "the pinned workbook carries only the municipios whose rents it does not suppress",
    ),
    "stock": Gap(
        "a stock of tenancies in force (the pinned workbooks publish flows, never a level)",
        "Incasòl, from the same deposit register",
        "a count of tenancies in force; the release counts contracts signed and ended in a quarter",
    ),
    "listings": Gap(
        "portal listings (what a portal advertises, not what is deposited)",
        "Idealista and Fotocasa, commercially",
        "the advertised stock of rental listings, which no official statistic counts",
    ),
    "asking_index": Gap(
        "a portal asking-price index",
        "Idealista and Fotocasa, commercially",
        "an asking-rent index; the repo pins sale prices and contract rents, never asking rents",
    ),
    "cgpj_dump": Gap(
        "the 2T2026 CGPJ dump (published, awaiting `make fetch`)",
        "Consejo General del Poder Judicial",
        "the quarterly lanzamientos workbook; the fetcher exists "
        "in this repo and needs a networked run",
    ),
    "surface_m2": Gap(
        "the surface of rented floors in square metres",
        "no statistical publisher identified",
        "no series publishes the surface of rented dwellings; the cadastral feeds this repo pins "
        "carry ownership and size, not tenancy",
    ),
    "mortgage_effort": Gap(
        "the surface, term and down payment a purchase-effort ratio assumes (its price, "
        "rate and household income are pinned)",
        "the portals, and the Banco de España for the rate",
        "the three assumptions a purchase-effort ratio needs; the repo pins the price, the rate "
        "and the income but not the mortgage a buyer is assumed to take",
    ),
    "counterfactual": Gap(
        "the Govern's counterfactual model",
        "Generalitat de Catalunya",
        "the counterfactual it argues from; the released "
        "balance publishes the result, not the model",
    ),
    "enforcement": Gap(
        "the enforcement statistics (files, inspections, staff)",
        "Generalitat de Catalunya, Agència de l'Habitatge",
        "the inspection and file counts behind the enforcement claims; no series is published",
    ),
    "zmrt_listado": Gap(
        "the ZMRT declaration's own listado (the 302 municipios the register does not flag)",
        "Ministerio de Vivienda y Agenda Urbana",
        "the listado attached to each ZMRT resolution, which "
        "is wider than the register this repo builds",
    ),
    "cbre_btr": Gap(
        "CBRE's built-to-rent capital series",
        "CBRE, commercially",
        "a broker's built-to-rent investment series; not a public statistic",
    ),
    "vdp006_split": Gap(
        "the VDP006 age split of the free regime",
        "Ministerio de Vivienda y Agenda Urbana (VDP006)",
        "the age breakdown of the appraisal table; this repo pins the totals only",
    ),
    "vdp006_municipal": Gap(
        "VDP006 municipal (capital-level) values",
        "Ministerio de Vivienda y Agenda Urbana (VDP006)",
        "the capital-level rows of the same table; the repo pins the provincial and CCAA levels",
    ),
    "wage_gross": Gap(
        "the EAES gross salary per worker that the portals' effort rates divide by "
        "(the ADRH per-person income is pinned, the wage survey is not)",
        "INE, Encuesta Anual de Estructura Salarial",
        "gross salary per worker; the ADRH household income is pinned, the wage survey is not",
    ),
    "survey_microdata": Gap(
        "the survey microdata behind a sample of respondents (the register counts "
        "contracts, not people, and only new ones)",
        "the publisher of the survey in question",
        "respondent-level microdata; the pinned register counts "
        "contracts, not people, and only new ones",
    ),
    "appraisals": Gap(
        "the appraisal counts behind each tasado quarter",
        "the tasadoras, via the Ministerio de Vivienda series",
        "how many appraisals each quarter's average rests "
        "on; the series publishes the average alone",
    ),
    "zmrt_national": Gap(
        "the national ZMRT totals (the seven BOE resolutions, awaiting `make fetch`)",
        "Boletín Oficial del Estado, on the Ministry's proposal",
        "the seven national resolutions; the fetcher exists in this repo and needs a networked run",
    ),
    "aeat_microdata": Gap(
        "the AEAT microdata behind the Banco de España's tax series",
        "Agencia Tributaria, via the Banco de España",
        "the tax records the Banco de España "
        "aggregates; it publishes the aggregate, not the microdata",
    ),
    "gov_tx_price": Gap(
        "the Govern's transaction-price series",
        "Generalitat de Catalunya",
        "its own transaction prices, which differ in "
        "method from the appraisal index this repo pins",
    ),
    "ine_ejecuciones": Gap(
        "the INE's statistic of foreclosure proceedings started",
        "INE, Estadística de ejecuciones hipotecarias",
        "the proceedings series, which the CGPJ lanzamientos do not substitute for",
    ),
}


@dataclass(frozen=True)
class ArtifactCheck:
    """A pinned measurement that lives in a JSON artifact rather than a mart.

    The contrast beside a claim is usually a SQL recomputation, because the
    series behind the claim is in the marts. Our own measurement of the same
    policy is not: it is an estimate in `artifacts/`, produced by a script the
    internal audit already pins. Reading it here rather than restating the
    number in Python is the whole point - a contrast that could drift from its
    artifact would be a second, unaudited copy of the estimate.

    Nothing about a contrast depends on this: a contrast is this repo's own
    statement printed beside someone else's, and a mismatch means an artifact
    regressed, not that the source was wrong. A record's *checks* may also use
    it, but only when the claim is about the workbook the artifact pins —
    there the artifact is pinned data like a mart, and an `ok is False` is a
    verdict finding (the claim misquotes the workbook), not a regression.
    """

    label: str
    artifact: str
    path: tuple[str, ...]
    expected: float
    tol: float = 0.0
    scale: float = 1.0
    # Same contract as `Check.printed`: what the page said, if a page is what
    # the number came from.
    printed: str = ""

    def run(self, con: duckdb.DuckDBPyConnection) -> tuple[float | None, bool | None, str | None]:
        """Return (pinned value, match, why it is unavailable).

        Missing and drifted are different failures and are kept apart. An absent
        artifact means it was not built - `None`, the n/a it is, as for a mart
        query on a checkout without `make build`. A *present* artifact that no
        longer has the key, or has stopped holding a number there, is drift: the
        estimate moved, so this is `False` and it fails the gate like any other
        regression. Treating those two the same is how a renamed key goes
        unnoticed while the contrast silently prints "n/a".
        """
        del con  # an artifact is not a query; the signature is the shared protocol
        try:
            node = json.loads((ARTIFACT.parent / self.artifact).read_text(encoding="utf-8"))
        except OSError as exc:
            return None, None, f"artifact unavailable: {exc.strerror or exc}"
        except json.JSONDecodeError as exc:
            return None, False, f"artifact is not JSON: {exc.msg}"
        for key in self.path:
            if not isinstance(node, dict) or key not in node:
                return None, False, f"artifact has no {'.'.join(self.path)}"
            node = node[key]
        if isinstance(node, bool) or not isinstance(node, (int, float)):
            return None, False, f"{'.'.join(self.path)} is not a number"
        got = float(node) * self.scale
        return got, abs(got - self.expected) <= self.tol, None


@dataclass(frozen=True)
class Record:
    id: str
    source: str
    url: str
    quote: str
    proposition: str
    checks: tuple[Check | ArtifactCheck, ...] = ()
    # For claims the pinned data cannot settle: the reason names the missing
    # input, and these checks pin what the repo *can* say about the claim's
    # building blocks. They must hold, or the register/mart has regressed.
    unverifiable: str | None = None
    # The one missing input an UNVERIFIABLE claim names, by key in `MISSING`.
    # Required exactly when the claim is UNVERIFIABLE, so the ledger's counts
    # are data rather than prose.
    missing: str | None = None
    context_checks: tuple[Check, ...] = ()
    # Pinned measurements the source does not assert. Printed beside the
    # claim because a nominal asking-price headline is only readable next to
    # the paid-rent series and the deflator; never part of the verdict.
    contrast_checks: tuple[Check | ArtifactCheck, ...] = ()
    # The pinned series this record rests on, by key in `SOURCES`. Declared so
    # the decidable surface is finite and checkable: a record cannot quietly
    # lean on a series the service has not said it covers, and the coverage
    # report can name who uses what.
    sources: tuple[str, ...] = ()
    caveats: tuple[str, ...] = field(default_factory=tuple)
    # The day the quote was taken. Defaults to the pass's own date; a record
    # mined later carries its own, because "quotes age" is only true if the
    # age is a per-record fact rather than one global constant the docs point
    # at on the reader's behalf.
    accessed: str = ACCESSED
    # The other outlets that printed this same claim, as "Outfit, YYYY-MM-DD".
    # The rule is one claim per record however many outlets carry it, and the
    # rule is only usable if the witnesses have somewhere to go: a reprint
    # belongs here and in the caveats, never in a row of its own. Listing them
    # makes the decision reviewable, and a test refuses a reprint that also
    # owns a record.
    reprints: tuple[str, ...] = ()
    # How the quote was obtained, because "care, not access, decides most
    # verdicts" is a claim about this corpus that cannot be measured while the
    # mode is prose: "direct" is a page read by an automated fetch, "indexed"
    # is text pinned from a search index because the site refused. Empty is
    # unrecorded, which is every record mined before this field; the ratchet is
    # that new ones cannot be.
    access: str = ""
    # Numbers the record applies rather than measures: the threshold its count
    # is taken against, or a legal cap its arithmetic uses. Declared so a
    # restated figure cannot sit undecided by accident — the prose measure
    # subtracts exactly what is named here, and a test requires each one to
    # appear in the restatement.
    inputs: tuple[float, ...] = ()


RECORDS: tuple[Record, ...] = (
    Record(
        id="cgpj-2025-breakdown",
        source="Antena 3 Noticias, 2026-09-24",
        url=(
            "https://www.antena3.com/noticias/economia/casi-45-desahucios-dia-espana-"
            "mayoria-impago-alquiler-estos-son-datos-comunidad-autonoma_"
            "202609246ab583445e0dc70596ab5add.html"
        ),
        quote=(
            "En total, en 2025, se practicaron 24.540 lanzamientos, de los cuales "
            "18.317 (74,6%) fueron por impagos del alquiler, mientras que 4.346 "
            "(17,7%) por impagos hipotecarios y 1.877 por otras causas."
        ),
        proposition=(
            "CGPJ 2025: 24.540 lanzamientos, 18.317 por LAU (74,6%), 4.346 por "
            "ejecución hipotecaria y 1.877 por otras causas."
        ),
        checks=(
            Check(
                "lanzamientos 2025", f"select sum(lanz_total) from {LANZ} where anyo=2025", 24540
            ),
            Check("LAU 2025", f"select sum(lanz_lau) from {LANZ} where anyo=2025", 18317),
            Check(
                "LAU share %",
                f"select 100.0 * sum(lanz_lau) / sum(lanz_total) from {LANZ} where anyo=2025",
                74.6,
                0.05,
            ),
            Check(
                "hipotecarios 2025",
                f"select sum(lanz_hipoteca) from {LANZ} where anyo=2025",
                4346,
            ),
            Check("otros 2025", f"select sum(lanz_otros) from {LANZ} where anyo=2025", 1877),
        ),
        sources=("desahucios",),
        caveats=(
            "Los subtipos suman exactamente 18.317 + 4.346 + 1.877 = 24.540: el "
            "desglose es exhaustivo en esta fuente, y por eso el 74,6% es una "
            "cuota del total y no de una parte.",
        ),
    ),
    Record(
        id="cgpj-2025-per-day",
        source="Electomanía, 2026",
        url=(
            "https://electomania.es/radiografia-de-los-desahucios-en-espana-"
            "67-al-dia-en-2025-y-un-desplome-en-2026-que-no-cuenta-toda-la-historia/"
        ),
        quote="Radiografía de los desahucios en España: 67 al día en 2025",
        proposition="En 2025 se practicaron 67 lanzamientos al día de media.",
        checks=(
            Check(
                "lanzamientos por día natural 2025 (365 d)",
                f"select sum(lanz_total) / 365.0 from {LANZ} where anyo=2025",
                67,
                0.5,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "El denominador es el año natural (365 días), no días hábiles "
            "judiciales: la media es una tasa de calendario, no de actividad "
            "de los juzgados.",
        ),
    ),
    Record(
        id="cgpj-2026q1-per-day",
        source="Antena 3 Noticias, 2026-09-24",
        url=(
            "https://www.antena3.com/noticias/economia/casi-45-desahucios-dia-espana-"
            "mayoria-impago-alquiler-estos-son-datos-comunidad-autonoma_"
            "202609246ab583445e0dc70596ab5add.html"
        ),
        quote=(
            "En España hay casi 45 desahucios diarios. […] en lo que llevamos de "
            "2026 se han efectuado 4.005 lanzamientos, lo que establece una media "
            "de 44,5 cada día. Respecto al año anterior, la cifra ha descendido un "
            "45,4% […]"
        ),
        proposition=(
            "1T2026: 4.005 lanzamientos, 44,5 al día, un 45,4% menos que el mismo periodo de 2025."
        ),
        checks=(
            Check(
                "lanzamientos 2026 (1T)",
                f"select sum(lanz_total) from {LANZ} where anyo=2026",
                4005,
            ),
            Check(
                "media diaria 1T2026 (90 d)",
                f"select sum(lanz_total) / 90.0 from {LANZ} where anyo=2026",
                44.5,
                0.05,
            ),
            Check(
                "variación vs 1T2025 %",
                (
                    f"select 100.0 * (select sum(lanz_total) from {LANZ} where anyo=2026)"
                    f" / (select sum(lanz_total) from {LANZ} where anyo=2025"
                    f" and trimestre=1) - 100.0"
                ),
                -45.4,
                0.15,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "El 44,5 usa 90 días de trimestre y el −45,4% compara 1T contra 1T; "
            "ambos son correctos y no comparables con la tasa anual de 67 al día.",
            "Una caída del 45,4% en lanzamientos no es una caída de desahucios "
            "de vivienda habitual: la serie cuenta actos de desalojo de todo "
            "tipo de inmueble.",
        ),
    ),
    Record(
        id="forbes-2025-headline",
        source="Forbes España, titular 2026",
        url="https://forbes.es/economia/893652/los-desahucios-caen-un-11-en-2025-hasta-los-25-540-segun-cgpj/",
        quote="Los desahucios caen un 11% en 2025, hasta los 25.540, según CGPJ",
        proposition="En 2025 se practicaron 25.540 lanzamientos, un 11% menos que en 2024.",
        checks=(
            Check(
                "lanzamientos 2025 (titular)",
                f"select sum(lanz_total) from {LANZ} where anyo=2025",
                25540,
            ),
            Check(
                "variación 2025 vs 2024 %",
                (
                    f"select 100.0 * (select sum(lanz_total) from {LANZ} where anyo=2025) "
                    f"/ (select sum(lanz_total) from {LANZ} where anyo=2024) - 100.0"
                ),
                -11.0,
                0.15,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "El cuerpo del mismo artículo da 24.540, así que el titular se "
            "contradice con su propia fuente: el error está en el titular, no "
            "en la serie. La variación del −11% sí reproduce.",
        ),
    ),
    Record(
        id="zmrt-national-scale",
        source="Filtrent, 2026 (citando BOE-A-2026-9175)",
        url="https://filtrent.com/blog/las-zonas-tensionadas-de-alquiler-eespana-2026/",
        quote=(
            "La última resolución del MIVAU publicada en el BOE (BOE-A-2026-9175, de "
            "27 de abril de 2026) recoge 310 ámbitos municipales declarados en cuatro "
            "comunidades autónomas. […] 271 municipios están declarados zona "
            "tensionada, lo que representa el 89% del total nacional […]"
        ),
        proposition=(
            "A abril de 2026: 310 ámbitos municipales en 4 CCAA, de los cuales 271 "
            "en Cataluña, que son el 89% del total nacional."
        ),
        missing="zmrt_national",
        unverifiable=(
            "Los totales nacionales (310 y 4 CCAA) requieren las 7 resoluciones del "
            "BOE de 2025–2026: `make fetch` en una máquina con red. El registro "
            "pinned sólo contiene las resoluciones catalanas, así que de esta frase "
            "sólo es verificable la pata catalana."
        ),
        context_checks=(
            Check(
                "municipios catalanes en el registro",
                f"select count(distinct codigo) from '{ZMRT}'",
                271,
            ),
            Check(
                "CCAA cubiertas por el registro",
                f"select count(distinct ccaa) from '{ZMRT}'",
                1,
            ),
        ),
        sources=("zmrt",),
        caveats=(
            "Internamente inconsistente: 271 sobre 310 es 87,4%, no 89%; el 89% "
            "implica un total de 304, la cifra que citan otras fuentes para abril "
            "de 2026. La diferencia entre «ámbitos» y «municipios» puede explicarla, "
            "pero la frase usa ambas como sinónimos.",
            "El registro pinned confirma 271 en Cataluña y nada más: la pata "
            "nacional de esta frase es hoy una promesa del roadmap, no un dato.",
        ),
    ),
    Record(
        id="fotocasa-94pct",
        source="Fotocasa, análisis acumulativo del alquiler (febrero 2025)",
        url=(
            "https://www.fotocasa.es/fotocasa-life/alquiler/"
            "analisis-acumulativo-precio-del-alquiler-en-espana/"
        ),
        quote=(
            "Analizando los incrementos porcentuales acumulados desde 2015, el precio "
            "medio del metro cuadrado de la vivienda en alquiler ha aumentado un 94% en "
            "España (de 6,97 euros/m² al mes en febrero de 2015 a 13,54 euros/m² al mes "
            "en febrero de 2025)."
        ),
        proposition=(
            "El precio medio del alquiler en España subió un 94% entre febrero de 2015 y "
            "febrero de 2025, de 6,97 a 13,54 euros/m² al mes; para un piso de 80 m², de "
            "558 a 1.083 euros al mes."
        ),
        checks=(
            Check("94% sobre 6,97 → 13,54", "select 100.0 * 13.54 / 6.97 - 100.0", 94, 0.5),
            Check("94% sobre 558 → 1.083", "select 100.0 * 1083.0 / 558.0 - 100.0", 94, 0.5),
        ),
        contrast_checks=(
            Check(
                "SERPAVI renta de contrato 2015→2024, nominal %",
                _nominal(2015, 2024),
                41.9844,
                0.05,
            ),
            Check(
                "SERPAVI renta de contrato 2015→2024, real (IPC) %",
                _real(2015, 2024),
                14.999,
                0.05,
            ),
            Check(
                "IPC nacional 2015→2025 %",
                f"select 100.0 * ({CPI.format(year=2025)}) / ({CPI.format(year=2015)}) - 100.0",
                26.7668,
                0.05,
            ),
        ),
        sources=("serpavi", "ipc"),
        caveats=(
            "Correcto como aritmética de su propio índice: 13,54/6,97 y 1.083/558 dan "
            "ambos 94%. Lo que la frase no dice es qué serie mide.",
            "Es precio de oferta de portal (lo que se pide), no renta de contrato "
            "firmado: la serie pinned de rentas de contrato sube 42,0% en 2015–2024, "
            "menos de la mitad del 94%, y su tramo real es +15,0%.",
            "Nominal y a diez años: el IPC nacional sube 26,8% en 2015–2025, así que "
            "una parte del 94% es el nivel general de precios.",
            "La ventana no coincide: el 94% llega a febrero de 2025; SERPAVI termina "
            "en 2024, de ahí que el contraste se corte en 2024 y no en 2025.",
        ),
    ),
    Record(
        id="bde-rentas-2015-2022",
        source="Banco de España, Documento Ocasional 2432 (2024)",
        url="https://www.bde.es/f/webbe/SES/Secciones/Publicaciones/PublicacionesSeriadas/DocumentosOcasionales/24/Fich/do2432.pdf",
        quote=(
            "la recuperación económica iniciada en 2014 coincidió con un notable "
            "crecimiento de las rentas por metro cuadrado del alquiler que alcanzó un "
            "28,5 % en términos acumulados en el territorio fiscal común entre 2015 y "
            "2022 (un 10,8 % en términos reales)."
        ),
        proposition=(
            "Entre 2015 y 2022 la renta del alquiler por metro cuadrado subió un 28,5% "
            "nominal y un 10,8% real en el territorio fiscal común."
        ),
        missing="aeat_microdata",
        unverifiable=(
            "La serie que lo decide son las rentas declaradas en IRPF (AEAT), que este "
            "repo no fija. Se puede contrastar con la serie de rentas de contrato "
            "pinned, no reproducir la suya."
        ),
        contrast_checks=(
            Check(
                "SERPAVI renta de contrato 2015→2022, nominal %",
                _nominal(2015, 2022),
                26.3243,
                0.05,
            ),
            Check(
                "SERPAVI renta de contrato 2015→2022, real (IPC) %",
                _real(2015, 2022),
                8.8677,
                0.05,
            ),
        ),
        sources=("serpavi", "ipc"),
        caveats=(
            "Segunda medida, no independiente por construcción: la serie pinned "
            "(SERPAVI, media provincial de renta de contrato) da +26,3% nominal y "
            "+8,9% real en la misma ventana, a unos 2 puntos del 28,5% y del 10,8%. "
            "No se ha verificado aquí si ambas series comparten fuente primaria.",
            "Este 28,5% es la cifra que hay que poner al lado del 94% de portal: "
            "misma pregunta, dos series distintas, y la de contratos firmados sube "
            "menos de un tercio de lo que sugiere la de oferta.",
        ),
    ),
    Record(
        id="generalitat-2025-rent-balance",
        source=(
            "Ministerio de Vivienda + Generalitat, balance of 2025-03-14, "
            "reported by idealista/news (2025-03-19)"
        ),
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2025/03/19/"
            "836947-dato-mata-relato-la-ley-de-vivienda-en-cataluna-no-impone-bajadas-de-precio-pero"
        ),
        quote=(
            "la declaración de zonas tensionadas en Cataluña ha provocado una rebaja del "
            "3,7% en el precio de los alquileres residenciales en dichas zonas y de un 3,3% "
            "en el conjunto de Cataluña, con especial incidencia en Barcelona, donde los "
            "alquileres han caído un 6,4%"
        ),
        proposition=(
            "Entre 1T2024 y 4T2024 la renta media de los contratos depositados cayó un 3,7% "
            "en las zonas tensionadas, un 3,3% en el conjunto de Cataluña y un 6,4% en "
            "Barcelona."
        ),
        checks=(
            Check(
                "Cataluña 1T2024→4T2024 %",
                _cat_rent("1=1", "2024Q1", "2024Q4"),
                -3.3,
                0.15,
            ),
            Check(
                "zonas tensionadas (oleada 1, 140 municipios) %",
                _cat_rent("wave = 1", "2024Q1", "2024Q4"),
                -3.7,
                0.15,
            ),
            Check(
                "Barcelona ciudad %",
                _cat_rent("codi = '08019'", "2024Q1", "2024Q4"),
                -6.4,
                0.15,
            ),
        ),
        contrast_checks=(
            Check(
                "tendencia previa: 1T2023→1T2024 %",
                _cat_rent("1=1", "2023Q1", "2024Q1"),
                6.8963,
                0.05,
            ),
            Check(
                "4T2024 vs 4T2023, mismo trimestre %",
                _cat_rent("1=1", "2023Q4", "2024Q4"),
                -1.6099,
                0.05,
            ),
            Check(
                "un año después: 1T2024→1T2025 %",
                _cat_rent("1=1", "2024Q1", "2025Q1"),
                -4.7007,
                0.05,
            ),
            Check(
                "contratos 1T2025 vs 1T2024 %",
                _cat_contracts_change("2024Q1", "2025Q1"),
                -19.5602,
                0.05,
            ),
            # This repo's own evaluation of the same policy, read from the
            # artifact rather than retyped: three specifications of the same
            # DiD on the same register the claim cites. They sit beside the
            # claim because a reader deciding whether "ha provocado" holds
            # needs to know what a counterfactual actually gives here - not
            # -3,7%, and not a verdict either.
            ArtifactCheck(
                "DiD del registro, ATT %",
                "zmrt_national.json",
                ("register_quarterly", "att_pct"),
                -6.83,
                0.005,
            ),
            ArtifactCheck(
                "DiD del registro, efectos fijos de comarca %",
                "zmrt_national.json",
                ("register_quarterly", "twfe_comarca", "pct"),
                -5.73,
                0.005,
            ),
            ArtifactCheck(
                "DiD del registro, panel equilibrado %",
                "zmrt_national.json",
                ("register_quarterly", "balanced", "att_pct"),
                -7.56,
                0.005,
            ),
        ),
        sources=("incasol", "did"),
        caveats=(
            "Las tres magnitudes reproducen desde el registro de fianzas de Incasòl, que "
            "es la fuente que ellas mismas citan: −3,22% / −3,66% / −6,38% frente a "
            "−3,3% / −3,7% / −6,4%.",
            "«Ha provocado» es lo que no se puede verificar aquí: la atribución causal "
            "necesita un contrafactual. Lo hay, medido sobre este mismo registro: el DiD "
            "da −6,83% (t −12,87), −5,73% con efectos fijos de comarca y −7,56% en panel "
            "equilibrado, el doble de la cifra que cita la noticia. No la refuta —son "
            "estimandos y ventanas distintos— y el veredicto de este repo sigue siendo "
            "DIRECTIONAL_ONLY: con una sola CCAA tratada la regla se niega a poner precio "
            "a su propia SE (docs/explorations/zmrt_national.md).",
            "La base es 1T2024→4T2024 del mismo año porque el tope entró en vigor el 16 de "
            "marzo de 2024: es defendible, pero arranca de una tendencia de +6,9% "
            "interanual. La caída no es sólo artefacto de la base elegida —4T2024 está "
            "1,6% por debajo de 4T2023—, pero el tamaño es muy distinto según la base.",
            "El registro son contratos nuevos depositados, no el parque en vigor: no mide "
            "qué pasa con quien ya tenía contrato firmado.",
        ),
    ),
    Record(
        id="elliberal-contratos-36-2026",
        source="El Liberal, 2026-10-01 (citing Generalitat / Incasòl, compiled by ON Economía)",
        url=(
            "https://www.elliberal.cat/2026/10/01/"
            "los-contratos-de-alquiler-en-cataluna-caen-un-36-en-cuatro-anos/"
        ),
        quote=(
            "En 2025 se firmaron 108.057 contratos, un 35,6% menos que en 2021 y la cifra "
            "más baja desde 2009."
        ),
        proposition=(
            "Cataluña: 108.057 contratos de alquiler depositados en 2025, un 35,6% menos "
            "que los 167.842 de 2021, y la cifra anual más baja desde 2009."
        ),
        checks=(
            Check("contratos 2025", _cat_year(2025), 108057, 60),
            Check("contratos 2021, el máximo de la serie", _cat_year(2021), 167842, 60),
            Check(
                "caída 2021→2025 %",
                f"select 100.0 * {_cat_year(2025)} / {_cat_year(2021)} - 100.0",
                -35.6,
                0.15,
            ),
            # "casi 60.000": approximate by construction, so the tolerance is in
            # the hundreds rather than the tens.
            Check(
                "contratos perdidos desde 2021",
                f"select {_cat_year(2021)} - {_cat_year(2025)}",
                59785,
                500,
            ),
            # The superlative, at the register's own resolution: no year after
            # 2009 may sit below 2025, or the sentence is describing a different
            # minimum.
            Check(
                "años 2010–2025 por debajo de 2025",
                (
                    f"select count(*) from (select anyo, sum(contractes) c from '{CAT}'"
                    " where anyo between 2010 and 2025 group by 1)"
                    f" where c < {_cat_year(2025)}"
                ),
                0,
            ),
        ),
        contrast_checks=(
            # The article's framing is that the fall accelerates from 2024, when
            # the cap came in. It does — but most of the fall had already
            # happened, which a level comparison shows and the article's window
            # hides.
            Check(
                "caída 2021→2023, antes del tope %",
                f"select 100.0 * {_cat_year(2023)} / {_cat_year(2021)} - 100.0",
                -20.77,
                0.05,
            ),
            Check(
                "contratos 2023 vs 2025",
                f"select {_cat_year(2023)} - {_cat_year(2025)}",
                24931,
                500,
            ),
            ArtifactCheck(
                "DiD del registro, ATT %",
                "zmrt_national.json",
                ("register_quarterly", "att_pct"),
                -6.83,
                0.005,
            ),
        ),
        sources=("incasol", "did"),
        caveats=(
            "Todas las magnitudes reproducen desde el registro de fianzas del Incasòl que "
            "la propia noticia cita: 108.057 y 167.842 exactos, −35,62% frente a −35,6%, y "
            "59.785 contratos perdidos frente a «casi 60.000».",
            "El superlativo anual sí se sostiene: ningún año entre 2010 y 2025 baja de "
            "108.057, así que «la cifra más baja desde 2009» describe bien el mínimo (2009 "
            "fue aún menor, con 97.818).",
            "«La caída se acelera desde 2024» es correcto y a la vez engañoso por la "
            "ventana: entre 2021 y 2023, antes de cualquier tope, el registro ya había "
            "perdido un 20,8% de los contratos. El tope explica el tramo final, no el "
            "descenso.",
            "La atribución causal («la caída se ha acentuado desde 2024, cuando entró en "
            "vigor el límite») no se decide aquí: este repo la evalúa con un contrafactual "
            "sobre el mismo registro, que llega a DIRECTIONAL_ONLY con una sola CCAA "
            "tratada (docs/explorations/zmrt_national.md).",
            "Los depósitos son contratos nuevos, no el parque en vigor: el propio registro "
            "muestra contratos «vigentes» creciendo mientras los nuevos caen, y esta "
            "noticia no recoge esa distinción.",
        ),
    ),
    Record(
        id="elliberal-repunte-1t2026",
        source="El Liberal, 2026-10-01 (citing Generalitat / Incasòl)",
        url=(
            "https://www.elliberal.cat/2026/10/01/"
            "los-contratos-de-alquiler-en-cataluna-caen-un-36-en-cuatro-anos/"
        ),
        quote=(
            "En el primer trimestre de 2026 se registraron 28.079 contratos de alquiler, "
            "331 más que en el mismo periodo de 2025, un aumento del 1,2%."
        ),
        proposition=(
            "En 1T2026 se registraron 28.079 contratos de alquiler en Cataluña, 331 más "
            "que en 1T2025, un aumento del 1,2%."
        ),
        checks=(
            Check("contratos 1T2026", _cat_contracts("2026Q1"), 28079, 60),
            Check(
                "diferencia vs 1T2025",
                f"select {_cat_contracts('2026Q1')} - {_cat_contracts('2025Q1')}",
                331,
                60,
            ),
            Check(
                "variación interanual %",
                _cat_contracts_change("2025Q1", "2026Q1"),
                1.2,
                0.15,
            ),
            # The superlative that follows in the article, and the reason this
            # record exists: the same quarter it calls second-worst is the best
            # one since 2024Q2. Six quarters precede it in the same slide, so the
            # sentence is not merely imprecise - it points the wrong way.
            Check(
                "trimestres desde 2011 por debajo de 1T2026 (la noticia afirma 1)",
                (
                    f"select count(*) from (select quarter_label, sum(contractes) c from '{CAT}'"
                    " where quarter_label between '2011Q1' and '2026Q1' group by 1)"
                    f" where c < {_cat_contracts('2026Q1')}"
                ),
                1,
            ),
        ),
        contrast_checks=(
            # The superlative's mirror image, as a number: how many quarters since
            # 2024Q2 came in *above* 1T2026. Zero, which is what makes 1T2026 the
            # best quarter in seven and the sentence's direction wrong.
            Check(
                "trimestres desde 2024Q2 por encima de 1T2026",
                (
                    f"select count(*) from (select quarter_label, sum(contractes) c from '{CAT}'"
                    " where quarter_label > '2024Q2' and quarter_label <= '2026Q1' group by 1)"
                    f" where c > {_cat_contracts('2026Q1')}"
                ),
                0,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Nivel, diferencia y porcentaje reproducen exactamente: 28.079 frente a 27.748 "
            "es +331 y +1,19%.",
            "El superlativo no. «La segunda peor cifra trimestral desde 2011, solo por "
            "detrás de la del primer trimestre de 2025» es falso en la dirección contraria: "
            "hay siete trimestres por debajo de 28.079 desde 2011 y el de 1T2026 es el mejor "
            "desde 2024Q2. La noticia describe un repunte como si fuera una caída.",
            "El contraste cuenta los trimestres desde 2024Q2 por encima de 1T2026: cero, "
            "que es la forma numérica de decir «el mejor desde 2024Q2».",
        ),
    ),
    Record(
        id="efe-precios-contratos-1t2025",
        source="EFE, 2025-06-17 (citing Incasòl deposits and the Generalitat)",
        url=(
            "https://efe.com/cataluna/2025-06-17/"
            "precio-alquiler-cae-cataluna-se-disparan-contratos-temporada/"
        ),
        quote=(
            "Barcelona (EFE).- El precio medio del alquiler en Cataluña cayó un 4,67 % con "
            "respecto a un año antes en los contratos firmados de enero a marzo de 2025, y "
            "en Barcelona ciudad retrocedió un 8,9 %"
        ),
        proposition=(
            "1T2024→1T2025: la renta media de los contratos nuevos cae un 4,67% en Cataluña "
            "y un 8,9% en la ciudad de Barcelona, según las fianzas del Incasòl."
        ),
        checks=(
            Check(
                "renta Cataluña 1T2024→1T2025 %", _cat_rent("1=1", "2024Q1", "2025Q1"), -4.67, 0.15
            ),
            Check(
                "renta Barcelona ciudad 1T2024→1T2025 %",
                _cat_rent("codi = '08019'", "2024Q1", "2025Q1"),
                -8.9,
                0.15,
            ),
        ),
        contrast_checks=(
            # The same paragraph's contract counts, which is where this agency
            # wire and the regional series part company by tens, not hundreds:
            # both sides of the debate quote the same deposits.
            Check("contratos Cataluña 1T2024", _cat_contracts("2024Q1"), 34503, 60),
            Check("contratos Cataluña 1T2025", _cat_contracts("2025Q1"), 27716, 60),
            Check(
                "contratos Cataluña 1T2024→1T2025 %",
                _cat_contracts_change("2024Q1", "2025Q1"),
                -19.67,
                0.2,
            ),
            Check(
                "contratos provincia de Barcelona 1T2025",
                _cat_prov_contracts("Barcelona", "2025Q1"),
                20259,
                60,
            ),
            Check(
                "contratos provincia de Barcelona 1T2024→1T2025 %",
                (
                    f"select 100.0 * {_cat_prov_contracts('Barcelona', '2025Q1')}"
                    f" / {_cat_prov_contracts('Barcelona', '2024Q1')} - 100.0"
                ),
                -21.59,
                0.2,
            ),
            # The seasonal series has its own column here, which is why this
            # claim is auditable at all rather than merely quotable.
            Check("temporada 1T2024", _cat_seasonal("2024Q1"), 2242, 60),
            Check("temporada 1T2025", _cat_seasonal("2025Q1"), 3417, 60),
            Check(
                "temporada 1T2024→1T2025 %",
                (f"select 100.0 * {_cat_seasonal('2025Q1')} / {_cat_seasonal('2024Q1')} - 100.0"),
                52.0,
                0.5,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Las dos rentas reproducen: −4,70% frente a −4,67% en Cataluña y −8,91% frente a "
            "−8,9% en Barcelona ciudad. La diferencia de 0,03 pp es redondeo de la nota, no "
            "una discrepancia de serie.",
            "Los recuentos también, con las ocho y las treinta y dos unidades de diferencia "
            "que ya aparecen en las otras notas de esta serie: 34.495 frente a 34.503, "
            "27.748 frente a 27.716, y −21,58% frente a −21,59% en la provincia de Barcelona. "
            "La supresión de municipios pequeños explica el desfase y no la lectura.",
            "El dato de temporada es el que esta serie no podía contrastar en las notas "
            "anteriores y aquí sí: 2.242 y 3.417 son exactos, y +52,4% frente al +52% "
            "declarado.",
            "Los 3.112 contratos «vigentes» que la nota atribuye a la Generalitat no son "
            "comprobables con este registro: los depósitos son flujos de contratos nuevos, no "
            "un parque en vigor. Es la única cifra de la pieza que este repo no puede decidir, "
            "y es justo la que sostiene la lectura oficial.",
        ),
    ),
    Record(
        id="idealista-contratos-1t2025",
        source="idealista/news, 2025-06-19, citing Generalitat (Incasòl)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2025/06/19/"
            "849601-se-desploman-los-nuevos-contratos-de-alquiler-en-cataluna-desde-que-se-aplica-la"
        ),
        quote=(
            "en el primer trimestre del año se firmaron 27.716 contratos de arrendamiento "
            "en la región, un 19,7% menos interanual y el peor dato desde verano de 2010"
        ),
        proposition=(
            "En 1T2025 se firmaron 27.716 contratos de alquiler en Cataluña, un 19,7% menos "
            "que un año antes, y es el peor dato desde el verano de 2010."
        ),
        checks=(
            Check("contratos 1T2025", _cat_contracts("2025Q1"), 27716, 60),
            Check(
                "variación interanual %",
                _cat_contracts_change("2024Q1", "2025Q1"),
                -19.7,
                0.2,
            ),
            Check(
                "trimestres con menos contratos entre 4T2010 y 4T2024",
                (
                    f"select count(*) from (select quarter_label, sum(contractes) c from '{CAT}'"
                    " where quarter_label >= '2010Q4' and quarter_label <= '2024Q4'"
                    f" group by 1) where c < {_cat_contracts('2025Q1')}"
                ),
                0,
            ),
        ),
        contrast_checks=(
            Check(
                "renta media 1T2024→1T2025 %",
                _cat_rent("1=1", "2024Q1", "2025Q1"),
                -4.7007,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El nivel y la caída reproducen: 27.748 contratos frente a 27.716 declarados "
            "(32 de diferencia, supresión de municipios pequeños) y −19,56% frente a "
            "−19,7%.",
            "El superlativo no: hay tres trimestres por debajo del nivel declarado entre "
            "4T2010 y 4T2024. Dos son concluyentes —2020Q2, con los juzgados parados, y "
            "sobre todo 2024Q3, con 27.098—; el tercero es 2024Q4 (27.722), que cae dentro "
            "del ruido de 32 contratos entre series y no sostendría nada por sí solo. Es el "
            "peor primer trimestre de la serie, no el peor dato desde 2010.",
            "Este registro es el mismo que usa el balance oficial (ver "
            "generalitat-2025-rent-balance): las dos partes de este debate citan la misma "
            "fuente y ambas citan bien. La discrepancia no es aritmética.",
        ),
    ),
    Record(
        id="xataka-bcn-renta-44",
        source="Xataka Magnet, 2026-11 (citing Incasòl deposit data)",
        url=(
            "https://www.xataka.com/magnet/"
            "barcelona-ha-conseguido-bajar-alquileres-ley-vivienda-problema-que-esta-pasando-pisos-disponibles"
        ),
        quote=(
            "Según los datos de fianzas del Incasòl, la renta media de los contratos "
            "nuevos en la ciudad ha caído un 4,4% desde marzo de 2024, cuando entraron "
            "en vigor los topes. Ahora rondaría los 1.140 euros al mes."
        ),
        proposition=(
            "Barcelona ciudad, 2024Q1→2026Q2: la renta media de los contratos nuevos "
            "depositados cae un 4,4% y ronda los 1.140 € al mes."
        ),
        checks=(
            Check(
                "renta Barcelona ciudad 2024Q1→2026Q2 %",
                _cat_rent("codi = '08019'", "2024Q1", "2026Q2"),
                -4.4,
                0.15,
            ),
            Check(
                "nivel 2026Q2 redondeado a decenas (€/mes)",
                _cat_level("codi = '08019'", "2026Q2", -1),
                1140,
            ),
        ),
        contrast_checks=(
            # The same sentence without its end date: at 2025Q3 — the latest
            # quarter other figures in the same piece reach — the same measure
            # gives a visibly different fall. The level is what pins the window.
            Check(
                "misma medida a 2025Q3 %",
                _cat_rent("codi = '08019'", "2024Q1", "2025Q3"),
                -3.3848,
                0.05,
            ),
            Check(
                "Cataluña entera 2024Q1→2026Q2 %",
                _cat_rent("1=1", "2024Q1", "2026Q2"),
                1.1690,
                0.05,
            ),
            ArtifactCheck(
                "DiD del registro, ATT %",
                "zmrt_national.json",
                ("register_quarterly", "att_pct"),
                -6.83,
                0.005,
            ),
        ),
        sources=("incasol", "did"),
        caveats=(
            "Reproduce: −4,41% frente a −4,4%, y 1.140,89 € redondea a «los 1.140». El "
            "«ahora» de la segunda frase fija el trimestre final: 2026Q2 es el último "
            "publicado cuando salió la pieza (noviembre de 2026), y es el único nivel de "
            "la serie que redondea a 1.140.",
            "«Desde marzo de 2024» es trimestral en este registro: 2024Q1, el trimestre "
            "de la entrada en vigor (16 de marzo), que es casi todo pre-tope y por eso "
            "una base legítima — la misma que usa el balance oficial ya auditado en "
            "generalitat-2025-rent-balance.",
            "El número depende del trimestre final y la frase sólo lo fija vía «ahora»: "
            "a 2025Q3 la misma medida da −3,39%, y a 2025Q2, −4,86%. Sin el nivel, el "
            "4,4% sería una ventana entre otras; con él, es la buena.",
            "La propia pieza advierte que la caída es «de la mensualidad, no del metro "
            "cuadrado» y que la superficie media cayó un 5,2%: el registro no tiene "
            "columna de superficie, así que este repo no puede decidir la renta por m², "
            "que podría haber subido.",
            "La lectura causal («Barcelona ha conseguido bajar los alquileres con la Ley "
            "de Vivienda») no se decide aquí: este repo la evalúa con un contrafactual "
            "sobre el mismo registro y llega a DIRECTIONAL_ONLY con una sola CCAA "
            "tratada (docs/explorations/zmrt_national.md).",
        ),
    ),
    Record(
        id="xataka-zones-tensionades",
        source="Xataka Magnet, 2026-11 (citing the Generalitat's balance of the cap)",
        url=(
            "https://www.xataka.com/magnet/"
            "barcelona-ha-conseguido-bajar-alquileres-ley-vivienda-problema-que-esta-pasando-pisos-disponibles"
        ),
        quote=(
            "En los municipios tensionados, donde rige el límite, las rentas han subido "
            "un 0,7%. En los que quedan fuera, un 11%."
        ),
        proposition=(
            "2024Q1→2026Q2: la renta media de los contratos nuevos sube un 0,7% en los "
            "municipios tensionados y un 11% en los que quedan fuera."
        ),
        checks=(
            Check(
                "zonas tensionadas (dos oleadas, 271 municipios) %",
                _cat_rent("wave in (1, 2)", "2024Q1", "2026Q2"),
                0.7,
                0.15,
            ),
            Check(
                "municipios no tensionados %",
                _cat_rent("wave = 0", "2024Q1", "2026Q2"),
                11.0,
                0.15,
            ),
        ),
        contrast_checks=(
            Check(
                "sólo oleada 1 (140 municipios, en vigor 2024Q2) %",
                _cat_rent("wave = 1", "2024Q1", "2026Q2"),
                0.8450,
                0.05,
            ),
            Check(
                "Cataluña entera 2024Q1→2026Q2 %",
                _cat_rent("1=1", "2024Q1", "2026Q2"),
                1.1690,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt"),
        caveats=(
            "El 0,7% reproduce exactamente (+0,71%) si «municipios tensionados» cuenta "
            "las dos oleadas del ZMRT: 140 municipios en vigor desde 2024Q2 y 131 desde "
            "2024Q4, los 271 del registro. Con la oleada 1 sola da +0,84%, que también "
            "redondearía a 0,8; la doble oleada es la lectura que clava el 0,7.",
            "El 11% no reproduce bajo ninguna medida probada: +13,81% ponderada por "
            "contratos, +12,74% como media simple de municipios, +13,22% con la mediana, "
            "+12,18% si la ventana acaba en 2026Q1 y +11,96% como mediana de los cambios "
            "municipio a municipio. Si la cifra sale de una construcción propia de la "
            "Generalitat, este repo no la conoce; la que este repo puede fijar es ~3 "
            "puntos más alta, y la dirección del contraste no cambia: fuera del tope se "
            "sube más que dentro.",
            "Ambas cifras son de renta mensual, no por m², sobre contratos nuevos "
            "depositados: el registro no publica superficie (ver xataka-bcn-renta-44).",
        ),
    ),
    Record(
        id="xataka-bcn-parque-activo",
        source="Xataka Magnet, 2026-11",
        url=(
            "https://www.xataka.com/magnet/"
            "barcelona-ha-conseguido-bajar-alquileres-ley-vivienda-problema-que-esta-pasando-pisos-disponibles"
        ),
        quote=(
            "No estamos hablando de un parque que encoge, sino que crece más despacio: "
            "en Barcelona, los contratos de larga duración activos pasaron de unos "
            "206.400 a finales de 2023 a unos 212.400 en septiembre de 2025."
        ),
        proposition=(
            "El parque de contratos de larga duración activos en Barcelona ciudad pasó "
            "de ~206.400 (finales de 2023) a ~212.400 (septiembre de 2025): +6.000."
        ),
        missing="stock",
        unverifiable=(
            "Los niveles del parque requieren la serie de contractes vigents de la "
            "Generalitat, que este repo no fija: los saldos del Incasòl son flujos del "
            "registro (altas menos bajas) y ningún workbook pinned publica un nivel de "
            "existencias, así que ni 206.400 ni 212.400 son decidibles aquí."
        ),
        contrast_checks=(
            # The closest decidable quantity over the claim's own window: the
            # city's cumulative net registry flow. A flow is not a stock, so it
            # sits beside the claim rather than grading it.
            ArtifactCheck(
                "flujo neto del registro BCN 2024Q1–2025Q3",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_2024Q1_2025Q3", "balance"),
                3251,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Lo único decidible es la dirección, y corrobora la frase: el saldo del "
            "registro de Barcelona es +3.251 contratos en 2024Q1–2025Q3, positivo, así "
            "que «crece más despacio» encaja mejor que «encoge».",
            "Pero es poco más de la mitad del aumento citado (+6.000), y es un flujo, no "
            "un parque: los depósitos no cubren todos los contratos vigentes ni caducan "
            "con ellos (docs/occupancy_catalonia_deposit_balances.md). Un flujo de +3.251 "
            "no convierte 206.400 en 212.400, ni lo refuta.",
        ),
    ),
    Record(
        id="xataka-govern-saldo",
        source="Xataka Magnet, 2026-11 (quoting the Generalitat's counter-argument)",
        url=(
            "https://www.xataka.com/magnet/"
            "barcelona-ha-conseguido-bajar-alquileres-ley-vivienda-problema-que-esta-pasando-pisos-disponibles"
        ),
        quote=(
            "Su argumento: en el último trimestre se firmaron 26.449 contratos de "
            "alquiler habitual y se extinguieron 23.937, un saldo de 2.512 a favor, y "
            "hay más de 850.000 contratos activos, un máximo histórico."
        ),
        proposition=(
            "En 2T2026 se depositaron 26.449 contratos de alquiler habitual en Cataluña "
            "y se dieron de baja 23.937: saldo +2.512."
        ),
        checks=(
            Check("contratos habituales 2T2026", _cat_contracts("2026Q2"), 26449, 60),
            ArtifactCheck(
                "bajas habituales 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2026Q2", "cancellations"),
                23937,
            ),
            ArtifactCheck(
                "saldo habituales 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2026Q2", "balance"),
                2512,
            ),
        ),
        contrast_checks=(
            Check(
                "renta media Cataluña 2024Q1→2026Q2 %",
                _cat_rent("1=1", "2024Q1", "2026Q2"),
                1.1690,
                0.05,
            ),
        ),
        sources=("incasol", "incasol_saldos"),
        caveats=(
            "Los tres números de flujo reproducen exactamente: 26.449 contratos en "
            "2T2026 (registro de fianzas) y 23.937 bajas con saldo +2.512 (workbook de "
            "saldos, clavado byte a byte en artifacts/occupancy_catalonia.json).",
            "Los 850.000 contratos activos y el «máximo histórico» son una afirmación "
            "sobre el parque, no sobre el registro: la misma serie que falta en "
            "xataka-bcn-parque-activo. Es la única parte de la frase que este repo no "
            "puede decidir, y es justo la que sostiene el argumento del Govern.",
            "Un saldo positivo del registro no es un parque creciente: los depósitos no "
            "cubren todos los contratos vigentes, así que el 2.512 dice que el registro "
            "entró más de lo que salió, no que existan 2.512 alquileres más.",
        ),
    ),
    Record(
        id="economista-temporada-primer-descenso",
        source="El Economista, 2026-04 (citing Incasòl deposit data)",
        url=(
            "https://www.eleconomista.es/vivienda-inmobiliario/noticias/13877902/04/26/"
            "los-alquileres-de-temporada-caen-por-primera-vez-en-cataluna-desde-el-tope-a-los-precios.html"
        ),
        quote=(
            "Cataluña registró una reducción de los alquileres de temporada durante el "
            "cuarto trimestre de 2025, con 1.233 contratos menos, el primer descenso de "
            "esta modalidad desde la entrada en vigor del tope de precios, según los "
            "últimos datos de las fianzas depositadas en el Instituto Catalán del Suelo "
            "(Incasòl)."
        ),
        proposition=(
            "4T2025: el saldo de los contratos de temporada (altas menos bajas del "
            "registro) fue −1.233, y es el primer trimestre en negativo desde la "
            "entrada en vigor del tope (marzo de 2024)."
        ),
        checks=(
            ArtifactCheck(
                "saldo de temporada 4T2025",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "temporada_saldo_2025Q4", "balance"),
                -1233,
            ),
            ArtifactCheck(
                "trimestres de temporada en negativo antes de 2025Q4 (la noticia afirma: ninguno)",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "temporada_trimestres_negativos_antes_2025Q4"),
                0,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Reproduce exactamente: −1.233 (1.486 altas, 2.719 bajas), y ningún trimestre "
            "de la serie pinned (2023T1–2025T3) está en negativo, así que «el primer "
            "descenso desde la entrada en vigor del tope» se sostiene incluso contra la "
            "ventana completa, que empieza antes del tope.",
            "La caída es de altas, no de bajas: 1.486 altas frente a 5.072 el trimestre "
            "anterior y 4.278 un año antes, mientras las bajas (2.719) quedan cerca de "
            "su nivel de 4T2024 (2.275). El saldo es negativo porque se firma poco, no "
            "porque se cancele mucho. La pieza lo atribuye a la nueva regulación de "
            "temporada aprobada el 18 de diciembre de 2025 —lectura causal que este "
            "registro no decide—, pero el saldo es del trimestre que acaba el 31 de "
            "diciembre: trece de sus trece semanas son anteriores a la norma.",
        ),
    ),
    Record(
        id="economista-saldo-habitual-tensio",
        source="El Economista, 2026-04 (citing Incasòl deposit data)",
        url=(
            "https://www.eleconomista.es/vivienda-inmobiliario/noticias/13877902/04/26/"
            "los-alquileres-de-temporada-caen-por-primera-vez-en-cataluna-desde-el-tope-a-los-precios.html"
        ),
        quote=(
            "el número de contratos de alquiler habitual en vigor siguió creciendo, con "
            "un saldo positivo de 1.882 contratos en Cataluña durante el cuarto "
            "trimestre de 2025, de los que 1.495 corresponden a municipios declarados "
            "como mercado tensionado"
        ),
        proposition=(
            "4T2025: saldo del registro de alquiler habitual +1.882 en Cataluña, de los "
            "que +1.495 corresponden a municipios tensionados."
        ),
        checks=(
            ArtifactCheck(
                "saldo habituales Cataluña 4T2025",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2025Q4", "balance"),
                1882,
            ),
            ArtifactCheck(
                "saldo habituales municipios tensionados 4T2025",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "zonas_tensionades_habitual_2025Q4", "balance"),
                1495,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Reproduce exactamente: +1.882 (26.931 altas, 25.049 bajas) y +1.495 en los "
            "municipios tensionados que clasifica el propio workbook, con los 387 "
            "restantes fuera del tope. La propia frase define bien el saldo —«la "
            "diferencia entre los nuevos contratos que depositaron fianza y las "
            "cancelaciones»—.",
            "El desliz está en «en vigor»: un saldo positivo del registro es un flujo, "
            "no un parque (docs/occupancy_catalonia_deposit_balances.md). El registro "
            "no cubre todos los contratos vigentes, así que «el número de contratos en "
            "vigor siguió creciendo» es una lectura, no una medida; los números sí son "
            "medida.",
        ),
    ),
    Record(
        id="economista-preus-27-16-94",
        source="El Economista, 2026-04 (citing the Generalitat's balance of the cap)",
        url=(
            "https://www.eleconomista.es/vivienda-inmobiliario/noticias/13877902/04/26/"
            "los-alquileres-de-temporada-caen-por-primera-vez-en-cataluna-desde-el-tope-a-los-precios.html"
        ),
        quote=(
            "Los precios bajan un 2,7% en Barcelona y suben un 9,4% en las zonas sin "
            "tope […] los precios del alquiler han caído un 2,7% en la ciudad de "
            "Barcelona en ese periodo y se han mantenido prácticamente estables en los "
            "municipios declarados zonas de mercado residencial tensionado (+1,6%)."
        ),
        proposition=(
            "1T2024→4T2025: la renta media de los contratos nuevos cae un 2,7% en "
            "Barcelona ciudad, sube un 1,6% en los municipios tensionados y un 9,4% "
            "en los municipios sin tope."
        ),
        checks=(
            Check(
                "renta Barcelona ciudad 1T2024→4T2025 %",
                _cat_rent("codi = '08019'", "2024Q1", "2025Q4"),
                -2.7,
                0.15,
            ),
            Check(
                "zonas tensionadas (dos oleadas, 271 municipios) %",
                _cat_rent("wave in (1, 2)", "2024Q1", "2025Q4"),
                1.6,
                0.15,
            ),
            Check(
                "municipios sin tope %",
                _cat_rent("wave = 0", "2024Q1", "2025Q4"),
                9.4,
                0.15,
            ),
        ),
        contrast_checks=(
            Check(
                "sólo oleada 1 (140 municipios, en vigor 2024Q2) %",
                _cat_rent("wave = 1", "2024Q1", "2025Q4"),
                1.6748,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt"),
        caveats=(
            "Dos de tres reproducen: −2,73% frente a −2,7% en Barcelona y +1,61% frente "
            "a +1,6% en las zonas tensionadas, contando las dos oleadas del ZMRT (con "
            "la oleada 1 sola, +1,67%).",
            "El 9,4% de las zonas sin tope no reproduce: el registro da +12,45% en la "
            "misma ventana. Es el mismo hueco, en la misma dirección, que el 11% de la "
            "pieza de Xataka sobre 2026Q2 (+13,81% pinned): en dos vintages distintos, "
            "la cifra «sin tope» de la Generalitat queda unos 3 puntos por debajo de lo "
            "que su propio registro da ponderado por contratos (ver "
            "xataka-zones-tensionades).",
            "La ventana la fija la frase anterior de la propia pieza: «desde el primer "
            "trimestre de 2024 -el último sin contención de rentas- hasta el cierre de "
            "2025».",
        ),
    ),
    Record(
        id="economista-nivel-884",
        source="El Economista, 2026-04 (citing the Generalitat's balance of the cap)",
        url=(
            "https://www.eleconomista.es/vivienda-inmobiliario/noticias/13877902/04/26/"
            "los-alquileres-de-temporada-caen-por-primera-vez-en-cataluna-desde-el-tope-a-los-precios.html"
        ),
        quote=(
            "El precio medio mensual de los contratos de alquiler habitual en el cuarto "
            "trimestre de 2025 se situó en 884,19 euros en Cataluña."
        ),
        proposition=(
            "4T2025: el precio medio mensual de los contratos de alquiler habitual en "
            "Cataluña fue de 884,19 €."
        ),
        missing="unsuppressed",
        unverifiable=(
            "Reproducir el 884,19 requiere el agregado sin supresión que publica la "
            "Generalitat: el registro pinned suprime la renta de los municipios con "
            "pocos contratos (791 contratos en 627 municipios en 4T2025), así que la "
            "media sobre todos los depósitos no es calculable aquí."
        ),
        contrast_checks=(
            Check(
                "media ponderada de los municipios publicados 4T2025 (€/mes)",
                _cat_level("1=1", "2025Q4", 2),
                891.69,
                0.05,
            ),
            Check(
                "contratos en municipios con renta suprimida 4T2025",
                (
                    f"(select sum(contractes) from '{CAT}' where quarter_label='2025Q4' "
                    "and lloguer_eur is null)"
                ),
                791,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El nivel pinned sobre los municipios publicados es 891,69 €, 7,50 € por "
            "encima del citado. Para que el 884,19 cierre, los 791 contratos "
            "suprimidos tendrían que promediar ~636 €/mes: por debajo de la mediana "
            "publicada (677,51 €), pero plausible para los municipios más pequeños. El "
            "dato es consistente con el registro, no reproducible desde él.",
            "Observación sin veredicto: el nivel pinned de 3T2025 es 883,79 €, a "
            "0,40 € del citado. La frase dice 4T; si el 884,19 fuera el 3T completo, "
            "sería una etiqueta de trimestre desplazada, pero este repo no puede "
            "decidirlo.",
        ),
    ),
    Record(
        id="economista-inflacio-41",
        source="El Economista, 2026-04 (citing the Generalitat's balance of the cap)",
        url=(
            "https://www.eleconomista.es/vivienda-inmobiliario/noticias/13877902/04/26/"
            "los-alquileres-de-temporada-caen-por-primera-vez-en-cataluna-desde-el-tope-a-los-precios.html"
        ),
        quote=(
            "Desde el primer trimestre de 2024 -el último sin contención de rentas- "
            "hasta el cierre de 2025, la inflación acumulada en Cataluña se sitúa en el "
            "4,1%, mientras que los precios del alquiler han seguido una senda más "
            "contenida."
        ),
        proposition=(
            "La inflación acumulada en Cataluña entre 1T2024 y el cierre de 2025 fue del 4,1%."
        ),
        checks=(
            Check(
                "IPC Cataluña, cierre 1T2024 (marzo) -> cierre 2025 (diciembre) %",
                _ipc_change_sql("Cataluña", 2024, 3, 2025, 12),
                4.1,
                0.05,
            ),
        ),
        contrast_checks=(
            Check(
                "el mismo tramo medido de media de trimestres (1T2024 -> 4T2025) %",
                _ipc_quarter_change_sql("Cataluña", 2024, 1, 2025, 4),
                4.5566,
                0.05,
            ),
            Check(
                "el tramo más largo que la frase admite (enero 2024 -> diciembre 2025) %",
                _ipc_change_sql("Cataluña", 2024, 1, 2025, 12),
                5.4379,
                0.05,
            ),
            Check(
                "IPC Cataluña, deriva entre medias anuales 2024→2025 %",
                (
                    "select 100.0 * (select ipc from ipc_anual where territorio='Cataluña' "
                    "and anyo=2025) / (select ipc from ipc_anual where territorio='Cataluña' "
                    "and anyo=2024) - 100.0"
                ),
                2.4443,
                0.05,
            ),
        ),
        sources=("ipc_mensual", "ipc"),
        caveats=(
            "El 4,1% se reproduce al céntimo (4,1068) si el tramo va del último mes del "
            "1T2024 al cierre de 2025, que es la lectura literal de «desde el primer "
            "trimestre… hasta el cierre». La base, no la cifra, es lo frágil: medido de "
            "media de trimestres da +4,56% y desde enero de 2024, +5,44%. Un punto "
            "porcentual y medio de horquilla en una frase que no dice qué mes usa.",
            "La segunda mitad de la frase —«una senda más contenida»— tiene su propio "
            "registro, `economista-senda-continguda`, donde la comparación se decide en "
            "términos reales con este mismo IPC: la media catalana cae un 2,07% real "
            "mientras los municipios sin tope suben un 8,01%.",
        ),
    ),
    Record(
        id="economista-senda-continguda",
        accessed="2026-11-30",
        source="El Economista, 2026-04 (citing the Generalitat's balance of the cap)",
        url=(
            "https://www.eleconomista.es/vivienda-inmobiliario/noticias/13877902/04/26/"
            "los-alquileres-de-temporada-caen-por-primera-vez-en-cataluna-desde-el-tope-a-los-precios.html"
        ),
        quote=("mientras que los precios del alquiler han seguido una senda más contenida."),
        proposition=(
            "1T2024→cierre de 2025: los precios del alquiler en Cataluña subieron menos "
            "que la inflación catalana, es decir, cayeron en términos reales."
        ),
        checks=(
            Check(
                "renta media de Cataluña 1T2024→4T2025, nominal %",
                _cat_rent("1 = 1", "2024Q1", "2025Q4"),
                1.9514,
                0.005,
            ),
            Check(
                "IPC catalán del mismo tramo (cierre 1T2024→cierre 2025) %",
                _ipc_change_sql("Cataluña", 2024, 3, 2025, 12),
                4.1068,
                0.005,
            ),
            Check(
                "renta media de Cataluña en términos reales, deflactada por ese IPC %",
                _cat_real("1 = 1", "2024Q1", "2025Q4", 2024, 3, 2025, 12),
                -2.0704,
                0.005,
            ),
        ),
        contrast_checks=(
            Check(
                "zonas tensionadas en términos reales %",
                _cat_real("wave in (1, 2)", "2024Q1", "2025Q4", 2024, 3, 2025, 12),
                -2.4012,
                0.005,
            ),
            Check(
                "municipios sin tope en términos reales %",
                _cat_real("wave = 0", "2024Q1", "2025Q4", 2024, 3, 2025, 12),
                8.0137,
                0.005,
            ),
            Check(
                "Barcelona ciudad en términos reales %",
                _cat_real(BCN, "2024Q1", "2025Q4", 2024, 3, 2025, 12),
                -6.5623,
                0.005,
            ),
            Check(
                "el mismo cálculo con el IPC medido por trimestres, no por meses %",
                (
                    f"select 100.0 * (({_CAT_W.format(where='1 = 1', q='2025Q4')})"
                    f" / ({_CAT_W.format(where='1 = 1', q='2024Q1')}))"
                    f" / ({_ipc_quarter_mean('Cataluña', 2025, 4)}"
                    f" / {_ipc_quarter_mean('Cataluña', 2024, 1)}) - 100.0"
                ),
                -2.4917,
                0.005,
            ),
        ),
        sources=("incasol", "ipc_mensual"),
        caveats=(
            "Se sostiene, y por poco: la renta media nueva en Cataluña sube un 1,95% "
            "nominal frente a un IPC catalán del 4,11%, así que en términos reales cae "
            "un 2,07%. Lo que la frase no dice es dónde: dentro del tope la caída real "
            "es del 2,40% y en Barcelona del 6,56%, mientras que los municipios sin "
            "tope suben un 8,01% por encima de la inflación. «Los precios del "
            "alquiler» es verdad de la media catalana y falso del tercio sin regular.",
            "Deflactar no es restar: el resultado correcto es (1+r)/(1+IPC) − 1, "
            "−2,07%, y no el −2,16% que sale de restar los dos porcentajes. La base "
            "del IPC mueve además 0,42 puntos: medida por trimestres en vez de por "
            "meses, la caída real de la media catalana es −2,49%, no −2,07%.",
            "Es una comparación, no una atribución: que la renta real caiga dentro del "
            "tope y suba fuera no decide si fue el tope. Eso es el DiD de "
            "`docs/explorations/zmrt_national.md`, que devuelve DIRECTIONAL_ONLY.",
        ),
    ),
    Record(
        id="elpais-bcn-detall",
        source="El País, 2025-06-17 (citing the Generalitat's one-year balance)",
        url=(
            "https://elpais.com/economia/2025-06-17/"
            "un-ano-de-regulacion-del-alquiler-en-cataluna-bajan-precios-y-nuevos-contratos-pero"
            "-se-dispara-el-alquiler-de-temporada.html"
        ),
        quote=(
            "Bajando al detalle, en Barcelona, los precios de los nuevos contratos "
            "cayeron un 8,9% (se sitúan en 1.087 euros al mes) y el número de "
            "contratos, un 22,5%."
        ),
        proposition=(
            "1T2024→1T2025 en Barcelona ciudad: la renta media de los contratos nuevos "
            "cae un 8,9% hasta 1.087 € al mes, y el número de contratos, un 22,5%."
        ),
        checks=(
            Check(
                "renta Barcelona ciudad 1T2024→1T2025 %",
                _cat_rent("codi = '08019'", "2024Q1", "2025Q1"),
                -8.9,
                0.15,
            ),
            Check(
                "nivel 1T2025 redondeado al euro (€/mes)",
                _cat_level("codi = '08019'", "2025Q1", 0),
                1087,
            ),
            Check(
                "contratos Barcelona ciudad 1T2024→1T2025 %",
                (
                    f"select 100.0 * {_cat_muni_contracts(BCN, '2025Q1')}"
                    f" / {_cat_muni_contracts(BCN, '2024Q1')} - 100.0"
                ),
                -22.5,
                0.15,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Los tres números reproducen: −8,91% de renta, 1.087,22 € que redondea a "
            "1.087, y 9.825 → 7.615 contratos (−22,49%).",
            "El −8,9% ya estaba auditado por la pieza de EFE del mismo día "
            "(efe-precios-contratos-1t2025); este registro añade el nivel y el recuento "
            "de contratos de la ciudad, que EFE no daba.",
        ),
    ),
    Record(
        id="elpais-tensionats-140",
        source="El País, 2025-06-17 (citing the Generalitat's one-year balance)",
        url=(
            "https://elpais.com/economia/2025-06-17/"
            "un-ano-de-regulacion-del-alquiler-en-cataluna-bajan-precios-y-nuevos-contratos-pero"
            "-se-dispara-el-alquiler-de-temporada.html"
        ),
        quote=(
            "En el conjunto de municipios tensionados, la caída de precio fue del 4,9% "
            "(866 euros al mes de media) y la de nuevos contratos, del 21%."
        ),
        proposition=(
            "1T2024→1T2025 en los 140 municipios tensionados (oleada 1): la renta media "
            "cae un 4,9% hasta 866 € al mes, y los nuevos contratos, un 21%."
        ),
        checks=(
            Check(
                "renta 140 municipios tensionados 1T2024→1T2025 %",
                _cat_rent("wave = 1", "2024Q1", "2025Q1"),
                -4.9,
                0.15,
            ),
            Check(
                "nivel 1T2025 redondeado al euro (€/mes)",
                _cat_level("wave = 1", "2025Q1", 0),
                866,
            ),
            Check(
                "contratos 140 tensionados 1T2024→1T2025 %",
                (
                    f"select 100.0 * {_cat_muni_contracts(WAVE1, '2025Q1')}"
                    f" / {_cat_muni_contracts(WAVE1, '2024Q1')} - 100.0"
                ),
                -21,
                0.15,
            ),
        ),
        contrast_checks=(
            Check(
                "nivel publicado de los 140 (€/mes)",
                _cat_level("wave = 1", "2025Q1", 2),
                866.80,
                0.05,
            ),
            Check(
                "con las dos oleadas (271 municipios) %",
                _cat_rent("wave in (1, 2)", "2024Q1", "2025Q1"),
                -4.8131,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt"),
        caveats=(
            "La renta (−4,92%) y los contratos (−20,93%) reproducen; el nivel no: el "
            "registro da 866,80 €, que redondeado al euro son 867. El «866» trunca en "
            "vez de redondear, y la diferencia (0,80 €, 0,09%) no la explica la "
            "supresión: los dos municipios de la oleada 1 sin renta publicada suman 8 "
            "contratos y tendrían que promediar ≤225 € para bajar la media a 866,5.",
            "El ámbito es la oleada 1 —«los 140 municipios catalanes declarados "
            "tensos», dice la propia pieza—, la misma que usó el balance oficial de "
            "marzo. Con las dos oleadas del registro (271), la caída es −4,81%.",
        ),
    ),
    Record(
        id="elpais-temporada-56",
        source="El País, 2025-06-17 (quoting Sílvia Paneque)",
        url=(
            "https://elpais.com/economia/2025-06-17/"
            "un-ano-de-regulacion-del-alquiler-en-cataluna-bajan-precios-y-nuevos-contratos-pero"
            "-se-dispara-el-alquiler-de-temporada.html"
        ),
        quote=(
            "El otro gran efecto de la regulación del mercado es que se dispararon los "
            "contratos de temporada […] En un año han crecido un 56%, explicó la "
            "consejera de Territorio y Vivienda, Sílvia Paneque, que entendió que el "
            "crecimiento «justifica la regulación que tramita el Parlamento catalán»."
        ),
        proposition=(
            "1T2024→1T2025: los contratos de temporada crecieron un 56% — la frase no "
            "dice el ámbito, y el registro da uno distinto para cada uno."
        ),
        checks=(
            Check(
                "Cataluña entera 1T2024→1T2025 %",
                f"select 100.0 * {_cat_temporada('2025Q1')} / {_cat_temporada('2024Q1')} - 100.0",
                56,
                0.5,
            ),
            Check(
                "140 municipios tensionados 1T2024→1T2025 %",
                (
                    f"select 100.0 * (select sum(temporada_contractes) from '{CAT}'"
                    " where wave = 1 and quarter_label='2025Q1')"
                    f" / (select sum(temporada_contractes) from '{CAT}'"
                    " where wave = 1 and quarter_label='2024Q1') - 100.0"
                ),
                56,
                0.5,
            ),
        ),
        contrast_checks=(
            Check(
                "Barcelona ciudad 1T2024→1T2025 %",
                (
                    f"select 100.0 * (select sum(temporada_contractes) from '{CAT}'"
                    " where codi = '08019' and quarter_label='2025Q1')"
                    f" / (select sum(temporada_contractes) from '{CAT}'"
                    " where codi = '08019' and quarter_label='2024Q1') - 100.0"
                ),
                61.9738,
                0.05,
            ),
            Check(
                "Cataluña, año natural 2023→2024 %",
                (
                    f"select 100.0 * (select sum(temporada_contractes) from '{CAT}'"
                    " where anyo=2024)"
                    f" / (select sum(temporada_contractes) from '{CAT}' where anyo=2023)"
                    " - 100.0"
                ),
                44.8767,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El 56% sólo reproduce en un ámbito: los 140 municipios tensionados "
            "(2.040 → 3.188, +56,27%). En Cataluña entera el mismo registro da +52,41% "
            "—que es lo que EFE contó el mismo día de la misma nota como «+52%» y ya "
            "está auditado (efe-precios-contratos-1t2025)— y en Barcelona, +61,97%.",
            "La frase no dice el ámbito, y el marco del artículo es Cataluña: un "
            "lector esperaría la cifra regional. El año natural 2023→2024, por si esa "
            "fuera la ventana, da +44,88%. Ninguna lectura da 56 salvo la tensionada.",
        ),
    ),
    Record(
        id="elpais-temporada-cuota",
        source="El País, 2025-06-17 (citing Incasòl deposits)",
        url=(
            "https://elpais.com/economia/2025-06-17/"
            "un-ano-de-regulacion-del-alquiler-en-cataluna-bajan-precios-y-nuevos-contratos-pero"
            "-se-dispara-el-alquiler-de-temporada.html"
        ),
        quote=(
            "En el primer trimestre de 2024 estos contratos suponían un 6,1% de los que "
            "se firmaron; mientras de enero a marzo de 2025 alcanzaron el 11% del total."
        ),
        proposition=(
            "La cuota de los contratos de temporada sobre todos los firmados pasó del "
            "6,1% en 1T2024 al 11% en 1T2025 en Cataluña."
        ),
        checks=(
            Check(
                "cuota de temporada 1T2024 %",
                _cat_temporada_share("2024Q1"),
                6.1,
                0.15,
            ),
            Check(
                "cuota de temporada 1T2025 %",
                _cat_temporada_share("2025Q1"),
                11.0,
                0.15,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Reproduce: 6,10% (2.242 de 36.737) y 10,96% (3.417 de 31.165). El "
            "denominador son todos los contratos firmados —habitual más temporada—, "
            "que es lo que «de los que se firmaron» dice.",
            "Es una cuota sobre depósitos nuevos, no sobre el parque: dice que una de "
            "cada nueve altas nuevas es de temporada, no que el 11% de los alquileres "
            "de Cataluña lo sea.",
        ),
    ),
    Record(
        id="elpais-cuota-temporada-3-281",
        source="El País, 2026-03-16 (citing Incasòl deposits)",
        url=(
            "https://elpais.com/espana/catalunya/2026-03-16/"
            "dos-anos-de-regulacion-del-alquiler-precios-contenidos-pero-mas-arrendamiento"
            "-de-temporada.html"
        ),
        quote=(
            "Sí constata mayor aumento del alquiler de temporada. Si en 2023 esa "
            "modalidad constituía el 3% de las nuevas altas, en 2025 ya era el 28,1%, "
            "de acuerdo con los datos del Incasòl."
        ),
        proposition=(
            "La cuota de los contratos de temporada sobre las nuevas altas pasó del 3% "
            "en 2023 al 28,1% en 2025 — la frase no dice ni el ámbito (¿Cataluña, "
            "Barcelona?) ni, para el 28,1%, el trimestre."
        ),
        checks=(
            Check(
                "cuota de temporada 2023, Cataluña (año) %",
                _cat_temporada_share_scope("1=1", "anyo=2023"),
                3,
                0.5,
            ),
            Check(
                "cuota de temporada 2023, Barcelona ciudad (año) %",
                _cat_temporada_share_scope(BCN, "anyo=2023"),
                3,
                0.5,
            ),
            Check(
                "cuota de temporada 3T2025, Barcelona ciudad %",
                _cat_temporada_share_scope(BCN, "quarter_label='2025Q3'"),
                28.1,
                0.15,
            ),
            Check(
                "cuota de temporada 2025, Cataluña (año) %",
                _cat_temporada_share_scope("1=1", "anyo=2025"),
                28.1,
                0.5,
            ),
        ),
        contrast_checks=(
            # The 28,1% is the peak quarter of the year, and the register goes
            # one quarter further than the piece: by 4T2025 the Barcelona share
            # had halved. Quoting the peak as "en 2025 ya era" is a choice.
            Check(
                "cuota Barcelona ciudad 4T2025 %",
                _cat_temporada_share_scope(BCN, "quarter_label='2025Q4'"),
                13.9499,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El 28,1% existe, pero sólo como Barcelona ciudad en 3T2025 —el vintage "
            "que la propia pieza declara («los datos oficiales… son del tercer "
            "trimestre de 2025»)— sin decir ni la ciudad ni el trimestre: 3.063 "
            "temporada sobre 10.918 altas, 28,05%. En Cataluña el año 2025 cerró en "
            "10,85% y Barcelona en el año entero en 22,22%.",
            "El 3% de 2023 no reproduce en ninguna lectura del registro: Cataluña "
            "6,56%, Barcelona 13,37% (y su peor trimestre de 2023, el primero, "
            "7,11%), las zonas sin tope 4,82%. Su origen plausible es la estimación "
            "de portal —«del 2%-5% de los contratos nuevos antes de 2024» según "
            "Cigna, citada por la pieza de Xataka ya auditada— y no el Incasòl que "
            "la frase cita como fuente de ambos extremos.",
            "El 28,1% es además el trimestre pico del año: a 4T2025 la cuota "
            "barcelonesa había caído a 13,95%, el efecto de la norma de temporada "
            "de diciembre de 2025 que la propia pieza dice que aún no se veía en su "
            "vintage.",
        ),
    ),
    Record(
        id="elpais-bcn-casi-1100",
        source="El País, 2026-03-16 (citing the Generalitat's 3T2025 data)",
        url=(
            "https://elpais.com/espana/catalunya/2026-03-16/"
            "dos-anos-de-regulacion-del-alquiler-precios-contenidos-pero-mas-arrendamiento"
            "-de-temporada.html"
        ),
        quote="En Barcelona, una vivienda media costaba casi 1.100 euros.",
        proposition=(
            "El alquiler medio de una vivienda en Barcelona ciudad era de casi "
            "1.100 € al mes según los datos del 3T2025 que la propia pieza cita."
        ),
        checks=(
            # "Casi 1.100" is a hedged round hundred, so the tolerance is half the
            # printed unit. The pinned level misses it by 53,11 €.
            Check(
                "nivel Barcelona ciudad 3T2025 (€/mes)",
                _cat_level(BCN, "2025Q3", 0),
                1100,
                50,
            ),
        ),
        contrast_checks=(
            Check(
                "nivel exacto 3T2025 (€/mes)",
                _cat_level(BCN, "2025Q3", 2),
                1153.11,
                0.05,
            ),
            Check(
                "nivel 1T2025 (€/mes), el «1.087» de la cobertura de junio",
                _cat_level(BCN, "2025Q1", 2),
                1087.22,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "En el vintage que la pieza misma declara (3T2025), la renta media de "
            "los contratos nuevos en Barcelona era 1.153,11 €: un 5% por encima de "
            "«casi 1.100», que ya lo ha pasado. La frase no puede decir «casi "
            "1.100» de esos datos.",
            "El nivel que sí encaja en «casi 1.100» es el de 1T2025: 1.087,22 €, la "
            "cifra que el propio El País publicó en su cobertura de junio de 2025 "
            "(elpais-bcn-detall) — dos trimestres antes del vintage que esta pieza "
            "cita. La frase lee como un nivel arrastrado de la cobertura del año "
            "anterior, no como el dato de 3T2025.",
        ),
    ),
    Record(
        id="elpais-topes-08",
        source="El País, 2026-03-16 (citing Incasòl deposits)",
        url=(
            "https://elpais.com/espana/catalunya/2026-03-16/"
            "dos-anos-de-regulacion-del-alquiler-precios-contenidos-pero-mas-arrendamiento"
            "-de-temporada.html"
        ),
        quote=(
            "Los datos de Generalitat, obtenidos a través de las fianzas depositadas "
            "por los caseros en el Incasòl, muestran que los precios de los pisos "
            "ubicados en las zonas en las que se han impuesto topes han aumentado un "
            "0,8% durante la vigencia de esa norma, por debajo de la inflación."
        ),
        proposition=(
            "Desde la entrada en vigor de los topes (marzo de 2024) hasta el 3T2025, "
            "la renta media de los contratos nuevos en las zonas tensionadas subió "
            "un 0,8%, por debajo de la inflación."
        ),
        checks=(
            Check(
                "zonas tensionadas (dos oleadas, 271 municipios) 1T2024→3T2025 %",
                _cat_rent("wave in (1, 2)", "2024Q1", "2025Q3"),
                0.8,
                0.15,
            ),
        ),
        contrast_checks=(
            Check(
                "sólo oleada 1 (140 municipios, en vigor 2024Q2) %",
                _cat_rent("wave = 1", "2024Q1", "2025Q3"),
                0.8087,
                0.05,
            ),
            Check(
                "IPC Cataluña, deriva entre medias anuales 2024→2025 %",
                (
                    "select 100.0 * (select ipc from ipc_anual where territorio='Cataluña' "
                    "and anyo=2025) / (select ipc from ipc_anual where territorio='Cataluña' "
                    "and anyo=2024) - 100.0"
                ),
                2.4443,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt", "ipc"),
        caveats=(
            "Reproduce: +0,78% en las zonas tensionadas contando las dos oleadas "
            "(271 municipios), con la ventana que la propia pieza fija —la vigencia "
            "del tope hasta su vintage declarado, 3T2025—. Con la oleada 1 sola, "
            "+0,81%.",
            "«Por debajo de la inflación» también se sostiene: +0,78% contra la "
            "deriva anual del IPC catalán que el repo puede fijar (+2,44% entre "
            "2024 y 2025). El índice trimestral punto a punto no está clavado "
            "(economista-inflacio-41).",
            "Es la misma medida que la pieza de Xataka leía a 2026Q2: +0,71% "
            "(xataka-zones-tensionades). La continuidad entre los dos vintages "
            "sugiere que la cifra viene de la propia Generalitat, no de un cálculo "
            "del diario.",
        ),
    ),
    Record(
        id="elpais-3112-vigents",
        source="El País, 2025-06-17 (quoting Sílvia Paneque)",
        url=(
            "https://elpais.com/economia/2025-06-17/"
            "un-ano-de-regulacion-del-alquiler-en-cataluna-bajan-precios-y-nuevos-contratos-pero"
            "-se-dispara-el-alquiler-de-temporada.html"
        ),
        quote=(
            "Paneque también respondió a las voces que aseguran que la regulación ha "
            "provocado una caída de la bolsa de alquiler […] «El número total de "
            "contratos de alquiler crece», aseguró y cifró el incremento en 3.112 "
            "contratos vigentes."
        ),
        proposition=(
            "El parque de contratos de alquiler en vigor en Cataluña creció en 3.112 "
            "contratos durante el primer año de regulación."
        ),
        missing="stock",
        unverifiable=(
            "El incremento del parque en vigor requiere la serie de contractes "
            "vigents de la Generalitat, que este repo no fija: el registro de fianzas "
            "son flujos, no existencias. Es la misma cifra, del mismo día y la misma "
            "nota, que la pieza de EFE ya auditada "
            "(efe-precios-contratos-1t2025)."
        ),
        sources=("incasol",),
        caveats=(
            "Dos salidas del mismo comunicado (EFE y El País) cuelgan el "
            "contraargumento del Govern de la misma cifra que este registro no puede "
            "decidir. Lo que el registro sí dice de esa ventana está clavado en la "
            "pieza de EFE: los nuevos contratos cayeron un 19,6% mientras el saldo "
            "siguió positivo.",
        ),
    ),
    Record(
        id="xataka-cigna-temporada",
        source="Xataka Magnet, 2026-11 (quoting Cigna)",
        url=(
            "https://www.xataka.com/magnet/"
            "barcelona-ha-conseguido-bajar-alquileres-ley-vivienda-problema-que-esta-pasando-pisos-disponibles"
        ),
        quote=(
            "Parte de la oferta se desvió a los contratos de temporada, que quedaron "
            "fuera del límite hasta enero de 2026. Según Cigna, en Barcelona pasaron "
            "del 2%-5% de los contratos nuevos antes de 2024 al 24% en la segunda "
            "mitad de ese año."
        ),
        proposition=(
            "En Barcelona ciudad, la cuota de los contratos de temporada sobre los "
            "contratos nuevos pasó del 2%–5% antes de 2024 (2023) al 24% en la segunda "
            "mitad de 2024."
        ),
        checks=(
            # A quoted range checks against its midpoint with half the range as
            # tolerance: 3.5 ± 1.5 is exactly [2, 5].
            Check(
                "cuota de temporada 2023, Barcelona ciudad (año) % — la frase dice 2%–5%",
                _cat_temporada_share_scope(BCN, "anyo=2023"),
                3.5,
                1.5,
            ),
            Check(
                "cuota de temporada 2S2024, Barcelona ciudad %",
                _cat_temporada_share_scope(
                    BCN, "(quarter_label='2024Q3' or quarter_label='2024Q4')"
                ),
                24,
                0.5,
            ),
        ),
        contrast_checks=(
            Check(
                "cuota 3T2024 %",
                _cat_temporada_share_scope(BCN, "quarter_label='2024Q3'"),
                25.473,
                0.05,
            ),
            Check(
                "cuota 4T2024 %",
                _cat_temporada_share_scope(BCN, "quarter_label='2024Q4'"),
                26.2641,
                0.05,
            ),
            Check(
                "el trimestre más bajo de 2023 (1T) %",
                _cat_temporada_share_scope(BCN, "quarter_label='2023Q1'"),
                7.1057,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Ninguno de los dos extremos reproduce desde el registro que las palabras "
            "de la frase invocan («contratos nuevos»): 2023 fue 13,37% —y su trimestre "
            "más bajo, 7,11%—, no 2%–5%; la segunda mitad de 2024 fue 25,88% (25,47% y "
            "26,26% por trimestre), no 24%.",
            "La dirección es correcta —la cuota sí se disparó— pero ambos números "
            "quedan a 2 y a 9 puntos del registro. Si Cigna mide anuncios de portal y "
            "no depósitos, el registro no puede confirmar su serie; pero la frase dice "
            "«contratos nuevos», que es el estimando del registro.",
            "Es la estimación de la que desciende el «3%» de El País ya auditado "
            "(elpais-cuota-temporada-3-281): el registro contradice su línea base "
            "todavía más claramente que la de El País.",
        ),
    ),
    Record(
        id="xataka-fedea-anuncios",
        source="Xataka Magnet, 2026-11 (quoting the Fedea study by Fernando Pinto)",
        url=(
            "https://www.xataka.com/magnet/"
            "barcelona-ha-conseguido-bajar-alquileres-ley-vivienda-problema-que-esta-pasando-pisos-disponibles"
        ),
        quote=(
            "Otra cara la aporta un estudio de Fedea firmado por Fernando Pinto: los "
            "anuncios de alquiler cayeron un 22,2% en la provincia de Barcelona entre "
            "el primer trimestre de 2024 y el cuarto de 2025, mientras en Madrid "
            "subían un 3,9%. Cada anuncio barcelonés recibió de media 462 contactos "
            "en sus diez primeros días, frente a los 103 de Madrid."
        ),
        proposition=(
            "1T2024→4T2025: los anuncios de alquiler cayeron un 22,2% en la provincia "
            "de Barcelona (en Madrid subieron un 3,9%); cada anuncio barcelonés recibió "
            "462 contactos de media en sus diez primeros días (103 en Madrid)."
        ),
        missing="listings",
        unverifiable=(
            "Los anuncios de portal y sus contactos no tienen serie clavada en este "
            "repo: son oferta y demanda de portal, no depósitos. Ni el 22,2%, ni el "
            "3,9% de Madrid ni los contactos por anuncio son decidibles aquí."
        ),
        contrast_checks=(
            # The closest decidable quantity over the study's own window: the
            # register's new deposits in the same province fell even more than
            # the listings the study counts.
            Check(
                "depósitos nuevos en la provincia de Barcelona, 1T2024→4T2025 %",
                (
                    f"select 100.0 * {_cat_prov_contracts('Barcelona', '2025Q4')}"
                    f" / {_cat_prov_contracts('Barcelona', '2024Q1')} - 100.0"
                ),
                -24.0845,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El registro dice lo suyo en la misma ventana: los depósitos nuevos de la "
            "provincia cayeron un 24,08% (25.834 → 19.612), más que los anuncios del "
            "estudio (−22,2%). Dirección y magnitud coinciden; serie distinta.",
            "Los contactos por anuncio (462 contra 103) no tienen contraste posible: "
            "ninguna serie clavada mide demanda de portal.",
            "Anuncios y contratos miden cosas distintas: que los anuncios caigan más "
            "o menos que los depósitos habla de rotación y duración, no directamente "
            "del parque.",
        ),
    ),
    Record(
        id="xataka-superficie-711",
        source=("Xataka Magnet, 2026-11 (quoting Crónica Global, citing the Ayuntamiento)"),
        url=(
            "https://www.xataka.com/magnet/"
            "barcelona-ha-conseguido-bajar-alquileres-ley-vivienda-problema-que-esta-pasando-pisos-disponibles"
        ),
        quote=(
            "Según Crónica Global, con datos del Ayuntamiento, los pisos que se "
            "alquilan en Barcelona miden de media 71,1 metros cuadrados, un 5,2% "
            "menos que hace dos años."
        ),
        proposition=(
            "Los pisos que se alquilan en Barcelona ciudad miden de media 71,1 m², un "
            "5,2% menos que dos años antes."
        ),
        missing="surface_m2",
        unverifiable=(
            "El registro de fianzas no publica superficie —no hay columna de m²— así "
            "que ni el 71,1 ni el −5,2% son decidibles aquí. Es la misma carencia que "
            "impide leer la renta por m² en xataka-bcn-renta-44."
        ),
        sources=("incasol",),
        caveats=(
            "Es el dato que decide qué significa la caída de la renta mensual: con "
            "mensualidad −4,4% y superficie −5,2%, la aritmética de las dos cifras que "
            "cita la propia pieza da una renta por m² al alza (~+0,9%). La pieza lo "
            "dice ella misma —«ese descenso es de la mensualidad, no del metro "
            "cuadrado»—; este repo no puede sustituir al Ayuntamiento en medirla.",
        ),
    ),
    Record(
        id="eldiario-temporada-caiguda",
        source="eldiario.es, 2026-11-02 (citing Incasòl deposit data)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "Los contratos de alquiler de temporada cayeron un 40,2% en el segundo "
            "trimestre de 2026 respecto al mismo periodo del año anterior. […] Esta "
            "norma tuvo efectos visibles ya en el primer trimestre de este año, cuando "
            "se registró una bajada del 32%."
        ),
        proposition=(
            "2T2026 vs 2T2025: los contratos de alquiler de temporada cayeron un 40,2%; "
            "en 1T2026, la bajada fue del 32%."
        ),
        checks=(
            Check(
                "contratos de temporada 2T2025→2T2026 %",
                f"select 100.0 * {_cat_seasonal('2026Q2')} / {_cat_seasonal('2025Q2')} - 100.0",
                -40.2,
                0.05,
            ),
            Check(
                "contratos de temporada 1T2025→1T2026 %",
                f"select 100.0 * {_cat_seasonal('2026Q1')} / {_cat_seasonal('2025Q1')} - 100.0",
                -32.0,
                0.5,
            ),
        ),
        context_checks=(
            # The composition the causal reading needs beside it: the fall
            # starts at the 3T2025 peak, a quarter before the seasonal-let
            # norm (18 December 2025) existed.
            Check(
                "altas de temporada 3T2025 (el pico de la serie)",
                _cat_seasonal("2025Q3"),
                5072,
            ),
            Check(
                "altas de temporada 4T2025 (antes de la norma del 18-12-2025)",
                _cat_seasonal("2025Q4"),
                1486,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Ninguno de los dos porcentajes reproduce a la precisión con la que se "
            "imprimen: el registro da −40,48% (redondea a −40,5, no a −40,2) y −32,69% "
            "(redondea a −33). Ambos fallan en la misma dirección y por menos de 0,7 "
            "puntos, como si el extracto del Govern tuviera alguna temporada de más en "
            "2025 o de menos en 2026; el workbook clavado aquí es el que la Generalitat "
            "publica, y da lo que da. El titular de la propia pieza («un 40%», ver "
            "eldiario-temporada-titol) sí pasa a su precisión.",
            "«Tuvo efectos visibles ya en el primer trimestre» es atribución, no "
            "aritmética, y este registro no la califica. Lo que el registro sí fija: la "
            "caída empieza en el pico de 3T2025 (5.072 altas), y el primer saldo "
            "negativo es 4T2025 —un trimestre cuyas trece semanas preceden a la norma "
            "de temporada (ver economista-temporada-primer-descenso)—, así que la "
            "serie empezó a caer antes de que la ley existiera.",
        ),
    ),
    Record(
        id="eldiario-temporada-titol",
        source="eldiario.es, 2026-11-02 (citing Incasòl deposit data)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "Los alquileres de temporada caen un 40% en Catalunya tras la aprobación de "
            "la ley que regula sus precios"
        ),
        proposition=("2T2026 vs 2T2025: los contratos de alquiler de temporada cayeron un 40%."),
        checks=(
            Check(
                "contratos de temporada 2T2025→2T2026 %",
                f"select 100.0 * {_cat_seasonal('2026Q2')} / {_cat_seasonal('2025Q2')} - 100.0",
                -40.0,
                0.5,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El mismo número que en el cuerpo de la pieza (eldiario-temporada-caiguda), "
            "impreso a la precisión del titular: −40,48% redondea a −40 y pasa, mientras "
            "que el «40,2%» del cuerpo falla. La precisión es parte de la afirmación.",
            "«Alquileres de temporada» son aquí contratos —el cuerpo de la pieza lo "
            "define: depósitos de fianza—, no precios: el registro no publica renta de "
            "temporada, así que una lectura de precio sería INDECIDIBLE. «Tras la "
            "aprobación de la ley» es cronología de la pieza, no un veredicto causal: "
            "la serie empezó a caer el trimestre anterior a la norma.",
        ),
    ),
    Record(
        id="eldiario-temporada-saldo-963",
        source="eldiario.es, 2026-11-02 (citing Incasòl deposit data)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "Los datos constatan que se han registrado 963 contratos de temporada menos "
            "en el conjunto de Catalunya."
        ),
        proposition="2T2026: el saldo de los contratos de temporada (altas menos bajas) fue −963.",
        checks=(
            ArtifactCheck(
                "saldo de temporada 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "temporada_saldo_2026Q2", "balance"),
                -963,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Reproduce exactamente: −963 (1.891 altas, 2.854 bajas). Es la misma "
            "convención que el «1.233 contratos menos» de economista-temporada-primer-"
            "descenso: «menos» es el saldo neto del trimestre, no la caída interanual de "
            "altas, que es −1.286 (el −40,48% de eldiario-temporada-caiguda).",
            "La frase siguiente —que «muchos de estos pisos se han pasado a alquiler "
            "de habitaciones»— no tiene serie clavada (el registro no distingue "
            "habitaciones), así que el trasvase que la consellera describe no es "
            "decidible aquí.",
        ),
    ),
    Record(
        id="eldiario-tensio-interanual",
        source="eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "En el conjunto de las zonas tensionadas -que son aquellas en las que se "
            "aplica el tope- la crecida de precios ha sido de un 2,6% interanual"
        ),
        proposition=(
            "2T2025→2T2026: la renta media de los contratos nuevos subió un 2,6% en los "
            "municipios tensionados."
        ),
        checks=(
            Check(
                "zonas tensionadas (dos oleadas, 271 municipios) interanual %",
                _cat_rent("wave in (1, 2)", "2025Q2", "2026Q2"),
                2.6,
                0.05,
            ),
        ),
        contrast_checks=(
            Check(
                "sólo oleada 1 (140 municipios) interanual %",
                _cat_rent("wave = 1", "2025Q2", "2026Q2"),
                2.7454,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt"),
        caveats=(
            "Reproduce a la décima con la que se imprime: +2,60% ponderado por "
            "contratos, contando las dos oleadas del ZMRT (con la oleada 1 sola, "
            "+2,75%). Es la primera vez que la cifra tensionada de la Generalitat "
            "reproduce en el marco interanual: las anteriores —+0,7%, +1,6%, +0,8%— "
            "eran ventanas desde marzo de 2024.",
            "La frase construye una comparación con la inflación («todavía por debajo "
            "de la inflación, que se sitúa en el 3,2%») que este registro separa en "
            "eldiario-inflacio-32: el 3,2% no es decidible aquí.",
        ),
    ),
    Record(
        id="eldiario-inflacio-32",
        source="eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote="todavía por debajo de la inflación, que se sitúa en el 3,2%",
        proposition="La inflación se sitúa en el 3,2% (interanual catalán, 2T2026).",
        checks=(
            Check(
                "IPC Cataluña, interanual del último mes del 2T2026 (junio) %",
                _ipc_month_sql("Cataluña", 2026, 6),
                3.2,
                0.05,
            ),
            Check(
                "IPC Cataluña, media interanual del 2T2026 %",
                _ipc_quarter_mean_sql("Cataluña", 2026, 2),
                3.2,
                0.05,
            ),
        ),
        contrast_checks=(
            Check(
                "IPC Cataluña, interanual de septiembre de 2026 (la pieza es de noviembre) %",
                _ipc_month_sql("Cataluña", 2026, 9),
                4.549,
                0.05,
            ),
            Check(
                "lo que la frase compara: zonas tensionadas interanual %",
                _cat_rent("wave in (1, 2)", "2025Q2", "2026Q2"),
                2.6042,
                0.05,
            ),
        ),
        sources=("ipc_mensual", "incasol"),
        caveats=(
            "El 3,2% vale para junio (3,1603: imprime 3,2) y no para el trimestre, cuya "
            "media es 3,07%. La frase dice «se sitúa», que es un nivel de trimestre, y "
            "el único mes que lo sostiene es el último — media punto, PARTIAL.",
            "La comparación —«todavía por debajo de la inflación»— sí se decide: las "
            "zonas tensionadas suben +2,60% interanual frente al +3,07% del IPC catalán "
            "del 2T2026 y al +4,55% de septiembre. El alquiler regulado queda por debajo "
            "de la inflación catalana, pero por debajo de una inflación que en la fecha "
            "de la pieza ya es del 4,5%, no del 3,2%.",
        ),
    ),
    Record(
        id="eldiario-bcn-interanual",
        source="eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote="En Barcelona, la subida es del 0,5%",
        proposition=(
            "2T2025→2T2026: la renta media de los contratos nuevos subió un 0,5% en "
            "Barcelona ciudad."
        ),
        checks=(
            Check(
                "renta Barcelona ciudad interanual %",
                _cat_rent(BCN, "2025Q2", "2026Q2"),
                0.5,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Reproduce: +0,47% (1.135,55 → 1.140,89 €). El hallazgo es el signo: en todas "
            "las ventanas auditadas hasta ahora Barcelona caía (−6,4%, −8,9%, −2,7%, "
            "−4,4%); en la interanual de 2T2026 la renta de los contratos nuevos ya "
            "sube, aunque sea menos que la inflación.",
        ),
    ),
    Record(
        id="eldiario-sin-tope-11",
        source="eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote="y, por contra, en el conjunto de las zonas no tensionadas, ha sido del 11%.",
        proposition=(
            "2T2025→2T2026: la renta media de los contratos nuevos subió un 11% en los "
            "municipios sin tope."
        ),
        checks=(
            Check(
                "municipios sin tope, interanual (el marco de la propia frase) %",
                _cat_rent("wave = 0", "2025Q2", "2026Q2"),
                11.0,
                0.5,
            ),
        ),
        contrast_checks=(
            Check(
                "municipios sin tope, 1T2024→4T2025 (la ventana de El Economista) %",
                _cat_rent("wave = 0", "2024Q1", "2025Q4"),
                12.4496,
                0.05,
            ),
            Check(
                "municipios sin tope, 1T2024→2T2026 (la ventana de Xataka) %",
                _cat_rent("wave = 0", "2024Q1", "2026Q2"),
                13.8087,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt"),
        caveats=(
            "El marco de la frase es interanual —su propio 2,6% tensionado y 0,5% de "
            "Barcelona reproducen como interanuales (eldiario-tensio-interanual, "
            "eldiario-bcn-interanual)— y en ese marco el registro da +5,35% para las "
            "zonas sin tope: el 11% falla por 5,65 puntos.",
            "El 11% tampoco reproduce en ninguna ventana del tope ensayada: +12,45% "
            "(1T2024→4T2025) y +13,81% (1T2024→2T2026). Es la cifra «sin tope» que la "
            "propia Generalitat imprimió para la ventana desde marzo de 2024 (Xataka "
            "la citó como «+11% en los que quedan fuera», ver xataka-zones-"
            "tensionades), injertada aquí en una frase interanual. Tercer vintage del "
            "hueco «sin tope» —y el primero en que el marco es inconsistente dentro "
            "de la propia frase.",
        ),
    ),
    Record(
        id="eldiario-nivel-cat-877",
        source="eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote="Actualmente, el precio medio es de 877 euros en Catalunya",
        proposition=(
            "2T2026: el precio medio de los contratos nuevos de alquiler en Cataluña es "
            "de 877 €/mes."
        ),
        missing="unsuppressed",
        unverifiable=(
            "Reproducir el 877 requiere el agregado sin supresión que publica la "
            "Generalitat: el registro clavado suprime la renta de los municipios con "
            "pocos contratos (781 contratos en 2T2026), así que la media sobre todos "
            "los depósitos no es calculable aquí (el mismo estimando que "
            "economista-nivel-884)."
        ),
        contrast_checks=(
            Check(
                "media ponderada de los municipios publicados 2T2026 (€/mes)",
                _cat_level("1=1", "2026Q2", 2),
                884.84,
                0.05,
            ),
            Check(
                "contratos en municipios con renta suprimida 2T2026",
                (
                    f"(select sum(contractes) from '{CAT}' "
                    "where quarter_label='2026Q2' and lloguer_eur is null)"
                ),
                781,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El nivel clavado sobre los municipios publicados es 884,84 €, 7,84 € por "
            "encima del citado. Para que el 877 cierre, los 781 contratos suprimidos "
            "tendrían que promediar ~619 €/mes: por debajo de la mediana publicada "
            "(681,89 €), pero plausible para los municipios más pequeños. El dato es "
            "consistente con el registro, no reproducible desde él.",
        ),
    ),
    Record(
        id="eldiario-nivel-bcn-1140",
        source="eldiario.es, 2026-11-02 (citing the Govern's 2T2026 analysis of Incasòl deposits)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote="y de 1.140 en Barcelona.",
        proposition=(
            "2T2026: el precio medio de los contratos nuevos en Barcelona ciudad es de 1.140 €/mes."
        ),
        checks=(
            Check(
                "nivel Barcelona ciudad 2T2026 (€/mes)",
                _cat_level(BCN, "2026Q2", 2),
                1140.0,
                0.5,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El registro da 1.140,89 €, que redondea a 1.141: el «1.140» trunca, el mismo "
            "modo de fallo que el «866» de El País (elpais-tensio-detall). El verbo "
            "importa: Xataka, sobre el mismo registro y el mismo trimestre, escribió "
            "«rondaría los 1.140» y pasó — «rondar» admite los 0,89 €; «es de» no los "
            "admite (ver xataka-bcn-renta-44).",
        ),
    ),
    Record(
        id="eldiario-contrafactual-89-106",
        source="eldiario.es, 2026-11-02 (quoting the Govern's counterfactual estimate)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "según estimaciones elaboradas por el Govern, el tope de precios ha "
            "conseguido que estos sean entre un 8,9% y un 10,6% menor de lo que "
            "habrían sido sin la ley."
        ),
        proposition=(
            "El tope ha conseguido que los precios sean entre un 8,9% y un 10,6% menores "
            "de lo que habrían sido sin la ley."
        ),
        missing="counterfactual",
        unverifiable=(
            "«Habrían sido sin la ley» es un contrafactual: no es aritmética sobre una "
            "serie clavada, sino el modelo de la Generalitat, que este repo no fija. La "
            "regla del punto medio (xataka-cigna-temporada) nunca llega a aplicarse: no "
            "hay serie contra la que comprobar 9,75 ± 0,85."
        ),
        contrast_checks=(
            # This repo's own estimate of the same policy, read from the
            # artifact rather than retyped: the claim is about the cap's
            # effect, so the DiD belongs beside it - never in the verdict.
            ArtifactCheck(
                "DiD del registro, ATT %",
                "zmrt_national.json",
                ("register_quarterly", "att_pct"),
                -6.83,
                0.005,
            ),
            ArtifactCheck(
                "DiD del registro, efectos fijos de comarca %",
                "zmrt_national.json",
                ("register_quarterly", "twfe_comarca", "pct"),
                -5.73,
                0.005,
            ),
            ArtifactCheck(
                "DiD del registro, panel equilibrado %",
                "zmrt_national.json",
                ("register_quarterly", "balanced", "att_pct"),
                -7.56,
                0.005,
            ),
        ),
        sources=("did",),
        caveats=(
            "La estimación propia de este repo sobre el mismo registro —−6,83% (t "
            "−12,87), −5,73% con efectos fijos de comarca, −7,56% en panel "
            "equilibrado— queda por debajo del rango del Govern (8,9%–10,6%), con "
            "ventana y estimando distintos: no lo refuta y no lo confirma. El "
            "veredicto del DiD sigue siendo DIRECTIONAL_ONLY: con una sola CCAA "
            "tratada, la regla se niega a poner precio a su propia SE "
            "(docs/explorations/zmrt_national.md).",
            "«La ley funciona» es evaluación, no aritmética: los veredictos cubren la "
            "frase, no la valoración de la política que la acompaña.",
        ),
    ),
    Record(
        id="eldiario-metro-quadrat",
        source="eldiario.es, 2026-11-02 (quoting the Govern's counterfactual estimate)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "Si se analiza por provincias, la estimación ilustra que el precio por metro "
            "cuadrado es 11 euros menor de lo que habría sido en Barcelona; 13 en "
            "Girona; 9 en Tarragona y 22 en Lleida."
        ),
        proposition=(
            "El precio por m² de los contratos nuevos es 11 € menor de lo que habría "
            "sido en Barcelona, 13 en Girona, 9 en Tarragona y 22 en Lleida."
        ),
        missing="surface_m2",
        unverifiable=(
            "Dos carencias en una: es un contrafactual («de lo que habría sido», el "
            "modelo del Govern, no clavado) y va en euros por metro cuadrado — el "
            "registro de fianzas no publica superficie (xataka-superficie-711). "
            "Ninguno de los cuatro números es decidible aquí."
        ),
        sources=("incasol",),
        caveats=(
            "Es la misma columna ausente que recorre todo el debate del tope: sin m², "
            "ni la renta por metro cuadrado ni su contrafactual son imprimibles desde "
            "el registro. La serie que los decidiría —superficie de los contratos "
            "nuevos— no la publica nadie que este repo clave.",
        ),
    ),
    Record(
        id="eldiario-saldo-dos-anys",
        source="eldiario.es, 2026-11-02 (quoting Sílvia Paneque on the cap's second anniversary)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "asegurando que en los dos años que hace que está en vigor se han registrado "
            "unas 2.000 viviendas más en el mercado, con 23.506 contratos más."
        ),
        proposition=(
            "Desde la entrada en vigor del tope (marzo de 2024) hasta 2T2026, el saldo "
            "del registro de alquiler habitual de Cataluña fue +23.506 contratos."
        ),
        checks=(
            ArtifactCheck(
                "saldo habituales Cataluña 2T2024→2T2026 (los nueve trimestres en vigor)",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2024Q2_2026Q2", "balance"),
                23506,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "El workbook de la Generalitat —el publicado— suma +23.503 sobre los nueve "
            "trimestres plenamente en vigor (2T2024–2T2026); el 23.506 citado queda a 3 "
            "contratos (0,01%). Dirección y orden son exactos, pero un entero exacto de "
            "una serie discreta tiene tolerancia 0 (la misma regla que el 27.716 de "
            "idealista: ver idealista-27716). El origen plausible es un extracto "
            "ligeramente revisado después de la pieza; las ventanas vecinas están más "
            "lejos (30.929 contando 1T2024; 20.991 hasta 1T2026).",
        ),
    ),
    Record(
        id="eldiario-vivendes-2000",
        source="eldiario.es, 2026-11-02 (quoting Sílvia Paneque on the cap's second anniversary)",
        url=(
            "https://www.eldiario.es/catalunya/"
            "alquileres-temporada-caen-40-catalunya-aprobacion-ley-regula-precios_1_13610760.html"
        ),
        quote=(
            "asegurando que en los dos años que hace que está en vigor se han registrado "
            "unas 2.000 viviendas más en el mercado"
        ),
        proposition=(
            "En los dos años de vigencia del tope, hay unas 2.000 viviendas más en el "
            "mercado de alquiler."
        ),
        missing="stock",
        unverifiable=(
            "«Viviendas en el mercado» es un parque: los workbooks clavados publican "
            "flujos (altas y bajas), nunca un nivel de contratos vigentes. Es la misma "
            "carencia de los 3.112 «vigentes» (EFE, El País) y de los 206.400→212.400 "
            "de Xataka: la cara del flujo está clavada, la del parque no la publica "
            "nadie."
        ),
        contrast_checks=(
            ArtifactCheck(
                "el flujo clavado sobre la ventana de la propia frase: saldo habituales "
                "2T2024→2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2024Q2_2026Q2", "balance"),
                23503,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Los dos números de la frase apuntan en la misma dirección pero viven a "
            "distinto lado de la línea flujo/parque: +23.503 es un saldo del registro "
            "—flujo clavado—, y «2.000 viviendas más» es una afirmación sobre el "
            "parque que ningún workbook publicado permite comprobar.",
        ),
    ),
    Record(
        id="publico-nivel-cat-877-81",
        source="Público, 2026-11-02 (citing the Departament de Territori on Incasòl deposits)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "según las fianzas depositadas en el Institut Català del Sòl (Incasòl), "
            "el precio medio de los alquileres firmados entre abril y junio de 2026 "
            "se situó en 877,81 euros mensuales en Catalunya, un 2,7% más que un año "
            "atrás pero apenas ocho euros más que los registrados en el primer "
            "trimestre de 2024, el último antes de la entrada en vigor del tope de "
            "precios."
        ),
        proposition=(
            "2T2026: el precio medio de los contratos nuevos en Cataluña fue 877,81 "
            "€/mes; +2,7% interanual y +8 € sobre 1T2024."
        ),
        missing="unsuppressed",
        unverifiable=(
            "Los tres números son el agregado sin supresión de la Generalitat: el "
            "registro clavado suprime la renta de los municipios con pocos contratos "
            "(781 en 2T2026), así que ni el nivel, ni el interanual, ni los «ocho "
            "euros» son calculables aquí (el mismo estimando que "
            "eldiario-nivel-cat-877 y economista-nivel-884)."
        ),
        contrast_checks=(
            Check(
                "media ponderada de los municipios publicados 2T2026 (€/mes)",
                _cat_level("1=1", "2026Q2", 2),
                884.84,
                0.05,
            ),
            Check(
                "media ponderada de los municipios publicados 1T2024 (€/mes)",
                _cat_level("1=1", "2024Q1", 2),
                874.62,
                0.05,
            ),
            Check(
                "interanual sobre los municipios publicados %",
                _cat_rent("1=1", "2025Q2", "2026Q2"),
                2.8609,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El nivel clavado sobre los municipios publicados es 884,84 € (7,03 € por "
            "encima del citado), el de 1T2024 es 874,62 € y su deriva interanual es "
            "+2,86%, cerca del 2,7% citado pero sobre otro estimando. Los «ocho "
            "euros» implican un 1T2024 de ~869,8 €, también por debajo del clavado "
            "(874,62): con los suprimidos promediando menos, todos los números de la "
            "frase son consistentes con el registro sin ser reproducibles desde él.",
            "El titular de la propia pieza redondea bien donde eldiario truncó: 877,81 "
            "redondea a 878 —lo que imprime el subtítulo de Público— y eldiario "
            "imprimió «877» (ver eldiario-nivel-cat-877). Mismo dato, mismo día, dos "
            "salidas.",
        ),
    ),
    Record(
        id="publico-bcn-44-11409",
        source="Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "En Barcelona, desde la aplicación del tope el precio medio de los nuevos "
            "contratos de alquiler ha caído en un 4,4% y ahora es de 1.140,9 euros"
        ),
        proposition=(
            "1T2024→2T2026 en Barcelona ciudad: la renta media de los contratos "
            "nuevos cayó un 4,4% y es de 1.140,9 €/mes."
        ),
        checks=(
            Check(
                "renta Barcelona ciudad 1T2024→2T2026 %",
                _cat_rent(BCN, "2024Q1", "2026Q2"),
                -4.4,
                0.05,
            ),
            Check(
                "nivel Barcelona ciudad 2T2026 (€/mes)",
                _cat_level(BCN, "2026Q2", 1),
                1140.9,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Reproduce: −4,41% y 1.140,9 € (el registro da 1.140,89). Es el mismo "
            "par que Xataka imprimió como «ha caído un 4,4%… rondaría los 1.140 "
            "euros» (xataka-bcn-renta-44). Tres salidas, mismo registro, tres "
            "precisiones: Xataka pasó con «rondaría», eldiario falló con el «es de "
            "1.140» truncado (eldiario-nivel-bcn-1140) y Público imprime el nivel a "
            "la décima y pasa.",
            "«Desde la aplicación del tope» es una ventana (base 1T2024, el último "
            "trimestre antes del 16 de marzo de 2024), no un contrafactual: la caída "
            "es aritmética sobre el registro, y el veredicto cubre eso, no la "
            "atribución.",
        ),
    ),
    Record(
        id="publico-tensio-07-894",
        source="Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "en el conjunto de zonas tensionadas las rentas han subido un 0,7%, hasta los 894 euros"
        ),
        proposition=(
            "1T2024→2T2026 en los municipios tensionados: la renta media de los "
            "contratos nuevos subió un 0,7%, hasta 894 €/mes."
        ),
        checks=(
            Check(
                "zonas tensionadas (dos oleadas, 271 municipios) 1T2024→2T2026 %",
                _cat_rent("wave in (1, 2)", "2024Q1", "2026Q2"),
                0.7,
                0.05,
            ),
            Check(
                "nivel zonas tensionadas 2T2026 (€/mes)",
                _cat_level("wave in (1, 2)", "2026Q2", 0),
                894,
                0.5,
            ),
        ),
        contrast_checks=(
            Check(
                "IPC Cataluña, deriva entre medias anuales 2024→2025 %",
                (
                    "select 100.0 * (select ipc from ipc_anual where territorio='Cataluña' "
                    "and anyo=2025) / (select ipc from ipc_anual where territorio='Cataluña' "
                    "and anyo=2024) - 100.0"
                ),
                2.4443,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt", "ipc"),
        caveats=(
            "Reproduce: +0,71% y 894,46 € (redondea a 894). El +0,7% es la cifra que "
            "Xataka citó del balance a dos años y que El País imprimió como +0,8% "
            "«durante la vigencia de esa norma» — la misma construcción de la "
            "Generalitat en tres salidas (xataka-zones-tensionades, "
            "elpais-topes-08).",
            "«Contener las rentas» es la lectura: +0,71% en dos años queda por debajo "
            "de la deriva anual del IPC catalán clavado (+2,44% entre 2024 y 2025), y "
            "eso es lo que el contraste fija. El veredicto cubre los dos números, no "
            "la valoración.",
        ),
    ),
    Record(
        id="publico-sin-tope-584-648",
        source="Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "En cambio, en las zonas sin tope las rentas han pasado de 584 euros el "
            "primer trimestre del 2024 a 648,2 euros mensuales, es decir, un incremento "
            "del 11%."
        ),
        proposition=(
            "1T2024→2T2026 en los municipios sin tope: la renta media de los "
            "contratos nuevos pasó de 584 a 648,2 €/mes (+11%)."
        ),
        missing="unsuppressed",
        unverifiable=(
            "Los dos niveles son el agregado sin supresión: las zonas sin tope son "
            "donde más suprime el registro (708 contratos en 2T2026), así que ni 584, "
            "ni 648,2 ni su ratio son calculables aquí. El 11% es aritmética interna "
            "de la propia frase (648,2/584 = +10,99%) sobre dos niveles que este repo "
            "no puede imprimir."
        ),
        contrast_checks=(
            Check(
                "municipios sin tope sobre los publicados, 1T2024→2T2026 %",
                _cat_rent("wave = 0", "2024Q1", "2026Q2"),
                13.8087,
                0.05,
            ),
            Check(
                "nivel sin tope sobre los publicados 1T2024 (€/mes)",
                _cat_level("wave = 0", "2024Q1", 2),
                577.17,
                0.05,
            ),
            Check(
                "nivel sin tope sobre los publicados 2T2026 (€/mes)",
                _cat_level("wave = 0", "2026Q2", 2),
                656.87,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Esta frase es la resolución del patrón «sin tope»: los 584→648,2 (+11%) "
            "son la construcción de la Generalitat sobre su agregado sin supresión, "
            "coherente internamente, y no reproducible aquí. Sobre los municipios "
            "publicados el mismo registro da 577,17→656,87 € (+13,81%). Los tres "
            "vintages del hueco —+9,4% de El Economista, +11% de Xataka y de "
            "eldiario— son esta misma cifra sobre ventanas y extractos distintos; el "
            "de eldiario la injertó además en un marco interanual donde el registro "
            "da +5,35% (eldiario-sin-tope-11).",
            "Lo que sobrevive a toda construcción: en el mismo periodo las zonas sin "
            "tope suben un orden de magnitud más que las tensionadas (+13,8% frente a "
            "+0,7% sobre los publicados). La dirección del contraste no depende del "
            "agregado.",
        ),
    ),
    Record(
        id="publico-saldo-23512",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "Desde la declaración de zonas tensionadas, el parque de alquiler ha "
            "aumentado en 23.512 contratos"
        ),
        proposition=(
            "Desde la entrada en vigor del tope hasta 2T2026, el saldo del registro de "
            "alquiler habitual de Cataluña fue +23.512 contratos."
        ),
        checks=(
            ArtifactCheck(
                "saldo habituales Cataluña 2T2024→2T2026 (los nueve trimestres en vigor)",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2024Q2_2026Q2", "balance"),
                23512,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "El workbook de la Generalitat suma +23.503 sobre los nueve trimestres "
            "plenamente en vigor; el 23.512 citado queda a 9 contratos. Es el mismo "
            "estimando que eldiario imprimió como 23.506 (eldiario-saldo-dos-anys): "
            "dos salidas del mismo día citan la misma cifra del Govern con 6 de "
            "diferencia entre sí, y las dos quedan a 3 y a 9 del dato publicado. Un "
            "entero exacto de una serie discreta tiene tolerancia 0; el origen "
            "plausible es un extracto interno revisado después del workbook, que "
            "ninguna serie clavada puede arbitrar.",
        ),
    ),
    Record(
        id="publico-parque-800",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote="actualmente el parque de alquiler supera las 800.000 viviendas",
        proposition="El parque de alquiler de Cataluña supera las 800.000 viviendas.",
        missing="stock",
        unverifiable=(
            "Un parque es un nivel de contratos vigentes: los workbooks clavados "
            "publican flujos (altas y bajas), nunca un nivel. Es la carencia "
            "recurrente del lado del parque (3.112 «vigentes», 206.400→212.400, "
            "«más de 850.000»)."
        ),
        contrast_checks=(
            ArtifactCheck(
                "el flujo clavado sobre la ventana del tope: saldo habituales 2T2024→2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2024Q2_2026Q2", "balance"),
                23503,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Es la cuarta cifra de parque que la audición acumula, y la segunda de la "
            "propia Generalitat en el mismo mes: Xataka citó «más de 850.000, máximo "
            "histórico» (xataka-bcn-parque-activo) y Público imprime ahora «supera las "
            "800.000». Ninguna es computable desde los workbooks publicados, y las dos "
            "del Govern difieren entre sí en 50.000 viviendas — la cara del flujo "
            "está clavada, la del parque nadie la publica en forma auditable.",
        ),
    ),
    Record(
        id="publico-saldo-2t-2512",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "Durante el segundo trimestre de 2026 se ha producido un saldo positivo "
            "de 2.512 contratos firmados"
        ),
        proposition="2T2026: el saldo del registro de alquiler habitual de Cataluña fue +2.512.",
        checks=(
            ArtifactCheck(
                "saldo habituales Cataluña 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2026Q2", "balance"),
                2512,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Reproduce exactamente: +2.512 (26.449 altas, 23.937 bajas) — las mismas "
            "cifras que Xataka citó como contratos firmados y extinguidos "
            "(xataka-govern-saldo). «El número de contratos de alquiler sigue "
            "creciendo» es la lectura de un flujo positivo; el saldo es la medida.",
        ),
    ),
    Record(
        id="publico-temporada-semestre-405",
        source="Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "En este semestre, los contratos de temporada han caído un 40,5% respecto "
            "del mismo semestre del año pasado"
        ),
        proposition=("1S2026 vs 1S2025: los contratos de alquiler de temporada cayeron un 40,5%."),
        checks=(
            Check(
                "contratos de temporada 1S2025→1S2026 %",
                (
                    f"select 100.0 * (select sum(temporada_contractes) from '{CAT}' "
                    "where quarter_label in ('2026Q1', '2026Q2'))"
                    f" / (select sum(temporada_contractes) from '{CAT}' "
                    "where quarter_label in ('2025Q1', '2025Q2')) - 100.0"
                ),
                -40.5,
                0.05,
            ),
        ),
        context_checks=(
            Check(
                "el trimestre: 2T2025→2T2026 %",
                f"select 100.0 * {_cat_seasonal('2026Q2')} / {_cat_seasonal('2025Q2')} - 100.0",
                -40.4784,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El semestre que la frase nombra cae un 36,44% (6.594 → 4.191 depósitos); "
            "el 40,5% impreso es la caída trimestral (−40,48%, 2T2026 contra 2T2025) "
            "puesta en un marco semestral. El subtítulo de la propia pieza lo dice "
            "bien («caen un 40,5% respecto del año pasado»). Es el desliz de ventana "
            "de la familia de eldiario: la cifra existe, el marco que la sostiene no "
            "es el que la frase declara.",
            "La pieza data la regulación de temporada «en vigor el 1 de enero de "
            "2026» (aprobada el 18 de diciembre de 2025): el primer saldo negativo "
            "es 4T2025, anterior a la norma (economista-temporada-primer-descenso), "
            "así que «evidencian que ha funcionado la regulación» es cronología que "
            "la serie no sostiene por sí sola.",
        ),
    ),
    Record(
        id="publico-temporada-963-tercer",
        source="Público, 2026-11-02 (citing the Departament de Territorio on Incasòl deposits)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "durante el segundo trimestre de 2026 se han reducido 963 contratos de "
            "temporada, y se consolida una tendencia decreciente, puesto que es el "
            "tercer trimestre consecutivo de reducción."
        ),
        proposition=(
            "2T2026: el saldo de temporada fue −963, y es el tercer trimestre "
            "consecutivo de saldo negativo."
        ),
        checks=(
            ArtifactCheck(
                "saldo de temporada 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "temporada_saldo_2026Q2", "balance"),
                -963,
            ),
            ArtifactCheck(
                "trimestres consecutivos en negativo hasta 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "temporada_negativos_consecutivos_2026Q2"),
                3,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Reproduce exactamente: −963 (1.891 altas, 2.854 bajas) y la racha es de "
            "tres: 4T2025 (−1.233), 1T2026 (−102) y 2T2026 (−963) son los únicos "
            "trimestres negativos de toda la serie clavada, así que «tercer "
            "consecutivo» se sostiene y la racha es además la única. La convención "
            "«contratos menos» = saldo es la del 1.233 de EFE y del 963 de eldiario.",
        ),
    ),
    Record(
        id="publico-expedients",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "ha incoado 45 expedientes con una propuesta de sanción que sumaría hasta "
            "1,3 millones de euros […] se habrían realizado unas 600 inspecciones, y "
            "hay 50 inspectores en activo de los 100 previstos."
        ),
        proposition=(
            "La Direcció General de Disciplina ha incoado 45 expedientes sancionadores "
            "por 1,3 millones de euros propuestos, tras 600 inspecciones, con 50 de "
            "los 100 inspectores previstos en activo."
        ),
        missing="enforcement",
        unverifiable=(
            "Los expedientes, las sanciones propuestas, las inspecciones y la plantilla "
            "de la Disciplina son series administrativas que este repo no clava: el "
            "registro de fianzas cuenta depósitos, no dossiers ni inspectores. Lo que "
            "decidiría los cuatro números es la publicación de la propia Disciplina, "
            "que no está clavada."
        ),
        sources=("incasol",),
        caveats=(
            "Los 45 expedientes y los 1,3 millones aparecían ya en la pieza de "
            "eldiario del mismo día, tampoco allí decidibles: dos salidas citando la "
            "misma presentación no la vuelven auditable. El operador «con hasta 900 "
            "viviendas» es del mismo tenor.",
        ),
    ),
    Record(
        id="publico-esforc-hipoteca",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "El esfuerzo de las familias para comprar un piso en Catalunya se ha "
            "mantenido estable en los últimos dos años, y el precio de una hipoteca "
            "estaría alrededor del 33% del salario. Por el contrario, en los últimos "
            "dos años, desde la aplicación del tope de alquileres, en Madrid el "
            "esfuerzo para comprar un piso habría pasado del 39% al 42,2% del salario."
        ),
        proposition=(
            "El esfuerzo de compra (hipoteca sobre salario) está en ~33% en Cataluña y "
            "en Madrid pasó del 39% al 42,2% en los dos años del tope."
        ),
        missing="mortgage_effort",
        unverifiable=(
            "El esfuerzo de compra ya tiene dos de sus tres patas clavadas —la "
            "tasación por m², los tipos hipotecarios del Banco de España y la renta "
            "neta del hogar (ADRH)—, pero el ratio necesita además la superficie, el "
            "plazo y la entrada que asumió el Departament, y ninguna fuente los "
            "publica. Con supuestos propios el audit fabricaría el 33%, no lo "
            "reproduciría."
        ),
        contrast_checks=(
            Check(
                "la pata de renta que sí está clavada: renta neta del hogar en Barcelona 2024 (€)",
                f"select renta_eur from '{RENTA_HOGAR}' where codigo = '08019'"
                " and indicador = 'neta_hogar' and anyo = 2024",
                49915,
                0.5,
            ),
        ),
        sources=("tasaciones", "renta_hogar"),
        caveats=(
            "Ni el 33%, ni el 39→42,2% se deciden aquí, pero la carencia es más "
            "estrecha de lo que este registro decía antes: precio de tasación, tipos "
            "y renta del hogar están clavados; lo que falta es la superficie, el "
            "plazo y la entrada con que se construyó el ratio. Un «33% del salario» "
            "sin decir sobre cuántos metros y a cuántos años no es una medida, es un "
            "supuesto con un número al lado.",
        ),
    ),
    Record(
        id="publico-esforc-hipoteca-estable",
        accessed="2026-11-30",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "El esfuerzo de las familias para comprar un piso en Catalunya se ha "
            "mantenido estable en los últimos dos años"
        ),
        proposition=(
            "El esfuerzo de compra en Cataluña se mantuvo estable en los últimos dos "
            "años: precio de tasación por los tipos hipotecarios sobre la renta del "
            "hogar apenas se movió."
        ),
        checks=(
            Check(
                "valor tasado libre de Cataluña 4T2024→4T2025 %",
                (
                    "select 100.0 * (select eur_m2 from valor_tasado_trimestral"
                    " where terr_key='CCATALUNA' and regimen='Libre' and anyo=2025"
                    " and trimestre=4) / (select eur_m2 from valor_tasado_trimestral"
                    " where terr_key='CCATALUNA' and regimen='Libre' and anyo=2024"
                    " and trimestre=4) - 100.0"
                ),
                11.4646,
                0.005,
            ),
            Check(
                "lo que se abarata la cuota con el tipo medio de 2024→2025 %, a 25 años",
                (
                    "with t as (select (select total from tipos_hipoteca_nacional"
                    " where anyo=2025)/100.0 r1, (select total from"
                    " tipos_hipoteca_nacional where anyo=2024)/100.0 r0)"
                    " select 100.0 * ((r1/12.0)/(1-pow(1+r1/12.0,-300)))"
                    " / ((r0/12.0)/(1-pow(1+r0/12.0,-300))) - 100.0 from t"
                ),
                -3.6437,
                0.005,
            ),
            Check(
                "el esfuerzo implícito si la renta crece lo que creció el último año "
                "clavado, 4T2024→4T2025 %",
                (
                    "with b as (select"
                    " (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2025 and"
                    " trimestre=4) / (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2024 and"
                    " trimestre=4) as price,"
                    " (select total from tipos_hipoteca_nacional where anyo=2025)/100.0"
                    " as r1,"
                    " (select total from tipos_hipoteca_nacional where anyo=2024)/100.0"
                    " as r0,"
                    " (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2024 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet'))"
                    " / (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2023 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet')) as income)"
                    " select 100.0 * ((price * ((r1/12.0)/(1-pow(1+r1/12.0,-300))))"
                    " / ((r0/12.0)/(1-pow(1+r0/12.0,-300)))) / income - 100.0 from b"
                ),
                1.6973,
                0.005,
            ),
        ),
        contrast_checks=(
            Check(
                "la renta que haría falta para que el esfuerzo no cambiara %",
                (
                    "with t as (select"
                    " (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2025 and"
                    " trimestre=4) / (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2024 and"
                    " trimestre=4) as price,"
                    " (select total from tipos_hipoteca_nacional where anyo=2025)/100.0"
                    " as r1,"
                    " (select total from tipos_hipoteca_nacional where anyo=2024)/100.0"
                    " as r0)"
                    " select 100.0 * (price * ((r1/12.0)/(1-pow(1+r1/12.0,-300))))"
                    " / ((r0/12.0)/(1-pow(1+r0/12.0,-300))) - 100.0 from t"
                ),
                7.4032,
                0.005,
            ),
            Check(
                "la misma deriva a 30 años %",
                (
                    "with b as (select"
                    " (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2025 and"
                    " trimestre=4) / (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2024 and"
                    " trimestre=4) as price,"
                    " (select total from tipos_hipoteca_nacional where anyo=2025)/100.0"
                    " as r1,"
                    " (select total from tipos_hipoteca_nacional where anyo=2024)/100.0"
                    " as r0,"
                    " (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2024 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet'))"
                    " / (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2023 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet')) as income)"
                    " select 100.0 * ((price * ((r1/12.0)/(1-pow(1+r1/12.0,-360))))"
                    " / ((r0/12.0)/(1-pow(1+r0/12.0,-360)))) / income - 100.0 from b"
                ),
                1.0759,
                0.005,
            ),
            Check(
                "y a 20 años %",
                (
                    "with b as (select"
                    " (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2025 and"
                    " trimestre=4) / (select eur_m2 from valor_tasado_trimestral where"
                    " terr_key='CCATALUNA' and regimen='Libre' and anyo=2024 and"
                    " trimestre=4) as price,"
                    " (select total from tipos_hipoteca_nacional where anyo=2025)/100.0"
                    " as r1,"
                    " (select total from tipos_hipoteca_nacional where anyo=2024)/100.0"
                    " as r0,"
                    " (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2024 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet'))"
                    " / (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2023 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet')) as income)"
                    " select 100.0 * ((price * ((r1/12.0)/(1-pow(1+r1/12.0,-240))))"
                    " / ((r0/12.0)/(1-pow(1+r0/12.0,-240)))) / income - 100.0 from b"
                ),
                2.3647,
                0.005,
            ),
            Check(
                "lo que creció la renta neta del hogar en su último año clavado (2023→2024) %",
                (
                    "select 100.0 * (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2024 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet'))"
                    " / (select avg(renta_eur) from 'data/raw/parquet/"
                    "adrh_renta_municipal.parquet' where indicador='neta_hogar' and"
                    " anyo=2023 and codigo in (select distinct codi from 'data/processed/"
                    "catalonia_rent_control.parquet')) - 100.0"
                ),
                5.6106,
                0.005,
            ),
        ),
        sources=("tasado", "renta_hogar"),
        caveats=(
            "Una afirmación de estabilidad parece no falsable hasta que se le pide el "
            "crecimiento necesario: con el precio de tasación subiendo un 11,46% y los "
            "tipos bajando del 3,27% al 2,93%, el esfuerzo de compra se queda igual "
            "sólo si la renta del hogar crece un 7,40% en el año. Creció un 5,61% en su "
            "último año clavado, así que el ratio derivó un 1,70% —«estable», en efecto, "
            "aunque la deriva va en la dirección de más esfuerzo, no de menos.",
            "La superficie y la entrada no entran: se cancelan al medir un cambio, que es "
            "la razón por la que esta mitad de la frase es decidable y la otra —el 33% "
            "del salario— no. El plazo sí entra, y no es cosmético: con 20 años la "
            "deriva es +2,36% y con 30, +1,08%. «Estable» aguanta en los tres, la "
            "dirección no cambia, y el audit clava los tres plazos en vez de elegir uno "
            "y callarlo.",
            "La ventana de dos años no se puede cerrar: los tipos clavados llegan a 2025 "
            "y el segundo año del tope es 2026. El audit mide el año completo que sí "
            "tiene y dice cuál falta.",
        ),
    ),
    Record(
        id="publico-compraventa-m2",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "En cifras de precio según metro cuadrado, en la provincia de Barcelona "
            "el coste de compra de un piso habría aumentado un 17,6% mientras que en "
            "Madrid se ha subido un 34,5%."
        ),
        proposition=(
            "En los dos años del tope, el coste de compra por m² subió un 17,6% en la "
            "provincia de Barcelona y un 34,5% en Madrid."
        ),
        missing="gov_tx_price",
        unverifiable=(
            "El «coste de compra» que cita el Govern es su serie de precios de "
            "transacción, que este repo no clava: la tasación es una tasación "
            "(€/m² de tasación, no un precio cerrado), y la tasación clavada no "
            "tiene filas de la provincia de Madrid. Ni el 17,6% ni el 34,5% son "
            "decidibles aquí."
        ),
        contrast_checks=(
            Check(
                "tasación libre provincia de Barcelona, 2024→2026 %",
                (
                    "select 100.0 * (select eur_m2 from valor_tasado_anual where "
                    "terr_key='P08' and regimen='Libre' and anyo=2026)"
                    " / (select eur_m2 from valor_tasado_anual where "
                    "terr_key='P08' and regimen='Libre' and anyo=2024) - 100.0"
                ),
                19.0545,
                0.05,
            ),
        ),
        sources=("tasaciones",),
        caveats=(
            "La tasación clavada responde en la ventana y la provincia de la frase: "
            "+19,05% (2.692,8 → 3.205,9 €/m² libre, con dos trimestres publicados de "
            "2026) contra el 17,6% citado — cerca, pero otra serie (una tasación no "
            "es una transacción). Para Madrid la tasación clavada sólo existe a "
            "nivel CCAA (+25,58% 2024→2026), así que el 34,5% queda sin contraste "
            "provincial. Dirección y orden coinciden con lo citado; el estimando no.",
        ),
    ),
    Record(
        id="publico-pisos-venda-18",
        source="Público, 2026-11-02 (quoting the Departament de Territorio)",
        url=(
            "https://www.publico.es/economia/"
            "govern-constata-regulacion-precios-funciona-alquileres-contienen-zonas-"
            "tensionadas-suben-resto-cataluna.html"
        ),
        quote=(
            "Desde datos de Territorio, desde el tercer trimestre de 2023 hasta la "
            "actualidad, la cantidad de pisos en venta en Catalunya habría aumentado "
            "un 18%"
        ),
        proposition=(
            "Desde 3T2023, la cantidad de pisos en venta en Cataluña ha aumentado un 18%."
        ),
        missing="listings",
        unverifiable=(
            "Los pisos en venta son oferta de portal: la misma carencia que los "
            "anuncios de Fedea (xataka-fedea-anuncios), y la tasación clavada mide "
            "valores, no listados. Ninguna serie clavada cuenta anuncios de venta en "
            "Cataluña por trimestre."
        ),
        sources=("tasaciones",),
        caveats=(
            "No hay contraste posible: el registro de fianzas cuenta alquileres, la "
            "tasación cuenta valores de tasación, y los anuncios de venta no los "
            "cuenta nadie que este repo clave. La serie que lo decidiría es la de "
            "oferta publicada (portales o Registradores), que no está clavada.",
        ),
    ),
    Record(
        id="abc-saldo-88",
        source="ABC, 2026-11-02 (citing Incasòl deposit data)",
        url=(
            "https://www.abc.es/espana/cataluna/"
            "saldo-pisos-alquiler-barcelona-sigue-estancado-solo-20261102144804-nt.html"
        ),
        quote=(
            "Los datos del segundo trimestre del mercado de la vivienda en Cataluña "
            "registrados en el Incasòl señalan que en Barcelona se firmaron 7.845 "
            "nuevos contratos de alquiler y se dieron de baja 7.757. El saldo es "
            "positivo en solo 88 contratos, la cifra más baja en un segundo trimestre "
            "desde 2019."
        ),
        proposition=(
            "2T2026 en Barcelona ciudad: 7.845 contratos nuevos, 7.757 bajas, saldo "
            "+88 — y es el saldo de segundo trimestre más bajo desde 2019."
        ),
        checks=(
            ArtifactCheck(
                "altas de fianza Barcelona 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_2026Q2", "entries"),
                7845,
            ),
            ArtifactCheck(
                "bajas de fianza Barcelona 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_2026Q2", "cancellations"),
                7757,
            ),
            ArtifactCheck(
                "saldo Barcelona 2T2026",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_2026Q2", "balance"),
                88,
            ),
            ArtifactCheck(
                "el saldo de 2T más bajo de la serie clavada (la afirmación: 88)",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_min_2T_2019_2026"),
                88,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Tres de cuatro reproducen exactamente: 7.845 altas, 7.757 bajas y saldo "
            "+88, del workbook de la Generalitat. El superlativo no: el saldo de 2T "
            "más bajo de la serie clavada (2019–2026) es el −2.452 de 2020, el "
            "trimestro pandémico — 88 es el más bajo de los segundos trimestres "
            "positivos, y el más bajo desde 2021, pero la frase dice «desde 2019» y "
            "la serie se niega. Es el modo de fallo superlativo por exceso de "
            "memoria corta: la cifra es más extrema todavía de lo que la pieza "
            "afirma.",
            "El titular de la propia pieza («solo 88 nuevos contratos») nombra mal "
            "el número que acierta: 88 es el saldo neto —el cuerpo de la pieza lo "
            "define bien—, no los contratos nuevos, que son 7.845. La pieza bloquea "
            "el acceso automatizado; las citas se fijan de su texto indexado.",
        ),
    ),
    Record(
        id="abc-tercers-negatius",
        source="ABC, 2026-11-02 (citing Incasòl deposit data)",
        url=(
            "https://www.abc.es/espana/cataluna/"
            "saldo-pisos-alquiler-barcelona-sigue-estancado-solo-20261102144804-nt.html"
        ),
        quote=(
            "Todos los trimestres muestran un freno en la oferta desde 2022-2023 y "
            "los terceros periodos de cada año ya dan saldos negativos en los dos "
            "últimos años. En 2025, -244 contratos (de restar las altas y las bajas "
            "en el Incasòl) y en 2024, -58 contratos."
        ),
        proposition=(
            "En Barcelona ciudad, el saldo del tercer trimestre fue −244 en 2025 y "
            "−58 en 2024: los dos últimos años, negativo."
        ),
        checks=(
            ArtifactCheck(
                "saldo Barcelona 3T2025",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_2025Q3", "balance"),
                -244,
            ),
            ArtifactCheck(
                "saldo Barcelona 3T2024",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_2024Q3", "balance"),
                -58,
            ),
            ArtifactCheck(
                "terceros trimestres en negativo entre los dos últimos años",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "barcelona_habitual_3T_negativos_2024_2025"),
                2,
            ),
        ),
        sources=("incasol_saldos",),
        caveats=(
            "Reproduce exactamente: −244 (7.855 altas, 8.099 bajas) y −58 (7.484 "
            "altas, 7.542 bajas), y los dos terceros trimestres de los dos últimos "
            "años son los negativos. El matiz que la frase no dice: 3T2020 también "
            "fue negativo (−1.952, pandemia), así que «ya» no significa "
            "inédito — significa nuevo fuera de la anomalía pandémica.",
        ),
    ),
    Record(
        id="abc-interanual-govern",
        source="ABC, 2026-11-02 (citing the Departament de Territorio's 2T2026 presentation)",
        url=(
            "https://www.abc.es/espana/cataluna/"
            "saldo-pisos-alquiler-barcelona-sigue-estancado-solo-20261102144804-nt.html"
        ),
        quote=(
            "Siempre según Incasòl, el incremento medio de las zonas tensionadas, en "
            "el mismo periodo, es decir, en el segundo trimestre de un año a otro, "
            "es del 2,62% y en las no tensionadas del 4,14%."
        ),
        proposition=(
            "2T2025→2T2026: la renta media subió un 2,62% en las zonas tensionadas y "
            "un 4,14% en las no tensionadas."
        ),
        missing="unsuppressed",
        unverifiable=(
            "Son los interanuales del agregado sin supresión del Govern (73 y 708 "
            "contratos suprimidos en 2T2026 en zonas tensionadas y sin tope): el "
            "registro clavado no publica esas rentas, así que ni el 2,62% ni el "
            "4,14% son calculables aquí (el mismo estimando que "
            "publico-sin-tope-584-648)."
        ),
        contrast_checks=(
            Check(
                "zonas tensionadas interanual sobre los municipios publicados %",
                _cat_rent("wave in (1, 2)", "2025Q2", "2026Q2"),
                2.6042,
                0.05,
            ),
            Check(
                "zonas sin tope interanual sobre los municipios publicados %",
                _cat_rent("wave = 0", "2025Q2", "2026Q2"),
                5.3491,
                0.05,
            ),
        ),
        sources=("incasol", "zmrt"),
        caveats=(
            "El contraste tensionado queda a 0,02 puntos del citado (+2,60% sobre "
            "los publicados frente al 2,62% del Govern): con Barcelona dominando el "
            "agregado, la supresión apenas lo mueve. El sin tope no: +5,35% sobre "
            "los publicados frente al 4,14% del Govern, 1,2 puntos del hueco de "
            "agregación de siempre (los municipios suprimidos crecen menos).",
            "Esta frase es la que cierra el caso del «+11%» de eldiario: el "
            "interanual «sin tope» del propio Govern es 4,14%, no 11 — el 11% es su "
            "cifra de la ventana del tope (584→648,2 €, ver publico-sin-tope-584-648 "
            "y eldiario-sin-tope-11). Tres marcos, tres cifras del mismo agregado: "
            "+4,14% interanual, +11% desde marzo de 2024, y el registro publicado "
            "que da +5,35% y +13,81%.",
        ),
    ),
    Record(
        id="europapress-causas-1t2026",
        source="Europa Press, 2026-09-24 (citing CGPJ 1T2026 lanzamientos)",
        url=(
            "https://www.europapress.es/economia/construccion-y-vivienda-00342/"
            "noticia-desahucios-espana-2026-graficos-cuantos-hay-dia-comunidades-"
            "registran-mas-20260924142327.html"
        ),
        quote=(
            "Los lanzamientos más numerosos fueron nuevamente los derivados del "
            "impago del alquiler, que representaron el 64,9% del total y se "
            "redujeron en un 53,9% con respecto a 2025, hasta los 2.600. Por su "
            "parte, los derivados de ejecuciones hipotecarias supusieron el 24,24% "
            "y mostraron una disminución interanual del 18,3%."
        ),
        proposition=(
            "1T2026: 2.600 lanzamientos por impago del alquiler (64,9% del total, "
            "−53,9% interanual) y el 24,24% por ejecución hipotecaria (−18,3% "
            "interanual)."
        ),
        checks=(
            Check(
                "lanzamientos por impago del alquiler 1T2026",
                f"select sum(lanz_lau) from {LANZ} where anyo=2026 and trimestre=1",
                2600,
            ),
            Check(
                "cuota del impago del alquiler sobre el total %",
                (
                    f"select 100.0 * sum(lanz_lau) / sum(lanz_total) from {LANZ} "
                    "where anyo=2026 and trimestre=1"
                ),
                64.9,
                0.05,
            ),
            Check(
                "impago del alquiler, 1T2025→1T2026 %",
                (
                    f"select 100.0 * {_lanz_national('lanz_lau', 2026, 1)}"
                    f" / {_lanz_national('lanz_lau', 2025, 1)} - 100.0"
                ),
                -53.9,
                0.05,
            ),
            Check(
                "cuota hipotecaria sobre el total %",
                (
                    f"select 100.0 * sum(lanz_hipoteca) / sum(lanz_total) from {LANZ} "
                    "where anyo=2026 and trimestre=1"
                ),
                24.24,
                0.005,
            ),
            Check(
                "hipotecarios, 1T2025→1T2026 %",
                (
                    f"select 100.0 * {_lanz_national('lanz_hipoteca', 2026, 1)}"
                    f" / {_lanz_national('lanz_hipoteca', 2025, 1)} - 100.0"
                ),
                -18.3,
                0.05,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "Los cinco números reproducen: 2.600 LAU (64,92%, −53,93% contra los "
            "5.644 de 1T2025) y 971 hipotecarios (24,24%, −18,34% contra 1.189). "
            "El total del que cuelan (4.005, −45,4%, 44,5 al día) es el que "
            "cgpj-2026q1-per-day ya calificó del mismo comunicado — otra salida, "
            "mismas cifras.",
            "«Lanzamientos» cuenta todo tipo de inmueble, no sólo vivienda "
            "habitual: la reserva de siempre de la serie del CGPJ.",
        ),
    ),
    Record(
        id="europapress-ccaa-totales",
        source="Europa Press, 2026-09-24 (citing CGPJ 1T2026 lanzamientos)",
        url=(
            "https://www.europapress.es/economia/construccion-y-vivienda-00342/"
            "noticia-desahucios-espana-2026-graficos-cuantos-hay-dia-comunidades-"
            "registran-mas-20260924142327.html"
        ),
        quote=(
            "Por comunidades autónomas, el 23% del total de lanzamientos practicados "
            "en España se efectuaron en Cataluña que, con 921, fue la comunidad "
            "autónoma con un mayor número de ellos. Le siguieron la Comunidad "
            "Valenciana, con 741; Andalucía, con 616 y Madrid, con 582."
        ),
        proposition=(
            "1T2026: Cataluña lidera los lanzamientos con 921 (el 23% del total); "
            "siguen C. Valenciana (741), Andalucía (616) y Madrid (582)."
        ),
        checks=(
            Check(
                "lanzamientos en Cataluña 1T2026",
                _lanz_ccaa("lanz_total", "Cataluña", 2026, 1),
                921,
            ),
            Check(
                "lanzamientos en la Comunitat Valenciana 1T2026",
                _lanz_ccaa("lanz_total", "Comunitat Valenciana", 2026, 1),
                741,
            ),
            Check(
                "lanzamientos en Andalucía 1T2026",
                _lanz_ccaa("lanz_total", "Andalucía", 2026, 1),
                616,
            ),
            Check(
                "lanzamientos en Madrid 1T2026",
                _lanz_ccaa("lanz_total", "Madrid, Comunidad de", 2026, 1),
                582,
            ),
            Check(
                "cuota de Cataluña sobre el total %",
                (
                    f"select 100.0 * {_lanz_ccaa('lanz_total', 'Cataluña', 2026, 1)}"
                    f" / {_lanz_national('lanz_total', 2026, 1)}"
                ),
                23.0,
                0.5,
            ),
            Check(
                "comunidades con más lanzamientos que Cataluña (la afirmación: ninguna)",
                (
                    "select count(*) from ("
                    f"select d.ccaa, sum(l.lanz_total) as t from {LANZ} l "
                    "join dim_territorio d on d.provincia = l.provincia "
                    "where l.anyo=2026 and l.trimestre=1 group by 1) g "
                    f"where g.t > {_lanz_ccaa('lanz_total', 'Cataluña', 2026, 1)}"
                ),
                0,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "Los seis números reproducen — es la primera afirmación geográfica que "
            "la auditoría califica: el mart es provincial y la suma a CCAA la hace "
            "dim_territorio. Cataluña (921, el 23,00% del total) encabeza las "
            "diecinueve, y las tres que la siguen son las que la frase nombra, en "
            "el orden que les da.",
        ),
    ),
    Record(
        id="europapress-ccaa-lau",
        source="Europa Press, 2026-09-24 (citing CGPJ 1T2026 lanzamientos)",
        url=(
            "https://www.europapress.es/economia/construccion-y-vivienda-00342/"
            "noticia-desahucios-espana-2026-graficos-cuantos-hay-dia-comunidades-"
            "registran-mas-20260924142327.html"
        ),
        quote=(
            "Si se atiende únicamente a los lanzamientos por impago del alquiler, "
            "la Comunidad Valenciana encabezó la lista, con 513 desahucios, seguida "
            "de Cataluña, con 489; Madrid, con 454; y Andalucía, con 355."
        ),
        proposition=(
            "1T2026, lanzamientos por impago del alquiler: C. Valenciana lidera con "
            "513; siguen Cataluña (489), Madrid (454) y Andalucía (355)."
        ),
        checks=(
            Check(
                "LAU en la Comunitat Valenciana 1T2026",
                _lanz_ccaa("lanz_lau", "Comunitat Valenciana", 2026, 1),
                513,
            ),
            Check(
                "LAU en Cataluña 1T2026",
                _lanz_ccaa("lanz_lau", "Cataluña", 2026, 1),
                489,
            ),
            Check(
                "LAU en Madrid 1T2026",
                _lanz_ccaa("lanz_lau", "Madrid, Comunidad de", 2026, 1),
                454,
            ),
            Check(
                "LAU en Andalucía 1T2026",
                _lanz_ccaa("lanz_lau", "Andalucía", 2026, 1),
                355,
            ),
            Check(
                "comunidades con más LAU que C. Valenciana (la afirmación: ninguna)",
                (
                    "select count(*) from ("
                    f"select d.ccaa, sum(l.lanz_lau) as t from {LANZ} l "
                    "join dim_territorio d on d.provincia = l.provincia "
                    "where l.anyo=2026 and l.trimestre=1 group by 1) g "
                    "where g.t > "
                    f"{_lanz_ccaa('lanz_lau', 'Comunitat Valenciana', 2026, 1)}"
                ),
                0,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "Los cinco números reproducen, y el detalle es el hallazgo: el ranking "
            "cambia con la causa. Cataluña encabeza el total (921) pero C. "
            "Valenciana encabeza el impago del alquiler (513 contra 489) — las dos "
            "afirmaciones geográficas de la pieza son ciertas a la vez porque miden "
            "cosas distintas.",
        ),
    ),
    Record(
        id="europapress-ine-ejecuciones",
        source="Europa Press, 2026-09-24 (citing INE 2T2026 ejecuciones hipotecarias)",
        url=(
            "https://www.europapress.es/economia/construccion-y-vivienda-00342/"
            "noticia-desahucios-espana-2026-graficos-cuantos-hay-dia-comunidades-"
            "registran-mas-20260924142327.html"
        ),
        quote=(
            "El número de ejecuciones hipotecarias sobre viviendas habituales se "
            "situó en 3.703 en el segundo trimestre del año, cifra un 10,3% "
            "superior a la del trimestre anterior y un 27,5% por encima de la del "
            "mismo trimestre de 2025. […] En el segundo trimestre se iniciaron "
            "7.141 ejecuciones hipotecarias, un 8,3% más en tasa trimestral y un "
            "12,2% más en la comparativa anual."
        ),
        proposition=(
            "2T2026: 3.703 ejecuciones hipotecarias sobre viviendas habituales "
            "(+10,3% trimestral, +27,5% interanual) y 7.141 ejecuciones iniciadas "
            "(+8,3% trimestral, +12,2% interanual)."
        ),
        missing="ine_ejecuciones",
        unverifiable=(
            "Es la estadística de ejecuciones hipotecarias del INE, que este repo "
            "no clava: la columna ej_hipotecarias del mart es del CGPJ y cuenta "
            "lanzamientos con causa hipotecaria dentro de la serie de desahucios "
            "—otro estimando, no los procedimientos iniciados del INE. Ni el 3.703 "
            "ni el 7.141 son decidibles aquí."
        ),
        contrast_checks=(
            Check(
                "lo que sí está clavado: lanzamientos con causa hipotecaria, 1T2025→1T2026 %",
                (
                    f"select 100.0 * {_lanz_national('lanz_hipoteca', 2026, 1)}"
                    f" / {_lanz_national('lanz_hipoteca', 2025, 1)} - 100.0"
                ),
                -18.335,
                0.05,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "Las dos series van en direcciones opuestas y las dos pueden ser "
            "ciertas: los lanzamientos hipotecarios del CGPJ caen (−18,3% en "
            "1T2026) mientras las ejecuciones iniciadas del INE suben — la propia "
            "pieza explica por qué («no todas las ejecuciones de hipoteca terminan "
            "con el lanzamiento»). La serie que lo decidiría es la del INE "
            "(estadística de ejecuciones hipotecarias), que no está clavada.",
        ),
    ),
    Record(
        id="idealista261-municipis",
        source="idealista/news, 2026-03-16 (on the ZMRT's second anniversary)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/03/16/"
            "888113-dos-anos-de-alquiler-en-zonas-tensionadas-en-cataluna-"
            "espantada-de-la-oferta-y-una"
        ),
        quote=(
            "En marzo la aplicó en 140 municipios, con las cuatro capitales "
            "catalanas, para ampliarlo en octubre hasta un total de 261 territorios "
            "catalanes."
        ),
        proposition=(
            "El tope se aplicó en marzo de 2024 en 140 municipios y en octubre se "
            "amplió hasta un total de 261 territorios catalanes."
        ),
        checks=(
            Check(
                "municipios de la oleada 1 (marzo de 2024)",
                f"(select count(distinct codi) from '{CAT}' where wave = 1)",
                140,
            ),
            Check(
                "total de municipios con tope (las dos oleadas)",
                f"(select count(distinct codi) from '{CAT}' where wave in (1, 2))",
                261,
            ),
        ),
        sources=("zmrt",),
        caveats=(
            "El 140 reproduce exactamente (oleada 1); el total no: el registro clava "
            "140 + 131 = 271 municipios, diez más que el «261 territorios» de la "
            "frase. La propia frase fija la unidad («140 municipios… hasta un total "
            "de 261»), y la cifra no sale de ninguna construcción del registro. Es "
            "el mismo registro cuyo 271 catalán ya reprodujo la escala nacional de "
            "Filtrent (zmrt-national-scale).",
        ),
    ),
    Record(
        id="idealista-oferta-temporal",
        source="idealista/news, 2026-03-16 (citing idealista/data portal listings)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/03/16/"
            "888113-dos-anos-de-alquiler-en-zonas-tensionadas-en-cataluna-"
            "espantada-de-la-oferta-y-una"
        ),
        quote=(
            "El alquiler de temporada ya suponía a cierre de 2025 casi el 64% de toda "
            "la oferta de arrendamientos en la capital catalana. […] En marzo de "
            "2024, el alquiler temporal significaba el 34% de la oferta en "
            "arrendamiento en Barcelona."
        ),
        proposition=(
            "A cierre de 2025, el 64% de la oferta de alquiler en Barcelona era "
            "temporal; en marzo de 2024 era el 34%."
        ),
        missing="listings",
        unverifiable=(
            "Es la composición del stock anunciado en el portal: oferta publicada, "
            "no depósitos. Ninguna serie clavada cuenta anuncios activos por "
            "modalidad — la misma carencia que los anuncios de Fedea "
            "(xataka-fedea-anuncios)."
        ),
        contrast_checks=(
            Check(
                "lo que sí está clavado: cuota de temporada sobre los contratos "
                "firmados en Barcelona, 1T2024 %",
                _cat_temporada_share_scope(BCN, "quarter_label='2024Q1'"),
                12.8526,
                0.05,
            ),
            Check(
                "cuota de temporada sobre los contratos firmados en Barcelona, 2025 %",
                _cat_temporada_share_scope(BCN, "anyo=2025"),
                22.2186,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "La dirección coincide —la temporada crece en ambos mundos— pero los "
            "niveles son de otro planeta: el 64% es sobre los anuncios activos al "
            "cierre; el 22,22% clavado es sobre los contratos firmados en 2025 (el "
            "12,85% en 1T2024). Ambas cosas pueden ser ciertas a la vez: la oferta "
            "que se anuncia y los contratos que se firman y depositan son series "
            "distintas, y la brecha entre las dos dice que la mayoría de los "
            "anuncios de temporada no termina en contrato de temporada depositado.",
        ),
    ),
    Record(
        id="idealista-preu-bcn-febrer",
        source="idealista/news, 2026-03-16 (citing idealista's asking-price index)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/03/16/"
            "888113-dos-anos-de-alquiler-en-zonas-tensionadas-en-cataluna-"
            "espantada-de-la-oferta-y-una"
        ),
        quote=(
            "la ciudad de Barcelona se mantiene como el mercado más caro de "
            "Cataluña, con un precio medio de 23,4 €/m2 en febrero de 2026, pese a "
            "registrar descensos tanto en su tasa mensual (-2,4%) como en la anual "
            "(-1,2%)."
        ),
        proposition=(
            "Febrero 2026: el precio de oferta del alquiler en Barcelona es 23,4 "
            "€/m², −2,4% mensual y −1,2% anual."
        ),
        missing="asking_index",
        unverifiable=(
            "Es el índice de precios de oferta del portal: niveles y tasas "
            "mensuales, sin serie clavada. El registro de fianzas es trimestral y "
            "cuenta rentas de contrato, no lo que se pide (la reserva del 94% de "
            "Fotocasa, fotocasa-94pct)."
        ),
        contrast_checks=(
            Check(
                "lo que sí está clavado: renta de contrato en Barcelona, interanual "
                "1T2025→1T2026 %",
                _cat_rent(BCN, "2025Q1", "2026Q1"),
                4.6107,
                0.05,
            ),
            Check(
                "renta de contrato en Barcelona, 1T2024→1T2026 (los dos años del tope) %",
                _cat_rent(BCN, "2024Q1", "2026Q1"),
                -4.7051,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Los signos se cruzan: la oferta del portal cae un 1,2% anual en "
            "febrero y la renta de los contratos firmados sube un +4,61% en el "
            "trimestre más cercano (1T2026), recuperándose del mínimo de 1.087,22 € "
            "de 1T2025. Oferta y contrato son series distintas con direcciones "
            "distintas en los mismos meses — ni una refuta a la otra, y el lector "
            "necesita las dos para leer el mercado.",
        ),
    ),
    Record(
        id="idealista-tarragona-159",
        source="idealista/news, 2026-03-16 (citing idealista's asking-price index)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/03/16/"
            "888113-dos-anos-de-alquiler-en-zonas-tensionadas-en-cataluna-"
            "espantada-de-la-oferta-y-una"
        ),
        quote=(
            "El mayor incremento de las rentas en estos dos años se observa en "
            "Tarragona, con un repunte del 15,9% respecto a entonces (de 10,1 a 11,7 "
            "€/m2)."
        ),
        proposition=(
            "Los precios de oferta en Tarragona subieron un 15,9% en dos años, de 10,1 a 11,7 €/m²."
        ),
        checks=(
            Check(
                "aritmética interna de la propia frase: 10,1 → 11,7 €/m² %",
                "select 100.0 * 11.7 / 10.1 - 100.0",
                15.9,
                0.05,
            ),
        ),
        contrast_checks=(
            Check(
                "lo que sí está clavado: renta de contrato en Tarragona, 1T2024→1T2026 %",
                _cat_rent("codi = '43148'", "2024Q1", "2026Q1"),
                2.2169,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Los dos niveles que la propia frase da no producen el porcentaje que "
            "imprime: 11,7/10,1 = +15,84%, que redondea a 15,8, no a 15,9. La "
            "diferencia (0,06 puntos) puede venir de redondear el índice sin "
            "redondear antes — pero la frase se califica como se imprime, con los "
            "niveles que ella misma aporta (la misma regla que el 94% de Fotocasa: "
            "fotocasa-94pct).",
            "El contraste clavado: la renta de los contratos firmados en Tarragona "
            "subió +2,22% en esos dos años, no +15,9% — la oferta del portal y el "
            "contrato depositado vuelven en direcciones muy distintas.",
        ),
    ),
    Record(
        id="idealista-dos-anys-ciutats",
        source="idealista/news, 2026-03-16 (citing idealista's asking-price index)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/03/16/"
            "888113-dos-anos-de-alquiler-en-zonas-tensionadas-en-cataluna-"
            "espantada-de-la-oferta-y-una"
        ),
        quote=(
            "Todas las ciudades analizadas presentan rentas del alquiler más altas "
            "que frente a marzo de 2024, cuando acababan de empezar a aplicarse las "
            "medidas dispuestas por las zonas tensionadas en vivienda. El mayor "
            "incremento de las rentas en estos dos años se observa en Tarragona, "
            "con un repunte del 15,9% respecto a entonces (de 10,1 a 11,7 €/m2). Le "
            "siguen Barcelona, con un alza del 12,9%, y Terrassa, con un 12%. "
            "También muestran crecimientos de doble dígito ciudades como Mataró "
            "(10,8%) y Badalona (10,3%). En contraste, las subidas más moderadas se "
            "registran en Hospitalet (5,7%) y Sabadell (6,7%), junto a Sant Cugat "
            "del Vallès (7,2%), Lleida (8,5%) y Girona (9,6%)."
        ),
        proposition=(
            "Frente a marzo de 2024, las rentas (de oferta) suben en las nueve "
            "ciudades: Tarragona +15,9%, Barcelona +12,9%, Terrassa +12%, Mataró "
            "+10,8%, Badalona +10,3%, Sant Cugat +7,2%, Lleida +8,5%, Girona +9,6%, "
            "Hospitalet +5,7% y Sabadell +6,7%."
        ),
        missing="asking_index",
        unverifiable=(
            "Son los dos años del índice de oferta del portal, ciudad a ciudad: "
            "ninguna serie clavada mide lo que se pide en anuncios. Sólo la "
            "aritmética interna de Tarragona es decidible (idealista-tarragona-159)."
        ),
        contrast_checks=(
            Check(
                "renta de contrato Barcelona, 1T2024→1T2026 %",
                _cat_rent(BCN, "2024Q1", "2026Q1"),
                -4.7051,
                0.05,
            ),
            Check(
                "renta de contrato Hospitalet, 1T2024→1T2026 %",
                _cat_rent("codi = '08101'", "2024Q1", "2026Q1"),
                -6.2908,
                0.05,
            ),
            Check(
                "renta de contrato Tarragona, 1T2024→1T2026 %",
                _cat_rent("codi = '43148'", "2024Q1", "2026Q1"),
                2.2169,
                0.05,
            ),
            Check(
                "renta de contrato Badalona, 1T2024→1T2026 %",
                _cat_rent("codi = '08015'", "2024Q1", "2026Q1"),
                11.4478,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El contraste es el hallazgo: en los mismos dos años, la renta de los "
            "contratos firmados cayó en Barcelona (−4,71%) y en Hospitalet "
            "(−6,29%), y también en Girona (−1,64%) y Lleida (−1,69%), mientras el "
            "índice de oferta dice que «todas las ciudades presentan rentas más "
            "altas». Ambas lecturas miden series distintas — lo que se pide contra "
            "lo que se firma — y en las ciudades del tope la primera sube mientras "
            "la segunda baja: es la divergencia oferta-contrato en su forma más "
            "pura.",
            "Badalona es el caso en que las dos series casi coinciden (+10,3% "
            "oferta, +11,45% contrato): la divergencia no es uniforme, y eso también "
            "es información.",
        ),
    ),
    Record(
        id="idealista-esforc",
        source="idealista/news, 2026-03-16 (citing idealista's effort-rate study)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/03/16/"
            "888113-dos-anos-de-alquiler-en-zonas-tensionadas-en-cataluna-"
            "espantada-de-la-oferta-y-una"
        ),
        quote=(
            "El porcentaje de los ingresos del hogar necesario para acceder a una "
            "vivienda en alquiler se encuentra en el 38% de todos los ingresos "
            "netos de una familia media en España, según un estudio publicado por "
            "idealista basado en los datos del cuarto trimestre de 2025. […] "
            "sobrepasando los límites recomendados por los expertos en el caso del "
            "alquiler en Barcelona y Badalona (ambos con un 46%) o en Hospitalet de "
            "Llobregat (41%), donde más ha subido el esfuerzo con más de seis "
            "puntos básicos frente a 2024."
        ),
        proposition=(
            "La tasa de esfuerzo de alquiler es el 38% en España (4T2025), el 46% "
            "en Barcelona y Badalona y el 41% en Hospitalet (+6 puntos desde 2024)."
        ),
        missing="asking_index",
        unverifiable=(
            "Las tres tasas del estudio se calculan sobre precios de oferta —el "
            "índice que publica el propio idealista— y ese índice no está clavado: "
            "lo que el repo fija es la renta de los contratos depositados. La renta "
            "de los hogares sí está clavada desde el pase 28 (ADRH, `renta_hogar`), "
            "así que lo que falta no es el denominador sino el numerador."
        ),
        contrast_checks=(
            Check(
                "el mismo ratio sobre el registro de contratos, Cataluña 2T2026 %",
                _esforc_lloguer_sql("1 = 1", "2026Q2"),
                23.1372,
                0.005,
            ),
            Check(
                "Barcelona ciudad sobre el registro, 2T2026 %",
                _esforc_lloguer_sql(BCN, "2026Q2"),
                27.4281,
                0.005,
            ),
            Check(
                "Badalona sobre el registro, 2T2026 %",
                _esforc_lloguer_sql("codi = '08015'", "2026Q2"),
                31.5980,
                0.005,
            ),
            Check(
                "L'Hospitalet sobre el registro, 2T2026 %",
                _esforc_lloguer_sql("codi = '08101'", "2026Q2"),
                25.8621,
                0.005,
            ),
            Check(
                "Barcelona, el cambio del esfuerzo registrado 4T2024→4T2025 (pp)",
                (
                    f"select ({_esforc_lloguer_sql(BCN, '2025Q4')})"
                    f" - ({_esforc_lloguer_sql(BCN, '2024Q4')})"
                ),
                1.0481,
                0.005,
            ),
        ),
        sources=("incasol", "renta_hogar"),
        caveats=(
            "El 38%, el 46% y el 41% no son decidibles porque el numerador es de "
            "oferta y aquí no hay índice de oferta. Lo que sí se decide es la misma "
            "cantidad sobre el registro: 23,14% en Cataluña, 27,43% en Barcelona, "
            "31,60% en Badalona y 25,86% en L'Hospitalet — de 1,4 a 1,7 veces menos "
            "que las cifras que la pieza cita.",
            "La brecha tiene nombre y no es un error del estudio: el alquiler "
            "anunciado en Barcelona (23,4 €/m² según la propia pieza) está muy por "
            "encima del que se firma (1.140,89 €/mes, 14,3 €/m² a 80 m²). Un titular "
            "de esfuerzo que use oferta mide el precio de entrar en el mercado, no "
            "el que paga quien entra; con el registro, sólo Badalona supera el 30% "
            "que la pieza llama límite recomendado, y Barcelona (27,43%) no.",
            "La renta de los hogares es de 2024 y la del alquiler de 2026: si la "
            "renta creció en esos dos años, el esfuerzo real de hoy es menor que el "
            "que el contraste imprime. El audit no puede corregirlo porque el atlas "
            "va dos años por detrás del registro, y lo dice en vez de extrapolar.",
        ),
    ),
    Record(
        id="idealista-demanda",
        source="idealista/news, 2026-03-16 (citing idealista/data demand metrics)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/03/16/"
            "888113-dos-anos-de-alquiler-en-zonas-tensionadas-en-cataluna-"
            "espantada-de-la-oferta-y-una"
        ),
        quote=(
            "En Barcelona, la demanda también se ha disparado un 57%, pero por debajo "
            "de las otras capitales, como Girona (97%) y Tarragona (68%). […] "
            "Barcelona es el gran mercado donde la competencia por encontrar una "
            "vivienda de alquiler es mayor, con 65 familias por cada anuncio, frente "
            "a los 34 contactos de media nacional."
        ),
        proposition=(
            "La demanda de alquiler (del portal) subió un 57% en Barcelona en dos "
            "años (Girona +97%, Tarragona +68%), con 65 familias por anuncio frente "
            "a los 34 contactos de media nacional."
        ),
        missing="listings",
        unverifiable=(
            "Los «leads» y contactos por anuncio son demanda de portal: ninguna "
            "serie clavada los cuenta (la misma carencia que los 462 contactos de "
            "Fedea, xataka-fedea-anuncios). Ni los porcentajes ni las familias por "
            "anuncio son decidibles aquí."
        ),
        sources=("incasol",),
        caveats=(
            "No hay contraste posible desde las series clavadas: el registro cuenta "
            "depósitos firmados, no interés de demanda. La dirección de la demanda "
            "no es falsable aquí — sólo lo serían los contratos que de ella nacen, "
            "y esos cayeron en Barcelona un 22,5% en el primer año del tope "
            "(elpais-bcn-detall).",
        ),
    ),
    Record(
        id="moncloa-lanzaments-2t2026",
        source="Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics)",
        url=(
            "https://www.moncloa.com/2026/10/16/"
            "cgpj-desahucios-lanzamientos-concursos-acreedores-3449594/"
        ),
        quote=(
            "El Consejo General del Poder Judicial ha publicado los datos de "
            "lanzamientos judiciales del segundo trimestre de 2026: 4.474 "
            "procedimientos, un 35,7% menos que en el mismo periodo del año "
            "anterior."
        ),
        proposition="2T2026: 4.474 lanzamientos, −35,7% interanual.",
        missing="cgpj_dump",
        unverifiable=(
            "El mart clava la serie del CGPJ hasta 1T2026: el volcado del 2T2026 "
            "(publicado el 16 de octubre) espera `make fetch` en una máquina con "
            "red. La serie que lo decide es la misma que decidió el 4.005 y el "
            "−45,4% de 1T2026 (cgpj-2026q1-per-day)."
        ),
        contrast_checks=(
            Check(
                "la base interanual sí está clavada: lanzamientos 2T2025",
                f"select sum(lanz_total) from {LANZ} where anyo=2025 and trimestre=2",
                6960,
            ),
            Check(
                "el último trimestre clavado: lanzamientos 1T2026",
                f"select sum(lanz_total) from {LANZ} where anyo=2026 and trimestre=1",
                4005,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "El −35,7% citado es consistente con la base clavada (6.960 × 0,643 = "
            "4.475, a uno del 4.474 citado), pero la consistencia no es "
            "verificación: hasta que el volcado del 2T2026 esté en el mart, el "
            "nivel y el interanual son indecidibles. Es el primer registro que "
            "documenta el retraso del mart en vez de un hueco de cobertura — el "
            "dato existe, sólo falta descargarlo.",
        ),
    ),
    Record(
        id="moncloa-composicio-2t2026",
        source="Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics)",
        url=(
            "https://www.moncloa.com/2026/10/16/"
            "cgpj-desahucios-lanzamientos-concursos-acreedores-3449594/"
        ),
        quote=(
            "De los 4.474 lanzamientos practicados, 2.244 —el 50,1%— procedieron "
            "de asuntos vinculados a la LAU; 1.109, el 24,78%, de ejecuciones "
            "hipotecarias; y los 1.121 restantes, de otras causas."
        ),
        proposition=(
            "2T2026: de 4.474 lanzamientos, 2.244 por LAU (el 50,1%), 1.109 por "
            "ejecución hipotecaria (el 24,78%) y 1.121 por otras causas."
        ),
        checks=(
            Check(
                "la suma de las tres causas (la afirmación: 4.474)",
                "select 2244 + 1109 + 1121",
                4474,
            ),
            Check(
                "cuota LAU sobre el total citado %",
                "select 100.0 * 2244 / 4474",
                50.1,
                0.05,
            ),
            Check(
                "cuota hipotecaria sobre el total citado %",
                "select 100.0 * 1109 / 4474",
                24.78,
                0.005,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "La suma reproduce — las dos cuotas no, y por el modo de siempre: "
            "2244/4474 = 50,16% (redondea a 50,2) e 1109/4474 = 24,79%, y la pieza "
            "imprime 50,1 y 24,78 — trunca en vez de redondear, el modo «866» de "
            "El País (elpais-tensio-detall). El veredicto cubre la aritmética "
            "interna de la frase; los niveles de 2T2026 esperan el volcado "
            "(moncloa-lanzaments-2t2026).",
        ),
    ),
    Record(
        id="moncloa-interanuals-2t2026",
        source="Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics)",
        url=(
            "https://www.moncloa.com/2026/10/16/"
            "cgpj-desahucios-lanzamientos-concursos-acreedores-3449594/"
        ),
        quote=(
            "La caída más acusada se produjo en los derivados del impago del "
            "arrendamiento, con un descenso del 57,7% interanual, frente al 8,9% "
            "de los hipotecarios."
        ),
        proposition=(
            "2T2026: los lanzamientos por LAU cayeron un 57,7% interanual y los "
            "hipotecarios un 8,9%."
        ),
        missing="cgpj_dump",
        unverifiable=(
            "Los niveles de 2T2026 no están en el mart (el volcado espera `make "
            "fetch`); sólo las bases interanuales de 2T2025 están clavadas, y una "
            "base no verifica una tasa."
        ),
        contrast_checks=(
            Check(
                "base clavada: lanzamientos por impago del alquiler 2T2025",
                f"select sum(lanz_lau) from {LANZ} where anyo=2025 and trimestre=2",
                5299,
            ),
            Check(
                "base clavada: lanzamientos hipotecarios 2T2025",
                f"select sum(lanz_hipoteca) from {LANZ} where anyo=2025 and trimestre=2",
                1217,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "Las tasas citadas son consistentes con las bases clavadas y con los "
            "niveles de la propia pieza: −57,7% sobre 5.299 da 2.241 (la pieza "
            "cuenta 2.244) y −8,9% sobre 1.217 da 1.109, exacto. Consistente, no "
            "verificado: hasta el volcado, la caída del 57,7% es una cifra de la "
            "fuente citada, no del mart.",
        ),
    ),
    Record(
        id="moncloa-caa-2t2026",
        source="Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics)",
        url=(
            "https://www.moncloa.com/2026/10/16/"
            "cgpj-desahucios-lanzamientos-concursos-acreedores-3449594/"
        ),
        quote=(
            "Por comunidades autónomas, Cataluña concentró 983 lanzamientos, el "
            "21,9% del total nacional, seguida de Madrid (778), Andalucía (737) y "
            "la Comunidad Valenciana (629). En el ámbito de la LAU, Cataluña volvió "
            "a liderar con 456 lanzamientos."
        ),
        proposition=(
            "2T2026: Cataluña concentra 983 lanzamientos (el 21,9%), seguida de "
            "Madrid (778), Andalucía (737) y C. Valenciana (629); en LAU, Cataluña "
            "lidera con 456."
        ),
        missing="cgpj_dump",
        unverifiable=(
            "La superficie de agregación a CCAA existe y ya se ha usado "
            "(europapress-ccaa-totales), pero el trimestre no: 2T2026 espera el "
            "volcado del CGPJ en `make fetch`. Ninguno de los cinco números es "
            "decidible aún."
        ),
        contrast_checks=(
            Check(
                "la CCAA líder del último trimestre clavado: Cataluña 1T2026",
                _lanz_ccaa("lanz_total", "Cataluña", 2026, 1),
                921,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "El orden citado (Cataluña, Madrid, Andalucía, C. Valenciana) difiere "
            "del de 1T2026 (Cataluña, C. Valenciana, Andalucía, Madrid): los "
            "rankings de un trimestre a otro pueden girar, y hasta el volcado no "
            "hay forma de saberlo. El 21,9% citado también es un truncamiento de "
            "su propia aritmética (983/4.474 = 21,97%, redondea a 22,0).",
        ),
    ),
    Record(
        id="moncloa-ejecucions-2t2026",
        source="Moncloa.com, 2026-10-16 (citing CGPJ 2T2026 statistics)",
        url=(
            "https://www.moncloa.com/2026/10/16/"
            "cgpj-desahucios-lanzamientos-concursos-acreedores-3449594/"
        ),
        quote=(
            "se presentaron 6.886 ejecuciones hipotecarias, un 28,6% menos que un "
            "año antes, con Cataluña a la cabeza (2.270)"
        ),
        proposition=(
            "2T2026: 6.886 ejecuciones hipotecarias presentadas (−28,6% interanual), "
            "con Cataluña a la cabeza (2.270)."
        ),
        missing="cgpj_dump",
        unverifiable=(
            "Es la serie de ejecuciones hipotecarias del propio CGPJ (la columna "
            "ej_hipotecarias del mart, no la estadística del INE): clavada hasta "
            "1T2026. El 2T2026 espera `make fetch`, así que ni el 6.886 ni el "
            "−28,6% son decidibles aquí."
        ),
        contrast_checks=(
            Check(
                "base clavada: ejecuciones hipotecarias del CGPJ 2T2025",
                f"select sum(ej_hipotecarias) from {LANZ} where anyo=2025 and trimestre=2",
                9640,
            ),
        ),
        sources=("desahucios",),
        caveats=(
            "El −28,6% citado es consistente con la base clavada (9.640 × 0,714 = "
            "6.883, a tres de los 6.886 citados). Nótese que esta sí es la serie "
            "del CGPJ, caída, y no la del INE que subía — la confusión entre las "
            "dos es la que europapress-ine-ejecuciones documenta en la misma "
            "semana estadística.",
        ),
    ),
    Record(
        id="moncloa-record-volum-cat",
        source="Moncloa.com, 2026-11-03 (citing Incasòl deposit data)",
        url="https://www.moncloa.com/2026/11/03/precio-alquiler-barcelona-record-3460457/",
        quote=(
            "Entre abril y junio de este año se firmaron en Catalunya 26.449 "
            "nuevos arrendamientos, frente a los 29.311 del mismo trimestre de "
            "2024. Son 2.862 contratos menos, un 9,8% de caída."
        ),
        proposition=(
            "2T2026: 26.449 contratos nuevos en Catalunya frente a los 29.311 del "
            "2T2024 — 2.862 menos, un −9,8%."
        ),
        checks=(
            Check("contratos Catalunya 2T2026", _cat_contracts("2026Q2"), 26449),
            Check("contratos Catalunya 2T2024", _cat_contracts("2024Q2"), 29311),
            Check(
                "diferencia (la afirmación: 2.862 menos)",
                f"select {_cat_contracts('2026Q2')} - {_cat_contracts('2024Q2')}",
                -2862,
            ),
            Check(
                "caída 2T2024→2T2026 % (la afirmación: −9,8)",
                _cat_contracts_change("2024Q2", "2026Q2"),
                -9.8,
                0.05,
            ),
            Check(
                "el titular redondea lo mismo a entero («caen un 10%»)",
                _cat_contracts_change("2024Q2", "2026Q2"),
                -10.0,
                0.5,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Los tres niveles son exactos y el −9,7643% redondea al −9,8 que "
            "imprime el cuerpo y al 10% del titular. Es la primera pieza del "
            "release de noviembre cuya afirmación de volumen reproduce entera — el "
            "registro cuenta lo mismo que la pieza, contrato a contrato.",
        ),
    ),
    Record(
        id="moncloa-record-descomposicio",
        source="Moncloa.com, 2026-11-03 (citing Incasòl deposit data)",
        url="https://www.moncloa.com/2026/11/03/precio-alquiler-barcelona-record-3460457/",
        quote=(
            "En las zonas tensionadas el descenso es del 9,3%; en Barcelona, "
            "apenas del 1,2%; en el resto de municipios afectados, del 16%, "
            "aunque ahí se concentra solo el 10% de las operaciones."
        ),
        proposition=(
            "2T2024→2T2026: los contratos caen un 9,3% en las zonas tensionadas, "
            "un 1,2% en Barcelona, un 16% en el resto de municipios afectados — "
            "donde se concentra sólo el 10% de las operaciones."
        ),
        checks=(
            Check(
                "zonas tensionadas (dos oleadas) % (la afirmación: −9,3)",
                f"select 100.0 * {_cat_muni_contracts(TENSIONED, '2026Q2')}"
                f" / {_cat_muni_contracts(TENSIONED, '2024Q2')} - 100.0",
                -9.3,
                0.05,
            ),
            Check(
                "Barcelona ciudad % (la afirmación: −1,2)",
                f"select 100.0 * {_cat_muni_contracts(BCN, '2026Q2')}"
                f" / {_cat_muni_contracts(BCN, '2024Q2')} - 100.0",
                -1.2,
                0.05,
            ),
            Check(
                "resto de municipios afectados (zona tensionada sin Barcelona) % "
                "(la afirmación: −16)",
                f"select 100.0 * {_cat_muni_contracts(REST_AFFECTED, '2026Q2')}"
                f" / {_cat_muni_contracts(REST_AFFECTED, '2024Q2')} - 100.0",
                -16.0,
                0.5,
            ),
            Check(
                "cuota del resto sobre las operaciones de Catalunya % (la afirmación: 10)",
                f"select 100.0 * {_cat_muni_contracts(REST_AFFECTED, '2026Q2')}"
                f" / {_cat_contracts('2026Q2')}",
                10.0,
                0.5,
            ),
        ),
        contrast_checks=(
            Check(
                "sólo la oleada 2 (131 municipios, en vigor 2024Q4) %",
                f"select 100.0 * {_cat_muni_contracts(WAVE2, '2026Q2')}"
                f" / {_cat_muni_contracts(WAVE2, '2024Q2')} - 100.0",
                -15.8636,
                0.05,
            ),
            Check(
                "municipios no tensionados %",
                f"select 100.0 * {_cat_muni_contracts('wave = 0', '2026Q2')}"
                f" / {_cat_muni_contracts('wave = 0', '2024Q2')} - 100.0",
                -15.6853,
                0.05,
            ),
            Check(
                "cuota de la oleada 2 sobre las operaciones de la zona tensionada %",
                f"select 100.0 * {_cat_muni_contracts(WAVE2, '2026Q2')}"
                f" / {_cat_muni_contracts(TENSIONED, '2026Q2')}",
                9.1895,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Los dos primeros porcentuales clavan el decimal impreso: −9,31% la "
            "zona tensionada y −1,17% Barcelona. El par −16%/10% no sale de la "
            "frase tal como está escrita: el «resto de municipios afectados» "
            "literal (la zona tensionada menos Barcelona) cayó un −12,66% y "
            "concentra el 63,73% de las operaciones de Catalunya.",
            "La lectura que produce el 16 es la oleada 2: sus 131 municipios "
            "cayeron un −15,86% y concentran el 9,19% de las operaciones de la "
            "zona tensionada — que redondea a 9, no al 10 que la pieza imprime. "
            "Y los municipios sin tope también cayeron un −15,69%: aun "
            "decodificado, el 16% no distingue la oleada 2 del mercado libre.",
        ),
    ),
    Record(
        id="moncloa-record-bcn-interanual",
        source="Moncloa.com, 2026-11-03 (citing Incasòl deposit data)",
        url="https://www.moncloa.com/2026/11/03/precio-alquiler-barcelona-record-3460457/",
        quote=(
            "el número de contratos vigentes en Catalunya creció en 2.512 durante "
            "el segundo trimestre y los nuevos arrendamientos en Barcelona "
            "subieron un 6% respecto al mismo periodo de 2025"
        ),
        proposition=("2T2026 frente a 2T2025: los contratos nuevos en Barcelona suben un 6%."),
        checks=(
            Check("contratos Barcelona 2T2025", _cat_muni_contracts(BCN, "2025Q2"), 7411),
            Check("contratos Barcelona 2T2026", _cat_muni_contracts(BCN, "2026Q2"), 7845),
            Check(
                "interanual % (la afirmación: +6)",
                f"select 100.0 * {_cat_muni_contracts(BCN, '2026Q2')}"
                f" / {_cat_muni_contracts(BCN, '2025Q2')} - 100.0",
                6.0,
                0.5,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Los 7.845 de 2T2026 son la misma cifra que el workbook de saldos "
            "clava como altas de Barcelona (abc-saldo-superlatiu) y que la pieza "
            "de ABC imprimió: dos artefactos, un número. El +5,86% redondea al 6% "
            "impreso — el mismo registro que da el −1,2% frente a 2024 da el +6% "
            "frente a 2025: la caída es frente al año del tope, no frente al "
            "año anterior.",
            "El 2.512 de la misma frase no se re-registra: es el saldo que "
            "Público ya clavó el mismo día (publico-saldo-2t-2512, "
            "26.449 altas menos 23.937 bajas). Y la lectura que la frase "
            "transporta —que un contrato que no se mueve es stock, no acceso— es "
            "interpretación, no aritmética: el veredicto no la toca.",
        ),
    ),
    Record(
        id="moncloa-record-euros-m2",
        source="Moncloa.com, 2026-11-03 (citing Incasòl deposit data)",
        url="https://www.moncloa.com/2026/11/03/precio-alquiler-barcelona-record-3460457/",
        quote=(
            "El precio del alquiler en Barcelona marca un récord de 17,13 euros "
            "por metro cuadrado mientras los contratos nuevos caen un 9,8%. […] "
            "Ya no negocia el precio. Negocia los metros."
        ),
        proposition=(
            "2T2026: la renta por m² de los contratos nuevos de Barcelona marca "
            "récord histórico en 17,13 €/m² al mes."
        ),
        missing="surface_m2",
        unverifiable=(
            "El registro de fianzas no publica superficie —no hay columna de m²— "
            "así que ni el 17,13 €/m² ni su carácter de récord son decidibles "
            "aquí. Es la misma carencia de xataka-superficie-711 y "
            "xataka-bcn-renta-44."
        ),
        contrast_checks=(
            Check(
                "lo que el registro sí clava: renta media Barcelona 2T2026 (€/mes)",
                _cat_level(BCN, "2026Q2", 2),
                1140.89,
                0.005,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "La pieza junta las dos series que este registro separa: la "
            "mensualidad media —1.140,89 €, los «1.140 euros» que la propia pieza "
            "cita y que ya está clavada (xataka-bcn-renta-44)— y un precio por "
            "m² que este registro no mide. La caída del 5,2% en la superficie "
            "media que imprime la misma pieza repite la cifra ya registrada en "
            "xataka-superficie-711 (dato del Ayuntamiento): mismo hueco, misma "
            "serie ausente, no se re-registra.",
        ),
    ),
    Record(
        id="moncloa-record-zmrt-escala",
        source="Moncloa.com, 2026-11-03",
        url="https://www.moncloa.com/2026/11/03/precio-alquiler-barcelona-record-3460457/",
        quote=(
            "dos años y medio después de que Catalunya declarara 302 municipios "
            "zona tensionada […] Catalunya fue de las primeras, con entrada en "
            "vigor el 16 de marzo de 2024."
        ),
        proposition=(
            "La declaración catalana cubrió 302 municipios, con entrada en vigor "
            "el 16 de marzo de 2024."
        ),
        missing="zmrt_listado",
        unverifiable=(
            "El registro de fianzas marca la oleada de cada municipio, no el "
            "instrumento de declaración: los 302 municipios declarados no son "
            "decidibles aquí. Tampoco el cómputo de «dos años y medio»: medido "
            "desde la entrada en vigor que la propia pieza fecha (16 de marzo de "
            "2024) son 2,29 años hasta el cierre del trimestre del dato y 2,63 "
            "hasta la publicación de la pieza — el extremo que elige la frase no "
            "está dicho."
        ),
        contrast_checks=(
            Check(
                "municipios con bandera de zona tensionada en el registro",
                f"select count(distinct codi) from '{CAT}' where {TENSIONED}",
                271,
            ),
            Check(
                "oleada 1 (en vigor 2024Q2) municipios",
                f"select count(distinct codi) from '{CAT}' where {WAVE1}",
                140,
            ),
            Check(
                "oleada 2 (en vigor 2024Q4) municipios",
                f"select count(distinct codi) from '{CAT}' where {WAVE2}",
                131,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "140 + 131 = 271: el registro bandera 271 municipios, no los 302 que "
            "la pieza cuenta declarados (xataka-zones-tensionades ya documentó "
            "la misma aritmética de oleadas). La diferencia no es error de "
            "ninguno de los dos — el registro publica fianzas, no la declaración "
            "— y sólo la Generalitat puede cerrarla publicando el listado.",
        ),
    ),
    Record(
        id="moncloa-record-cbre-btr",
        source="Moncloa.com, 2026-11-03 (citing CBRE)",
        url="https://www.moncloa.com/2026/11/03/precio-alquiler-barcelona-record-3460457/",
        quote=(
            "En 2025 se movilizaron 45 millones de euros en toda Catalunya en "
            "ese segmento, según los datos de CBRE."
        ),
        proposition=(
            "En 2025 se movilizaron 45 millones de euros de capital en built-to-rent en Catalunya."
        ),
        missing="cbre_btr",
        unverifiable=(
            "El capital movilizado en built-to-rent es una serie propietaria de "
            "CBRE: ninguna serie clavada lo cuenta, ni su nivel ni su ventana. "
            "El registro de fianzas cuenta contratos, no inversión."
        ),
        sources=("incasol",),
        caveats=(
            "La lectura causal que la frase transporta —que el tope trasladó "
            "parque hacia la compraventa y frenó el built-to-rent— es de las que "
            "el veredicto no toca por construcción (ver docs/explorations/"
            "zmrt_national.md); el número tampoco es decidible aquí.",
        ),
    ),
    Record(
        id="elmundo-temporada-interanual",
        source="El Mundo, 2026-11-02 (citing Incasòl deposit data)",
        url=("https://www.elmundo.es/economia/vivienda/2026/11/02/6ae88c7fe4d4d883668b4592.html"),
        quote=(
            "Para el alquiler temporal, cuyos precios se topan desde el pasado "
            "diciembre, hay nuevos datos de la Generalitat: la oferta ha caído "
            "un 40,5% respecto al mismo trimestre de 2025, marcando el tercer "
            "trimestre consecutivo de caída interanual (disminuyó un 65,3% en "
            "el cuarto trimestre de 2025 y un 32,7% en el primero de 2026)."
        ),
        proposition=(
            "Interanual de los depósitos de temporada: −40,5% en 2T2026 —tercera "
            "caída consecutiva—, tras −65,3% en 4T2025 y −32,7% en 1T2026."
        ),
        checks=(
            Check(
                "temporada 2T2025→2T2026 % (la afirmación: −40,5)",
                f"select 100.0 * {_cat_seasonal('2026Q2')} / {_cat_seasonal('2025Q2')} - 100.0",
                -40.5,
                0.05,
            ),
            Check(
                "temporada 4T2024→4T2025 % (la afirmación: −65,3)",
                f"select 100.0 * {_cat_seasonal('2025Q4')} / {_cat_seasonal('2024Q4')} - 100.0",
                -65.3,
                0.05,
            ),
            Check(
                "temporada 1T2025→1T2026 % (la afirmación: −32,7)",
                f"select 100.0 * {_cat_seasonal('2026Q1')} / {_cat_seasonal('2025Q1')} - 100.0",
                -32.7,
                0.05,
            ),
            Check(
                "caídas interanuales consecutivas hasta 2T2026 (la afirmación: 3)",
                "select case"
                f" when 100.0 * {_cat_seasonal('2025Q3')} / {_cat_seasonal('2024Q3')}"
                " - 100.0 < 0 then 4"
                f" when 100.0 * {_cat_seasonal('2025Q4')} / {_cat_seasonal('2024Q4')}"
                " - 100.0 < 0 then 3"
                f" when 100.0 * {_cat_seasonal('2026Q1')} / {_cat_seasonal('2025Q1')}"
                " - 100.0 < 0 then 2"
                f" when 100.0 * {_cat_seasonal('2026Q2')} / {_cat_seasonal('2025Q2')}"
                " - 100.0 < 0 then 1 else 0 end",
                3,
            ),
        ),
        contrast_checks=(
            Check(
                "el trimestre que rompe la racha hacia atrás: 3T2024→3T2025 %",
                f"select 100.0 * {_cat_seasonal('2025Q3')} / {_cat_seasonal('2024Q3')} - 100.0",
                14.5956,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "Los cuatro componentes reproducen, y con ellos se cierra el "
            "expediente del 40,5: la misma cifra había salido dos veces el mismo "
            "día con una cosa mal cada vez — eldiario imprimió el marco "
            "interanual con el número torcido (−40,2; el registro da −40,48, "
            "eldiario-temporada-caiguda) y Público imprimió el número exacto en "
            "el marco equivocado («en este semestre», que cae −36,44%, "
            "publico-temporada-semestre-405). El Mundo imprime las dos cosas "
            "bien: número y ventana.",
            "La racha empieza en 4T2025: el interanual de 3T2025 era una subida "
            "(+14,60%). «Cuyos precios se topan desde el pasado diciembre» fecha "
            "la norma (18-12-2025), pero la serie ya bajaba desde el pico de "
            "3T2025 — la cronología de economista-temporada-primer-descenso, "
            "ahora con el conteo que la frase afirma.",
        ),
    ),
    Record(
        id="elmundo-euros-m2-interanual",
        source="El Mundo, 2026-11-02 (citing Incasòl deposit data)",
        url=("https://www.elmundo.es/economia/vivienda/2026/11/02/6ae88c7fe4d4d883668b4592.html"),
        quote=(
            "El precio medio del alquiler por metro cuadrado en Barcelona marca "
            "un nuevo récord en el segundo trimestre del 2026: se sitúa en los "
            "17,13 euros mensuales, la cifra más alta de la serie histórica, "
            "tras crecer interanualmente un 3,4%."
        ),
        proposition=(
            "2T2026: la renta por m² de Barcelona marca récord histórico en "
            "17,13 €/m² al mes, un +3,4% interanual."
        ),
        missing="surface_m2",
        unverifiable=(
            "El registro de fianzas no publica superficie —no hay columna de m²—: "
            "ni el 17,13 €/m² ni su +3,4% interanual son decidibles aquí. El nivel "
            "de récord ya está registrado (moncloa-record-euros-m2); lo nuevo de "
            "esta pieza es la tasa, y necesita la misma serie ausente."
        ),
        contrast_checks=(
            Check(
                "lo que el registro sí clava: mensualidad media Barcelona, interanual 2T2026 %",
                _cat_rent(BCN, "2025Q2", "2026Q2"),
                0.4708,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "La mensualidad media creció un +0,47% en el mismo interanual: si el "
            "+3,4% del m² fuera correcto, la superficie media implícita habría "
            "caído ~−2,8% — el récord del metro saldría de pisos más pequeños, "
            "que es exactamente el «doble fenómeno» del titular. La misma "
            "aritmética de dos cifras de una pieza que xataka-superficie-711 hizo "
            "con el −4,4% y el −5,2%: la serie que las conciliaría no está "
            "clavada, así que la conciliación queda dicha, no verificada.",
        ),
    ),
    Record(
        id="elmundo-idealista-preexistencia",
        source="El Mundo, 2026-11-02 (quoting Idealista data)",
        url=("https://www.elmundo.es/economia/vivienda/2026/11/02/6ae88c7fe4d4d883668b4592.html"),
        quote=(
            "Claro que la situación previa ya era, de por sí, complicada: antes "
            "de que entrase en vigor esta última normativa -es decir, poco antes "
            "de que se cumpliesen los dos años de zonas declaras de alquiler "
            "tensionado- la oferta temporal en Barcelona se había disparado un "
            "58%, pero menguaba un 56% el de larga duración, según los datos de "
            "Idealista."
        ),
        proposition=(
            "Antes de la norma de temporada (diciembre 2025), la oferta temporal "
            "de Barcelona creció un 58% y la de larga duración cayó un 56% "
            "(anuncios de Idealista)."
        ),
        missing="listings",
        unverifiable=(
            "Son anuncios de portal, no depósitos: ninguna serie clavada cuenta "
            "listings — la misma carencia del 64% de idealista-dos-anys y de los "
            "462 contactos de xataka-fedea-anuncios. Ni el 58% ni el −56% son "
            "decidibles aquí."
        ),
        contrast_checks=(
            Check(
                "lo que el registro dice del mismo fenómeno: cuota de temporada "
                "en Barcelona, 1T2024 %",
                _cat_temporada_share_scope(BCN, "quarter_label='2024Q1'"),
                12.8526,
                0.05,
            ),
            Check(
                "… y en 2025, el año antes de la norma %",
                _cat_temporada_share_scope(BCN, "anyo=2025"),
                22.2186,
                0.05,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "El registro cuenta la misma dirección con otra serie: los contratos "
            "de temporada firmados en Barcelona crecieron un +4,6% entre 2024 y "
            "2025 y su cuota pasó del 12,85% al 22,22%; los habituales cayeron un "
            "−6,4%. «Se había disparado» y «menguaba» no se refutan — miden "
            "oferta publicada y contratos firmados, mundos distintos para la "
            "misma dirección.",
        ),
    ),
    Record(
        id="catalunyapress-nivells-extracte",
        source="Catalunya Press, 2026-11-02 (quoting the consellera Paneque)",
        url=(
            "https://www.catalunyapress.es/articulo/economia/2026-11-02/"
            "6074470-alquiler-sube-07-zonas-tensionadas-11-fuera"
        ),
        quote=(
            "En Catalunya, el precio medio en el segundo trimestre de 2026 es de "
            "877,81 euros; en las zonas tensionadas, 894,05 euros; y en las no "
            "tensionadas, 648,22 euros."
        ),
        proposition=(
            "2T2026: los niveles del extracto del Govern son 877,81 € en "
            "Catalunya, 894,05 € en las zonas tensionadas y 648,22 € en las no "
            "tensionadas."
        ),
        missing="unsuppressed",
        unverifiable=(
            "Los tres números son el agregado sin supresión de la Generalitat a "
            "una cifra decimal más que en las salidas de Público: el registro "
            "publicado suprime la renta de los municipios con pocos contratos — "
            "628 de 947 municipios con contratos en 2T2026, 781 contratos — y la "
            "media de los publicados es 884,84 / 894,46 / 656,87. Ni el nivel, "
            "ni la precisión de dos decimales, son calculables aquí."
        ),
        contrast_checks=(
            Check(
                "nivel publicado Cataluña 2T2026 (€/mes; el citado: 877,81)",
                _cat_level("1=1", "2026Q2", 2),
                884.84,
                0.005,
            ),
            Check(
                "nivel publicado zonas tensionadas 2T2026 (el citado: 894,05)",
                _cat_level(TENSIONED, "2026Q2", 2),
                894.46,
                0.005,
            ),
            Check(
                "nivel publicado zonas sin tope 2T2026 (el citado: 648,22)",
                _cat_level("wave = 0", "2026Q2", 2),
                656.87,
                0.005,
            ),
            Check(
                "municipios sin tope con renta suprimida 2T2026 (de 676 con contratos)",
                f"select count(*) from '{CAT}' where wave = 0 "
                "and quarter_label = '2026Q2' and lloguer_eur is null",
                607,
            ),
            Check(
                "municipios tensionados con renta suprimida 2T2026 (de 271)",
                f"select count(*) from '{CAT}' where {TENSIONED} "
                "and quarter_label = '2026Q2' and lloguer_eur is null",
                21,
            ),
        ),
        sources=("incasol",),
        caveats=(
            "La brecha de agregación no está repartida: en las zonas sin tope el "
            "publicado (656,87) queda 8,65 € por encima del citado (648,22), "
            "porque 607 de los 676 municipios de ese segmento no publican renta; "
            "en las tensionadas la diferencia es de 0,41 € (894,46 contra "
            "894,05), con sólo 21 municipios suprimidos. La construcción es del "
            "Govern y este repo no la reproduce; lo que sí clava es dónde la "
            "supresión muerde — y muerde casi toda en el «sin tope».",
            "Los 21 municipios tensionados suprimidos pesan 73 contratos: para "
            "que la media ponderada baje de 894,46 a 894,05 su renta media "
            "tendría que ser ~756 €, plausible para municipios pequeños — la "
            "aritmética cuadra, lo que no la convierte en verificada.",
            "El 877,81 y el 648,22 de la frase repiten las claims de Público "
            "(publico-nivel-cat-877-81 y el par sin tope); lo nuevo aquí es la "
            "precisión impresa — 894,05 no es la media publicada a dos decimales, "
            "y eso es lo que este registro fija. El 0,7%, el 11%, el −4,4% y los "
            "1.140 € de la misma pieza están ya registrados (publico-tensio-07-894, "
            "xataka-zones-tensionades, xataka-bcn-renta-44) y no se re-registran.",
        ),
    ),
    Record(
        id="metropoli-rotacio",
        source="Metrópoli Abierta, 2026-11-02 (citing Incasòl deposit data)",
        url=(
            "https://metropoliabierta.elespanol.com/economia/20261102/"
            "precio-alquiler-metro-cuadrado-alcanza-nuevo-record-barcelona-situa-"
            "euros/1003742808252_0.html"
        ),
        quote=(
            "la regulación no ha reducido la oferta, ya que el número de contratos "
            "vigentes en Cataluña ha aumentado en 2.512 en el segundo trimestre y "
            "en 23.506 desde la declaración de las zonas tensionadas, aunque sí ha "
            "disminuido la rotación, es decir, los inquilinos cambian menos de "
            "vivienda y prorrogan más sus contratos."
        ),
        proposition=(
            "Desde la declaración de las zonas tensionadas, la rotación del "
            "alquiler habitual en Catalunya disminuyó."
        ),
        checks=(
            Check(
                "altas de contratos nuevos 2T2024→2T2026 % (la rotación sólo cae "
                "si el numerador baja)",
                _cat_contracts_change("2024Q2", "2026Q2"),
                -9.7643,
                0.05,
            ),
            ArtifactCheck(
                "saldo acumulado de contratos vigentes 2T2024→2T2026 (positivo: el "
                "parque no mengua)",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2024Q2_2026Q2", "balance"),
                23503,
            ),
            ArtifactCheck(
                "saldo del trimestre (positivo: el parque crece también en 2T2026)",
                "occupancy_catalonia.json",
                ("balances", "claim_windows", "catalonia_habitual_2026Q2", "balance"),
                2512,
            ),
        ),
        sources=("incasol", "incasol_saldos"),
        caveats=(
            "Es una claim sin número, y el registro decide su signo sin medirla: "
            "las altas cayeron un −9,76% en la ventana al tiempo que el parque "
            "crecía (+23.503 netos), así que altas entre contratos vigentes cayó "
            "por más del 9,76% — cualquier nivel de parque que no mengüe da el "
            "mismo signo. Lo que el veredicto no cubre es la magnitud: exige el "
            "nivel del parque, que los workbooks no publican (el mismo input "
            "ausente del recuento de contratos vigentes).",
            "«Prorrogan más sus contratos» es la lectura que la frase da a la "
            "rotación, no una segunda medida: el registro cuenta depósitos de "
            "contratos nuevos, no prórrogas. El 2.512 y el 23.506 de la misma "
            "frase están ya registrados (publico-saldo-2t-2512; eldiario-saldo-"
            "dos-anys, donde el 23.506 quedó REFUTED contra los 23.503 del "
            "workbook) y no se re-registran.",
        ),
    ),
    Record(
        id="ejeprime-tasat-4t2025-nivell",
        source="EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025)",
        url=(
            "https://www.ejeprime.com/residencial/"
            "el-precio-de-la-vivienda-libre-fija-un-nuevo-maximo-historico-tras-subir-"
            "el-131-en-2025"
        ),
        quote=(
            "El precio medio de la vivienda libre subió un 13,1% en el último "
            "trimestre de 2025 en tasa interanual, hasta alcanzar los 2.230 euros "
            "por metro cuadrado, nuevo récord de la serie histórica tras el máximo "
            "alcanzado el trimestre previo."
        ),
        proposition=(
            "4T2025: la vivienda libre marca récord en 2.230 €/m², +13,1% "
            "interanual sobre los 2.153 €/m² de 3T2025 y +3,6% trimestral."
        ),
        checks=(
            Check("nivel nacional libre 4T2025 (€/m²)", _tasa("NACIONAL", 2025, 4), 2230),
            Check("nivel 3T2025 (la afirmación: 2.153)", _tasa("NACIONAL", 2025, 3), 2153, 0.5),
            Check(
                "el máximo anterior de 2008 (la afirmación: 2.101)",
                _tasa("NACIONAL", 2008, 1),
                2101,
                0.5,
            ),
            Check(
                "interanual 4T2024→4T2025 % (la afirmación: +13,1)",
                _tasa_ratio("NACIONAL", 2024, 4, 2025, 4),
                13.1,
                0.05,
            ),
            Check(
                "trimestral 3T2025→4T2025 % (la afirmación: +3,6)",
                _tasa_ratio("NACIONAL", 2025, 3, 2025, 4),
                3.6,
                0.05,
            ),
            Check(
                "récord: máximo nacional de la serie hasta 4T2025 (la afirmación: 2.230)",
                f"select max(eur_m2) from {TASADO} where terr_key='NACIONAL'"
                " and regimen='Libre' and (anyo < 2025 or (anyo = 2025"
                " and trimestre <= 4))",
                2230,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Los seis componentes reproducen: el nivel es exacto y las dos tasas "
            "redondean (13,0774 y 3,5572). El récord se comprueba contra la serie "
            "publicada hasta la fecha de la pieza: 2026Q1 (2.315,7) y 2026Q2 "
            "(2.355) son más altos y existen hoy en el mart, pero no en febrero "
            "de 2026 — el máximo se computa con la ventana, no contra ella.",
        ),
    ),
    Record(
        id="ejeprime-tasat-4t2025-protegida",
        source="EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025)",
        url=(
            "https://www.ejeprime.com/residencial/"
            "el-precio-de-la-vivienda-libre-fija-un-nuevo-maximo-historico-tras-subir-"
            "el-131-en-2025"
        ),
        quote=(
            "En relación a la vivienda protegida en España, el precio medio del "
            "metro cuadrado fue de 1.201 euros, un 2,7% más respecto a 2024."
        ),
        proposition="4T2025: la vivienda protegida vale 1.201 €/m², un +2,7% sobre 2024.",
        checks=(
            Check(
                "nivel protegida 4T2025 (la afirmación: 1.201)",
                _tasa("NACIONAL", 2025, 4, "Protegida"),
                1201,
                0.5,
            ),
            Check(
                "interanual protegida 4T2024→4T2025 % (la afirmación: +2,7)",
                _tasa_ratio("NACIONAL", 2024, 4, 2025, 4, "Protegida"),
                2.7,
                0.05,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "«Respecto a 2024» se lee como el mismo trimestre del año anterior "
            "(2,7108%); contra la media anual de 2024 la tasa sería otra, y la "
            "frase no elige. Reproduce en la lectura trimestral.",
        ),
    ),
    Record(
        id="ejeprime-tasat-4t2025-ccaa",
        source="EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025)",
        url=(
            "https://www.ejeprime.com/residencial/"
            "el-precio-de-la-vivienda-libre-fija-un-nuevo-maximo-historico-tras-subir-"
            "el-131-en-2025"
        ),
        quote=(
            "Por comunidades autónomas, ninguna redujo su precio frente al año "
            "previo. Sólo se registró un retroceso en Extremadura, con un ligero "
            "descenso del 0,3%. De esta manera, la Comunidad de Madrid cerró el "
            "año con el precio del metro cuadrado más elevado, con 3.902 euros. "
            "Le siguen Islas Baleares, con 3.809 euros por metro cuadrado, y País "
            "Vasco, con 2.967,1 euros por metro cuadrado."
        ),
        proposition=(
            "4T2025: ninguna CCAA cae interanual; la única caída es la trimestral "
            "de Extremadura (−0,3%); Madrid (3.902), Baleares (3.809) y País Vasco "
            "(2.967,1) son los niveles más caros."
        ),
        checks=(
            Check(
                "CCAA que caen interanual 4T2024→4T2025 (la afirmación: ninguna)",
                f"select count(*) from {TASADO} a join {TASADO} b"
                " on a.terr_key = b.terr_key"
                " where a.anyo=2025 and a.trimestre=4 and b.anyo=2024 and b.trimestre=4"
                " and a.regimen='Libre' and b.regimen='Libre'"
                " and (a.terr_key like 'C%' and a.terr_key <> 'C51+52'"
                " or a.terr_key in ('P07', 'P39', 'P26'))"
                " and a.eur_m2 < b.eur_m2",
                0,
            ),
            Check(
                "nivel Madrid CCAA (la afirmación: 3.902)",
                _tasa("CMADRIDCOMUNIDADDE", 2025, 4),
                3902,
                0.5,
            ),
            Check("nivel Baleares (la afirmación: 3.809)", _tasa("P07", 2025, 4), 3809, 0.5),
            Check(
                "nivel País Vasco (la afirmación: 2.967,1)",
                _tasa("CPAISVASCO", 2025, 4),
                2967.1,
                0.005,
            ),
            Check(
                "la única caída es trimestral: Extremadura 3T→4T2025 % (la afirmación: −0,3)",
                _tasa_ratio("CEXTREMADURA", 2025, 3, 2025, 4),
                -0.3,
                0.05,
            ),
            Check(
                "trimestral Madrid % (la afirmación: +4,5)",
                _tasa_ratio("CMADRIDCOMUNIDADDE", 2025, 3, 2025, 4),
                4.5,
                0.05,
            ),
            Check(
                "trimestral C. Valenciana % (la afirmación: +4,1)",
                _tasa_ratio("CCOMUNITATVALENCIANA", 2025, 3, 2025, 4),
                4.1,
                0.05,
            ),
            Check(
                "trimestral Ceuta y Melilla % (la afirmación: +4,1)",
                _tasa_ratio("C51+52", 2025, 3, 2025, 4),
                4.1,
                0.05,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Siete de ocho reproducen. La frase que parece contradecirse no se "
            "contradice: el −0,3% de Extremadura es la variación **trimestral** "
            "(−0,34%) y ninguna CCAA cae interanualmente — el mismo día, en otro "
            "marco, la serie anual da Extremadura +3,0% y también «ninguna cae». "
            "La juxtaposición es confusa, no falsa.",
            "El 3.809 de Baleares no reproduce a su precisión: el valor es "
            "3.809,9, que redondea a 3.810 — la pieza trunca donde imprime 2.967,1 "
            "con decimal en la misma frase. Es el modo «866» otra vez, y el único "
            "componente que falla.",
            "La comprobación de «ninguna cae» cubre las 14 CCAA con fila propia "
            "más Baleares, Cantabria y La Rioja, que publican sólo fila "
            "provincial; Madrid como provincia no existe en la fuente (sin filas "
            "P28) y Ceuta y Melilla se cuenta aparte.",
        ),
    ),
    Record(
        id="ejeprime-tasat-tipologies",
        source="EjePrime, 2026-02 (citing MIVAU valor tasado, 4T2025)",
        url=(
            "https://www.ejeprime.com/residencial/"
            "el-precio-de-la-vivienda-libre-fija-un-nuevo-maximo-historico-tras-subir-"
            "el-131-en-2025"
        ),
        quote=(
            "El valor medio del metro cuadrado de la vivienda libre de hasta cinco "
            "años de antigüedad se situó en los 2.600 euros por metro cuadrado en "
            "el cuarto trimestre, lo que supone un avance del 12,8% en comparación "
            "al año anterior. […] Por municipios de más de 25.000 habitantes, el "
            "más caro fue Santa Eulalia del Río, en Baleares, con 6.233 el metro "
            "cuadrado, y el más económico es Villarobledo (Albacete), con 634 euros"
        ),
        proposition=(
            "4T2025: la vivienda libre de hasta 5 años vale 2.600 €/m² (+12,8%); "
            "el municipio más caro es Santa Eulalia del Río (6.233) y el más "
            "barato Villarrobledo (634)."
        ),
        missing="vdp006_split",
        unverifiable=(
            "El desglose por antigüedad y los valores municipales son tablas "
            "distintas de la fuente (VDP006, series separadas de la provincial): "
            "el mart clavado sólo tiene régimen libre/protegida por provincia, CCAA "
            "y nación. Ni el 2.600, ni su +12,8%, ni los dos municipios son "
            "decidibles aquí."
        ),
        contrast_checks=(
            Check(
                "lo que sí clava el mart: la vivienda libre entera 4T2025 (€/m²)",
                _tasa("NACIONAL", 2025, 4),
                2230,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "La aritmética de la pieza encaja consigo misma: los 2.600 de hasta "
            "cinco años y el 2.219 de más de cinco que imprime la misma noticia "
            "rodean los 2.230 del conjunto —el segmento caro tiene poco peso—, "
            "pero la tabla que lo decide es otro fichero que el repo no tiene. "
            "Es el primer claim del audit que pide una tabla VDP006 hermana; el "
            "ledger lo anota como input descargable.",
        ),
    ),
    Record(
        id="elboletin-tasat-ratxa",
        source="El Boletín, 2026-02 (citing MIVAU valor tasado, 4T2025)",
        url=(
            "https://www.elboletin.com/"
            "el-precio-de-la-vivienda-libre-sube-un-131-en-2025-y-marca-record-en-2-230-"
            "euros-por-metro-cuadrado/"
        ),
        quote=(
            "La aceleración del precio consolida cinco trimestres consecutivos de "
            "incrementos interanuales por encima del 10%."
        ),
        proposition=(
            "La serie cierra 4T2025 con cinco trimestres consecutivos de "
            "incrementos interanuales superiores al 10%."
        ),
        checks=(
            Check(
                "trimestres consecutivos con interanual >10% hasta 4T2025 (la afirmación: 5)",
                "select case"
                f" when {_tasa_pct('NACIONAL', 2023, 4, 2024, 4)} > 10 then 5"
                f" when {_tasa_pct('NACIONAL', 2024, 1, 2025, 1)} > 10 then 4"
                f" when {_tasa_pct('NACIONAL', 2024, 2, 2025, 2)} > 10 then 3"
                f" when {_tasa_pct('NACIONAL', 2024, 3, 2025, 3)} > 10 then 2"
                f" when {_tasa_pct('NACIONAL', 2024, 4, 2025, 4)} > 10 then 1"
                " else 0 end",
                5,
            ),
        ),
        contrast_checks=(
            Check(
                "el trimestre que rompe la racha: 4T2023→4T2024 %",
                _tasa_ratio("NACIONAL", 2023, 4, 2024, 4),
                7.05,
                0.05,
            ),
            Check(
                "el otro por debajo del 10%: 1T2024→1T2025 %",
                _tasa_ratio("NACIONAL", 2024, 1, 2025, 1),
                8.98,
                0.05,
            ),
        ),
        sources=("tasado",),
        inputs=(10.0,),
        caveats=(
            "La racha existe, pero es de tres: los interanuales son 4,33% (1T2024), "
            "5,71% (2T2024), 5,99% (3T2024), 7,05% (4T2024), 8,98% (1T2025), "
            "10,44% (2T2025), 12,10% (3T2025) y 13,08% (4T2025). «Cinco "
            "trimestres por encima del 10%» no se sostiene en ningún corte: la "
            "lectura correcta es «cinco trimestres de aceleración».",
            "El 8,9% con el que otra salida del mismo día (noticiastrabajo) "
            "resume 1T2025 trunca el 8,98% — el modo «866» en la misma semana "
            "estadística, esta vez impreso como aceleración y no como caída.",
        ),
    ),
    Record(
        id="elindependiente-tasat-2t2026",
        source="El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026)",
        url=(
            "https://www.elindependiente.com/economia/2026/09/17/"
            "vivienda-vuelve-marcar-nuevo-record-2-355-euros-metro-cuadrado/"
        ),
        quote=(
            "El precio de la vivienda en España subió en el segundo trimestre del "
            "año un 12,5 %, hasta los 2.355 euros por metro cuadrado, un nuevo "
            "récord histórico, según la estadística de valor tasado […] Si se "
            "compara con el trimestre anterior, el primero de 2026, el incremento "
            "fue del 1,7 %"
        ),
        proposition=(
            "2T2026: la vivienda libre marca récord en 2.355 €/m², +12,5% "
            "interanual y +1,7% trimestral."
        ),
        checks=(
            Check("nivel nacional libre 2T2026 (€/m²)", _tasa("NACIONAL", 2026, 2), 2355),
            Check(
                "interanual 2T2025→2T2026 % (la afirmación: +12,5)",
                _tasa_ratio("NACIONAL", 2025, 2, 2026, 2),
                12.5,
                0.05,
            ),
            Check(
                "trimestral 1T2026→2T2026 % (la afirmación: +1,7)",
                _tasa_ratio("NACIONAL", 2026, 1, 2026, 2),
                1.7,
                0.05,
            ),
            Check(
                "récord: máximo nacional de la serie hasta 2T2026 (la afirmación: 2.355)",
                f"select max(eur_m2) from {TASADO} where terr_key='NACIONAL'"
                " and regimen='Libre' and (anyo < 2026 or (anyo = 2026"
                " and trimestre <= 2))",
                2355,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Los cuatro reproducen; el interanual es 12,491 y el trimestral 1,697. "
            "La serie arranca en 1995 y el 2T2026 es su máximo: este récord no "
            "necesita ventana, porque no hay dato posterior en el mart.",
        ),
    ),
    Record(
        id="elindependiente-tasat-2t2026-ratxa",
        source="El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026)",
        url=(
            "https://www.elindependiente.com/economia/2026/09/17/"
            "vivienda-vuelve-marcar-nuevo-record-2-355-euros-metro-cuadrado/"
        ),
        quote=(
            "Con este nuevo repunte, el valor tasado de la vivienda encadena seis "
            "trimestres por encima de los 2.000 euros/m2 y supera así los valores "
            "que se daban en plena burbuja inmobiliaria."
        ),
        proposition=(
            "2T2026: la serie nacional de vivienda libre encadena seis trimestres "
            "por encima de 2.000 €/m²."
        ),
        checks=(
            Check(
                "trimestres consecutivos por encima de 2.000 €/m² hasta 2T2026 (la afirmación: 6)",
                "select case"
                f" when {_tasa('NACIONAL', 2024, 3)} > 2000 then 8"
                f" when {_tasa('NACIONAL', 2024, 4)} > 2000 then 7"
                f" when {_tasa('NACIONAL', 2025, 1)} > 2000 then 6"
                f" when {_tasa('NACIONAL', 2025, 2)} > 2000 then 5"
                f" when {_tasa('NACIONAL', 2025, 3)} > 2000 then 4"
                f" when {_tasa('NACIONAL', 2025, 4)} > 2000 then 3"
                f" when {_tasa('NACIONAL', 2026, 1)} > 2000 then 2"
                f" when {_tasa('NACIONAL', 2026, 2)} > 2000 then 1"
                " else 0 end",
                6,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "La racha empieza en 1T2025 (2.033,4): el 4T2024 quedó en 1.972,1 y el "
            "3T2024 en 1.921,0. «Por encima de la burbuja» se sostiene en el mismo "
            "sentido: el máximo trimestral de 2007-2008 fue 2.101 (1T2008) y el "
            "2T2026 lo supera en un 12%.",
        ),
    ),
    Record(
        id="elindependiente-tasat-2t2026-semestre",
        source="El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026)",
        url=(
            "https://www.elindependiente.com/economia/2026/09/17/"
            "vivienda-vuelve-marcar-nuevo-record-2-355-euros-metro-cuadrado/"
        ),
        quote=(
            "De esta forma, el valor tasado de la vivienda ha aumentado de media "
            "un 13,2 % en el primer semestre del ejercicio."
        ),
        proposition="1S2026: el valor tasado creció de media un 13,2%.",
        checks=(
            Check(
                "media de las dos tasas interanuales del semestre % (la afirmación: 13,2)",
                "select ("
                f"{_tasa_pct('NACIONAL', 2025, 1, 2026, 1)} + "
                f"{_tasa_pct('NACIONAL', 2025, 2, 2026, 2)}) / 2.0",
                13.2,
                0.05,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "La frase no dice qué media construye, y las dos plausibles dan lo "
            "mismo a un decimal: la media de las tasas interanuales trimestrales "
            "(13,8832 y 12,491 → 13,187) y el cociente de medias semestrales "
            "(4.670,7 / 4.126,9 → 13,174). Ambas imprimen 13,2; el registro "
            "comprueba la primera y la caveat deja la segunda dicha.",
        ),
    ),
    Record(
        id="expansion-tasat-2t2026-protegida",
        source="Expansión, 2026-09-17 (citing MIVAU valor tasado, 2T2026)",
        url=(
            "https://www.expansion.com/inmobiliario/mercado/2026/09/17/"
            "6aabeb1de5fdea287a8b4580.html"
        ),
        quote=(
            "En relación a la vivienda protegida en España, el precio medio del "
            "metro cuadrado fue de 1.247 euros entre abril y junio, un 5% más "
            "respecto al mismo trimestre de 2025."
        ),
        proposition=(
            "2T2026: la vivienda protegida vale 1.247 €/m², un +5% interanual "
            "(y +2% trimestral, como imprime El Independiente)."
        ),
        checks=(
            Check(
                "nivel protegida 2T2026 (la afirmación: 1.247)",
                _tasa("NACIONAL", 2026, 2, "Protegida"),
                1247,
            ),
            Check(
                "interanual protegida 2T2025→2T2026 % (la afirmación: +5)",
                _tasa_ratio("NACIONAL", 2025, 2, 2026, 2, "Protegida"),
                5.0,
                0.5,
            ),
            Check(
                "trimestral protegida 1T2026→2T2026 % (la afirmación: +2)",
                _tasa_ratio("NACIONAL", 2026, 1, 2026, 2, "Protegida"),
                2.0,
                0.5,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Reproduce: 1.247 exacto, +4,97% interanual y +2,02% trimestral. La "
            "tasa interanual se imprime sin decimal (5), así que se comprueba con "
            "tolerancia de medio punto; el nivel es exacto y es el que fija la "
            "lectura.",
        ),
    ),
    Record(
        id="elindependiente-tasat-2t2026-antiguitat",
        source="El Independiente, 2026-09-17 (citing MIVAU valor tasado, 2T2026)",
        url=(
            "https://www.elindependiente.com/economia/2026/09/17/"
            "vivienda-vuelve-marcar-nuevo-record-2-355-euros-metro-cuadrado/"
        ),
        quote=(
            "Por tipo de vivienda libre, aquella de más de cinco años de "
            "antigüedad, subió un 12,5 % interanual en el segundo trimestre hasta "
            "alcanzar los 2.342,5 euros/m2; mientras que la vivienda de hasta "
            "cinco años también subió a doble dígito, un 12,1 %, hasta los 2.736,6 "
            "euros/m2."
        ),
        proposition=(
            "2T2026: la vivienda libre de más de cinco años vale 2.342,5 €/m² "
            "(+12,5%); la de hasta cinco años, 2.736,6 €/m² (+12,1%)."
        ),
        missing="vdp006_split",
        unverifiable=(
            "El desglose por antigüedad es una tabla VDP006 hermana que el repo "
            "no tiene: el mart clavado sólo separa régimen libre/protegida. Los "
            "cuatro números —y los «17 trimestres consecutivos por encima de "
            "2.000» que El Periódico cuenta de la misma serie— son decidibles "
            "sólo con ese fichero."
        ),
        contrast_checks=(
            Check(
                "lo que sí clava el mart: la vivienda libre entera 2T2026 (€/m²)",
                _tasa("NACIONAL", 2026, 2),
                2355,
            ),
            Check(
                "y su interanual %",
                _tasa_ratio("NACIONAL", 2025, 2, 2026, 2),
                12.491,
                0.05,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "La aritmética interna de la pieza encaja: los 2.342,5 de más de "
            "cinco años quedan por debajo del 2.355 conjunto y los 2.736,6 de "
            "hasta cinco años, muy por encima, lo que implica un parque nuevo "
            "pequeño y caro. Es el segundo claim del audit que pide la tabla de "
            "antigüedad; el ledger ya la cuenta como input descargable.",
        ),
    ),
    Record(
        id="expansion-tasat-2t2026-capitals",
        source="Expansión, 2026-09-17 (citing MIVAU valor tasado, 2T2026)",
        url=(
            "https://www.expansion.com/inmobiliario/mercado/2026/09/17/"
            "6aabeb1de5fdea287a8b4580.html"
        ),
        quote=(
            "Concretamente, en todas las capitales de provincia donde se actúa con "
            "esta herramienta que facilita la Ley de Vivienda, el crecimiento de "
            "los precios por metro cuadrado se sitúa por debajo de la media del "
            "12,5%. Es el caso de Pamplona (5,2%), Vitoria (6,5%), Girona (6,4%), "
            "Barcelona (6,9%), A Coruña (7,6%), Bilbao (7,9%), San "
            "Sebastián/Donostia (8,5%), y Lleida (9,9%)."
        ),
        proposition=(
            "2T2026: en las capitales con zona tensionada el precio crece por "
            "debajo del 12,5% medio (Pamplona 5,2%, Vitoria 6,5%, Girona 6,4%, "
            "Barcelona 6,9%, A Coruña 7,6%, Bilbao 7,9%, San Sebastián 8,5%, "
            "Lleida 9,9%)."
        ),
        missing="vdp006_municipal",
        unverifiable=(
            "La estadística clavada es provincial y autonómica, no municipal: no "
            "hay filas de capital de provincia en VDP006_01, así que ninguno de "
            "los ocho porcentajes es decidible aquí. Las tablas municipales de la "
            "misma fuente son otro fichero (ver el ledger)."
        ),
        contrast_checks=(
            Check(
                "provincia, no capital: Vitoria (Araba) %",
                _tasa_ratio("P01", 2025, 2, 2026, 2),
                7.69,
                0.05,
            ),
            Check("provincia: Girona %", _tasa_ratio("P17", 2025, 2, 2026, 2), 9.88, 0.05),
            Check("provincia: Barcelona %", _tasa_ratio("P08", 2025, 2, 2026, 2), 9.7, 0.05),
            Check("provincia: A Coruña %", _tasa_ratio("P15", 2025, 2, 2026, 2), 11.95, 0.05),
            Check("provincia: Bizkaia %", _tasa_ratio("P48", 2025, 2, 2026, 2), 10.84, 0.05),
            Check("provincia: Gipuzkoa %", _tasa_ratio("P20", 2025, 2, 2026, 2), 12.8, 0.05),
            Check("provincia: Lleida %", _tasa_ratio("P25", 2025, 2, 2026, 2), 6.76, 0.05),
        ),
        sources=("tasado",),
        caveats=(
            "Las provincias que contienen esas capitales crecen, en la serie "
            "clavada, entre el 6,76% de Lleida y el 12,80% de Gipuzkoa. La "
            "dirección que la pieza afirma (capital por debajo de la media) no es "
            "comprobable aquí, porque la capital no es la provincia: Barcelona "
            "provincia +9,70% contiene una capital que la pieza dice +6,9%, y la "
            "diferencia es el resto de la provincia.",
            "Navarra no publicó renta provincial en el par de trimestres que la "
            "comparación necesita, así que Pamplona (5,2%) se queda sin ni "
            "siquiera el contraste provincial.",
        ),
    ),
    Record(
        id="expansion-tasat-2t2026-tasacions",
        source="Expansión, 2026-09-17 (citing MIVAU valor tasado, 2T2026)",
        url=(
            "https://www.expansion.com/inmobiliario/mercado/2026/09/17/"
            "6aabeb1de5fdea287a8b4580.html"
        ),
        quote=(
            "el número de tasaciones inmobiliarias utilizadas para realizar el "
            "cálculo de los precios de la vivienda fue de 177.112 viviendas."
        ),
        proposition=("2T2026: el cálculo del valor tasado se apoyó en 177.112 tasaciones."),
        missing="appraisals",
        unverifiable=(
            "El mart clavado tiene el valor tasado, no el recuento de tasaciones "
            "que lo sostiene: VDP006_01 no publica ese campo. El 177.112 es "
            "trazable a la fuente pero no auditable desde el repo."
        ),
        sources=("tasado",),
        caveats=(
            "Es el primer claim del audit sobre el tamaño de la muestra de una "
            "estadística en vez de sobre su resultado — el dato que decide cuánta "
            "precisión tiene el resto de la pieza, impreso sin poder comprobarse.",
        ),
    ),
    Record(
        id="deia-tasat-1t2026",
        source="Deia, 2026-05-28 (citing MIVAU valor tasado, 1T2026)",
        url=(
            "https://www.deia.eus/economia/2026/05/28/"
            "vivienda-sube-14-marzo-bate-record-11127994.amp.html"
        ),
        quote=(
            "entre enero y marzo, el valor medio se disparó un 13,9 % interanual "
            "hasta alcanzar los 2.315,7 euros por metro cuadrado, un nuevo máximo "
            "histórico en la serie […] En comparación con el último trimestre de "
            "2025, los precios subieron un 3,8 %"
        ),
        proposition=(
            "1T2026: la vivienda libre marca récord en 2.315,7 €/m², +13,9% "
            "interanual y +3,8% trimestral."
        ),
        checks=(
            Check(
                "nivel nacional libre 1T2026 (la afirmación: 2.315,7)",
                _tasa("NACIONAL", 2026, 1),
                2315.7,
                0.005,
            ),
            Check(
                "interanual 1T2025→1T2026 % (la afirmación: +13,9)",
                _tasa_ratio("NACIONAL", 2025, 1, 2026, 1),
                13.9,
                0.05,
            ),
            Check(
                "trimestral 4T2025→1T2026 % (la afirmación: +3,8)",
                _tasa_ratio("NACIONAL", 2025, 4, 2026, 1),
                3.8,
                0.05,
            ),
            Check(
                "récord: máximo nacional de la serie hasta 1T2026 (la afirmación: 2.315,7)",
                f"select max(eur_m2) from {TASADO} where terr_key='NACIONAL'"
                " and regimen='Libre' and (anyo < 2026 or (anyo = 2026"
                " and trimestre <= 1))",
                2315.7,
                0.005,
            ),
        ),
        contrast_checks=(
            Check(
                "el récord superado: 4T2025 (€/m²)",
                _tasa("NACIONAL", 2025, 4),
                2230,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Los cuatro reproducen — 13,8832 y 3,843 impresos como 13,9 y 3,8 — y "
            "aquí el récord sí necesita ventana, al revés que en el 4T2025: el "
            "máximo es el 2T2026 (2.355). La regla del audit se ve en los dos "
            "sentidos: el 2T2026 no tenía sucesor; el 1T2026 lo tiene, y su "
            "récord es de fecha, no de serie actual.",
            "La pieza añade el marco 2025 — «cerró 2025 con un alza del 13,1% y "
            "2.230 €/m², un importe relegado al segundo más alto» — que también "
            "reproduce: 2.230 es el segundo valor de la serie hasta 1T2026.",
        ),
    ),
    Record(
        id="deia-tasat-1t2026-ratxa",
        source="Deia, 2026-05-28 (citing MIVAU valor tasado, 1T2026)",
        url=(
            "https://www.deia.eus/economia/2026/05/28/"
            "vivienda-sube-14-marzo-bate-record-11127994.amp.html"
        ),
        quote=(
            "Con los datos del primer trimestre de 2026, la vivienda encadena "
            "cinco trimestres consecutivos por encima de los 2.000 euros/m2, una "
            "barrera psicológica que supera los valores que se daban en plena "
            "burbuja inmobiliaria."
        ),
        proposition=(
            "1T2026: la serie nacional de vivienda libre encadena cinco trimestres "
            "por encima de 2.000 €/m²."
        ),
        checks=(
            Check(
                "trimestres consecutivos por encima de 2.000 €/m² hasta 1T2026 (la afirmación: 5)",
                "select case"
                f" when {_tasa('NACIONAL', 2024, 4)} > 2000 then 6"
                f" when {_tasa('NACIONAL', 2025, 1)} > 2000 then 5"
                f" when {_tasa('NACIONAL', 2025, 2)} > 2000 then 4"
                f" when {_tasa('NACIONAL', 2025, 3)} > 2000 then 3"
                f" when {_tasa('NACIONAL', 2025, 4)} > 2000 then 2"
                f" when {_tasa('NACIONAL', 2026, 1)} > 2000 then 1"
                " else 0 end",
                5,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Cinco exactos: la racha empieza en 1T2025 (2.033,4) y el 4T2024 se "
            "quedó en 1.972,1. El conteo del 2T2026 — seis — se publica tres "
            "meses después, y las dos piezas lo dicen bien cada una en su fecha.",
        ),
    ),
    Record(
        id="deia-tasat-1t2026-antiguitat",
        source="Deia, 2026-05-28 (citing MIVAU valor tasado, 1T2026)",
        url=(
            "https://www.deia.eus/economia/2026/05/28/"
            "vivienda-sube-14-marzo-bate-record-11127994.amp.html"
        ),
        quote=(
            "Por tipo de vivienda, el valor tasado de aquella de hasta cinco años "
            "de antigüedad registró una subida del 3,4 % intertrimestral. […] Su "
            "precio se situó en 2.303,8 euros/m2 tras un incremento del 13,8 %, el "
            "mayor avance entre los tipos de vivienda analizados."
        ),
        proposition=(
            "1T2026: la vivienda libre de hasta cinco años sube un 3,4% "
            "trimestral, hasta 2.303,8 €/m² (+13,8% interanual)."
        ),
        missing="vdp006_split",
        unverifiable=(
            "El desglose por antigüedad sigue siendo la tabla VDP006 hermana que "
            "el repo no tiene: el mart clavado solo separa régimen "
            "libre/protegida. Es la tercera pieza del audit que la necesita."
        ),
        contrast_checks=(
            Check(
                "lo que sí clava el mart: la vivienda libre entera 1T2026 (€/m²)",
                _tasa("NACIONAL", 2026, 1),
                2315.7,
                0.005,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "La aritmética interna encaja: 2.303,8 con +3,4% trimestral implica "
            "~2.228 en 4T2025 para el segmento nuevo, coherente con el 2.230 del "
            "conjunto. Dicho, no verificado: la tabla que lo decide no está.",
        ),
    ),
    Record(
        id="istac-canarias-1t2026",
        source="ISTAC (Gobierno de Canarias), 2026-05 (citing MIVAU valor tasado, 1T2026)",
        url=(
            "https://www.gobiernodecanarias.org/istac/.content/noticias/"
            "estadistica-valor-tasado-vivienda-canarias-noticia-2026-primer-trimestre.htm"
        ),
        quote=(
            "En el primer trimestre de 2026, el valor tasado medio de la vivienda "
            "libre en Canarias se situó en 2.233,7 euros el metro cuadrado, lo que "
            "supone un 13,6% más que en el mismo periodo de 2025. A nivel "
            "nacional, el incremento anual ha sido algo mayor: un 13,9%; y el "
            "valor asciende a 2.315,7 euros por metro cuadrado."
        ),
        proposition=("1T2026: Canarias 2.233,7 €/m² (+13,6%); España 2.315,7 €/m² (+13,9%)."),
        checks=(
            Check(
                "nivel Canarias 1T2026 (la afirmación: 2.233,7)",
                _tasa("CCANARIAS", 2026, 1),
                2233.7,
                0.005,
            ),
            Check(
                "interanual Canarias % (la afirmación: +13,6)",
                _tasa_ratio("CCANARIAS", 2025, 1, 2026, 1),
                13.6,
                0.05,
            ),
            Check(
                "nivel nacional 1T2026 (la afirmación: 2.315,7)",
                _tasa("NACIONAL", 2026, 1),
                2315.7,
                0.005,
            ),
            Check(
                "interanual nacional % (la afirmación: +13,9)",
                _tasa_ratio("NACIONAL", 2025, 1, 2026, 1),
                13.9,
                0.05,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Un estadístico autonómico citando al Ministerio reproduce las cuatro "
            "cifras —13,63% canario contra 13,88% nacional, en el orden que la "
            "nota afirma («algo mayor» a nivel nacional)—. Es la primera salida "
            "del audit firmada por una oficina estadística en vez de un medio, y "
            "la que menos redondea.",
        ),
    ),
    Record(
        id="aquimicasa-tasat-1t2026-ccaa",
        source="Aquí Mi Casa, 2026-06 (citing MIVAU valor tasado, 1T2026)",
        url=(
            "https://www.aquimicasa.net/blog/vivienda/"
            "compraventa-de-viviendas/precio-de-la-vivienda-primer-trimestre/"
        ),
        quote=(
            "Por encima de los 2.000 euros por metro cuadrado se encuentran también "
            "Cataluña (2.748,7 euros), Andalucía (2.315,7 euros), Canarias (2.233,7 "
            "euros) y Ceuta y Melilla (2.161,6 euros). Los incrementos interanuales "
            "más acusados del trimestre se registraron en Cantabria (17,4%), "
            "Comunidad Valenciana (17,2%), Comunidad de Madrid (16,4%), Aragón "
            "(15,6%) y Asturias (15,4%). Incluso en los territorios más asequibles "
            "la situación es preocupante: Extremadura fue la única comunidad donde "
            "el valor tasado quedó por debajo de los 1.000 euros por metro "
            "cuadrado, con 970,5 euros."
        ),
        proposition=(
            "1T2026: Cataluña 2.748,7, Andalucía 2.315,7, Canarias 2.233,7 y Ceuta "
            "y Melilla 2.161,6 €/m²; las mayores subidas en Cantabria 17,4%, C. "
            "Valenciana 17,2%, Madrid 16,4%, Aragón 15,6% y Asturias 15,4%; "
            "Extremadura, única por debajo de 1.000, con 970,5."
        ),
        checks=(
            Check(
                "nivel Cataluña (la afirmación: 2.748,7)",
                _tasa("CCATALUNA", 2026, 1),
                2748.7,
                0.005,
            ),
            Check(
                "nivel Andalucía (la afirmación: 2.315,7)",
                _tasa("CANDALUCIA", 2026, 1),
                2315.7,
                0.005,
            ),
            Check(
                "nivel Canarias (la afirmación: 2.233,7)",
                _tasa("CCANARIAS", 2026, 1),
                2233.7,
                0.005,
            ),
            Check(
                "nivel Ceuta y Melilla (la afirmación: 2.161,6)",
                _tasa("C51+52", 2026, 1),
                2161.6,
                0.005,
            ),
            Check(
                "interanual Cantabria % (la afirmación: 17,4)",
                _tasa_ratio("P39", 2025, 1, 2026, 1),
                17.4,
                0.05,
            ),
            Check(
                "interanual C. Valenciana % (la afirmación: 17,2)",
                _tasa_ratio("CCOMUNITATVALENCIANA", 2025, 1, 2026, 1),
                17.2,
                0.05,
            ),
            Check(
                "interanual Madrid % (la afirmación: 16,4)",
                _tasa_ratio("CMADRIDCOMUNIDADDE", 2025, 1, 2026, 1),
                16.4,
                0.05,
            ),
            Check(
                "interanual Aragón % (la afirmación: 15,6)",
                _tasa_ratio("CARAGON", 2025, 1, 2026, 1),
                15.6,
                0.05,
            ),
            Check(
                "interanual Asturias % (la afirmación: 15,4)",
                _tasa_ratio("CASTURIASPRINCIPADODE", 2025, 1, 2026, 1),
                15.4,
                0.05,
            ),
            Check(
                "nivel Extremadura (la afirmación: 970,5)",
                _tasa("CEXTREMADURA", 2026, 1),
                970.5,
                0.005,
            ),
            Check(
                "CCAA por debajo de 1.000 €/m² (la afirmación: única)",
                f"select count(*) from {TASADO} where anyo=2026 and trimestre=1"
                " and regimen='Libre' and eur_m2 < 1000"
                " and (terr_key like 'C%' or terr_key in ('P07', 'P39', 'P26'))",
                1,
            ),
        ),
        sources=("tasado",),
        caveats=(
            "Diez de once reproducen — las cinco subidas al decimal, Extremadura "
            "clavada y únicamente por debajo de 1.000 —. La que falla es de "
            "manada: el «Andalucía (2.315,7)» de la frase es el valor nacional "
            "pegado a la comunidad; Andalucía vale 1.924,9 €/m². El número que el "
            "lector ve junto a «Andalucía» existe en la fuente, sólo que como "
            "España.",
            "La lista de «por encima de 2.000» tampoco está completa: Madrid "
            "(4.047,5), Baleares (3.885,6), País Vasco (3.036,3) y Cantabria "
            "(2.081,7) también lo superan en el mismo trimestre — siete claves "
            "regionales, no cuatro. La frase es un ejemplo, no un censo, y el "
            "audit la trata como tal: las cuatro que nombra se comprueban, las "
            "que omite no la refutan.",
        ),
    ),
    Record(
        id="idealista-irav-octubre-2026",
        source="idealista/news, 2026-11-13 (citing the INE IRAV)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/11/13/"
            "924082-se-confirma-la-renovacion-de-alquileres-al-2-con-el-ipc-al-4-9-"
            "y-el-irav-2-57-en"
        ),
        quote=(
            "el índice de referencia para la actualización anual de los contratos "
            "de alquiler (IRAV), se situó en el 2,57% interanual en octubre, una "
            "tasa superior al 2,54% de septiembre y la más elevada desde que "
            "comenzó a publicarse este indicador, en noviembre de 2024."
        ),
        proposition=(
            "IRAV de octubre de 2026: 2,57% interanual, por encima del 2,54% de "
            "septiembre y máximo de la serie desde noviembre de 2024."
        ),
        checks=(
            Check(
                "IRAV octubre 2026 % (la afirmación: 2,57)",
                _irav(2026, 10),
                2.57,
                0.005,
            ),
            Check(
                "IRAV septiembre 2026 % (la afirmación: 2,54)",
                _irav(2026, 9),
                2.54,
                0.005,
            ),
            Check(
                "máximo de la serie hasta octubre de 2026 (la afirmación: 2,57)",
                f"select max(irav_pct) from '{IRAV}'",
                2.57,
                0.005,
            ),
            Check(
                "la serie empieza en noviembre de 2024 (el 2,20% de arranque)",
                _irav(2024, 11),
                2.2,
                0.005,
            ),
        ),
        sources=("irav",),
        reprints=("Europapress, 2026-11-13",),
        caveats=(
            "Europapress imprimió las mismas tres cifras ese mismo viernes: «se "
            "situó en el 2,57% interanual en octubre, tasa superior al 2,54% de "
            "septiembre y la más elevada desde que comenzó a publicarse este "
            "indicador, en noviembre de 2024». Es la misma afirmación, así que no "
            "gana registro propio: la regla es una afirmación y un registro, y sus "
            "tres cifras ya están decididas aquí. El mismo cable apareció en "
            "informacion.es con el mismo titular. Una tercera pieza, de "
            "eldiariodemadrid.es, no se pudo abrir —el sitio bloquea el acceso "
            "automatizado— y por tanto no se audita: una afirmación que no se puede "
            "citar no se puede auditar.",
            "Los cuatro reproducen exactamente: 2,57 y 2,54 son los dos últimos "
            "publicados, el máximo de la serie de 24 meses es el 2,57 de octubre, "
            "y la serie arranca en el 2,20 de noviembre de 2024. Es la primera vez "
            "que el audit decide una afirmación sobre el índice que *es* el tope "
            "de actualización: mide el techo, no una renta observada.",
            "El decreto (RDL 29/2026) que devuelve el tope al 2% hasta el 31 de "
            "diciembre de 2027 es un instrumento legal, no una serie: el audit lo "
            "lee como contexto y no lo califica. Lo que sí fija la fuente es lo "
            "que dispone ese decreto: el IRAV no se aplica directamente mientras "
            "el tope del 2% esté vigente.",
        ),
    ),
    Record(
        id="idealista-irav-ratxa",
        source="idealista/news, 2026-11-13 (citing the INE IRAV)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/11/13/"
            "924082-se-confirma-la-renovacion-de-alquileres-al-2-con-el-ipc-al-4-9-"
            "y-el-irav-2-57-en"
        ),
        quote=(
            "Con este dato en el décimo mes de 2026, el IRAV acumula 17 meses "
            "consecutivos por encima del 2%."
        ),
        proposition=(
            "Con el dato de octubre de 2026, el IRAV acumula 17 meses consecutivos "
            "por encima del 2%."
        ),
        checks=(
            Check(
                "meses consecutivos con IRAV >2% hasta octubre de 2026 (la afirmación: 17)",
                "select case"
                f" when {_irav(2025, 5)} > 2 then 18"
                f" when {_irav(2025, 6)} > 2 then 17"
                f" when {_irav(2025, 7)} > 2 then 16"
                f" when {_irav(2025, 8)} > 2 then 15"
                f" when {_irav(2025, 9)} > 2 then 14"
                f" when {_irav(2025, 10)} > 2 then 13"
                f" when {_irav(2025, 11)} > 2 then 12"
                f" when {_irav(2025, 12)} > 2 then 11"
                f" when {_irav(2026, 1)} > 2 then 10"
                f" when {_irav(2026, 2)} > 2 then 9"
                f" when {_irav(2026, 3)} > 2 then 8"
                f" when {_irav(2026, 4)} > 2 then 7"
                f" when {_irav(2026, 5)} > 2 then 6"
                f" when {_irav(2026, 6)} > 2 then 5"
                f" when {_irav(2026, 7)} > 2 then 4"
                f" when {_irav(2026, 8)} > 2 then 3"
                f" when {_irav(2026, 9)} > 2 then 2"
                f" when {_irav(2026, 10)} > 2 then 1"
                " else 0 end",
                17,
            ),
        ),
        context_checks=(
            Check(
                "el mes que rompe la racha hacia atrás: mayo de 2025 %",
                _irav(2025, 5),
                1.99,
                0.005,
            ),
            Check(
                "el otro mes por debajo del 2%: marzo de 2025 %",
                _irav(2025, 3),
                1.98,
                0.005,
            ),
        ),
        sources=("irav",),
        reprints=("Europapress, 2026-11-13",),
        inputs=(2.0,),
        caveats=(
            "Europapress contó lo mismo: «Con el dato de octubre, este índice "
            "acumula 17 meses consecutivos por encima del 2%». Misma afirmación y "
            "mismo recuento, así que el registro es este y no un segundo.",
            "Diecisiete exactos: la racha empieza en junio de 2025 (2,10) y el "
            "mayo anterior se quedó en 1,99; marzo de 2025 fue el otro mes por "
            "debajo del 2%. Es el mismo tipo de conteo que el audit usa para las "
            "rachas del 10% y del 2.000 €/m² — la diferencia es que aquí la serie "
            "es la que fija el tope de la actualización, no un resultado medido.",
        ),
    ),
    Record(
        id="idealista-ipc-octubre-4-9",
        source="idealista/news, 2026-11-13 (citing the INE CPI)",
        url=(
            "https://www.idealista.com/news/inmobiliario/vivienda/2026/11/13/"
            "924082-se-confirma-la-renovacion-de-alquileres-al-2-con-el-ipc-al-4-9-"
            "y-el-irav-2-57-en"
        ),
        quote=(
            "En un momento en el que la inflación se mantiene alta, con un 4,9% "
            "octubre, similar al de septiembre, los alquileres solo podrán "
            "incrementarse hasta un 2%, y ni siquiera en todos los casos."
        ),
        proposition=("Octubre de 2026: el IPC interanual fue del 4,9%, similar al de septiembre."),
        checks=(
            Check(
                "IPC nacional, interanual de octubre de 2026 %",
                _ipc_month_sql("Nacional", 2026, 10),
                4.9,
                0.05,
            ),
            Check(
                "IPC nacional, interanual de septiembre de 2026 %",
                _ipc_month_sql("Nacional", 2026, 9),
                4.9,
                0.05,
            ),
        ),
        contrast_checks=(
            Check(
                "la distancia que la frase llama «similar» (pp entre septiembre y octubre)",
                f"select ({_ipc_rate('Nacional', 2026, 10)}) - ({_ipc_rate('Nacional', 2026, 9)})",
                -0.0495,
                0.005,
            ),
            Check(
                "IPC medio anual 2026 sobre 2025 %",
                "select 100.0 * (select ipc from ipc_anual where territorio"
                "='Nacional' and anyo=2026) / (select ipc from ipc_anual where"
                " territorio='Nacional' and anyo=2025) - 100.0",
                3.314,
                0.05,
            ),
        ),
        sources=("ipc_mensual", "ipc", "irav"),
        caveats=(
            "Octubre cierra en 4,8666 y septiembre en 4,9161: los dos imprimen 4,9, así "
            "que «similar» es exacto y la diferencia real es de medio punto de los que "
            "la frase no habla (−0,05 pp).",
            "La media anual de 2026 crece un 3,31%, no el 4,9% de octubre: las dos "
            "cifras son compatibles y no comparables. La segunda mitad de la frase —el "
            "tope del 2%— es el decreto, que el audit no califica.",
        ),
    ),
    Record(
        id="alquigest-irav-bajo-ipc-2026",
        accessed="2026-11-30",
        source="Alquigest, noticia fechada 2026-09-28, consultada 2026-11 (cifras de octubre)",
        url="https://alquigest.com/noticias/actualizacion-renta-alquiler-irav-ipc/",
        quote=(
            "Por su forma de cálculo, el IRAV es más estable que el IPC y en 2026 se ha "
            "mantenido siempre por debajo de él, por lo que en la práctica es el "
            "porcentaje que se [aplica]."
        ),
        proposition=(
            "En 2026 el IRAV se ha mantenido siempre por debajo del IPC, y es más estable que él."
        ),
        checks=(
            Check(
                "meses de 2026 con IRAV e IPC comparables (enero a octubre)",
                f"select count(*) from ({_irav_vs_ipc()}) as p",
                10,
                0,
            ),
            Check(
                "meses de 2026 en que el IRAV no quedó por debajo del IPC",
                f"select count(*) from ({_irav_vs_ipc()}) as p where irav_pct >= ipc_pct",
                0,
                0,
            ),
            Check(
                "distancia mínima IRAV↔IPC en 2026 (enero, pp)",
                f"select min(ipc_pct - irav_pct) from ({_irav_vs_ipc()}) as p",
                0.1495,
                0.005,
            ),
            Check(
                "distancia máxima IRAV↔IPC en 2026 (septiembre, pp)",
                f"select max(ipc_pct - irav_pct) from ({_irav_vs_ipc()}) as p",
                2.3761,
                0.005,
            ),
            Check(
                "dispersión del IRAV en 2026 (desviación típica, pp)",
                f"select stddev_samp(irav_pct) from ({_irav_vs_ipc()}) as p",
                0.148,
                0.005,
            ),
            Check(
                "dispersión del IPC en 2026 (desviación típica, pp)",
                f"select stddev_samp(ipc_pct) from ({_irav_vs_ipc()}) as p",
                0.9158,
                0.005,
            ),
        ),
        contrast_checks=(
            Check(
                "IRAV de octubre de 2026 %",
                _irav(2026, 10),
                2.57,
                0.005,
            ),
            Check(
                "IPC interanual de octubre de 2026 %",
                _ipc_month_sql("Nacional", 2026, 10),
                4.8666,
                0.005,
            ),
        ),
        sources=("irav", "ipc_mensual"),
        caveats=(
            "La primera mitad es casi una identidad: el IRAV es el mínimo entre la "
            "variación anual del IPC, la de la inflación subyacente y la media ajustada "
            "(DA 11ª de la Ley 12/2023), con suelo en 0 y techo en 2. Que quede por "
            "debajo del IPC general no es un hallazgo del mercado: es su definición, y "
            "lo que la frase llama «más estable» es el techo haciendo su trabajo. La "
            "distancia crece de 0,15 pp en enero a 2,38 pp en septiembre según el IPC "
            "se despega y el IRAV no puede seguirlo.",
            "Los dos registros que la pieza cita —2,57% y 4,9%— son los de octubre y ya "
            "están auditados en `idealista-irav-octubre-2026` e `idealista-ipc-octubre-4-9`; "
            "aquí no se repiten. La noticia aparece fechada el 28 de septiembre en el "
            "índice del sitio y cita cifras de octubre, que el INE publicó a mediados "
            "de noviembre: o la fecha es la de publicación y el cuerpo se actualizó, o "
            "la del índice está mal. El audit no lo decide.",
        ),
    ),
    Record(
        id="ocu-ipc-octubre-4-9",
        accessed="2026-11-30",
        source="OCU (fincas y casas), 2026-11-13 (citing the INE CPI, IRAV of October)",
        url=(
            "https://www.ocu.org/fincas-y-casas/gestion/alquiler/analisis/2025/12/"
            "subira-la-renta-en-2026"
        ),
        quote=(
            "La variación anual del IPC en el mes de octubre se situó en el 4,9% según "
            "el INE. El IRAV de octubre se fijó en el 2,57%."
        ),
        proposition=(
            "La variación anual del IPC de octubre de 2026 fue del 4,9%, y a dos "
            "decimales del 4,90%."
        ),
        checks=(
            Check(
                "IPC nacional, interanual de octubre de 2026, a un decimal %",
                _ipc_month_sql("Nacional", 2026, 10),
                4.9,
                0.05,
            ),
            Check(
                "IPC nacional, interanual de octubre de 2026, a dos decimales %",
                _ipc_month_sql("Nacional", 2026, 10),
                4.90,
                0.005,
            ),
        ),
        contrast_checks=(
            Check(
                "lo que imprime el dato a dos decimales: 4,87 %",
                _ipc_month_sql("Nacional", 2026, 10),
                4.8666,
                0.005,
            ),
            Check(
                "IPC interanual de septiembre de 2026 %",
                _ipc_month_sql("Nacional", 2026, 9),
                4.9161,
                0.005,
            ),
        ),
        sources=("ipc_mensual",),
        caveats=(
            "Un decimal y dos no dicen lo mismo aquí: el dato es 4,8666, que imprime "
            "4,9 y también 4,87. El 4,90 del gráfico y de la nota reclama un decimal "
            "que el índice no tiene, así que la frase vale en su forma de un decimal y "
            "falla en la de dos: PARTIAL, por precisión y no por cifra.",
            "La misma página dice «el IPC fue del 4,9%» arriba y «del 4,90%» al pie; "
            "el audit las mide por separado porque el lector que compara con su recibo "
            "usa la segunda.",
        ),
    ),
    Record(
        id="ocu-irav-octubre-2-57",
        accessed="2026-11-30",
        source="OCU (fincas y casas), 2026-11-13 (citing the INE IRAV)",
        url=(
            "https://www.ocu.org/fincas-y-casas/gestion/alquiler/analisis/2025/12/"
            "subira-la-renta-en-2026"
        ),
        quote="El IRAV de octubre se fijó en el 2,57%.",
        proposition="El IRAV de octubre de 2026 fue del 2,57%.",
        checks=(
            Check(
                "IRAV de octubre de 2026 % (la afirmación: 2,57)",
                _irav(2026, 10),
                2.57,
                0.005,
            ),
        ),
        contrast_checks=(
            Check(
                "IRAV de septiembre de 2026 % (donde se quedó el escaparate de la página)",
                _irav(2026, 9),
                2.54,
                0.005,
            ),
        ),
        sources=("irav",),
        caveats=(
            "Exacto, y es el índice que la página necesita: el escaparate de "
            "actualización se quedó en el 2,54 de septiembre y el cuerpo ya usa el "
            "2,57 de octubre, que es el que rige las anualidades desde el 13 de "
            "noviembre.",
        ),
    ),
    Record(
        id="ocu-grafico-dos-meses",
        accessed="2026-11-30",
        source="OCU (fincas y casas), 2026-11-13 (the IRAV/IPC chart)",
        url=(
            "https://www.ocu.org/fincas-y-casas/gestion/alquiler/analisis/2025/12/"
            "subira-la-renta-en-2026"
        ),
        quote=(
            "Gráfica de barras que compara los valores mensuales del IRAV y del IPC "
            "entre febrero y octubre de 2026."
        ),
        proposition=(
            "Las nueve barras del gráfico son, cada una, el par IRAV/IPC de su propio "
            "mes, de febrero a octubre de 2026."
        ),
        checks=(
            Check(
                "barras (feb–oct) cuyo par coincide con el de su propio mes, de 9",
                f"{_ocu_chart_pairs()} select count(*) from chart c join pinned p"
                " on p.anyo=c.anyo and p.mes=c.mes"
                " where round(p.irav_pct, 2)=c.irav and round(p.ipc_pct, 1)=c.ipc",
                9,
                0,
            ),
            Check(
                "barras cuyo par coincide con el de dos meses antes, de 9",
                f"{_ocu_chart_pairs()} select count(*) from chart c join pinned p"
                " on p.anyo=case when c.mes<=2 then c.anyo-1 else c.anyo end"
                " and p.mes=case when c.mes<=2 then c.mes+10 else c.mes-2 end"
                " where round(p.irav_pct, 2)=c.irav and round(p.ipc_pct, 1)=c.ipc",
                0,
                0,
            ),
        ),
        contrast_checks=(
            Check(
                "la barra de octubre, la única que coincide con su propio mes: IRAV %",
                _irav(2026, 10),
                2.57,
                0.005,
            ),
            Check(
                "el par de abril del gráfico (2,00/2,00) frente al real (2,40/3,25) %",
                f"{_ocu_chart_pairs()} select round(p.irav_pct, 2) from chart c"
                " join pinned p on p.anyo=c.anyo and p.mes=c.mes where c.mes=4",
                2.40,
                0.005,
            ),
        ),
        sources=("irav", "ipc_mensual"),
        caveats=(
            "Siete de las nueve barras son el par correcto de exactamente dos meses "
            "antes: la de febrero es el par de diciembre de 2025 (2,32/2,90), la de "
            "septiembre el de julio (2,49/3,60). Octubre es la única que coincide con "
            "su mes, y es la que el texto destaca. Abril no coincide con ninguno de "
            "los dos: el gráfico pone 2,00/2,00 donde la serie tiene 2,40/3,25 — el "
            "2% del decreto, no un dato del INE.",
            "La consecuencia práctica es la que un inquilino paga: quien mire las "
            "barras para saber qué IPC le toca en septiembre leerá 3,6% cuando el "
            "publicado fue 4,92%, y un propietario que aplique el IRAV de la barra de "
            "septiembre (2,49) usará el de julio. El audit no califica la intención; "
            "fija que las etiquetas no corresponden.",
        ),
    ),
    Record(
        id="lavanguardia-esforc-30",
        accessed="2026-11-30",
        source="La Vanguardia, 2026-06-09 (citing the Cofidis observatory, 6.185 interviews)",
        url=(
            "https://www.lavanguardia.com/economia/20260609/11560116/"
            "76-barceloneses-dedican-mas-30-ingresos-pagar-hipoteca-alquiler.html"
        ),
        quote=(
            "un 71,9% de catalanes encuestados por esta entidad financiera superan la "
            "llamada tasa de esfuerzo del 30%, porcentaje que aumenta hasta el 75,8% en "
            "el caso de la ciudad de Barcelona, según la muestra, que parte de 6.185 "
            "encuestas realizadas a personas en todo el territorio español."
        ),
        proposition=(
            "El 71,9% de los catalanes encuestados (75,8% en Barcelona) destina más del "
            "30% de sus ingresos a pagar hipoteca o alquiler."
        ),
        missing="survey_microdata",
        unverifiable=(
            "Es una encuesta de personas, no un registro de contratos: sin la muestra de "
            "6.185 entrevistas no hay forma de recalcular el porcentaje, y el registro "
            "clavado no es la misma población —cuenta contratos nuevos de alquiler, no "
            "personas, ni pagos de hipoteca, ni alquileres firmados hace años—. El audit "
            "no puede emparejar las dos cosas, y decir lo contrario sería su propio error "
            "de ámbito."
        ),
        contrast_checks=(
            Check(
                "contratos nuevos cuyo alquiler pasa del 30% de la renta neta del hogar, "
                "Cataluña 2T2026 %",
                _esforc_share_sql("1 = 1", "2026Q2"),
                2.6180,
                0.005,
            ),
            Check(
                "… y en Barcelona ciudad %",
                _esforc_share_sql(BCN, "2026Q2"),
                0.0,
                0.005,
            ),
            Check(
                "los mismos contratos contra el salario bruto por persona, Cataluña %",
                _esforc_share_sql("1 = 1", "2026Q2", indicador="bruta_persona"),
                97.1599,
                0.005,
            ),
            Check(
                "… y en Barcelona ciudad %",
                _esforc_share_sql(BCN, "2026Q2", indicador="bruta_persona"),
                100.0,
                0.005,
            ),
            Check(
                "la misma pregunta con la línea en el 25% de la renta del hogar, Cataluña %",
                _esforc_share_sql("1 = 1", "2026Q2", thr=0.25),
                40.6031,
                0.005,
            ),
        ),
        sources=("incasol", "renta_hogar"),
        caveats=(
            "El registro no contradice el 71,9%: mide otra cosa. Contesta a la pregunta "
            "con dos poblaciones distintas y dos respuestas que no se parecen —2,62% de "
            "los contratos nuevos de Cataluña superan el 30% de la renta neta del hogar, "
            "97,16% si se divide por el salario bruto de una persona—, y el 71,9% de la "
            "encuesta cae entre las dos porque no es ni una ni otra: son personas, con "
            "hipotecas incluidas y contratos de cualquier año.",
            "El umbral también decide. Con la línea en el 25% de la renta del hogar, el "
            "registro pasa de 2,62% a 40,60% de los contratos: la distribución catalana "
            "se concentra justo por debajo del 30%, así que la misma estadística es «casi "
            "nadie» o «dos de cada cinco» según dónde se ponga la raya. Un titular que "
            "cita el 30% como límite recomendado está citando el punto donde su propia "
            "distribución se acaba.",
            "Lo único que el audit puede afirmar del 71,9% es que no puede comprobarlo, y "
            "que la parte del registro que sí clava no sirve para confirmarlo ni para "
            "desmentirlo. Es la primera vez que la negativa protege a la fuente de una "
            "comparación que el propio audit habría hecho mal.",
        ),
    ),
    Record(
        id="fotocasa-esforc-50",
        accessed="2026-11-30",
        source="La Vanguardia, 2026-06-01 (citing Fotocasa's salary report for 2025)",
        url=(
            "https://www.lavanguardia.com/economia/20260601/11552649/"
            "inquilino-alquiler-vivienda-salario-sueldo-f.html"
        ),
        quote=(
            "El inquilino medio ya dedica la mitad de su sueldo al pago del alquiler, "
            "con Barcelona como la provincia donde mayor proporción se destina, un "
            "76%, según un informe de Fotocasa que compara el salario con el pago del "
            "arrendamiento."
        ),
        proposition=(
            "En 2025 el inquilino medio dedicó el 50% de su sueldo bruto al alquiler, y "
            "en la provincia de Barcelona el 76%."
        ),
        missing="wage_gross",
        unverifiable=(
            "El denominador del estudio es el salario bruto por trabajador (la EAES del "
            "INE) y ese dato no está clavado —ni el salario de 2025 ni el de la ventana "
            "que usa el portal—, y el 76% de Barcelona exige además el precio de oferta "
            "que el propio portal publica. Ni el 50% ni el 76% se reproducen aquí."
        ),
        contrast_checks=(
            Check(
                "el registro con el denominador del portal (salario bruto por persona), "
                "Cataluña 4T2025 %",
                _esforc_lloguer_sql("1 = 1", "2025Q4", indicador="bruta_persona"),
                46.9072,
                0.005,
            ),
            Check(
                "el mismo registro con la renta neta del hogar, Cataluña 4T2025 %",
                _esforc_lloguer_sql("1 = 1", "2025Q4"),
                23.2791,
                0.005,
            ),
            Check(
                "provincia de Barcelona con salario bruto por persona, 4T2025 %",
                _esforc_lloguer_sql("provincia = 'Barcelona'", "2025Q4", indicador="bruta_persona"),
                49.7498,
                0.005,
            ),
            Check(
                "provincia de Barcelona con renta neta del hogar, 4T2025 %",
                _esforc_lloguer_sql("provincia = 'Barcelona'", "2025Q4"),
                24.8908,
                0.005,
            ),
            Check(
                "la subida de «tres puntos» entre 4T2024 y 4T2025, Cataluña, salario por "
                "persona (pp)",
                (
                    f"select ({_esforc_lloguer_sql('1 = 1', '2025Q4', indicador='bruta_persona')})"
                    f" - ({_esforc_lloguer_sql('1 = 1', '2024Q4', indicador='bruta_persona')})"
                ),
                2.0571,
                0.005,
            ),
        ),
        sources=("incasol", "renta_hogar"),
        caveats=(
            "El 50% no es falso: es la misma renta dividida por un sueldo y no por una "
            "casa. Con el denominador del portal (salario bruto por persona), el registro "
            "da 46,91% en Cataluña —el 50% del titular queda a cuatro puntos—, y 49,75% "
            "en la provincia de Barcelona. Con la renta neta del hogar, la misma renta es "
            "23,28% y 24,89%. El titular dobla el esfuerzo sin cambiar un solo contrato.",
            "De las dos cifras de la pieza, la primera (50%) se sostiene sobre el registro "
            "con ese denominador; la segunda (76% en Barcelona) no se alcanza con rentas "
            "de contrato ni con salario por persona (49,75%), así que exige el precio de "
            "oferta: es la brecha oferta-contrato otra vez, y aquí se ve que el titular "
            "mezcla dos denominadores y dos numeradores en la misma frase.",
            "El «tres puntos más que en 2024» reproduce casi exacto con el denominador del "
            "portal (+2,06 pp entre 4T2024 y 4T2025 en Cataluña con rentas de contrato): "
            "la dirección y el tamaño son correctos, lo que cambiaría es el nivel.",
        ),
    ),
    Record(
        id="gibobs-ejemplo-900-euros",
        accessed="2026-11-30",
        source="gibobs, 2026-11 (calculadora de actualización, consultada 2026-11-30)",
        url="https://www.gibobs.com/blog/cuanto-puede-subir-alquiler/",
        quote=(
            "Ejemplo práctico: pagas 900 € al mes. El 4,9 % de 900 son 44,10 €, pero "
            "como el IRAV de octubre está en el 2,57 %, lo máximo que te pueden subir "
            "son 23,13 €, y tu renta quedaría como mucho en 923,13 € al mes. Y si no "
            "llegas a un nuevo acuerdo con el casero, el tope del 2 % … lo deja en 18 €."
        ),
        proposition=(
            "Sobre una renta de 900 €: el 4,9% son 44,10 €, el IRAV del 2,57% son "
            "23,13 € (renta de 923,13 €) y el tope del 2% son 18 €."
        ),
        checks=(
            Check(
                "900 € al 4,9 % tal como se imprime (€)",
                "select 900 * 0.049",
                44.10,
                0.005,
            ),
            Check(
                "900 € al IRAV de octubre de 2026 (€)",
                f"select 900 * ({_irav(2026, 10)} / 100.0)",
                23.13,
                0.005,
            ),
            Check(
                "la renta resultante: 900 € más el IRAV de octubre (€/mes)",
                f"select 900 * (1 + {_irav(2026, 10)} / 100.0)",
                923.13,
                0.005,
            ),
            Check(
                "900 € al tope del 2 % del RDL 29/2026 (€)",
                "select 900 * 0.02",
                18.00,
                0.005,
            ),
            # The two rates the example multiplies by are not its own: one is
            # the pinned IRAV for October, the other the pinned CPI the example
            # compares itself with. Both are decidable, so they are decided.
            Check(
                "el IRAV de octubre de 2026 que el ejemplo aplica % (la página: 2,57)",
                f"select {_irav(2026, 10)}",
                2.57,
                0.005,
                "2,57",
            ),
            Check(
                "el 4,9 % con el que compara es el IPC de octubre (la página: 4,9)",
                f"select {_ipc_rate('Nacional', 2026, 10)}",
                4.9,
                0.055,
                "4,9",
            ),
        ),
        inputs=(2.0,),
        contrast_checks=(
            Check(
                "lo que son 900 € al IPC publicado, sin redondear el tipo (€)",
                f"select 900 * (({_ipc_rate('Nacional', 2026, 10)}) / 100.0)",
                43.7994,
                0.005,
            ),
        ),
        sources=("irav", "ipc_mensual"),
        caveats=(
            "Es la primera afirmación del audit en euros al mes y no en porcentajes: "
            "la aritmética del hogar. Las cuatro cifras son exactas, incluido el tope "
            "del 2% que la pieza sí aplica —el mismo que el gráfico de la OCU pone "
            "donde va un IPC—, y el IRAV del 2,57% es exacto, así que 23,13 y 923,13 "
            "lo son al céntimo.",
            "El 44,10 es correcto como operación sobre el tipo impreso y 0,30 € alto "
            "como euro real: el 4,8666% publicado da 43,80 €. Multiplicar un tipo "
            "redondeado a un decimal convierte una décima de porcentaje en céntimos "
            "del recibo, y aquí el audit mide las dos cosas por separado.",
        ),
    ),
    Record(
        id="calculalo-datos-septiembre",
        accessed="2026-11-30",
        source="calculalo.net, calculadora consultada 2026-11-30",
        url="https://calculalo.net/vivienda/calculadora-actualizacion-alquiler",
        quote=(
            "Con los últimos datos publicados, el IPC de septiembre de 2026 es del "
            "4,9 % y el IRAV, del 2,54 %."
        ),
        proposition=(
            "El IPC de septiembre de 2026 fue del 4,9% y el IRAV, del 2,54% — y son "
            "los últimos datos publicados."
        ),
        checks=(
            Check(
                "IPC nacional, interanual de septiembre de 2026 %",
                _ipc_month_sql("Nacional", 2026, 9),
                4.9,
                0.05,
            ),
            Check(
                "IRAV de septiembre de 2026 % (la afirmación: 2,54)",
                _irav(2026, 9),
                2.54,
                0.005,
            ),
        ),
        contrast_checks=(
            Check(
                "el par que sí era el publicado al consultar la página: IPC de octubre %",
                _ipc_month_sql("Nacional", 2026, 10),
                4.8666,
                0.005,
            ),
            Check(
                "… y su IRAV %",
                _irav(2026, 10),
                2.57,
                0.005,
            ),
        ),
        sources=("ipc_mensual", "irav"),
        caveats=(
            "Las dos cifras son exactas, así que el veredicto es sobre ellas. Lo que "
            "envejece es el «últimos datos publicados»: el INE publicó el par de "
            "octubre el 13 de noviembre y la página seguía sirviendo el de septiembre "
            "al consultarla el 30. Un propietario que aplique el 2,54 de la "
            "calculadora se queda 0,03 puntos por debajo del índice que le toca.",
            "Es la primera vez que el audit fecha una afirmación de actualidad en vez "
            "de una cifra: el registro lleva la fecha de consulta porque la frase, "
            "correcta en octubre, no lo es en noviembre — y el audit no puede saber "
            "cuándo se escribió.",
        ),
    ),
    Record(
        id="alquigest-irav-tabla-2026",
        accessed="2026-11-30",
        source="Alquigest, guía del IRAV actualizada 2026-11-15 (tabla del INE)",
        url="https://alquigest.com/noticias/actualizacion-renta-alquiler-irav-ipc/",
        quote=(
            "Estos son los valores del IRAV publicados en 2026, junto al IPC "
            "general del mismo mes, para que veas la diferencia entre ambos "
            "índices: […] Fuente: INE. Datos definitivos de octubre publicados el "
            "13/11/2026."
        ),
        proposition=(
            "Tabla del IRAV mensual de 2026, con el IPC general del mismo mes a un "
            "decimal: enero 2,14 / 2,3; febrero 2,16 / 2,3; marzo 2,47 / 3,4; "
            "abril 2,40 / 3,2; mayo 2,48 / 3,2; junio 2,44 / 3,2; julio 2,49 / 3,6; "
            "agosto 2,47 / 4,3; septiembre 2,54 / 4,9; octubre 2,57 / 4,9."
        ),
        checks=(
            Check("IRAV enero % (la tabla: 2,14)", _irav(2026, 1), 2.14, 0.005, "2,14"),
            Check("IRAV febrero % (la tabla: 2,16)", _irav(2026, 2), 2.16, 0.005, "2,16"),
            Check("IRAV marzo % (la tabla: 2,47)", _irav(2026, 3), 2.47, 0.005, "2,47"),
            Check("IRAV abril % (la tabla: 2,40)", _irav(2026, 4), 2.40, 0.005, "2,40"),
            Check("IRAV mayo % (la tabla: 2,48)", _irav(2026, 5), 2.48, 0.005, "2,48"),
            Check("IRAV junio % (la tabla: 2,44)", _irav(2026, 6), 2.44, 0.005, "2,44"),
            Check("IRAV julio % (la tabla: 2,49)", _irav(2026, 7), 2.49, 0.005, "2,49"),
            Check("IRAV agosto % (la tabla: 2,47)", _irav(2026, 8), 2.47, 0.005, "2,47"),
            Check("IRAV septiembre % (la tabla: 2,54)", _irav(2026, 9), 2.54, 0.005, "2,54"),
            Check("IRAV octubre % (la tabla: 2,57)", _irav(2026, 10), 2.57, 0.005, "2,57"),
            Check(
                "IPC enero % (la tabla: 2,3)",
                f"select {_ipc_rate('Nacional', 2026, 1)}",
                2.3,
                0.055,
                "2,3",
            ),
            Check(
                "IPC febrero % (la tabla: 2,3)",
                f"select {_ipc_rate('Nacional', 2026, 2)}",
                2.3,
                0.055,
                "2,3",
            ),
            Check(
                "IPC marzo % (la tabla: 3,4)",
                f"select {_ipc_rate('Nacional', 2026, 3)}",
                3.4,
                0.055,
                "3,4",
            ),
            Check(
                "IPC abril % (la tabla: 3,2)",
                f"select {_ipc_rate('Nacional', 2026, 4)}",
                3.2,
                0.055,
                "3,2",
            ),
            Check(
                "IPC mayo % (la tabla: 3,2)",
                f"select {_ipc_rate('Nacional', 2026, 5)}",
                3.2,
                0.055,
                "3,2",
            ),
            Check(
                "IPC junio % (la tabla: 3,2)",
                f"select {_ipc_rate('Nacional', 2026, 6)}",
                3.2,
                0.055,
                "3,2",
            ),
            Check(
                "IPC julio % (la tabla: 3,6)",
                f"select {_ipc_rate('Nacional', 2026, 7)}",
                3.6,
                0.055,
                "3,6",
            ),
            Check(
                "IPC agosto % (la tabla: 4,3)",
                f"select {_ipc_rate('Nacional', 2026, 8)}",
                4.3,
                0.055,
                "4,3",
            ),
            Check(
                "IPC septiembre % (la tabla: 4,9)",
                f"select {_ipc_rate('Nacional', 2026, 9)}",
                4.9,
                0.055,
                "4,9",
            ),
            Check(
                "IPC octubre % (la tabla: 4,9)",
                f"select {_ipc_rate('Nacional', 2026, 10)}",
                4.9,
                0.055,
                "4,9",
            ),
        ),
        context_checks=(
            Check(
                "filas del IPC cuyo valor impreso no es el redondeo a un decimal de "
                "la serie clavada (la tabla imprime lo que redondea)",
                "select count(*) from ("
                "  values (1, 2.3), (2, 2.3), (3, 3.4), (4, 3.2), (5, 3.2),"
                "         (6, 3.2), (7, 3.6), (8, 4.3), (9, 4.9), (10, 4.9)"
                ") as printed(mes, valor)"
                f" join (select mes, ipc_pct from ({_irav_vs_ipc(2026)}) as q) as s"
                "  on s.mes = printed.mes"
                " where abs(printed.valor - round(s.ipc_pct, 1)) > 1e-9",
                0,
                0,
            ),
        ),
        sources=("irav", "ipc_mensual"),
        access="direct",
        caveats=(
            "La columna del IRAV reproduce los diez valores al céntimo, y la del IPC "
            "es la serie clavada impresa a un decimal: el audit compara con una banda "
            "de ±0,055, que es lo que un número con un decimal puede sostener, y "
            "ninguna fila la usa entera — la mayor distancia es 0,033 en octubre.",
            "Las diez filas del IPC son el redondeo ordinario de la serie: 3,4497 se "
            "imprime 3,4 y 3,2475 se imprime 3,2, que es lo que da redondear al "
            "decimal más cercano sin ninguna regla especial. Es una tabla bien "
            "construida, y es el primer registro del corpus cuya afirmación es una "
            "tabla entera decidida fila a fila: veinte comprobaciones, una por celda "
            "de las dos columnas.",
            "La pieza tiene otro registro —`alquigest-irav-bajo-ipc-2026`, sobre la "
            "frase «en 2026 se ha mantenido siempre por debajo»— así que Alquigest no "
            "es un reprint: es una fuente con dos afirmaciones propias. El nivel de "
            "octubre (2,57) y el recuento de 17 meses que la guía también repite ya "
            "están decididos en los registros de idealista, y por eso no se cuentan "
            "aquí.",
            "Lo que la tabla no decide es lo que la ley decide: el 2% del RDL 29/2026 "
            "y el techo del IRAV con acuerdo son texto legal, no serie, y el audit los "
            "lee como contexto. La guía fecha la entrada en vigor de la Ley de "
            "Vivienda el 26 de mayo de 2023 y Europapress la fechó el 25; esa "
            "discrepancia es sobre el BOE, no sobre los índices, y el audit no la "
            "califica.",
        ),
    ),
)


def evaluate(record: Record, con: duckdb.DuckDBPyConnection) -> dict:
    quoted_text = quoted_values(record.quote)
    rows = []
    passed = 0
    for c in record.checks:
        got, ok, error = c.run(con)
        passed += ok is True
        rows.append(
            {
                "label": c.label,
                "expected": c.expected,
                # What the page printed, when the value was read off one: the
                # difference between this and `expected` is the whole point.
                "printed": c.printed,
                # Whether the quote itself contains this number, character for
                # character. False is not a fault: most of the misses are
                # percentages the outlet left to its reader, computed here from
                # the levels it did print.
                "quoted": abs(c.expected) in quoted_text,
                "tol": c.tol,
                "pinned": None if got is None else round(got, 4),
                "ok": ok,
                "error": error,
            }
        )

    # Three states, and the verdict has to respect all three. A required check
    # that could not be read carries no evidence either way — an absent
    # artifact, a mart not built — so the claim is undecided, exactly as
    # `Check.run` says. Counting it as a failure would turn a missing
    # `artifacts/` file into a REFUTED verdict about an outlet, and the
    # committed summary would carry that verdict to every table in the
    # document.
    unreadable = [row for row in rows if row["ok"] is None]
    # `ok is False` *with* an error is a different thing: the artifact was
    # found and no longer holds what the record declares. That is a rename or a
    # schema change in this repo, not a source being wrong, and it must not be
    # filed as a disagreement with the outlet.
    broken = [row for row in rows if row["ok"] is False and row["error"]]
    if broken:
        detail = "; ".join(f"{row['label']}: {row['error']}" for row in broken)
        raise SystemExit(
            f"{record.id}: a required check no longer finds what it points at "
            f"({detail}). That is a pinned-data regression in this repo, not a "
            "verdict about the source."
        )

    if record.unverifiable or not rows or unreadable:
        verdict = "UNVERIFIABLE"
    elif passed == len(rows):
        verdict = "SUPPORTED"
    elif passed == 0:
        verdict = "REFUTED"
    else:
        verdict = "PARTIAL"

    context = []
    for c in record.context_checks:
        got, ok, error = c.run(con)
        context.append(
            {
                "label": c.label,
                "expected": c.expected,
                "tol": c.tol,
                "pinned": None if got is None else round(got, 4),
                "ok": ok,
                "error": error,
            }
        )

    contrasts = []
    for c in record.contrast_checks:
        got, ok, error = c.run(con)
        contrasts.append(
            {
                "label": c.label,
                "expected": c.expected,
                "tol": c.tol,
                "pinned": None if got is None else round(got, 4),
                "ok": ok,
                "error": error,
            }
        )

    if (record.unverifiable is None) != (record.missing is None):
        raise SystemExit(
            f"{record.id}: a claim names a missing input exactly when it is "
            "UNVERIFIABLE — set `missing=` with `unverifiable=`, or neither"
        )
    if record.access not in ("", "direct", "indexed"):
        raise SystemExit(
            f"{record.id}: access {record.access!r} is not one of '', 'direct', 'indexed'"
        )
    if record.access == "direct":
        for c in record.checks:
            _printed_number(c, record.id)
    restated = _percentages(record.proposition)
    for value in record.inputs:
        if not any(abs(abs(value) - abs(restated_value)) <= 1e-9 for restated_value in restated):
            raise SystemExit(
                f"{record.id}: input {value} is declared as applied, but the restatement "
                "does not contain it — a declaration cannot excuse a figure nobody asserted"
            )
    if record.missing is not None and record.missing not in MISSING:
        raise SystemExit(
            f"{record.id}: missing input '{record.missing}' is not declared in MISSING"
        )

    return {
        "id": record.id,
        "accessed": record.accessed,
        "source": record.source,
        "url": record.url,
        "quote": record.quote,
        "proposition": record.proposition,
        "verdict": verdict,
        "checks_passed": f"{passed}/{len(rows)}",
        "checks": rows,
        "context_checks": context,
        "contrast_checks": contrasts,
        "unverifiable_reason": record.unverifiable,
        # Undecided because the data could not be read, not because the input
        # is missing: no `MISSING` key, so the ledger does not count it.
        "unreadable_checks": [{"label": row["label"], "error": row["error"]} for row in unreadable],
        "missing": record.missing,
        "sources": list(record.sources),
        "caveats": list(record.caveats),
        "reprints": list(record.reprints),
        "access": record.access,
        "inputs": list(record.inputs),
    }


def _print(result: dict) -> None:
    print(f"[{result['verdict']}] {result['id']} — {result['source']}")
    print(f"    «{result['quote']}»")
    for c in result["checks"]:
        mark = "ok " if c["ok"] is True else ("n/a " if c["ok"] is None else "MISMATCH")
        as_read = f" (leído: {c['printed']})" if c.get("printed") else ""
        print(f"    {mark} {c['label']}: claimed {c['expected']} / pinned {c['pinned']}{as_read}")
        if c["error"]:
            print(f"        unavailable: {c['error']}")
    for c in result["context_checks"]:
        mark = "ok " if c["ok"] is True else ("n/a " if c["ok"] is None else "MISMATCH")
        print(f"    ctx {mark} {c['label']}: {c['expected']} / pinned {c['pinned']}")
        if c["error"]:
            print(f"        unavailable: {c['error']}")
    for c in result["contrast_checks"]:
        mark = "ok " if c["ok"] is True else ("n/a " if c["ok"] is None else "MISMATCH")
        print(f"    vs  {mark} {c['label']}: pinned {c['pinned']} (expected {c['expected']})")
        if c["error"]:
            print(f"        unavailable: {c['error']}")
    if result["unverifiable_reason"]:
        print(f"    why: {result['unverifiable_reason']}")
    for note in result["caveats"]:
        print(f"    note: {note}")


def changes(results: list[dict], previous: list[list[str]]) -> list[str]:
    """What moved since the committed summary, as a reviewer would read it.

    The summary is a checkpoint: the document quotes its counts, and its
    per-piece table is checked against them. A verdict that flips under a
    refreshed pin therefore rewrites prose nobody edited, and the aggregate
    counts alone cannot say which paragraph is now wrong. Comparing against
    the checkpoint names the claims, including the ones that appeared or
    disappeared since it was written.
    """
    before = {row[0]: row[2] for row in previous}
    after = {result["id"]: result["verdict"] for result in results}
    lines = []
    for claim in sorted(set(before) | set(after)):
        was, now = before.get(claim), after.get(claim)
        if was == now:
            continue
        if was is None:
            lines.append(f"  new       {claim}: {now}")
        elif now is None:
            lines.append(f"  dropped   {claim}: was {was}")
        else:
            lines.append(f"  moved     {claim}: {was} -> {now}")
    return lines


def explain(result: dict, missing_report: dict[str, dict]) -> str:
    """One claim's whole case, in the order a reader asks the questions.

    The run prints every record in passing; this prints the one a reader came
    for, with the things the run leaves implicit: the URL and the day the
    quote was taken, the proposition the checks were written against, which
    series the record rests on, and — for a refusal — the input it waits on
    rather than only the reason it gave. `--explain` is the counterpart of
    publishing the ids: an index nobody can query is decoration.
    """

    def mark(check: dict) -> str:
        return "ok " if check["ok"] is True else ("n/a" if check["ok"] is None else "MISMATCH")

    lines = [f"{result['id']} — {result['verdict']}", f"  outlet:   {result['source']}"]
    lines.append(f"  url:      {result['url']}")
    lines.append(f"  accessed: {result['accessed']}")
    lines.append(f"  claims:   {result['proposition']}")
    lines.append(f"  quote:    «{result['quote']}»")
    lines.append(f"  rests on: {', '.join(result['sources']) or 'NOTHING DECLARED'}")
    if result["missing"]:
        label = missing_report[result["missing"]]["label"]
        lines.append(f"  refused:  {label} (key `{result['missing']}`)")

    held = sum(1 for c in result["checks"] if c["ok"] is True)
    if result["checks"]:
        lines.append(f"  checks ({held}/{len(result['checks'])} held):")
    else:
        lines.append("  checks: none — nothing the pinned data can hold this claim to")
    for c in result["checks"]:
        lines.append(
            f"    {mark(c)} {c['label']}: claimed {c['expected']} / pinned {c['pinned']}"
            f" (±{c['tol']})"
        )
        if c["error"]:
            lines.append(f"        unavailable: {c['error']}")
    for kind, checks in (
        ("context", result["context_checks"]),
        ("contrast", result["contrast_checks"]),
    ):
        if not checks:
            continue
        lines.append(f"  {kind} (never part of the verdict):")
        for c in checks:
            lines.append(
                f"    {mark(c)} {c['label']}: pinned {c['pinned']} (expected {c['expected']})"
            )
            if c["error"]:
                lines.append(f"        unavailable: {c['error']}")
    if result["unverifiable_reason"]:
        lines.append(f"  why refused: {result['unverifiable_reason']}")
    for row in result.get("unreadable_checks", []):
        lines.append(f"  could not read: {row['label']}: {row['error']}")
    if result.get("reprints"):
        lines.append(f"  also printed: {', '.join(result['reprints'])}")
    undecided = unchecked_percentages(result)
    if undecided:
        shown = ", ".join(f"{v:g} %" for v in sorted(set(undecided)))
        lines.append(f"  not decided by any check: {shown}")
    for note in result["caveats"]:
        lines.append(f"  note: {note}")
    return "\n".join(lines)


def coverage(results: list[dict]) -> dict[str, dict]:
    """Which series the service covers, and which claims rest on each.

    The point of the report is the empty `records` list: a declared series no
    claim uses is a promise, not a capability, and a test refuses to let one
    stand. Likewise a record that rests on a series the map does not declare is
    audit against data the service never said it could read.
    """
    out = {}
    for key, series in SOURCES.items():
        users = [r["id"] for r in results if key in r["sources"]]
        out[key] = {
            "source": series.source,
            "settles": series.settles,
            "cannot": series.cannot,
            "claims": users,
        }
    return out


def _print_coverage(report: dict[str, dict]) -> None:
    print("decidable surface (what the pinned series can settle):")
    for key, entry in report.items():
        print(f"  {key}: {entry['source']}")
        print(f"    settles: {entry['settles']}")
        print(f"    cannot:  {entry['cannot']}")
        print(f"    claims:  {', '.join(entry['claims']) or 'NONE'}")


def ledger(results: list[dict]) -> dict[str, dict]:
    """Group the refusals by the missing input they name.

    Every key in `MISSING` is present even when no claim names it, so a gap
    nobody has mined yet is visible as an empty row rather than absent from
    the report.
    """
    report: dict[str, dict] = {
        key: {"label": gap.label, "publisher": gap.publisher, "where": gap.where, "claims": []}
        for key, gap in MISSING.items()
    }
    for result in results:
        if result["missing"]:
            report[result["missing"]]["claims"].append(result["id"])
    return report


def gap_view(key: str, entry: dict, results: list[dict]) -> str:
    """One row of the agenda, and the claims waiting on it.

    The ledger groups the refusals; a reader who picks a row wants to know who
    publishes the thing, where it lives and which claims it is holding up —
    and then to open one of them with `--explain`, which is why the ids are
    printed rather than counted.
    """
    lines = [
        f"{key}: {entry['label']}",
        f"  published by: {entry['publisher']}",
        f"  where:        {entry['where']}",
    ]
    if not entry["claims"]:
        lines.append("  waiting on it: nothing yet — no claim mined rests on this gap")
        return "\n".join(lines)
    lines.append(f"  waiting on it ({len(entry['claims'])}):")
    by_id = {result["id"]: result for result in results}
    for claim in sorted(entry["claims"]):
        result = by_id[claim]
        lines.append(f"    {claim} — {result['verdict']} — {result['source']}")
    return "\n".join(lines)


def _print_ledger(missing_report: dict[str, dict]) -> None:
    """The refusal agenda: what the audit cannot decide, and who needs it."""
    ordered = sorted(missing_report.items(), key=lambda item: (-len(item[1]["claims"]), item[0]))
    total = sum(len(entry["claims"]) for entry in missing_report.values())
    print(f"refusal ledger ({total} claims over {len(missing_report)} missing inputs):")
    for key, entry in ordered:
        print(f"  {len(entry['claims']):>2}  {key}: {entry['label']}")
        print(f"      published by {entry['publisher']} — {entry['where']}")
        if entry["claims"]:
            print(f"      {', '.join(entry['claims'])}")


def main() -> int:
    marts = PROCESSED / "marts.duckdb"
    if not marts.exists():
        print(f"missing {marts}: run `make build` first", file=sys.stderr)
        return 1
    con = duckdb.connect(str(marts), read_only=True)

    results = [evaluate(r, con) for r in RECORDS]
    missing_report = ledger(results)

    # A query, not a gate: it answers for one record and prints nothing else.
    if "--changes" in sys.argv[1:]:
        previous: list[list[str]] = []
        if SUMMARY.exists():
            previous = json.loads(SUMMARY.read_text(encoding="utf-8")).get("records", [])
        moved = changes(results, previous)
        if not previous:
            print("no committed summary to compare against: `make audit` writes one")
        elif not moved:
            print(f"no verdict moved since the committed summary ({len(results)} claims)")
        else:
            print(f"{len(moved)} verdicts moved since the committed summary:")
            print("\n".join(moved))
        return 0

    if "--gap" in sys.argv[1:]:
        flag = sys.argv.index("--gap")
        if flag + 1 >= len(sys.argv):
            print("--gap needs a missing input key; `--ledger` lists them", file=sys.stderr)
            return 2
        key = sys.argv[flag + 1]
        if key not in missing_report:
            print(
                f"no missing input named {key!r}; `--ledger` lists every key",
                file=sys.stderr,
            )
            return 2
        print(gap_view(key, missing_report[key], results))
        return 0

    if "--explain" in sys.argv[1:]:
        flag = sys.argv.index("--explain")
        if flag + 1 >= len(sys.argv):
            print("--explain needs a record id; `--ledger` lists them", file=sys.stderr)
            return 2
        target = sys.argv[flag + 1]
        chosen = [r for r in results if r["id"] == target]
        if not chosen:
            close = difflib.get_close_matches(target, [r["id"] for r in results], n=5, cutoff=0.5)
            hint = f"; nearest: {', '.join(close)}" if close else "; `--ledger` lists every id"
            print(f"no record named {target!r}{hint}", file=sys.stderr)
            return 2
        print(explain(chosen[0], missing_report))
        return 0
    for result in results:
        _print(result)

    report = coverage(results)
    if "--coverage" in sys.argv[1:]:
        _print_coverage(report)
    if "--ledger" in sys.argv[1:]:
        _print_ledger(missing_report)

    counts: dict[str, int] = {}
    for result in results:
        counts[result["verdict"]] = counts.get(result["verdict"], 0) + 1
    summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
    print(f"{len(results)} claims audited: {summary}")

    # Misprinted claims are findings, not gate failures. A broken context
    # check means the pinned data moved under a record, which is a regression.
    # `ok` is three-state: False is a pinned measurement that moved (a
    # regression), None is one that could not be read (not evidence of anything).
    regressions = [
        f"{r['id']}: {c['label']}"
        for r in results
        for c in (*r["context_checks"], *r["contrast_checks"])
        if c["ok"] is False
    ]
    if regressions:
        print("pinned-data regressions: " + "; ".join(regressions), file=sys.stderr)

    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT.write_text(
        json.dumps(
            {
                "_meta": {
                    "script": "scripts/audit_external_claims.py",
                    "accessed": ACCESSED,
                    "source_marts": [
                        "marts.duckdb:desahucios_provincia",
                        "zmrt_municipios.parquet",
                        "artifacts/zmrt_national.json",
                    ],
                    "note": (
                        "Verdicts are about the quoted sentences, not about the "
                        "phenomena they describe. REFUTED never fails the gate; "
                        "a failing context_check does, and so does a required "
                        "check the artifact no longer holds a value for. Contrasts may come from a "
                        "mart (Check) or from a pinned artifact (ArtifactCheck), "
                        "and a contrast that drifts from its artifact is a "
                        "regression in this repo. `coverage` is the declared "
                        "decidable surface: each pinned series, what it settles, "
                        "what it cannot, and the claims resting on it. "
                        "`missing_inputs` is the refusal ledger: every input an "
                        "UNVERIFIABLE claim names, with the claims naming it."
                    ),
                },
                "records": results,
                "coverage": report,
                "missing_inputs": missing_report,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    _write_summary(results, missing_report, report)
    return 1 if regressions else 0


PERCENT = re.compile(r"([-\u2212]?\d[\d.,]*)\s*(?:%|pp\b)")


def _percentages(text: str) -> list[float]:
    """The percentages and percentage points a sentence asserts."""
    values = []
    for raw in PERCENT.findall(text):
        token = raw.replace("\u2212", "-").rstrip(".,")
        negative = token.startswith("-")
        token = token.lstrip("-")
        if not token:
            continue
        try:
            value = float(token.replace(".", "").replace(",", "."))
        except ValueError:
            continue
        values.append(-value if negative else value)
    return values


def unchecked_percentages(result: dict) -> list[float]:
    """Percentages in the restatement that no check decides.

    Protocol step two says a proposition "lists every number it asserts", and
    step four says one check per asserted number. The two are not the same
    rule: a proposition can restate a figure the record leaves to a contrast,
    to a sibling record, or to the source's own unreproducible text — and then
    the verdict is about less of the sentence than a reader would assume. This
    returns the difference, so it can be counted instead of assumed.
    """
    decided = [
        (c["expected"], c["tol"])
        for c in (*result["checks"], *result["context_checks"], *result["contrast_checks"])
    ]

    def decides(value: float) -> bool:
        # A fall written as a magnitude ("un 45,4% menos") is the same figure
        # as the signed check it belongs to (-45,4), so both directions count.
        return any(abs(abs(value) - abs(expected)) <= max(tol, 1e-9) for expected, tol in decided)

    applied = [abs(value) for value in result.get("inputs", ())]
    return [
        value
        for value in _percentages(result["proposition"])
        if not decides(value) and not any(abs(abs(value) - a) <= 1e-9 for a in applied)
    ]


def prose_coverage(results: list[dict]) -> dict:
    """Per record, the asserted percentages the checks do not decide."""
    unchecked = [[r["id"], unchecked_percentages(r)] for r in results if unchecked_percentages(r)]
    return {
        "records": len(unchecked),
        "values": sum(len(values) for _, values in unchecked),
        "unchecked": unchecked,
    }


def tolerance_margins(results: list[dict]) -> dict:
    """How much of the green rests on the tolerance, not on the data.

    A pass at `|claimed - pinned| / tol = 0,95` is a pass because the tolerance
    was chosen there, and the document tells readers to trust these verdicts.
    So measure the margin instead of asserting it: how many passing checks sit
    within 10% of failing, how many would fail at half their tolerance, and how
    many passes have no margin to speak of because the check is exact-match.
    Tightening a tolerance is a stress test, not a better standard — the
    tolerance was set from the source's own precision — which is why the answer
    is reported rather than enforced.
    """
    exact = 0
    buckets = {"[0.9,1]": 0, "[0.5,0.9)": 0, "[0.2,0.5)": 0, "<0.2": 0}
    half = 0
    for result in results:
        for check in result["checks"]:
            if check["ok"] is not True:
                continue
            if check["tol"] <= 0:
                exact += 1
                continue
            margin = abs(check["pinned"] - check["expected"]) / check["tol"]
            if margin >= 0.9:
                buckets["[0.9,1]"] += 1
            elif margin >= 0.5:
                buckets["[0.5,0.9)"] += 1
            elif margin >= 0.2:
                buckets["[0.2,0.5)"] += 1
            else:
                buckets["<0.2"] += 1
            if margin > 0.5:
                half += 1
    claims = 0
    for result in results:
        if result["verdict"] not in ("SUPPORTED", "PARTIAL"):
            continue
        if any(
            c["ok"] is True and c["tol"] > 0 and abs(c["pinned"] - c["expected"]) > c["tol"] / 2
            for c in result["checks"]
        ):
            claims += 1
    # The other side of the same boundary: how far the wrong ones missed by.
    # A miss at 1,1x its tolerance is a rounding disagreement; a miss at 500x
    # is a different number. Both are REFUTED, which is why the size is
    # reported beside the count.
    missed_exact = 0
    missed = {"(1,1.5]": 0, "(1.5,2]": 0, "(2,5]": 0, "(5,50]": 0, "(50,inf)": 0}
    for result in results:
        for check in result["checks"]:
            if check["ok"] is not False:
                continue
            if check["tol"] <= 0:
                missed_exact += 1
                continue
            miss = abs(check["pinned"] - check["expected"]) / check["tol"]
            if miss <= 1.5:
                missed["(1,1.5]"] += 1
            elif miss <= 2:
                missed["(1.5,2]"] += 1
            elif miss <= 5:
                missed["(2,5]"] += 1
            elif miss <= 50:
                missed["(5,50]"] += 1
            else:
                missed["(50,inf)"] += 1
    return {
        "passed": exact + sum(buckets.values()),
        "exact": exact,
        "buckets": [[name, buckets[name]] for name in buckets],
        "would_fail_at_half": half,
        "claims_would_drop_at_half": claims,
        "failed_exact": missed_exact,
        "misses": [[name, missed[name]] for name in missed],
    }


def quoted_coverage(results: list[dict]) -> dict:
    """How much of what the audit asserts is on the page it quotes.

    A verdict is only as good as the number behind it, and a number is only
    checkable by a reader if the quote contains it. This counts the required
    checks whose asserted value appears, character for character, in the
    record's own quote, and names the ones that do not — which are mostly
    percentages the outlet left to its reader, computed here from the levels it
    did print. A quote with an ellipsis cannot carry the numbers it elided, so
    those records are named apart rather than counted as failures.
    """
    total = sum(len(r["checks"]) for r in results)
    in_quote = sum(1 for r in results for c in r["checks"] if c["quoted"])
    elided = sorted(r["id"] for r in results if "\u2026" in r["quote"])
    gaps = sorted(r["id"] for r in results if any(not c["quoted"] for c in r["checks"]))
    return {
        "checks": total,
        "in_quote": in_quote,
        "records_all_quoted": sum(1 for r in results if all(c["quoted"] for c in r["checks"])),
        "records_with_gaps": gaps,
        "records_elided": elided,
    }


def _write_summary(
    results: list[dict], missing_report: dict, coverage_report: dict[str, dict]
) -> None:
    """Write the committed, data-free summary the doc tests read.

    Everything here is derived from `results` and sorted, so two runs over the
    same data produce byte-identical files: no timestamps, no ordering that
    depends on dictionary insertion.
    """
    from collections import Counter, defaultdict

    verdicts: Counter = Counter(result["verdict"] for result in results)
    pieces: defaultdict[str, Counter] = defaultdict(Counter)
    for result in results:
        pieces[result["url"]][result["verdict"]] += 1
    fractions: Counter = Counter(
        result["checks_passed"] for result in results if result["verdict"] != "UNVERIFIABLE"
    )
    summary = {
        "_meta": {
            "script": "scripts/audit_external_claims.py",
            "note": (
                "Committed so the docs' pinned tables can be checked without a built "
                "pipeline. Regenerate with `make audit`; the surface tests compare it "
                "against both the docs and, when the marts are present, the artifact."
            ),
        },
        "n_claims": len(results),
        "n_required_checks": sum(len(result["checks"]) for result in results),
        "verdicts": dict(sorted(verdicts.items())),
        "accessed": dict(sorted(Counter(r["accessed"] for r in results).items())),
        "pieces": [
            [sum(counts.values()), [list(item) for item in sorted(counts.items())]]
            for _, counts in sorted(pieces.items())
        ],
        "fractions": [list(item) for item in sorted(fractions.items())],
        "tolerance": tolerance_margins(results),
        "access": {
            "direct": sum(1 for r in results if r["access"] == "direct"),
            "indexed": sum(1 for r in results if r["access"] == "indexed"),
            "unrecorded": sum(1 for r in results if r["access"] == ""),
        },
        "prose": prose_coverage(results),
        "quoted": quoted_coverage(results),
        "coverage": sorted([key, len(entry["claims"])] for key, entry in coverage_report.items()),
        # The tallies above say how many; this says which. Without it a reader
        # holding a verdict in the document cannot find the row behind it
        # without a built pipeline, which is the one thing a committed summary
        # exists to avoid.
        "records": [
            [r["id"], r["source"], r["verdict"], r["missing"] or ""]
            for r in sorted(results, key=lambda r: r["id"])
        ],
        # Label, publisher, where, and the claims themselves: the ledger is an
        # agenda, and an agenda row that cannot name who is waiting on it is a
        # count. The ids resolve through the index above and `--explain`.
        "missing_inputs": sorted(
            [
                [entry["label"], entry["publisher"], entry["where"], sorted(entry["claims"])]
                for entry in missing_report.values()
            ],
            key=lambda row: (-len(row[3]), row[0]),
        ),
    }
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
