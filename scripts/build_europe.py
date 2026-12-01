"""Refresh, build, or verify the harmonized EU-27 Evidence sidecar."""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import json
import os
import shutil
import sys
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


def _fetch(url: str, timeout: int) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "housing-data-analysis/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.read()


def _source(url: str, publisher: str) -> dict:
    return {"url": url, "publisher": publisher, "accessed": date.today().isoformat()}


def collect_series() -> dict[Path, tuple[bytes, dict]]:
    """Fetch and validate every Eurostat series without writing anything."""
    candidates = {}
    for spec in SERIES:
        payload = _fetch(spec.url, 60)
        decode(json.loads(payload), spec)
        candidates[INPUTS[spec.file_stem]] = (payload, _source(spec.url, "Eurostat"))
    return candidates


def collect_completions() -> dict[Path, tuple[bytes, dict]]:
    """Fetch and validate every national completions input without writing anything."""
    candidates = {}
    for geo, (publisher, url, _) in SOURCES.items():
        payload = _fetch(url, 30)
        if all(v is None for v in PARSERS[geo](payload).values()):
            raise ValueError(f"{geo}: no observed completions")
        candidates[COMPLETIONS[geo]] = (payload, _source(url, publisher))
    return candidates


def collect_mortgage_rates() -> dict[Path, tuple[bytes, dict]]:
    """Fetch and validate the ECB mortgage-rate CSV without writing anything."""
    payload = _fetch(MORTGAGE_URL, 60)
    annual_rates(payload)
    return {MORTGAGES: (payload, _source(MORTGAGE_URL, "European Central Bank"))}


def spain_series() -> dict:
    from fetch_mivau_terminadas import pinned_rows

    return spain(pinned_rows())


def assemble_rows(observations: dict, mortgage_payload: bytes) -> list[dict]:
    rows = country_years(observations)
    add_mortgage_scenario(rows, annual_rates(mortgage_payload))
    return rows


def assemble_completions(series: dict) -> list[dict]:
    return build_rows(series)


def expected_completions():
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
    series["ES"] = spain_series()
    return assemble_completions(series)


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
    return assemble_rows(observations, MORTGAGES.read_bytes())


def candidate_manifest(base: dict, candidates: dict[Path, tuple[bytes, dict]]) -> bytes:
    """Serialize a manifest copy with only the Europe input pins updated."""
    man = copy.deepcopy(base)
    man["snapshot_date"] = date.today().isoformat()
    for path, (payload, source) in candidates.items():
        rel = path.relative_to(ROOT).as_posix()
        man.setdefault("sha256", {})[rel] = hashlib.sha256(payload).hexdigest()
        man.setdefault("sources", {})[rel] = source
    return (json.dumps(man, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def _stage_bytes(dest: Path, data: bytes, suffix: str = ".stage") -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except BaseException:
        with contextlib.suppress(OSError):
            Path(name).unlink(missing_ok=True)
        raise
    return Path(name)


def publish(replacements: list[tuple[Path, Path]]) -> None:
    """Replace each destination with its staged file, rolling back on failure.

    Single-writer precondition: the caller must have verified that no other
    writer touched the manifest or destinations during staging. An ordinary
    OSError mid-publication rolls back the writes made by this invocation,
    restoring previous bytes or absence. If rollback itself fails, the backups
    are kept and reported for manual recovery. This is not crash-atomic.
    """
    done: list[tuple[Path, Path | None]] = []  # (dest, backup) once staged landed on dest
    backups: list[Path] = []  # every backup temp this invocation owns
    try:
        for dest, staged in replacements:
            backup = None
            if dest.is_file():
                # Copy the old bytes to a staged same-parent backup first: if the
                # copy fails the old destination is still in place, and no empty
                # placeholder is left behind.
                backup = _stage_bytes(dest, dest.read_bytes(), suffix=".bak")
                backups.append(backup)
            os.replace(staged, dest)
            done.append((dest, backup))
    except OSError as exc:
        retained: list[str] = []
        for dest, backup in reversed(done):
            try:
                if backup is None:
                    dest.unlink(missing_ok=True)
                else:
                    os.replace(backup, dest)
            except OSError:
                retained.append(str(backup) if backup is not None else str(dest))
        for path in (*backups, *(staged for _, staged in replacements)):
            if str(path) in retained:
                continue  # keep recoverable original bytes for manual recovery
            # cleanup must not mask the original publish/rollback error
            with contextlib.suppress(OSError):
                Path(path).unlink(missing_ok=True)
        if retained:
            raise OSError(
                "publication failed and rollback incomplete; original bytes kept as "
                f"backups for recovery at: {', '.join(retained)}"
            ) from exc
        raise
    leftovers: list[str] = []
    for backup in backups:
        try:
            backup.unlink(missing_ok=True)
        except OSError:
            leftovers.append(str(backup))
    if leftovers:
        print(
            "Europe: refresh committed, but post-success cleanup failed; "
            f"leftover temp files: {', '.join(leftovers)}",
            file=sys.stderr,
        )


def refresh_all() -> tuple[list[dict], list[dict]]:
    """Fetch, validate, and stage a full refresh, then publish it in one step."""
    candidates = {}
    candidates.update(collect_series())
    candidates.update(collect_completions())
    candidates.update(collect_mortgage_rates())
    observations = {}
    for spec in SERIES:
        observations.update(decode(json.loads(candidates[INPUTS[spec.file_stem]][0]), spec))
    rows = assemble_rows(observations, candidates[MORTGAGES][0])
    series = {geo: PARSERS[geo](candidates[COMPLETIONS[geo]][0]) for geo in SOURCES}
    series["ES"] = spain_series()
    completions = assemble_completions(series)

    base = manifest.load()
    manifest_bytes = candidate_manifest(base, candidates)
    scratch = Path(tempfile.mkdtemp(dir=OUT.parent))
    staged_temps: list[Path] = []
    try:
        staged_mart = build_staged_mart(rows, completions, scratch, OUT.name)
        check_mart(rows, staged_mart, completions)
        replacements = []
        for path, (payload, _) in candidates.items():
            staged = _stage_bytes(path, payload)
            staged_temps.append(staged)
            replacements.append((path, staged))
        manifest_staged = _stage_bytes(manifest.MANIFEST, manifest_bytes)
        staged_temps.append(manifest_staged)
        replacements.append((manifest.MANIFEST, manifest_staged))
        replacements.append((OUT, staged_mart))
        if manifest.load() != base:
            raise ValueError(
                "input manifest changed during refresh; refusing to publish "
                "(single-writer precondition)"
            )
        publish(replacements)
    finally:
        for temp in staged_temps:
            with contextlib.suppress(OSError):
                temp.unlink(missing_ok=True)  # consumed temps are already gone
        shutil.rmtree(scratch, ignore_errors=True)
    return rows, completions


def build_staged_mart(rows, completions, scratch: Path, name: str) -> Path:
    """Build the mart inside scratch (same filesystem as its destination)."""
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
    staging = scratch / name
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
    return staging


def write_mart(rows, output: Path, completions):
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        build_staged_mart(rows, completions, Path(directory), output.name).replace(output)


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
            rows, completions = refresh_all()
            print(f"Wrote {OUT.relative_to(ROOT)} ({len(rows)} EU country-years)")
        else:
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
