"""ES/PT/IE/GR housing-cycle comparison on Eurostat NUTS-2 data (roadmap 3).

Reads data/raw/parquet/eurostat_nuts2.parquet (written by
scripts/fetch_eurostat_nuts2.py on make fetch) and builds the national
comparison: HPI (prc_hpi_a), building permits in dwellings (sts_cobp_a,
BPRM_DW/F41001/NSA, unit NR), population (demo_r_d2jan). Aggregates NUTS-2 to
country level, indexes each series to its 2010 value, and reports the
boom-bust-tightening arc per country.

Fails with a clear message if the parquet is not pinned yet.

Writes artifacts/eurostat_comparison.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "parquet" / "eurostat_nuts2.parquet"
OUT = ROOT / "artifacts" / "eurostat_comparison.json"
# Eurostat geo codes; Greece is EL. Greece reports no HPI (see fetch script).
COUNTRIES = ("ES", "PT", "IE", "EL")


def load() -> list[dict]:
    if not SRC.exists():
        raise SystemExit(
            "eurostat_nuts2.parquet not pinned — run make fetch on a networked machine first"
        )
    return pq.read_table(SRC).to_pylist()


def national_series(
    rows: list[dict], dataset: str, unit: str | None = None
) -> dict[str, dict[str, float]]:
    """country -> year -> value, summing NUTS-2 geos (levels) — caller picks unit.

    Prefers 4-character NUTS-2 codes; falls back to the 2-character country
    aggregate only where the dataset publishes no regional detail (prc_hpi_a).
    Summing both levels would double count.
    """
    by_country: dict[str, list[dict]] = {}
    for r in rows:
        if r["dataset"] != dataset:
            continue
        if unit is not None and r.get("unit") != unit:
            continue
        ctry = r["geo"][:2]
        if ctry not in COUNTRIES:
            continue
        by_country.setdefault(ctry, []).append(r)
    agg: dict[str, dict[str, float]] = {}
    for ctry, rs in by_country.items():
        nuts2 = [r for r in rs if len(r["geo"]) == 4]
        use = nuts2 or [r for r in rs if len(r["geo"]) == 2] or rs
        for r in use:
            agg.setdefault(ctry, {}).setdefault(r["time"], 0.0)
            agg[ctry][r["time"]] += r["value"]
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
    permits = national_series(rows, "sts_cobp_a", unit="NR")
    pop = {c: index_to(s) for c, s in national_series(rows, "demo_r_d2jan", unit="NR").items()}
    years = sorted({y for c in hpi for y in hpi[c]})
    out = {
        "years": years,
        "hpi_2010_100": {
            c: {y: round(v, 1) for y, v in sorted(hpi.get(c, {}).items())} for c in COUNTRIES
        },
        "permits_dwellings": {
            c: {y: round(v) for y, v in sorted(permits.get(c, {}).items())} for c in COUNTRIES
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
