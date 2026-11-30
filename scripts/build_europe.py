"""Refresh, build, or verify the harmonized EU-27 Evidence sidecar."""

from __future__ import annotations

import argparse
import json
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

import duckdb
import pyarrow as pa

from spanish_housing import manifest
from spanish_housing.data_paths import PROCESSED, RAW, ROOT
from spanish_housing.europe import METRICS, SERIES, country_years, decode
from spanish_housing.europe_completions import PARSERS, SOURCES, build_rows, spain
from spanish_housing.europe_mortgages import URL as MORTGAGE_URL
from spanish_housing.europe_mortgages import add_mortgage_scenario, annual_rates

OUT = PROCESSED / "europe.duckdb"
INPUTS = {spec.file_stem: RAW / "europe" / f"{spec.file_stem}.json" for spec in SERIES}
MORTGAGES = RAW / "europe" / "ecb_mir_mortgages.csv"
COMPLETIONS = {
    geo: RAW / "europe" / f"completions_{geo.lower()}.{ext}" for geo, (_, _, ext) in SOURCES.items()
}
STRING_COLUMNS = {
    "geo",
    "pais",
    "ipv_base_flag",
    "ipv_rupturas_desde_base",
    "ipca_base_flag",
    "ipca_rupturas_desde_base",
    "alquiler_ipca_base_flag",
    "alquiler_ipca_rupturas_desde_base",
    "renta_hogares_base_flag",
    "renta_hogares_rupturas_desde_base",
    "poblacion_media_base_flag",
    "poblacion_media_rupturas_desde_base",
    "hogares_prev_flag",
    "cambio_hogares_estado",
    *(f"{metric}_flag" for metric in METRICS),
}


def refresh_completions():
    responses = {}
    for geo, (_, url, _) in SOURCES.items():
        request = urllib.request.Request(url, headers={"User-Agent": "housing-data-analysis/1.0"})
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            payload = response.read()
        if all(v is None for v in PARSERS[geo](payload).values()):
            raise ValueError(f"{geo}: no observed completions")
        responses[geo] = payload
    for geo, (publisher, url, _) in SOURCES.items():
        path = COMPLETIONS[geo]
        path.write_bytes(responses[geo])
        manifest.record(
            path.relative_to(ROOT).as_posix(),
            {
                "url": url,
                "publisher": publisher,
                "accessed": date.today().isoformat(),
            },
        )


def expected_completions():
    from fetch_mivau_terminadas import pinned_rows

    pins = manifest.load()
    expected = {}
    for geo, (_, url, _) in SOURCES.items():
        path = COMPLETIONS[geo].relative_to(ROOT).as_posix()
        digest = pins["sha256"].get(path)
        if not digest or pins["sources"].get(path, {}).get("url") != url:
            raise ValueError(f"Missing or outdated pin for {path}; run make europe-refresh")
        expected[path] = digest
    missing, changed = manifest.check(expected)
    if missing or changed:
        raise ValueError(f"Completion inputs missing={missing}, changed={changed}")
    series = {geo: PARSERS[geo](path.read_bytes()) for geo, path in COMPLETIONS.items()}
    series["ES"] = spain(pinned_rows())
    return build_rows(series)


def refresh():
    responses = {}
    for spec in SERIES:
        request = urllib.request.Request(
            spec.url, headers={"User-Agent": "housing-data-analysis/1.0"}
        )
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            payload = response.read()
        decode(json.loads(payload), spec)
        responses[spec.file_stem] = payload
    for spec in SERIES:
        path = INPUTS[spec.file_stem]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(responses[spec.file_stem])
        manifest.record(
            path.relative_to(ROOT).as_posix(),
            {"url": spec.url, "publisher": "Eurostat", "accessed": date.today().isoformat()},
        )


