"""Replay two-window ZMRT placebo screens before 2020 with designation labels fixed.

Run: uv run --with scipy==1.17.1 python explorations/zmrt_placebo_replay.py
The 3-year windows overlap, and observed outcomes can contain genuine pretrends.
Counts are historical diagnostic flags, not false-positive rates or power.
The injected shifts are paired stress tests on the same historical backgrounds.
"""

from __future__ import annotations

import json
import math
import statistics as stats

import zmrt_inference_experiment as experiment
import zmrt_national as did
import zmrt_preperiod_shocks as history

from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import PROCESSED, RAW  # noqa: E402

METHODS = ("shared_arm", "pooled_welch", "province_welch", "max_province_welch")
BASE_SHOCK = 0.0053  # rounded pre-2020 pooled scale, not a calibrated cutoff


def _welch(arms):
    effect = stats.fmean(arms[0]) - stats.fmean(arms[1])
    terms = [(stats.variance(arm) / len(arm), len(arm) - 1) for arm in arms]
    return effect, terms


def _pool(strata):
    total = sum(len(t) for t, _ in strata)
    effects, components = [], []
    for arms in strata:
        effect, terms = _welch(arms)
        w = len(arms[0]) / total
        effects.append(w * effect)
        components.extend((w * w * v, df) for v, df in terms)
    effect = math.fsum(effects)
    return effect, experiment._welch_t(effect, components)


def _screen(buckets, i, student_cdf, *, slope=0.0, base_shock=0.0, local=None):
    # Within a three-year window, a yearly shift s adds s and 2s to the
    # one- and two-year changes. A shared shock at the base adds to both.
    deltas = {}
    for province, arms in buckets.items():
        injected = slope + (local or {}).get(province, 0.0)
        deltas[province] = tuple(
            [(v[i + 2] - v[i + 1] + shift, v[i + 2] - v[i] + shift + trend) for v in arm]
            for arm, shift, trend in zip(
                arms, (injected + base_shock, 0), (injected, 0), strict=True
            )
        )
    combined = tuple([row for arms in deltas.values() for row in arms[k]] for k in (0, 1))
    cells = []
    for lag in (0, 1):
        arms = tuple([row[lag] for row in arm] for arm in combined)
        effect, terms = _welch(arms)
        cells.append(
            {"att": effect, "n_treated": len(arms[0]), "se": math.sqrt(sum(v for v, _ in terms))}
        )
    raw = did._weighted(cells)

    def collapse(arms):
        return tuple([stats.fmean(row) for row in arm] for arm in arms)

    def p_value(stat):
        if stat is None:
            return None
        t, df = stat
        return float(2 * student_cdf(df, -abs(t)))

    pooled_effect, pooled_stat = _pool([collapse(combined)])
    if not math.isclose(pooled_effect, raw["att"], rel_tol=0, abs_tol=1e-12):
        raise ValueError("Within-market pooling changed the raw placebo estimand")
    strata = [collapse(arms) for arms in deltas.values()]
    province_effect, province_stat = _pool(strata)
    province_p = {p: p_value(_pool([a])[1]) for p, a in zip(deltas, strata, strict=True)}
    minimum = min(province_p.values()) if all(p is not None for p in province_p.values()) else None
    t = raw["t_shared_arm"]
    return {
        "pooled_gap": pooled_effect,
        "province_weighted_gap": province_effect,
        "province_p": province_p,
        "p": {
            "shared_arm": 2 * stats.NormalDist().cdf(-abs(t)) if t is not None else None,
            "pooled_welch": p_value(pooled_stat),
            "province_welch": p_value(province_stat),
            "max_province_welch": min(1.0, len(strata) * minimum) if minimum is not None else None,
        },
    }


def _history(buckets, start, end, student_cdf):
    if not buckets or any(min(map(len, arms)) < history.MIN_ARM for arms in buckets.values()):
        return {"error": "insufficient complete-panel sample in at least one province"}
    # Girona and Tarragona have support in both waves. Weight signs to cancel
    # in the province-matched pooled contrast, not within either province.
    a, b = "17", "43"
    if a not in buckets or b not in buckets:
        return {"error": "opposing-trend provinces absent"}
    positive = {a: 0.02, b: -0.02 * len(buckets[a][0]) / len(buckets[b][0])}
    scenarios = {
        "historical": {},
        "common_plus_1pp": {"slope": 0.01},
        "common_minus_1pp": {"slope": -0.01},
        "opposing": {"local": positive},
        "opposing_reversed": {"local": {p: -v for p, v in positive.items()}},
        "base_shock_plus": {"base_shock": BASE_SHOCK},
        "base_shock_minus": {"base_shock": -BASE_SHOCK},
    }
    rows = {}
    for name, params in scenarios.items():
        windows = {
            base: _screen(buckets, base - start - 2, student_cdf, **params)
            for base in range(start + 2, end + 1)
        }
        rows[name] = {
            "flags": {
                method: [
                    year
                    for year, row in windows.items()
                    if row["p"][method] is not None and row["p"][method] < experiment.ALPHA
                ]
                for method in METHODS
            },
            "windows": windows,
        }
    return {
        "municipality_counts": {p: list(map(len, v)) for p, v in buckets.items()},
        "opposing_slopes": positive,
        "scenarios": rows,
    }


def run(student_cdf):
    panel = did.load_rent_panel(did.RENT_MEASURES["serpavi"])
    treated = did.load_treatment()
    start, end = history.WINDOWS["primary_2011_19"]
    return {
        "inputs": {
            p.name: ols.sha_file(str(p))
            for p in (
                RAW / "parquet" / "serpavi_municipal.parquet",
                PROCESSED / "zmrt_municipios.parquet",
            )
        },
        "level_years": [start, end],
        "window_labels": "last observed year (pseudo-designation would be next year)",
        "base_shock": BASE_SHOCK,
        "cohorts": {
            str(cohort or "ever_designated"): _history(
                history._complete_levels(panel, treated, start, end, cohort),
                start,
                end,
                student_cdf,
            )
            for cohort in (None, *sorted(set(treated.values())))
        },
    }


if __name__ == "__main__":
    try:
        from scipy.special import stdtr
    except ModuleNotFoundError as e:
        raise SystemExit("Use uv run --with scipy==1.17.1 for this replay") from e
    print(json.dumps(run(stdtr), indent=2, allow_nan=False))
