"""Compare ZMRT placebo screens at a common simulated size, not nominal alpha.

Run: uv run --with scipy==1.17.1 python explorations/zmrt_placebo_size_match.py
The default fits cutoffs on flat iid synthetic panels. --joint compares an iid
joint cutoff with a worst-case cutoff over a prespecified shock envelope.
Both freeze cutoffs before evaluation. No changes to the registered verdict.
"""

from __future__ import annotations

import argparse
import json
import math
import random

import zmrt_calibration as cal
import zmrt_inference_experiment as experiment
import zmrt_national as did

METHODS = ("shared_arm", "pooled_welch", "regional_max", "regional_fisher")
# Two equal-weight regions in the same adoption wave. Neither is the dominant
# cohort, and equal-and-opposite slopes exactly cancel in the signed contrast.
A, B = cal.NATIONAL_SHAPE["region_pool"][6:8]


def _shift_region_slopes(obs, treated, slopes):
    return [
        (
            unit,
            year,
            outcome + slopes.get(unit[:2], 0.0) * (year - 2019)
            if treated.get(unit, 0) > 0
            else outcome,
        )
        for unit, year, outcome in obs
    ]


def _scores(obs, treated, student_cdf):
    result = did.att_gt(obs, treated, min_treated=2, min_controls=5, boot_reps=0)
    regional = []
    pooled = experiment._pooled_welch(result, obs, treated, regional=regional)
    if pooled is None or not regional or any(stat is None for stat in regional):
        raise ValueError("Size-match design requires estimable disjoint regional placebos")

    def surprise(stat):
        t, df = stat
        return -math.log(max(1e-300, float(2 * student_cdf(df, -abs(t)))))

    scores = [surprise(stat) for stat in regional]
    return (
        abs(result["pretrend"]["t_shared_arm"]),
        surprise(pooled),
        max(scores),
        math.fsum(scores),
    )


def _draws(sims, seed, student_cdf, *, slope=0.0, local=None, persistence=0.0, shocks=0.0):
    rng = random.Random(seed)
    shock_rng = random.Random(seed + 1)
    for _ in range(sims):
        obs, treated = cal.panel(
            rng, 0, pre_slope=slope, persistence=persistence, **cal.NATIONAL_SHAPE
        )
        if shocks:
            obs = experiment._arm_shocks(obs, treated, shocks, shock_rng)
        if local:
            obs = _shift_region_slopes(obs, treated, local)
        yield _scores(obs, treated, student_cdf)


def _cutoff(values, alpha=experiment.ALPHA):
    """Strict exceedance; rank cutoff for an independent exchangeable draw."""
    ordered = sorted(values)
    rank = math.ceil((len(ordered) + 1) * (1 - alpha))
    return ordered[rank - 1] if rank <= len(ordered) else math.inf


def run(sims, seed, student_cdf):
    cutoffs = tuple(map(_cutoff, zip(*_draws(sims, seed, student_cdf), strict=True)))
    evaluation_seed = seed + 100_003
    results = {}
    for key, params in {
        "heldout_iid_flat": {},
        "persistent_flat": {"persistence": 0.8},
        "shared_arm_shocks": {"shocks": 0.015},
        "common_slope_1pp": {"slope": 0.01},
        "local_slope_3pp": {"local": {A: 0.03}},
        "opposing_slopes_3pp": {"local": {A: 0.03, B: -0.03}},
    }.items():
        counts = [0] * len(METHODS)
        # Share innovations across the held-out scenarios, not with training.
        for scores in _draws(sims, evaluation_seed, student_cdf, **params):
            for i, (score, cutoff) in enumerate(zip(scores, cutoffs, strict=True)):
                counts[i] += score > cutoff
        results[key] = {
            name: {"hits": hits, "rate": hits / sims}
            for name, hits in zip(METHODS, counts, strict=True)
        }
    return {
        "fit_seed": seed,
        "evaluation_seed": evaluation_seed,
        "sims_per_design": sims,
        "local_provinces": [A, B],
        "cutoffs": dict(zip(METHODS, cutoffs, strict=True)),
        "results": results,
    }


