"""Count-only readiness audit for the annual ZMRT design.

Run: uv run python explorations/zmrt_readiness.py
Audits the pinned register by default; a byte-identical copy at another path
is reported as a scratch candidate, not as the pinned input. No effects,
downloads, or changes to the registered verdict. Comparison counts are
provisional until every relevant designation has been linked to an INE code.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq
import zmrt_national as did

from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import PROCESSED, RAW  # noqa: E402

MIN_TREATED, MIN_CONTROLS = 5, 10  # default att_gt, not inferential guarantees
REGISTER = PROCESSED / "zmrt_municipios.parquet"
OUTCOMES = {
    "serpavi": RAW / "parquet" / "serpavi_municipal.parquet",
    "ipva": RAW / "parquet" / "ipva_municipal.parquet",
}


def support(keys, register):
    """Use municipality/year keys only; match default att_gt eligibility."""
    keys = set(keys)
    if not keys:
        raise ValueError("Missing outcome coverage")
    years = sorted({year for _, year in keys})
    counts = Counter(unit for unit, year in keys if 2019 <= year <= 2023)
    active = {unit for unit, n in counts.items() if n >= did.MIN_PRE_OBS}
    treated = {}
    partial = {}
    waves = defaultdict(set)
    for row in register:
        unit, q, ccaa = row["codigo"], row["trimestre"], row["ccaa"]
        if ccaa != did.ccaa_of(unit):
            raise ValueError(f"Designation region does not match INE code: {unit}")
        year = did.first_treated_year(q)
        target = partial if row.get("partial_scope") else treated
        target[unit] = min(target.get(unit, year), year)
        waves[ccaa, q, row["boe_id"]].add(unit)

    def wave_summary():
        return [
            {
                "region": ccaa,
                "quarter": q,
                "boe_id": bid,
                "outcome_start_year": did.first_treated_year(q),
                "listed": len(units),
                "active": len(units & active),
            }
            for (ccaa, q, bid), units in sorted(waves.items())
        ]

    # For this audit only, avoid treating a partial designation as a whole town,
    # or letting it serve as a control after exposure. An earlier partial spell
    # also invalidates a later whole-town cohort's untreated base.
    treated = {u: g for u, g in treated.items() if partial.get(u, g + 1) > g}
    cohorts = defaultdict(set)
    for unit, year in treated.items():
        cohorts[did.ccaa_of(unit), year].add(unit)
    rows = []
    for (region, year), units in sorted(cohorts.items()):
        base = year - 1
        cells = []
        for period in (y for y in years if y >= year):
            paired = {u for u in active if (u, base) in keys and (u, period) in keys}
            eligible = {
                u
                for u in paired
                if treated.get(u, period + 1) > period and partial.get(u, period + 1) > period
            }
            local = sum(did.ccaa_of(unit) == region for unit in eligible)
            n_treated = len(units & paired)
            if n_treated < MIN_TREATED:
                status = "too_few_treated_pairs"
            elif len(eligible) < MIN_CONTROLS:
                status = "too_few_control_pairs"
            else:
                status = "within_region" if local >= MIN_CONTROLS else "national_fallback"
            cells.append(
                {
                    "year": period,
                    "treated_pairs": n_treated,
                    "within_region_controls": local,
                    "national_controls": len(eligible),
                    "status": status,
                }
            )
        rows.append(
            {
                "region": region,
                "first_treated_year": year,
                "base_year": base,
                "listed": len(units),
                "active": len(units & active),
                "status": "no_post_year" if not cells else "post_years_audited",
                "post_years": cells,
            }
        )
    return {
        "outcome_years": years,
        "active_municipalities": len(active),
        "active_non_catalonia_treated": sum(
            did.ccaa_of(u) != "Cataluña" for u in active & treated.keys()
        ),
        "partial_municipalities_excluded_after_exposure": len(partial),
        "waves": wave_summary(),
        "cohorts": rows,
    }


def run(register_path: Path | None = None):
    if register_path is None:
        register_path = REGISTER
    register_path = Path(register_path)
    register = pq.read_table(register_path).to_pylist()
    # The role describes which source was selected, not a cryptographic
    # certification: byte-identical copies at other paths are scratch candidates.
    role = (
        "estimator_snapshot"
        if register_path.resolve() == REGISTER.resolve()
        else "scratch_candidate"
    )
    warning = "Missing designations can contaminate apparent controls."
    note = (
        f"Pinned inputs only. {warning}"
        if role == "estimator_snapshot"
        else f"Scratch candidate inputs, not the estimator snapshot. {warning}"
    )
    digests = {p: ols.sha_file(str(p)) for p in (register_path, *OUTCOMES.values())}
    # Key by basename; on a collision (e.g. the register basename matching an
    # outcome filename in another directory) the register digest stays
    # available separately under register.sha256, so no absolute paths.
    inputs = {p.name: digests[p] for p in OUTCOMES.values()}
    inputs.setdefault(register_path.name, digests[register_path])
    return {
        "note": note,
        "register": {
            "role": role,
            "name": register_path.name,
            "sha256": digests[register_path],
        },
        "inputs": inputs,
        "thresholds": {"treated_pairs": MIN_TREATED, "control_pairs": MIN_CONTROLS},
        "outcomes": {
            "serpavi": support(did.load_rent_panel(did.RENT_MEASURES["serpavi"]), register),
            "ipva": support(did.load_ipva_panel(), register),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", type=Path, default=REGISTER, help="audit a scratch register")
    print(json.dumps(run(parser.parse_args().register), indent=2, ensure_ascii=False))
