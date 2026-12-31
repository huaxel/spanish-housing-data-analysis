"""Export INE PROH household projections (table 54562) for the /deficit/ page.

Projects the already-audited artifact (`artifacts/proh_households.json`) and
pinned raw parquet (`data/raw/parquet/proh_hogares.parquet`) into a standalone
presentation sidecar (`data/processed/proh_households.duckdb`):
  - `proh_nacional_serie`: annual national household projection and mean
    household size (2026–2040), cross-checked against the audited artifact.
  - `proh_ccaa_resumen`: regional 2026–2040 household change and 2025
    dwellings-per-household baseline (31-Dec-2024 stock / 1-Jan-2025 households)
    for the 17 CCAA, checked to add up to the national projection (Ceuta and
    Melilla excluded).

--check verifies exact rows and input/exporter hashes without writing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import duckdb
import pyarrow as pa

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import PROCESSED, RAW, ROOT  # noqa: E402

PROH_ARTIFACT = ROOT / "artifacts/proh_households.json"
PROH_PARQUET = RAW / "parquet/proh_hogares.parquet"
DATABASE = PROCESSED / "proh_households.duckdb"

NACIONAL_SCHEMA = pa.schema(
    [
        ("anyo", pa.int64()),
        ("hogares", pa.float64()),
        ("tamano_medio", pa.float64()),
    ]
)

CCAA_SCHEMA = pa.schema(
    [
        ("ccaa", pa.string()),
        ("hogares_2026", pa.float64()),
        ("hogares_2040", pa.float64()),
        ("cambio", pa.float64()),
        ("cambio_pct", pa.float64()),
        ("viv_por_hogar_2025", pa.float64()),
    ]
)


def check_ccaa_roster(ccaa_rows: list[dict]) -> None:
    """The summary covers the 17 CCAA; a dropped or repeated region must not pass."""
    names = {row["ccaa"] for row in ccaa_rows}
    if len(ccaa_rows) != 17 or len(names) != 17:
        raise ValueError(
            f"PROH CCAA summary must list 17 distinct regions, got {len(names)} "
            f"distinct across {len(ccaa_rows)} rows"
        )


def build_tables(artifact: dict, parquet_path: Path) -> tuple[pa.Table, pa.Table]:
    national = artifact["national"]
    with duckdb.connect(":memory:") as con:
        rows = con.execute(
            """
            select
                cast(anyo as bigint) as anyo,
                max(case when medida = 'Total' then valor end) as hogares,
                max(case when medida = 'Tamaño medio del hogar' then valor end) as tamano_medio
            from read_parquet(?)
            where territorio = 'Total Nacional'
            group by anyo
            order by anyo
            """,
            [str(parquet_path)],
        ).fetchall()

    if not rows:
        raise ValueError("Missing Total Nacional rows in proh_hogares.parquet")

    if any(hogares is None for _, hogares, _ in rows):
        raise ValueError(
            "Missing 'Total' households for some PROH year; INE may have renamed the measure"
        )
    first_year, first_val = int(rows[0][0]), float(rows[0][1])
    last_year, last_val = int(rows[-1][0]), float(rows[-1][1])
    years = [int(anyo) for anyo, _, _ in rows]
    if years != list(range(first_year, last_year + 1)):
        raise ValueError(f"PROH national series is not one row per year: {years}")
    if (
        first_year != int(national["first_year"])
        or last_year != int(national["last_year"])
        or abs(first_val - float(national["households_first"])) > 1.0
        or abs(last_val - float(national["households_last"])) > 1.0
    ):
        raise ValueError(
            "PROH parquet national series disagrees with artifacts/proh_households.json"
        )

    nacional_rows = [
        {
            "anyo": int(anyo),
            "hogares": float(hogares),
            "tamano_medio": float(tamano) if tamano is not None else None,
        }
        for anyo, hogares, tamano in rows
    ]

    ccaa_list = artifact["ccaa"]
    if not ccaa_list:
        raise ValueError("Missing ccaa summary in artifacts/proh_households.json")

    ccaa_rows = [
        {
            "ccaa": str(row["ccaa"]),
            "hogares_2026": float(row["households_2026"]),
            "hogares_2040": float(row["households_2040"]),
            "cambio": float(row["change"]),
            "cambio_pct": float(row["change_pct"]),
            "viv_por_hogar_2025": float(row["dwellings_per_household_2025"]),
        }
        for row in sorted(ccaa_list, key=lambda item: (-float(item["change"]), str(item["ccaa"])))
    ]

    for row in ccaa_rows:
        if abs((row["hogares_2040"] - row["hogares_2026"]) - row["cambio"]) > 1.0:
            raise ValueError(f"PROH CCAA change disagrees with its endpoints: {row['ccaa']}")
    # The 17 CCAA exclude Ceuta and Melilla, so the regions add up just under the
    # national projection (0.9973 today). That band cannot see a small region
    # vanish — La Rioja is only ~0.7% of the total — so pin the roster as well.
    check_ccaa_roster(ccaa_rows)
    endpoints = (("hogares_2026", "households_first"), ("hogares_2040", "households_last"))
    for column, source in endpoints:
        share = sum(row[column] for row in ccaa_rows) / float(national[source])
        if not 0.98 <= share <= 1.0:
            raise ValueError(
                f"PROH CCAA {column} adds up to {share:.4f} of the national projection"
            )
    return (
        pa.Table.from_pylist(nacional_rows, schema=NACIONAL_SCHEMA),
        pa.Table.from_pylist(ccaa_rows, schema=CCAA_SCHEMA),
    )


def source_tables() -> tuple[pa.Table, pa.Table, dict[str, str]]:
    for path in (PROH_ARTIFACT, PROH_PARQUET):
        if not path.is_file():
            raise ValueError(f"Missing {path.relative_to(ROOT)}; run make analysis")
    artifact = json.loads(PROH_ARTIFACT.read_text())
    nacional_table, ccaa_table = build_tables(artifact, PROH_PARQUET)
    metadata = {
        "proh_artifact_sha": ols.sha_file(PROH_ARTIFACT),
        "proh_parquet_sha": ols.sha_file(PROH_PARQUET),
        "export_script_sha": ols.sha_file(__file__),
    }
    return nacional_table, ccaa_table, metadata


def verify(nacional_table: pa.Table, ccaa_table: pa.Table, metadata: dict[str, str]) -> None:
    if not DATABASE.is_file():
        raise ValueError("Missing proh_households.duckdb; run make proh-households")
    with duckdb.connect(str(DATABASE), read_only=True) as con:
        actual_nacional = con.execute(
            "select * from proh_nacional_serie order by anyo"
        ).to_arrow_table()
        actual_ccaa = con.execute(
            "select * from proh_ccaa_resumen order by cambio desc, ccaa"
        ).to_arrow_table()
        actual_meta = dict(con.execute("select key, value from export_meta").fetchall())
    if (
        not actual_nacional.cast(NACIONAL_SCHEMA).equals(nacional_table)
        or not actual_ccaa.cast(CCAA_SCHEMA).equals(ccaa_table)
        or actual_meta != metadata
    ):
        raise ValueError("proh_households.duckdb stale or changed; run make proh-households")
    print(
        f"proh households: {nacional_table.num_rows} national years, "
        f"{ccaa_table.num_rows} CCAA summaries verified"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    nacional_table, ccaa_table, metadata = source_tables()
    if not args.check:
        DATABASE.parent.mkdir(parents=True, exist_ok=True)
        tmp = DATABASE.with_suffix(".tmp.duckdb")
        if tmp.exists():
            tmp.unlink()
        with duckdb.connect(str(tmp)) as con:
            con.register("nacional_derived", nacional_table)
            con.register("ccaa_derived", ccaa_table)
            con.execute(
                "create or replace table proh_nacional_serie as select * from nacional_derived"
            )
            con.execute("create or replace table proh_ccaa_resumen as select * from ccaa_derived")
            con.execute("create or replace table export_meta(key varchar, value varchar)")
            con.executemany("insert into export_meta values (?, ?)", list(metadata.items()))
        tmp.replace(DATABASE)
    verify(nacional_table, ccaa_table, metadata)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, duckdb.Error) as error:
        raise SystemExit(f"proh households: {error}") from error
