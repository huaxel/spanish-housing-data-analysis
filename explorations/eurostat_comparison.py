"""ES/PT/IE/GR housing-cycle comparison on Eurostat NUTS-2 data (roadmap 3).

Reads data/raw/parquet/eurostat_nuts2.parquet (written by
scripts/fetch_eurostat_nuts2.py on make fetch) and builds the national
comparison: HPI (prc_hpi_a), building permits in dwellings (sts_cobp_a,
BPRM_DW/CPA_F41001_X_410014/NSA, unit THS converted to dwellings), population
(demo_r_d2jan). Aggregates NUTS-2 to country level, indexes each series to its
2010 value, and reports the boom-bust-tightening arc per country.

Fails with a clear message if the parquet is not pinned yet.

Writes artifacts/eurostat_comparison.json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "parquet" / "eurostat_nuts2.parquet"
OUT = ROOT / "artifacts" / "eurostat_comparison.json"
# Eurostat geo codes; Greece is EL. Greece reports no HPI (see fetch script).
COUNTRIES = ("ES", "PT", "IE", "EL")
# Overlapping NUTS-2 vintages published for the same country-year, preferred
# first, with the years each vintage is expected to cover. Portugal carries
# NUTS 2021 and NUTS 2024 codes side by side in 2014-2023; summing both double
# counts the country.
# First year with complete NUTS-2 detail for the country; earlier years fall
# back to the published national row.
NUTS2_START_YEAR = {"ES": 1990, "PT": 1992, "IE": 2012, "EL": 1991}
NUTS2_VINTAGES = {
    "PT": (
        (
            "NUTS 2024",
            frozenset({"PT11", "PT15", "PT19", "PT1A", "PT1B", "PT1C", "PT1D", "PT20", "PT30"}),
            2014,
            None,
        ),
        (
            "NUTS 2021",
            frozenset({"PT11", "PT15", "PT16", "PT17", "PT18", "PT20", "PT30"}),
            1992,
            2023,
        ),
    ),
}


def load() -> list[dict]:
    if not SRC.exists():
        raise SystemExit(
            "eurostat_nuts2.parquet not pinned — run make fetch on a networked machine first"
        )
    return pq.read_table(SRC).to_pylist()


def _select_nuts2(dataset: str, ctry: str, year: str, rows: list[dict]) -> list[dict] | None:
    """Return one complete NUTS-2 vintage for a country-year, or None if none applies."""
    geos = {r["geo"] for r in rows}
    if len(geos) != len(rows):
        raise ValueError(f"{dataset}: duplicate NUTS-2 rows for {ctry} {year}")
    vintages = NUTS2_VINTAGES.get(ctry)
    if not vintages:
        return rows
    known = set().union(*(codes for _, codes, _, _ in vintages))
    unknown = geos - known
    if unknown:
        raise ValueError(f"{dataset}: {ctry} {year} unknown NUTS-2 codes {sorted(unknown)}")
    year_int = int(year)
    applicable = False
    for _, codes, first, last in vintages:
        if year_int < first or (last is not None and year_int > last):
            continue
        applicable = True
        if codes <= geos:
            return [r for r in rows if r["geo"] in codes]
    if not applicable:
        return None
    raise ValueError(f"{dataset}: {ctry} {year} incomplete NUTS-2 vintage: {sorted(geos)}")


def national_series(
    rows: list[dict], dataset: str, unit: str | None = None
) -> dict[str, dict[str, float]]:
    """country -> year -> value, summing NUTS-2 geos (levels) — caller picks unit.

    Prefers 4-character NUTS-2 codes from one vintage per country-year; falls
    back to the 2-character country aggregate where no complete regional
    vintage is published (prc_hpi_a, and early years without NUTS-2 detail).
    Every NUTS-2 sum must equal the published national total for that
    country-year, or the comparison fails loudly.
    """
    by_country_year: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        if r["dataset"] != dataset:
            continue
        if unit is not None and r.get("unit") != unit:
            continue
        ctry = r["geo"][:2]
        if ctry not in COUNTRIES:
            continue
        by_country_year.setdefault(ctry, {}).setdefault(r["time"], []).append(r)
    agg: dict[str, dict[str, float]] = {}
    for ctry, years in by_country_year.items():
        series: dict[str, float] = {}
        for year, rs in years.items():
            country = [r for r in rs if len(r["geo"]) == 2]
            if len(country) > 1:
                raise ValueError(f"{dataset}: duplicate national rows for {ctry} {year}")
            national = country[0]["value"] if country else None
            nuts2_rows = [r for r in rs if len(r["geo"]) == 4]
            if int(year) < NUTS2_START_YEAR.get(ctry, 0):
                nuts2_rows = []
            selected = _select_nuts2(dataset, ctry, year, nuts2_rows) if nuts2_rows else None
            if selected is not None:
                if national is None:
                    raise ValueError(
                        f"{dataset}: {ctry} {year} has NUTS-2 rows but no national total"
                    )
                total = sum(r["value"] for r in selected)
                if not math.isclose(total, national, rel_tol=1e-6, abs_tol=1.0):
                    raise ValueError(
                        f"{dataset}: {ctry} {year} NUTS-2 sum {total} != national total {national}"
                    )
                series[year] = total
            elif national is not None:
                series[year] = national
            elif rs:
                series[year] = sum(r["value"] for r in rs)
        if series:
            agg[ctry] = series
    return agg


def index_to(series: dict[str, float], base_year: str = "2010") -> dict[str, float]:
    if base_year not in series or series[base_year] == 0:
        # Fall back to the first available year.
        base_year = sorted(series)[0]
    b = series[base_year]
    return {y: v / b * 100.0 for y, v in series.items()}


def run() -> dict:
    rows = load()
    hpi = {c: index_to(s) for c, s in national_series(rows, "prc_hpi_a").items()}
    permits_thousands = national_series(rows, "sts_cobp_a", unit="THS")
    pop = {c: index_to(s) for c, s in national_series(rows, "demo_r_d2jan", unit="NR").items()}
    years = sorted({y for c in hpi for y in hpi[c]})
    out = {
        "years": years,
        "hpi_2010_100": {
            c: {y: round(v, 1) for y, v in sorted(hpi.get(c, {}).items())} for c in COUNTRIES
        },
        "permits_dwellings": {
            c: {y: round(v * 1000) for y, v in sorted(permits_thousands.get(c, {}).items())}
            for c in COUNTRIES
        },
        "population_2010_100": {
            c: {y: round(v, 1) for y, v in sorted(pop.get(c, {}).items())} for c in COUNTRIES
        },
    }
    # Headline: HPI change 2010->peak->2024 per country.
    headline = {}
    for c in COUNTRIES:
        s = hpi.get(c, {})
        if not s:
            continue
        peak_y = max(s, key=s.get)
        headline[c] = {
            "hpi_2010": round(s.get("2010", float("nan")), 1),
            "hpi_peak": round(s[peak_y], 1),
            "peak_year": peak_y,
            "hpi_latest": round(s[sorted(s)[-1]], 1),
            "latest_year": sorted(s)[-1],
        }
    out["headline"] = headline
    return out


def main() -> None:
    result = run()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result["headline"], indent=2))


if __name__ == "__main__":
    main()
