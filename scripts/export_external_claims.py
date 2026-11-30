"""Export the external-claim audit for the /prensa/ page.

Projects `artifacts/external_claims.json` (rebuilt by `make audit`) into a
standalone presentation sidecar (`data/processed/external_claims.duckdb`):
  - `claims`: one row per audited published claim, with its verdict and the
    fraction of components that reproduced.
  - `checks`: every numeric assertion the audit ran (verdict, context and
    contrast kinds), with the claimed value, the pinned value and whether it
    matched.
  - `coverage`: the surface the service declares - what each pinned series
    settles and what it refuses - with the claims resting on it.
  - `missing_inputs`: the refusal ledger - every input an UNVERIFIABLE claim
    names, with the claims naming it, so the counts are data.

The verdicts are recomputed by the audit on every run; this exporter only
projects them, and it refuses an artifact whose verdicts disagree with its
own counts, so a drifted audit cannot render as a clean page.

--check verifies exact rows and input/exporter hashes without writing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import duckdb
import pyarrow as pa

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import PROCESSED, ROOT  # noqa: E402

ARTIFACT = ROOT / "artifacts" / "external_claims.json"
DATABASE = PROCESSED / "external_claims.duckdb"

CLAIMS_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("outlet", pa.string()),
        ("url", pa.string()),
        ("quote", pa.string()),
        ("proposition", pa.string()),
        ("verdict", pa.string()),
        ("checks_passed", pa.string()),
        ("n_checks", pa.int64()),
        ("n_passed", pa.int64()),
        ("series", pa.string()),
        ("unverifiable_reason", pa.string()),
        ("missing", pa.string()),
        ("accessed", pa.string()),
    ]
)

CHECKS_SCHEMA = pa.schema(
    [
        ("claim_id", pa.string()),
        ("kind", pa.string()),
        ("label", pa.string()),
        ("claimed", pa.float64()),
        ("tol", pa.float64()),
        ("pinned", pa.float64()),
        ("ok", pa.bool_()),
    ]
)

COVERAGE_SCHEMA = pa.schema(
    [
        ("series", pa.string()),
        ("settles", pa.string()),
        ("cannot", pa.string()),
        ("source", pa.string()),
        ("n_claims", pa.int64()),
    ]
)

MISSING_SCHEMA = pa.schema(
    [
        ("input", pa.string()),
        ("label", pa.string()),
        ("n_claims", pa.int64()),
        ("claims", pa.string()),
    ]
)

_KINDS = (
    ("checks", "verificacion"),
    ("context_checks", "contexto"),
    ("contrast_checks", "contraste"),
)


def _verdict_of(record: dict) -> str:
    """Recompute the audit's verdict rule from the record's own counts.

    `scripts/audit_external_claims.py` decides: UNVERIFIABLE when a reason
    exists or nothing was checked; otherwise SUPPORTED / REFUTED / PARTIAL by
    how many components reproduced. The exporter recomputes the same rule so
    the page cannot render a verdict its own numbers contradict.
    """
    reason = record.get("unverifiable_reason")
    n_checks = len(record.get("checks", []))
    n_passed = sum(1 for c in record.get("checks", []) if c.get("ok") is True)
    if reason or n_checks == 0:
        return "UNVERIFIABLE"
    if n_passed == n_checks:
        return "SUPPORTED"
    if n_passed == 0:
        return "REFUTED"
    return "PARTIAL"


def build_tables(artifact: dict) -> tuple[pa.Table, pa.Table, pa.Table]:
    claims_rows = []
    checks_rows = []
    for record in artifact["records"]:
        checks = record.get("checks", [])
        n_checks = len(checks)
        n_passed = sum(1 for c in checks if c.get("ok") is True)
        verdict = record["verdict"]
        recomputed = _verdict_of(record)
        if recomputed != verdict:
            raise ValueError(
                f"{record['id']}: verdict '{verdict}' contradicts its own counts "
                f"({n_passed}/{n_checks}, reason={bool(record.get('unverifiable_reason'))}); "
                f"recomputed '{recomputed}'. Rebuild the artifact with make audit."
            )
        claims_rows.append(
            {
                "id": record["id"],
                "outlet": record["source"],
                "url": record["url"],
                "quote": record["quote"],
                "proposition": record["proposition"],
                "verdict": verdict,
                "checks_passed": f"{n_passed}/{n_checks}",
                "n_checks": n_checks,
                "n_passed": n_passed,
                "series": ", ".join(record["sources"]),
                "unverifiable_reason": record.get("unverifiable_reason"),
                "missing": record.get("missing"),
                "accessed": record.get("accessed"),
            }
        )
        for key, kind in _KINDS:
            for check in record.get(key, []):
                checks_rows.append(
                    {
                        "claim_id": record["id"],
                        "kind": kind,
                        "label": check["label"],
                        "claimed": check["expected"],
                        "tol": check["tol"],
                        "pinned": check["pinned"],
                        "ok": check["ok"],
                    }
                )

    coverage_rows = []
    for name, entry in artifact["coverage"].items():
        coverage_rows.append(
            {
                "series": name,
                "settles": entry["settles"],
                "cannot": entry["cannot"],
                "source": entry["source"],
                "n_claims": len(entry["claims"]),
            }
        )

    missing_rows = []
    for name, entry in artifact["missing_inputs"].items():
        missing_rows.append(
            {
                "input": name,
                "label": entry["label"],
                "n_claims": len(entry["claims"]),
                "claims": ", ".join(entry["claims"]),
            }
        )
    # The ledger must account for every UNVERIFIABLE claim exactly once: a
    # claim with a reason but no named input (or the reverse) is a drift the
    # service must refuse to publish.
    named = sum(row["n_claims"] for row in missing_rows)
    unverifiable = sum(1 for row in claims_rows if row["verdict"] == "UNVERIFIABLE")
    if named != unverifiable:
        raise ValueError(
            f"the refusal ledger covers {named} claims, the artifact has {unverifiable} "
            "UNVERIFIABLE ones; rebuild the artifact with make audit"
        )

    claims = pa.Table.from_pylist(claims_rows, schema=CLAIMS_SCHEMA)
    checks = pa.Table.from_pylist(checks_rows, schema=CHECKS_SCHEMA)
    coverage = pa.Table.from_pylist(coverage_rows, schema=COVERAGE_SCHEMA)
    missing = pa.Table.from_pylist(missing_rows, schema=MISSING_SCHEMA)
    if (
        claims.num_rows == 0
        or checks.num_rows == 0
        or coverage.num_rows == 0
        or missing.num_rows == 0
    ):
        raise ValueError("empty external-claim tables; rebuild the artifact with make audit")
    return claims, checks, coverage, missing


def source_tables() -> tuple[pa.Table, pa.Table, pa.Table, dict[str, str]]:
    if not ARTIFACT.is_file():
        raise ValueError(
            f"Missing artifact {ARTIFACT.relative_to(ROOT)}; run make audit "
            "(scripts/audit_external_claims.py writes it)"
        )
    artifact = json.loads(ARTIFACT.read_text())
    claims, checks, coverage, missing = build_tables(artifact)
    metadata = {
        "artifact_sha": ols.sha_file(ARTIFACT),
        "export_script_sha": ols.sha_file(__file__),
    }
    return claims, checks, coverage, missing, metadata


def verify(
    claims: pa.Table,
    checks: pa.Table,
    coverage: pa.Table,
    missing: pa.Table,
    metadata: dict[str, str],
) -> None:
    if not DATABASE.is_file():
        raise ValueError("Missing external_claims.duckdb; run make external-claims")
    with duckdb.connect(str(DATABASE), read_only=True) as con:
        actual_claims = con.execute("select * from claims order by id").to_arrow_table()
        actual_checks = con.execute(
            "select * from checks order by claim_id, kind, label"
        ).to_arrow_table()
        actual_coverage = con.execute("select * from coverage order by series").to_arrow_table()
        actual_missing = con.execute(
            "select * from missing_inputs order by input desc"
        ).to_arrow_table()
        actual_meta = dict(con.execute("select key, value from export_meta").fetchall())
    ordered = (
        claims.sort_by("id"),
        checks.sort_by([("claim_id", "ascending"), ("kind", "ascending"), ("label", "ascending")]),
        coverage.sort_by("series"),
        missing.sort_by([("input", "descending")]),
    )
    if (
        not actual_claims.cast(CLAIMS_SCHEMA).equals(ordered[0])
        or not actual_checks.cast(CHECKS_SCHEMA).equals(ordered[1])
        or not actual_coverage.cast(COVERAGE_SCHEMA).equals(ordered[2])
        or not actual_missing.cast(MISSING_SCHEMA).equals(ordered[3])
        or actual_meta != metadata
    ):
        raise ValueError("external_claims.duckdb stale or changed; run make external-claims")
    print(
        f"external claims: {claims.num_rows} audited claims, {checks.num_rows} checks, "
        f"{coverage.num_rows} declared series, {missing.num_rows} missing inputs verified"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    claims, checks, coverage, missing, metadata = source_tables()
    if not args.check:
        DATABASE.parent.mkdir(parents=True, exist_ok=True)
        tmp = DATABASE.with_suffix(".tmp.duckdb")
        if tmp.exists():
            tmp.unlink()
        with duckdb.connect(str(tmp)) as con:
            con.register("claims_derived", claims)
            con.register("checks_derived", checks)
            con.register("coverage_derived", coverage)
            con.register("missing_derived", missing)
            con.execute("create or replace table claims as select * from claims_derived")
            con.execute("create or replace table checks as select * from checks_derived")
            con.execute("create or replace table coverage as select * from coverage_derived")
            con.execute("create or replace table missing_inputs as select * from missing_derived")
            con.execute("create table export_meta(key varchar, value varchar)")
            con.executemany("insert into export_meta values (?, ?)", list(metadata.items()))
        tmp.replace(DATABASE)
    verify(claims, checks, coverage, missing, metadata)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, duckdb.Error) as error:
        raise SystemExit(f"external claims: {error}") from error