JOINT_METHODS = ("shared_arm", "regional_max", "joint")
CALIBRATION_ENVELOPE = {
    "iid": {},
    "persistent": {"persistence": 0.8},
    "moderate_shocks": {"shocks": 0.0075},
    "strong_shocks": {"shocks": 0.015},
}


def _joint_scores(scores, scales):
    by_method = dict(zip(METHODS, scores, strict=True))
    pooled, regional = (by_method[name] / scales[name] for name in ("shared_arm", "regional_max"))
    return pooled, regional, max(pooled, regional)


def run_joint(sims, seed, student_cdf):
    # Fit the units of comparison independently of the joint cutoff and the
    # holdout. The component 95th percentiles put the two scores on equal footing.
    scale_columns = zip(*_draws(sims, seed, student_cdf), strict=True)
    scales = dict(zip(METHODS, map(_cutoff, scale_columns), strict=True))
    cutoff_seed, evaluation_seed = seed + 100_003, seed + 200_003

    def draws(draw_seed, **params):
        for scores in _draws(sims, draw_seed, student_cdf, **params):
            yield _joint_scores(scores, scales)

    by_scenario = {
        name: tuple(map(_cutoff, zip(*draws(cutoff_seed, **params), strict=True)))
        for name, params in CALIBRATION_ENVELOPE.items()
    }
    # The envelope cutoff protects each listed DGP separately. It is not a
    # guarantee for unlisted shocks, or even for every parameter in between.
    worst = tuple(map(max, zip(*by_scenario.values(), strict=True)))
    cutoffs = {"iid": by_scenario["iid"], "envelope": worst}
    evaluation = {
        **CALIBRATION_ENVELOPE,
        "persistent_with_shocks": {"persistence": 0.8, "shocks": 0.015},
        "outside_envelope": {"shocks": 0.03},
        "common_slope": {"slope": 0.01},
        "local_slope": {"local": {A: 0.03}},
        "opposing_slopes": {"local": {A: 0.03, B: -0.03}},
        "common_slope_with_shocks": {"slope": 0.01, "shocks": 0.015},
        "opposing_slopes_with_shocks": {"local": {A: 0.03, B: -0.03}, "shocks": 0.015},
    }
    results = {}
    for design, params in evaluation.items():
        counts = {name: [0] * len(JOINT_METHODS) for name in cutoffs}
        for scores in draws(evaluation_seed, **params):
            for name, threshold in cutoffs.items():
                for i, (score, limit) in enumerate(zip(scores, threshold, strict=True)):
                    counts[name][i] += score > limit
        results[design] = {
            name: {
                method: {"hits": hits, "rate": hits / sims}
                for method, hits in zip(JOINT_METHODS, row, strict=True)
            }
            for name, row in counts.items()
        }
    return {
        "scale_seed": seed,
        "cutoff_seed": cutoff_seed,
        "evaluation_seed": evaluation_seed,
        "sims_per_design": sims,
        "scales": {name: scales[name] for name in JOINT_METHODS[:-1]},
        "cutoffs_by_fit_scenario": {
            name: dict(zip(JOINT_METHODS, row, strict=True)) for name, row in by_scenario.items()
        },
        "envelope_cutoffs": dict(zip(JOINT_METHODS, worst, strict=True)),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sims", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20320405)
    parser.add_argument("--joint", action="store_true", help="compare joint cutoff strategies")
    args = parser.parse_args()
    if args.sims < 19:
        parser.error("--sims must be ≥19 for a finite 5% cutoff")
    try:
        from scipy.special import stdtr
    except ModuleNotFoundError:
        parser.error("SciPy required; use uv run --with scipy==1.17.1")
    study = run_joint if args.joint else run
    print(json.dumps(study(args.sims, args.seed, stdtr), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
