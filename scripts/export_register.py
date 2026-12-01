"""Export the pinned ZMRT estimator snapshot as a redistributable CSV.

Reads data/processed/zmrt_municipios.parquet (written by
scripts/fetch_zmrt_national.py on `make fetch`) and writes a tidy
one-row-per-municipality CSV plus a JSON metadata sidecar. The snapshot
covers the pinned Catalan BOE resolutions only; it is not a national
census of designations, and the sidecar says so explicitly.

**Publication is gated on an explicit license argument.** The repo's README
currently says "code license TBD — ask before reusing", so this script refuses
to write without `--license`, and embeds the value in the metadata sidecar.
That way the register cannot be published by accident, and when the license is
decided the release is one flag away.

Usage:
  python scripts/export_register.py --license "CC-BY-4.0" [--out DIR]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "processed" / "zmrt_municipios.parquet"
DEFAULT_OUT = ROOT / "evidence" / "static" / "zmrt_register"


def reduce_rows(rows: list[dict]) -> list[dict]:
    """One row per municipality: earliest quarter and the BOE id behind it."""
    first: dict[str, dict] = {}
    for r in rows:
        code = str(r["codigo"])
        cur = first.get(code)
        # Quarter labels are lexicographically ordered ("2024Q1" < "2025Q2").
        if cur is None or str(r["trimestre"]) < str(cur["trimestre"]):
            first[code] = {
                "codigo": code,
                "municipio": r["municipio"],
                "ccaa": r["ccaa"],
                "trimestre": r["trimestre"],
                "boe_id": r["boe_id"],
            }
    return [first[c] for c in sorted(first)]


def coverage_of(rows: list[dict]) -> dict:
    """Geographic/temporal coverage of the reduced rows actually written."""
    return {
        "regions": sorted({str(r["ccaa"]) for r in rows}),
        "boe_ids": sorted({str(r["boe_id"]) for r in rows}),
        "first_quarter": min(str(r["trimestre"]) for r in rows),
        "last_quarter": max(str(r["trimestre"]) for r in rows),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--license",
        required=False,
        help="license to publish under; required, because the repo's license is undecided",
    )
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    if not args.license:
        raise SystemExit(
            "refusing to publish: pass --license. The README says the code "
            "license is TBD — ask before reusing, so a public register release "
            "is a decision, not a default."
        )
    if not SRC.exists():
        raise SystemExit("zmrt_municipios.parquet not built — run make fetch first")

    rows = reduce_rows(pq.read_table(SRC).to_pylist())
    if not rows:
        raise SystemExit(
            "refusing to export: the reduced register has zero rows; "
            "an empty CSV would look like a successful export"
        )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    csv_path = out.with_suffix(".csv")
    meta_path = out.with_suffix(".json")

    header = ["codigo", "municipio", "ccaa", "trimestre", "boe_id"]
    lines = [",".join(header)]
    for r in rows:
        lines.append(",".join('"' + str(r[k]).replace('"', '""') + '"' for k in header))
    csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    meta = {
        "name": "zmrt_register",
        "rows": len(rows),
        "license": args.license,
        "columns": header,
        "grain": "one row per municipality, earliest ZMRT quarter",
        "quarter_convention": "quarter of the BOE resolution date (fecha_disposicion)",
        "provenance": "BOE quarterly resolutions under Ley 12/2023 art. 18, pinned by hash",
        "regenerate": "make fetch && python scripts/export_register.py --license <spdx>",
        "register_role": "estimator_snapshot",
        "nationally_complete": False,
        "coverage": coverage_of(rows),
        "caveats": [
            "Declarations can be extended or withdrawn; this export keeps the first quarter only.",
            "Quarter assigned by resolution date, not declaration date (see design note).",
            "Absence of a municipality from this CSV is not evidence that it was never designated.",
            "coverage lists the BOE resolutions represented in this earliest-quarter CSV; "
            "it is not a census of all source declarations.",
        ],
    }
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {csv_path} ({len(rows)} municipalities) and {meta_path}")


if __name__ == "__main__":
    main()
