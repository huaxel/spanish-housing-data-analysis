"""Per-capital physical-stock summary from the all-capitals cadastral layer.

Reads data/raw/parquet/cadastre_all_capitals.parquet (written by
scripts/fetch_cadastre_all_capitals.py) and summarises, per provincial
capital: building records, dwelling properties, gross floor area, footprint,
construction-year coverage and era distribution, current-use and condition
mix, and the snapshot date. Writes artifacts/cadastre_all_capitals.json.

This is a physical-stock layer only. Counts are cadastral BU records and
property units — not households, not occupied homes, and not an availability
or vacancy measure. Municipal grain only: barrio_id is NULL for these rows
(match_status "municipal_only"), so no intra-city allocation is claimed.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "parquet" / "cadastre_all_capitals.parquet"
OUT = ROOT / "artifacts" / "cadastre_all_capitals.json"

# Era buckets for the construction-date distribution.
ERAS = [
    ("pre_1951", None, 1950),
    ("1951_1980", 1951, 1980),
    ("1981_2000", 1981, 2000),
    ("2001_2010", 2001, 2010),
    ("2011_plus", 2011, None),
]

SINGLE_MUNICIPALITY_PROVINCES = {"51", "52"}


def era_of(year: int | None) -> str:
    if year is None:
        return "unknown"
    for name, lo, hi in ERAS:
        if (lo is None or year >= lo) and (hi is None or year <= hi):
            return name
    return "unknown"


def summarise(rows: list[dict]) -> dict:
    """Per-capital summary. Pure function so tests can drive it directly."""
    by_muni: dict[str, list[dict]] = {}
    for r in rows:
        by_muni.setdefault(str(r["ine_municipality"]), []).append(r)
    capitals: list[dict] = []
    for ine, rs in sorted(by_muni.items()):
        years = [r["year_start"] for r in rs if r["year_start"] is not None]
        eras = Counter(era_of(r["year_start"]) for r in rs)
        uses = Counter(str(r["current_use"]) for r in rs)
        conds = Counter(str(r["condition"]) for r in rs)
        capitals.append(
            {
                "ine_municipality": ine,
                "cat_municipality": sorted({str(r["cat_municipality"]) for r in rs}),
                "snapshot_date": sorted({str(r["snapshot_date"]) for r in rs}),
                "records": len(rs),
                "dwelling_properties": sum(r["dwelling_properties"] or 0 for r in rs),
                "building_units": sum(r["building_units"] or 0 for r in rs),
                "gross_floor_m2": round(sum(r["gross_floor_m2"] or 0 for r in rs), 1),
                "footprint_m2": round(sum(r["footprint_m2"] or 0 for r in rs), 1),
                "year_start_coverage_pct": round(100 * len(years) / len(rs), 1),
                "year_start_median": statistics.median(years) if years else None,
                "eras": {k: v for k, v in sorted(eras.items())},
                "residential_share_pct": round(100 * uses.get("1_residential", 0) / len(rs), 1),
                "condition_mix": dict(sorted(conds.items())),
            }
        )
    return {
        "capitals": capitals,
        "n_capitals": len(capitals),
        "province_coverage": sorted({c["ine_municipality"][:2] for c in capitals}),
        "notes": [
            "Counts are cadastral BU records and property units, not households "
            "or occupied homes; no availability or vacancy claim is made.",
            "Municipal grain only (match_status municipal_only, barrio_id NULL): "
            "no intra-city allocation is claimed.",
            "gross_floor_m2 includes all uses in a housing-bearing record; it is "
            "not residential-only floor area.",
            "Not covered: provinces 01, 20, 31 and 48 (the Basque foral diputaciones "
            "and Navarra), which run their own cadastres outside the DGC INSPIRE "
            "Buildings service.",
            "Ceuta and Melilla feeds contain no capital entry; they remain failures, "
            "not not-covered.",
        ],
    }


def main() -> None:
    if not SRC.exists():
        raise SystemExit(
            "cadastre_all_capitals.parquet not pinned — run make fetch on a networked machine"
        )
    rows = pq.read_table(SRC).to_pylist()
    result = summarise(rows)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(
        f"cadastre_all_capitals: {result['n_capitals']} capitals, "
        f"{len(result['province_coverage'])} provinces, {len(rows)} records"
    )


if __name__ == "__main__":
    main()
