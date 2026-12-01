"""Measure common differential rent variation before Catalonia's pinned ZMRT waves.

Run: uv run python explorations/zmrt_preperiod_shocks.py
Reads pinned SERPAVI and the designation register; writes only to stdout.
The primary window ends in 2019. The 2020–23 extension is not a clean untreated
benchmark: it includes the pandemic and earlier Catalan rent regulation
(Law 11/2020, https://www.boe.es/eli/es-ct/l/2020/09/18/11).
"""

from __future__ import annotations

import json
import math
import statistics as stats
from collections import defaultdict

import zmrt_national as did

from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import PROCESSED, RAW  # noqa: E402

MIN_ARM = 10
WINDOWS = {
    "primary_2011_19": (2011, 2019),
    "later_pre_2020_2015_19": (2015, 2019),
    "pre_zmrt_2011_23": (2011, 2023),
}


def _sample_variances(arm):
    """Return the mean path and independent-market contribution to its variance.

    Cross-municipality variance is applied to demeaned paths, so persistent
    differences in each municipality's mean growth do not inflate the noise term.
    """
    means = [stats.fmean(row) for row in arm]
    centered = [[v - m for v in row] for row, m in zip(arm, means, strict=True)]
    return (
        [stats.fmean(col) for col in zip(*arm, strict=True)],
        stats.fmean(stats.variance(col) for col in zip(*centered, strict=True))
        / len(arm)
        * len(arm[0])
        / (len(arm[0]) - 1),
    )


def _moments(strata):
    """Subtract the independent-market variance from the annual gap variance.

    Strata have disjoint municipalities. Weight both arms by the observed
    designated-municipality share; use a single stratum for the raw CCAA gap.
    The remainder includes any systematic arm-specific time variation, not
    just iid shocks. Positive variance is not evidence that the DGP is iid.
    """
    total = sum(len(t) for t, _ in strata)
    terms = []
    for t, c in strata:
        t_path, t_var = _sample_variances(t)
        c_path, c_var = _sample_variances(c)
        w = len(t) / total
        terms.append(
            ([w * (a - b) for a, b in zip(t_path, c_path, strict=True)], w**2 * (t_var + c_var))
        )
    gap = [math.fsum(col) for col in zip(*(path for path, _ in terms), strict=True)]
    idiosyncratic = math.fsum(var for _, var in terms)
    total_var = stats.variance(gap)
    return gap, total_var, idiosyncratic, total_var - idiosyncratic


def _summarize(strata, years):
    gap, total, idio, excess = _moments(strata)

    # Iid level shocks imply Var(first difference) = 2 * Var(level shock).
    # This equivalent scale is a bridge to the simulation, not an iid fit.
    def equivalent(var):
        return math.sqrt(var / 2) if var > 0 else None

    leave_one_out = []
    for i in range(len(years)):
        reduced = [
            ([row[:i] + row[i + 1 :] for row in t], [row[:i] + row[i + 1 :] for row in c])
            for t, c in strata
        ]
        _, _, _, remaining = _moments(reduced)
        leave_one_out.append(
            {
                "removed_growth_year": years[i],
                "excess_growth_variance": remaining,
                "iid_level_shock_equivalent": equivalent(remaining),
            }
        )
    try:
        lag_one = stats.correlation(gap[:-1], gap[1:])
    except stats.StatisticsError:
        lag_one = None
    return {
        "n_treated": sum(len(t) for t, _ in strata),
        "n_controls": sum(len(c) for _, c in strata),
        "annual_log_growth_gap": dict(zip(years, gap, strict=True)),
        "mean_log_growth_gap": stats.fmean(gap),
        "gap_growth_sd": math.sqrt(total),
        "independent_market_growth_sd": math.sqrt(idio),
        "excess_growth_variance": excess,
        "iid_level_shock_equivalent": equivalent(excess),
        "gap_growth_lag_one_correlation": lag_one,
        "leave_one_year_out": leave_one_out,
    }


def _complete_levels(panel, treated, start, end, cohort=None):
    if not treated or start + 3 > end or end >= min(treated.values()):
        raise ValueError("Need at least three growth years strictly before the first designation")
    regions = {did.ccaa_of(code) for code in treated}
    if len(regions) != 1:
        raise ValueError("This diagnostic requires a single-region pinned register")
    (region,) = regions
    buckets = defaultdict(lambda: ([], []))
    for code in sorted({c for c, _ in panel if did.ccaa_of(c) == region}):
        path = [panel.get((code, year)) for year in range(start, end + 1)]
        if any(v is None for v in path):
            continue
        if code in treated and cohort is not None and treated[code] != cohort:
            continue  # never mix the other designated wave into the comparison arm
        buckets[code[:2]][0 if code in treated else 1].append(path)
    return buckets


def _window(panel, treated, start, end, cohort=None):
    levels = _complete_levels(panel, treated, start, end, cohort)
    buckets = {
        province: tuple(
            [[b - a for a, b in zip(path, path[1:], strict=False)] for path in arm] for arm in arms
        )
        for province, arms in levels.items()
    }
    t_all = [row for t, _ in buckets.values() for row in t]
    c_all = [row for _, c in buckets.values() for row in c]
    if min(len(t_all), len(c_all)) < MIN_ARM:
        return {
            "error": "insufficient complete-panel sample",
            "n_treated": len(t_all),
            "n_controls": len(c_all),
        }
    years = list(range(start + 1, end + 1))
    result = {
        "pooled": _summarize([(t_all, c_all)], years),
        "province_counts": {p: [len(t), len(c)] for p, (t, c) in sorted(buckets.items())},
    }
    # No silent reweighting if any province is thin: standardization answers a
    # different question when any treated province has to be dropped.
    if all(min(len(t), len(c)) >= MIN_ARM for t, c in buckets.values()):
        result["province_standardized"] = _summarize(list(buckets.values()), years)
    return result


def run():
    treatment = did.load_treatment()
    panel = did.load_rent_panel(did.RENT_MEASURES["serpavi"])
    start, end = WINDOWS["primary_2011_19"]
    return {
        "inputs": {
            str(p.name): ols.sha_file(str(p))
            for p in (
                RAW / "parquet" / "serpavi_municipal.parquet",
                PROCESSED / "zmrt_municipios.parquet",
            )
        },
        "comparison_arm": "municipalities not listed in the pinned register",
        "shock_scales_from_simulation": [0.0075, 0.015, 0.03],
        "windows": {name: _window(panel, treatment, *bounds) for name, bounds in WINDOWS.items()},
        "primary_by_first_treatment_year": {
            cohort: _window(panel, treatment, start, end, cohort=cohort)
            for cohort in sorted(set(treatment.values()))
        },
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
