"""Synthetic-only ZMRT experiment; does not change the registered verdict.

Compare fixed-weight market influence SEs with the cell and shared-arm SEs,
and simultaneous placebo screening with the pooled placebo. Run with
`uv run python explorations/zmrt_inference_experiment.py`. For the additional
Welch tests, use `uv run --with scipy==1.17.1 python
explorations/zmrt_inference_experiment.py --welch`. Results go to stdout.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from statistics import NormalDist

import zmrt_calibration as cal
import zmrt_national as did

ALPHA = 0.05
Z95 = NormalDist().inv_cdf(1 - ALPHA / 2)
EFFECT = -0.0256  # existing A2's advertised MDE, not refit to these simulations


def _gate_stats(result: dict) -> dict[str, bool | None]:
    pooled = result["pretrend"] or {}
    t_stats = [c["att"] / c["se"] if c["se"] else None for c in result["placebos"]]
    # Bonferroni does not assume independent windows, but the normal cutoff
    # still assumes well-calibrated marginal t statistics. Measure that.
    max_reject = None
    if t_stats and all(t is not None for t in t_stats):
        cutoff = NormalDist().inv_cdf(1 - ALPHA / (2 * len(t_stats)))
        max_reject = any(abs(t) > cutoff for t in t_stats if t is not None)
    t_cell, t_shared = pooled.get("t_stat"), pooled.get("t_shared_arm")
    return {
        "pooled_cell": abs(t_cell) > Z95 if t_cell is not None else None,
        "pooled_shared": abs(t_shared) > Z95 if t_shared is not None else None,
        "max_bonferroni_normal": max_reject,
    }


def _welch_t(effect, components):
    """Welch statistic and df for independent variance terms (variance, df)."""
    if not components or any(df < 1 for _, df in components):
        return None
    variance = math.fsum(v for v, _ in components)
    denominator = math.fsum(v * v / df for v, df in components)
    if variance <= 0 or denominator <= 0:
        return None
    return effect / math.sqrt(variance), variance**2 / denominator


def _pooled_welch(result, obs, treated, *, regional=None):
    """Price the same pooled placebo using within-market window covariances.

    This is only defined here for balanced synthetic within-region cells with
    disjoint regions. The average of the window deltas is one value per market;
    its sample variance includes the overlapping windows' cross terms. Welch's
    approximation assumes independent market errors; it does not price arm-level
    shocks and the signed contrast can miss opposing regional trends.
    """
    groups = defaultdict(list)
    for cell in result["placebos"]:
        if len(cell["group_ccaas"]) != 1:
            return None
        (region,) = cell["group_ccaas"]
        if cell["control_scope"] != f"ccaa:{region}":
            return None
        groups[region].append(cell)
    if not groups:
        return None
    by_region = defaultdict(dict)
    for unit, period, outcome in obs:
        by_region[did.ccaa_of(unit)].setdefault(unit, {})[period] = outcome
    components, effects = [], []
    total_weight = sum(c["n_treated"] for c in result["placebos"])
    for region, cells in groups.items():
        first = cells[0]
        if any(
            (c["g"], c["n_treated"], c["n_controls"])
            != (first["g"], first["n_treated"], first["n_controls"])
            for c in cells
        ):
            return None
        g = first["g"]
        base = g - 1
        periods = [c["t"] for c in cells]
        arms = ([], [])
        for unit, values in by_region[region].items():
            cohort = treated.get(unit)
            if cohort == g:
                arm = arms[0]
            elif cohort is None or cohort > base:
                arm = arms[1]
            else:
                continue
            if base not in values or any(t not in values for t in periods):
                return None
            arm.append(statistics.fmean(values[base] - values[t] for t in periods))
        treated_arm, control_arm = arms
        if (len(treated_arm), len(control_arm)) != (first["n_treated"], first["n_controls"]):
            return None
        if min(map(len, arms)) < 2:
            return None
        weight = len(cells) * len(treated_arm) / total_weight
        effect = statistics.fmean(treated_arm) - statistics.fmean(control_arm)
        terms = [(statistics.variance(arm) / len(arm), len(arm) - 1) for arm in arms]
        if regional is not None:
            regional.append(_welch_t(effect, terms))
        effects.append(weight * effect)
        components.extend((weight**2 * v, df) for v, df in terms)
    effect = math.fsum(effects)
    if not math.isclose(effect, result["pretrend"]["att"], rel_tol=0, abs_tol=1e-12):
        raise ValueError("Welch pooling must preserve the pooled placebo contrast")
    return _welch_t(effect, components)


def _welch_gates(result, obs, treated, student_cdf):
    marginal = [
        _welch_t(
            c["att"],
            [(c["se2_treated"], c["n_treated"] - 1), (c["se2_control"], c["n_controls"] - 1)],
        )
        for c in result["placebos"]
    ]
    pooled = _pooled_welch(result, obs, treated)

    def reject(stat, alpha):
        t, df = stat
        return bool(2 * student_cdf(df, -abs(t)) < alpha)

    return {
        "max_bonferroni_welch": (
            any(reject(stat, ALPHA / len(marginal)) for stat in marginal)
            if marginal and all(stat is not None for stat in marginal)
            else None
        ),
        "pooled_welch": reject(pooled, ALPHA) if pooled is not None else None,
    }


def _arm_shocks(obs, treated, sd, rng):
    # Region-period shocks shared by treated markets but not their controls.
    # They average to zero across panels, but market-level SEs cannot see them
    # within the dominant treated arm. This is a stress case, not fitted data.
    shocks = {}
    out = []
    for unit, period, outcome in obs:
        if unit in treated and treated[unit] != 0:
            key = (did.ccaa_of(unit), period)
            if key not in shocks:
                shocks[key] = rng.gauss(0, sd)
            outcome += shocks[key]
        out.append((unit, period, outcome))
    return out


def _simulate(sims, seed, *, tau=0.0, slope=0.0, shock_sd=0.0, student_cdf=None, **shape):
    rng = random.Random(seed)
    shocks = random.Random(seed + 1)
    hit: Counter[str] = Counter()
    seen: Counter[str] = Counter()
    atts = []
    ses: dict[str, list[float]] = {k: [] for k in ("cell", "shared_arm", "market_score")}

    def record(key, value):
        if value is not None:
            seen[key] += 1
            hit[key] += value

    for _ in range(sims):
        obs, treated = cal.panel(rng, tau, pre_slope=slope, **shape)
        if shock_sd:
            obs = _arm_shocks(obs, treated, shock_sd, shocks)
        result = did.att_gt(obs, treated, min_treated=2, min_controls=5, boot_reps=0, keep_dy=True)
        overall = result["overall"]
        att = overall["att"]
        # Group scores by market instead of CCAA. Keep the estimator and weights
        # fixed; no region can disappear or be reweighted between draws.
        score_att, market_se, _ = did._gt_influence(result["cells"], cluster_of=str)
        if abs(score_att - att) > 1e-12:
            raise ValueError("Market scores do not target the reported ATT")
        gates = _gate_stats(result)
        if student_cdf is not None:
            gates.update(_welch_gates(result, obs, treated, student_cdf))
        for name, rejected in gates.items():
            record(f"gate_{name}", rejected)
        if slope:
            continue  # slopes break parallel trends; only score placebo power here
        atts.append(att)
        for name, se in zip(ses, [overall["se"], overall["se_shared_arm"], market_se], strict=True):
            if se is None or se <= 0:
                continue
            ses[name].append(se)
            reject_effect = abs(att) > Z95 * se
            record(f"coverage_{name}", abs(att - tau) <= Z95 * se)
            record(f"effect_reject_{name}", reject_effect)
            # Diagnostic only, not the registered verdict (which has other gates).
            if gates["pooled_shared"] is not None:
                record(
                    f"detect_after_shared_gate_{name}", reject_effect and not gates["pooled_shared"]
                )
            if name == "shared_arm":
                for gate in ("pooled_welch", "max_bonferroni_welch"):
                    if gates.get(gate) is not None:
                        record(f"detect_shared_arm_after_{gate}", reject_effect and not gates[gate])

    return {
        "bias": statistics.fmean(atts) - tau if atts else None,
        "true_sd": statistics.stdev(atts) if len(atts) > 1 else None,
        "mean_se": {k: statistics.fmean(v) for k, v in ses.items() if v},
        "rates": {
            k: {"hits": hit[k], "available": n, "rate": round(hit[k] / n, 4)}
            for k, n in sorted(seen.items())
        },
    }


def run(sims: int, seed: int, *, student_cdf=None) -> dict:
    national = {**cal.NATIONAL_SHAPE, "student_cdf": student_cdf}
    pilot = {"regions": 1, "cohort_years": (2023,), "student_cdf": student_cdf}
    return {
        "seed": seed,
        "sims_per_design": sims,
        "designs": {
            "national_iid_null": _simulate(sims, seed, **national),
            "national_iid_mde": _simulate(sims, seed, tau=EFFECT, **national),
            "national_slope_1pp": _simulate(sims, seed, slope=0.01, **national),
            "national_persistent_null": _simulate(sims, seed, persistence=0.8, **national),
            "national_arm_shock_null": _simulate(sims, seed, shock_sd=0.015, **national),
            "pilot_flat": _simulate(sims, seed, **pilot),
            "pilot_slope_1pp": _simulate(sims, seed, slope=0.01, **pilot),
            "pilot_slope_2pp": _simulate(sims, seed, slope=0.02, **pilot),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sims", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261130)
    parser.add_argument("--welch", action="store_true", help="add Welch tests (requires SciPy)")
    args = parser.parse_args()
    if args.sims < 2:
        parser.error("--sims must be at least 2")
    student_cdf = None
    if args.welch:
        try:
            from scipy.special import stdtr
        except ModuleNotFoundError:
            parser.error("--welch requires SciPy; use uv run --with scipy==1.17.1")
        student_cdf = stdtr
    print(json.dumps(run(args.sims, args.seed, student_cdf=student_cdf), indent=2))


if __name__ == "__main__":
    main()
