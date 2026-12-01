"""Fetch Eurostat NUTS-2 annual series for the ES/PT/IE/GR comparison (roadmap 3).

Datasets (JSON-stat API, same pattern as fetch_housing_conditions.py):
- prc_hpi_a:   house price index, annual (2015=100)
- sts_cobp_a:  building permits, annual, dwellings (indic_bt=BPRM_DW, CPA F41001)
- demo_r_d2jan: population on 1 January by NUTS-2 (age=TOTAL, sex=T, unit=NR)

Countries: ES, PT, IE, GR. Grain: NUTS-2 (geo codes as published, NUTS 2021).
Cells melt to long form; the mirror retains the dimensions used in the comparison.

Writes data/raw/parquet/eurostat_nuts2.parquet:
  dataset, geo, time, value, purchase, unit.
Pins each dataset URL in data/input_manifest.json.

Use --offline to re-parse pinned JSON; --check to verify without rewriting.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spanish_housing import manifest  # noqa: E402

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
# Eurostat geo code for Greece is EL. Verified 2026-11 against the live API:
# Greece reports no HPI to Eurostat (geo EL and GR both return an empty
# category), so the price leg covers ES/PT/IE and EL is silently dropped.
COUNTRIES = ("ES", "PT", "IE", "EL")

# dataset -> query suffix (filters) and dims expected besides freq/geo/time.
# Codes verified against the live API 2026-11:
#   prc_hpi_a   purchase in {TOTAL,DW_NEW,DW_EXST}; unit I15_A_AVG/I25_A_AVG/RCH_A_AVG
#   sts_cobp_a  indic_bt=BPRM_DW; cpa2_1=CPA_F41001 (dwellings); s_adj=NSA; unit NR/I15/I21
#   demo_r_d2jan unit=NR, age=TOTAL, sex=T
DATASETS = {
    "prc_hpi_a": {
        "query": "freq=A&purchase=TOTAL&unit=I15_A_AVG",
        "extra_dims": {"purchase", "unit"},
    },
    "sts_cobp_a": {
        "query": "freq=A&indic_bt=BPRM_DW&cpa2_1=CPA_F41001&s_adj=NSA&unit=NR",
        "extra_dims": {"indic_bt", "cpa2_1", "s_adj", "unit"},
    },
    "demo_r_d2jan": {
        "query": "freq=A&unit=NR&age=TOTAL&sex=T",
        "extra_dims": {"unit", "age", "sex"},
    },
}

CACHE = ROOT / "data/raw/eurostat"
OUT = ROOT / "data/raw/parquet/eurostat_nuts2.parquet"
# The original mirror inferred its columns from the first (HPI) row.
# Keep those columns but fix their order, previously dependent on set iteration.
SCHEMA = pa.schema(
    [
        ("dataset", pa.string()),
        ("geo", pa.string()),
        ("time", pa.string()),
        ("value", pa.float64()),
        ("purchase", pa.string()),
        ("unit", pa.string()),
    ]
)


def url(code: str) -> str:
    # No geo filter: geo=ES returns only the country aggregate, and the NUTS-2
    # regions are what this comparison needs. Parse keeps ES/PT/IE/EL prefixes.
    return f"{BASE}{code}?lang=EN&{DATASETS[code]['query']}"


def fetch(code: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"{code}.json"
    req = urllib.request.Request(url(code), headers={"User-Agent": "housing-data-analysis/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310
        payload = resp.read()
    dest.write_bytes(payload)
    manifest.record(
        dest.relative_to(ROOT).as_posix(),
        {
            "url": url(code),
            "publisher": "Eurostat",
            "accessed": date.today().isoformat(),
            "note": f"Eurostat {code} NUTS-2 annual, countries {','.join(COUNTRIES)}",
        },
    )
    print(f"fetched {code} ({len(payload):,} bytes)")
    return dest


def cells(container, index):
    if isinstance(container, dict):
        return container.get(str(index))
    if isinstance(container, list):
        return container[index] if index < len(container) else None
    return None


def parse(payload: dict, code: str) -> list[dict]:
    ids, sizes = payload["id"], payload["size"]
    if len(ids) != len(set(ids)) or len(ids) != len(sizes):
        raise ValueError(f"{code}: malformed dimensions {ids}")
    extra = DATASETS[code]["extra_dims"]
    expected = {"freq", "geo", "time"} | extra
    if set(ids) != expected:
        raise ValueError(f"{code}: unexpected dimensions {sorted(ids)} != {sorted(expected)}")
    categories = {d: payload["dimension"][d]["category"]["index"] for d in ids}
    value = payload["value"]
    rows: list[dict] = []
    total_cells = 1
    for s in sizes:
        total_cells *= s
    for flat, v in value.items():
        if v is None:
            continue
        idx = int(flat)
        # JSON-stat category["index"] maps label -> flat index within the dim.
        combo: dict[str, str] = {}
        rem = idx
        for d, s in zip(ids, sizes, strict=True):
            i = rem % s
            rem //= s
            inv = {v: k for k, v in categories[d].items()}
            combo[d] = inv.get(i, str(i))
        row = {"dataset": code, "geo": combo["geo"], "time": combo["time"], "value": float(v)}
        for d in extra:
            row[d] = combo[d]
        rows.append(row)
    if not rows:
        raise ValueError(f"{code}: no cells parsed")
    return rows


def sanity(rows: list[dict]) -> None:
    by_ds: dict[str, list[dict]] = {}
    for r in rows:
        by_ds.setdefault(r["dataset"], []).append(r)
    for code, rs in by_ds.items():
        geos = {r["geo"] for r in rs}
        es_geos = {g for g in geos if g.startswith("ES")}
        years = sorted({r["time"] for r in rs})
        es_nuts2 = {g for g in es_geos if len(g) == 4}
        if code == "demo_r_d2jan" and len(es_nuts2) < 19:
            raise SystemExit(f"{code}: ES NUTS-2 geos {len(es_nuts2)} < 19 — NUTS vintage drift")
        print(f"{code}: {len(rs)} cells, {len(geos)} geos, {years[0]}–{years[-1]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.offline or args.check:
        pins = manifest.load()["sha256"]
        keys = [(CACHE / f"{code}.json").relative_to(ROOT).as_posix() for code in DATASETS]
        missing, changed = manifest.check({k: pins.get(k, "") for k in keys})
        if missing or changed:
            raise SystemExit(f"Eurostat: missing or changed pins: {missing + changed}")

    all_rows: list[dict] = []
    for code in DATASETS:
        path = CACHE / f"{code}.json" if args.offline or args.check else fetch(code)
        rows = parse(json.loads(path.read_text()), code)
        all_rows.extend(rows)
    sanity(all_rows)
    table = pa.Table.from_pylist(all_rows, schema=SCHEMA)
    if args.check:
        if not OUT.is_file():
            raise SystemExit(f"Eurostat: missing mirror {OUT}")
        if not table.equals(pq.read_table(OUT)):
            raise SystemExit("Eurostat: parquet schema or rows differ from pinned JSON")
        print(f"Eurostat: {table.num_rows} cells; input pins and mirror verified")
        return

    OUT.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, OUT)
    print(f"wrote {OUT} ({table.num_rows} rows, cols {table.schema.names})")


if __name__ == "__main__":
    main()