def refresh_mortgage_rates():
    request = urllib.request.Request(
        MORTGAGE_URL, headers={"User-Agent": "housing-data-analysis/1.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        payload = response.read()
    annual_rates(payload)
    MORTGAGES.write_bytes(payload)
    manifest.record(
        MORTGAGES.relative_to(ROOT).as_posix(),
        {
            "url": MORTGAGE_URL,
            "publisher": "European Central Bank",
            "accessed": date.today().isoformat(),
        },
    )


def expected_rows():
    pins = manifest.load()
    relative = {key: path.relative_to(ROOT).as_posix() for key, path in INPUTS.items()}
    for spec in SERIES:
        path = relative[spec.file_stem]
        if not pins["sha256"].get(path) or pins["sources"].get(path, {}).get("url") != spec.url:
            raise ValueError(f"Missing or outdated pin for {path}; run make europe-refresh")
    mortgage = MORTGAGES.relative_to(ROOT).as_posix()
    if (
        not pins["sha256"].get(mortgage)
        or pins["sources"].get(mortgage, {}).get("url") != MORTGAGE_URL
    ):
        raise ValueError(f"Missing or outdated pin for {mortgage}; run make europe-refresh")
    missing, changed = manifest.check(
        {path: pins["sha256"][path] for path in (*relative.values(), mortgage)}
    )
    if missing or changed:
        raise ValueError(
            f"Missing {missing}; changed {changed}. "
            "Restore pinned inputs or run make europe-refresh"
        )
    observations = {}
    for spec in SERIES:
        observations.update(decode(json.loads(INPUTS[spec.file_stem].read_bytes()), spec))
    rows = country_years(observations)
    add_mortgage_scenario(rows, annual_rates(MORTGAGES.read_bytes()))
    return rows


def write_mart(rows, output: Path, completions):
    schema = pa.schema(
        [
            (
                key,
                pa.string()
                if key in STRING_COLUMNS
                else pa.int32()
                if key == "anyo"
                else pa.float64(),
            )
            for key in rows[0]
        ]
    )
    table = pa.Table.from_pylist(rows, schema=schema)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        staging = Path(directory) / output.name
        with duckdb.connect(str(staging)) as con:
            con.register("pinned_rows", table)
            con.execute("create table pais_anyo as select * from pinned_rows")
            con.execute("alter table pais_anyo add primary key (geo, anyo)")
            completed = pa.Table.from_pylist(
                completions,
                schema=pa.schema(
                    [
                        ("geo", pa.string()),
                        ("pais", pa.string()),
                        ("anyo", pa.int32()),
                        ("terminadas", pa.int64()),
                        ("alcance", pa.string()),
                    ]
                ),
            )
            con.register("completed", completed)
            con.execute("create table terminadas_nacionales as select * from completed")
            con.execute("alter table terminadas_nacionales add primary key (geo, anyo)")
        staging.replace(output)


def check_mart(rows, output: Path, completions):
    if not output.is_file():
        raise ValueError(f"{output.name} is missing; run make europe")
    with duckdb.connect(str(output), read_only=True) as con:
        current = con.execute("select * from pais_anyo order by geo, anyo").to_arrow_table()
        completed = con.execute("select * from terminadas_nacionales order by geo, anyo")
        completed = completed.to_arrow_table().to_pylist()
    if completed != completions:
        raise ValueError(f"{output.name} differs from pinned national completion inputs")
    if current.to_pylist() != sorted(rows, key=lambda row: (row["geo"], row["anyo"])):
        raise ValueError(
            f"{output.name} differs from pinned Eurostat or ECB inputs; run make europe"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        if args.refresh:
            refresh()
            refresh_completions()
            refresh_mortgage_rates()
        rows = expected_rows()
        completions = expected_completions()
        if args.check:
            check_mart(rows, OUT, completions)
            print(
                f"Verified {len(rows)} EU country-years (Eurostat and ECB) "
                f"and {len(completions)} national completion rows"
            )
        else:
            write_mart(rows, OUT, completions)
            print(f"Wrote {OUT.relative_to(ROOT)} ({len(rows)} EU country-years)")
    except (ValueError, OSError) as exc:
        raise SystemExit(f"Europe: {exc}") from exc


if __name__ == "__main__":
    main()
