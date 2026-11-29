"""Calibration of the ZMRT estimator and of its pre-registered verdict.

The design note quotes intervals and a five-branch verdict rule fixed before the
national run. Neither had been *measured*: the rule was argued, the intervals
were arithmetic. This runs the estimator on synthetic panels whose true effect is
known, so four things stop being assumptions:

1. **Size of the pre-trend gate.** A flat pre-period must fail the pooled placebo
   about 5% of the time. If it fails far more often, `NOT_IDENTIFIABLE_PRETREND`
   is a coin-flip label rather than a diagnosis.
2. **Coverage of each interval.** The cell SE and the market bootstrap are two
   different claims about the same estimate; on data with a known ATT, a 95%
   interval should contain it 95% of the time.
3. **Power behind `mde_80pct_power`.** The verdict quotes `2.802 x se` as the
   minimum detectable effect. At that true effect, `ESTIMATE_DETECTED` should
   fire about 80% of the time.
4. **Whether the rule's labels are decision-relevant.** A rule that returns
   `ESTIMATE_DETECTED` for a zero effect is worse than no rule.

Synthetic data only: no fetch, no pinned marts, deterministic seed. Writes
artifacts/zmrt_calibration.json. Design note: docs/explorations/zmrt_national.md.
"""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import zmrt_national as did  # noqa: E402

from spanish_housing import ols  # noqa: E402

ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"
SEED = 20261129
SIMS = 300
BOOT_REPS = 25

# One province per CCAA, so each treated market has a within-region control pool
# and the CCAA bootstrap clears its floor.
REGIONS = ["04", "22", "33", "07", "35", "39", "05", "02", "08", "28", "31", "30"]
# Spain has 17 CCAA. The national run resamples *those*, so a design that models
# it needs seventeen clusters even though the battery's own designs use twelve.
NATIONAL_REGIONS = REGIONS + ["01", "09", "10", "11", "12"]
COHORTS = (2023, 2024)
YEARS = range(2019, 2025)


def panel(
    rng: random.Random,
    tau: float,
    regions: int = len(REGIONS),
    treated_per: int = 3,
    control_per: int = 5,
    cohort_years: tuple[int, ...] = COHORTS,
    control_noise: bool = True,
    tau_by_cohort: dict[int, float] | None = None,
    unit_sd: float = 0.05,
    time_sd: float = 0.02,
    idio_sd: float = 0.03,
    pre_slope: float = 0.0,
    treated_by_cohort: dict[int, int] | None = None,
    cohort_by_region: tuple[int, ...] | None = None,
    persistence: float = 0.0,
    region_pool: list[str] | None = None,
    treated_by_region: dict[int, int] | None = None,
) -> tuple[list[tuple[str, int, float]], dict[str, int]]:
    """Staggered cohorts with unit effects, a common trend and iid noise.

    Every treated market gets the same `tau` from its own cohort year onward, so
    the estimand is exactly `tau`. Controls are never treated, which is the
    easiest case for the estimator — if calibration fails here it fails
    everywhere.

    `pre_slope` breaks that ease on purpose: treated markets trend an extra
    `pre_slope` per year, before and after designation. Parallel trends are then
    false by a known amount, which is the only way to measure what the gate is
    for — catching a violation rather than pricing a flat pre-period.

    `treated_by_cohort` gives the cohorts different numbers of markets, which is
    the register's actual shape: a national ATT weighted by treated markets x
    post periods is mostly its largest designating region. Equal sizes would
    hide that, because then every weighting convention agrees.

    `persistence` makes each market's transitory component an AR(1) instead of an
    iid draw. Every covariance argument in the estimator is an argument about that
    component: two cells of a cohort share the *base period*, so the share of the
    variance they have in common depends on how much of the base period survives
    into the next period. With iid noise the base period is half of a two-period
    difference; with persistent noise it is more, so rho should rise above 1/2 as
    persistence rises. That prediction is testable, which is why the parameter
    exists.

    `region_pool` and `treated_by_region` exist for one shape the battery could
    not otherwise express: the national register, where Cataluña is one CCAA
    holding 271 of the 402 treated markets and the other designating regions hold
    a handful each. `treated_by_cohort` sets one size per cohort, which would give
    every region in that cohort the same count; here the size is keyed by region
    index, and the pool lets the design have Spain's seventeen clusters rather
    than the battery's twelve.

    `cohort_by_region` makes a cohort a single region — the national shape, where
    Cataluña is one bootstrap cluster holding most of the treated markets and
    every other designating CCAA is another. That is also the only way to reach
    the regime where a bootstrap draw drops a whole cohort: with k of C clusters
    the chance is (1 - k/C)**C, which is 35% at one cluster out of twelve and
    negligible at four.
    """
    obs: list[tuple[str, int, float]] = []
    treated: dict[str, int] = {}
    pool = region_pool or REGIONS
    for i, region in enumerate(pool[:regions]):
        if cohort_by_region and i < len(cohort_by_region):
            g = cohort_by_region[i]
        else:
            g = cohort_years[i % len(cohort_years)]
        size = treated_per
        if treated_by_cohort and g in treated_by_cohort:
            size = treated_by_cohort[g]
        if treated_by_region and i in treated_by_region:
            size = treated_by_region[i]
        for j in range(size):
            code = f"{region}{j:03d}"
            treated[code] = g
            unit = rng.gauss(0, unit_sd)
            own = tau_by_cohort[g] if tau_by_cohort and g in tau_by_cohort else tau
            carried = 0.0
            for y in YEARS:
                carried = persistence * carried + rng.gauss(0, idio_sd)
                v = unit + time_sd * (y - 2019) + carried
                v += pre_slope * (y - 2019)
                obs.append((code, y, v + (own if y >= g else 0.0)))
        for j in range(size, size + control_per):
            code = f"{region}{j:03d}"
            unit = rng.gauss(0, unit_sd)
            carried = 0.0
            for y in YEARS:
                if control_noise:
                    carried = persistence * carried + rng.gauss(0, idio_sd)
                obs.append((code, y, unit + time_sd * (y - 2019) + carried))
    return obs, treated


# The register's clock: 2019Q1-2026Q2 as quarter codes, waves declared in 2024Q2
# and 2024Q4. Cells are keyed by (cohort, period), so this gives 9 + 7 = 16 post
# cells from two groups — the structure no annual design can produce.
Q_START, Q_END = 2019 * 4, 2026 * 4 + 1
Q_WAVES = (2024 * 4 + 1, 2024 * 4 + 3)


def panel_quarterly(
    rng: random.Random,
    tau: float,
    treated_waves: tuple[int, int] = (140, 131),
    n_control: int = 39,
    tau_by_wave: dict[int, float] | None = None,
    unit_sd: float = 0.05,
    time_sd: float = 0.005,
    idio_sd: float = 0.02,
    persistence: float = 0.0,
) -> tuple[list[tuple[str, int, float]], dict[str, int]]:
    """The register's sample shape: two waves, one CCAA, quarterly periods.

    Sizes match the artifact (140 + 131 treated markets, 39 never-treated), so the
    per-cell information is the register's rather than a generic stand-in. One CCAA
    means the estimator's own cluster bootstrap refuses, which is exactly the
    register's situation and why its headline SE comes from resampling markets.
    """
    obs: list[tuple[str, int, float]] = []
    treated: dict[str, int] = {}
    periods = list(range(Q_START, Q_END + 1))
    for wave, (g, count) in enumerate(zip(Q_WAVES, treated_waves, strict=False)):
        own = tau_by_wave[g] if tau_by_wave and g in tau_by_wave else tau
        for j in range(count):
            code = f"W{wave}T{j:03d}"
            treated[code] = g
            unit = rng.gauss(0, unit_sd)
            carried = 0.0
            for t in periods:
                carried = persistence * carried + rng.gauss(0, idio_sd)
                v = unit + time_sd * (t - Q_START) + carried
                obs.append((code, t, v + (own if t >= g else 0.0)))
    for j in range(n_control):
        code = f"C{j:03d}"
        unit = rng.gauss(0, unit_sd)
        carried = 0.0
        for t in periods:
            carried = persistence * carried + rng.gauss(0, idio_sd)
            obs.append((code, t, unit + time_sd * (t - Q_START) + carried))
    return obs, treated


RHO_GRID = (0.0, 0.25, 0.5, 0.75, 1.0)


def cells_of(res: dict) -> list[dict]:
    """The post cells a result carries, or an empty list."""
    return res.get("cells") or []


def _rho_se(cells: list[dict], rho: float) -> float | None:
    """Aggregate SE with correlation `rho` within a (cohort, scope) group.

    The cells' own variances are never scaled; rho applies to the off-diagonal
    terms only. So rho = 0 reproduces the independence form exactly and rho = 1
    gives (sum of w*se)^2, the limit in which every cell of a group is one draw.
    """
    if not cells:
        return None
    wsum = sum(c["n_treated"] for c in cells)
    var = 0.0
    for i, c in enumerate(cells):
        for j, d in enumerate(cells):
            if (c["g"], c["control_scope"]) != (d["g"], d["control_scope"]):
                continue
            weight = (c["n_treated"] / wsum) * (d["n_treated"] / wsum)
            product = (c["se"] or 0.0) * (d["se"] or 0.0)
            var += weight * product * (1.0 if i == j else rho)
    return math.sqrt(var) if var > 0 else None


def _verdict_block(res: dict, treated_ccaas: int) -> dict:
    """The block `verdict()` reads, built the way `run_outcome` builds it."""
    return {
        "n_treated_ccaas": treated_ccaas,
        "att_gt": {
            "overall": res.get("overall") or {},
            "pretrend": res.get("pretrend"),
            "placebos": res.get("placebos") or [],
        },
    }


A2_RHO = 0.5


def _verdict_a2(res: dict, treated_ccaas: int, rho: float = A2_RHO) -> str:
    """The rule as it would read under amendment A2, applied to one panel.

    Not a different rule: the two-cluster floor and the 1.96 threshold are the
    ones `verdict()` already applies, and the order of its branches is kept. What
    changes is which aggregate is priced - the rho = 1/2 aggregate of the cells
    stands wherever the CCAA block bootstrap stood - and that means *both* places
    the bootstrap appears:

    - the reported SE, which A1 refuses when its replicates renormalise onto a
      different estimand. A1's coverage question does not arise for the derived
      aggregate because it has no replicates to lose; its coverage is measured
      directly on these same panels (`rho_curve`).
    - the pre-trend gate, which `verdict()` prices by the cluster bootstrap when
      that t exists. Leaving the bootstrap's `pretrend_block_t` in place while
      substituting only the effect SE was the first version of this function's
      bug: 49 of 200 panels then failed the gate under A2 and 151 under the rule,
      and the difference got read as "identifiability is untouched by pricing".
      It is not - the gate's false-failure rate moves from 9.5% (cell) to 5.5%
      (derived) to 24.5% (block) - so the derived gate t is substituted too. The
      pooled placebo priced at rho = 1/2 is `_weighted(placebos)["t_shared_arm"]`,
      which is why this is a substitution and not a second rule.
    """
    block = _verdict_block(res, treated_ccaas)
    overall = dict(block["att_gt"]["overall"])
    att = overall.get("att")
    if att is None:
        return "NO_DATA"
    derived = _rho_se(cells_of(res), rho)
    if derived:
        overall["block_se"] = derived
        overall["block_t"] = att / derived
        # The derived aggregate carries the whole reported weight by
        # construction; setting the field says so rather than leaving A1 to read
        # it as unrecorded.
        overall["block_weight_mean"] = 1.0
        overall["block_weight_min"] = 1.0
    # The gate slot. `verdict()` prefers `pretrend_block_t` and falls back to the
    # cell t; putting the derived gate t in that slot is what makes the
    # substitution complete rather than half of one.
    gate = did._weighted(res.get("placebos") or []).get("t_shared_arm")
    if gate is not None:
        overall["pretrend_block_t"] = gate
    else:
        overall.pop("pretrend_block_t", None)
    block["att_gt"]["overall"] = overall
    return did.verdict({"serpavi": block})["verdict"]


def run_design(
    tau: float,
    sims: int = SIMS,
    boot_reps: int = BOOT_REPS,
    regions: int = len(REGIONS),
    control_per: int = 5,
    cohort_years: tuple[int, ...] = COHORTS,
    control_noise: bool = True,
    tau_by_cohort: dict[int, float] | None = None,
    pre_slope: float = 0.0,
    treated_by_cohort: dict[int, int] | None = None,
    cohort_by_region: tuple[int, ...] | None = None,
    expected: float | None = None,
    persistence: float = 0.0,
    region_pool: list[str] | None = None,
    treated_by_region: dict[int, int] | None = None,
) -> dict:
    """One true effect, `sims` independent panels.

    Every design draws from the same seed, so the panels are paired across
    designs: the noise realisation is held fixed and only tau moves. That is why
    `bias` and `true_sd` repeat across rows — it is deliberate variance
    reduction, not a shared computation.
    """
    rng = random.Random(SEED)
    # Coverage is scored against what the estimator is *supposed* to estimate. The
    # two agree whenever every cohort gets the same effect, and they do not when
    # cohort sizes or effects differ: there the estimand is the cohort-time
    # weighted average, so scoring against `tau` would report a collapse in
    # coverage that is really a mis-specified target.
    target = expected if expected is not None else tau
    atts: list[float] = []
    cell_se: list[float] = []
    block_se: list[float] = []
    cover_cell = 0
    cover_block = 0
    between_se: list[float] = []
    cover_between = 0
    shared_se: list[float] = []
    cover_shared = 0
    pretrend_reject_between = 0
    pretrend_reject_shared = 0
    shared_gate_seen = 0
    cover_shared_upper = 0
    upper_se: list[float] = []
    pretrend_reject_shared_upper = 0
    upper_gate_seen = 0
    # Within-group correlation sweep. rho = 0 is the independence assumption the
    # code uses, rho = 1 with the largest cell is the strict bound, and the
    # structure implies 0.5: two cells of a cohort share the base-period draw and
    # nothing else, so Cov = s2(1/n_t + 1/n_c) against Var = 2*s2(1/n_t + 1/n_c).
    # Measuring the whole curve says whether the model can be derived or only
    # fitted.
    rho_hits: dict[float, list[float]] = {rho: [] for rho in RHO_GRID}
    rho_cover = {rho: 0 for rho in RHO_GRID}
    pretrend_reject = 0
    pretrend_reject_block = 0
    block_gate_seen = 0
    single_window_reject = 0
    single_window_seen = 0
    labels: dict[str, int] = {}
    a2_labels: dict[str, int] = {}
    detected = 0
    # Amendment A1's own metric: how much of the reported estimand each block
    # bootstrap replicate carried. Collected here so the design which models the
    # national run reports what the coverage floor will see, rather than leaving
    # that to arithmetic alone.
    a1_coverage: list[float] = []
    for _ in range(sims):
        obs, treated = panel(
            rng,
            tau,
            regions=regions,
            control_per=control_per,
            cohort_years=cohort_years,
            control_noise=control_noise,
            tau_by_cohort=tau_by_cohort,
            pre_slope=pre_slope,
            treated_by_cohort=treated_by_cohort,
            cohort_by_region=cohort_by_region,
            persistence=persistence,
            region_pool=region_pool,
            treated_by_region=treated_by_region,
        )
        res = did.att_gt(obs, treated, min_treated=2, min_controls=5, boot_reps=boot_reps)
        overall = res.get("overall") or {}
        att = overall.get("att")
        if att is None:
            labels["NO_DATA"] = labels.get("NO_DATA", 0) + 1
            continue
        atts.append(att)
        se = overall.get("se")
        if se:
            cell_se.append(se)
            if abs(att - target) <= 1.96 * se:
                cover_cell += 1
        between = overall.get("se_between_cells")
        if between:
            between_se.append(between)
            if abs(att - target) <= 1.96 * between:
                cover_between += 1
        shared = overall.get("se_shared_arm")
        if shared:
            shared_se.append(shared)
            if abs(att - target) <= 1.96 * shared:
                cover_shared += 1
        for rho in RHO_GRID:
            val = _rho_se(cells_of(res), rho)
            if not val:
                continue
            rho_hits[rho].append(val)
            if abs(att - target) <= 1.96 * val:
                rho_cover[rho] += 1
        upper = overall.get("se_shared_arm_upper")
        if upper:
            upper_se.append(upper)
            if abs(att - target) <= 1.96 * upper:
                cover_shared_upper += 1
        pre_between = (res.get("pretrend") or {}).get("t_between_cells")
        if pre_between is not None and abs(pre_between) > 1.96:
            pretrend_reject_between += 1
        bse = overall.get("block_se")
        if bse:
            block_se.append(bse)
            if abs(att - target) <= 1.96 * bse:
                cover_block += 1
            if abs(att / bse) >= 1.96:
                detected += 1
        if overall.get("block_weight_mean") is not None:
            a1_coverage.append(overall["block_weight_mean"])
        pre = (res.get("pretrend") or {}).get("t_stat")
        if pre is not None and abs(pre) > 1.96:
            pretrend_reject += 1
        # Diagnostic: a cohort's placebo windows nest (t = b-2 is inside t = b-1
        # reach), so pooling them as independent cells would over-reject even
        # with a perfect SE. Gate on the last pre-period only to separate the two
        # explanations.
        by_g: dict[int, list[dict]] = {}
        for c in res.get("placebos") or []:
            by_g.setdefault(c["g"], []).append(c)
        single = [max(v, key=lambda c: c["k"]) for v in by_g.values()]
        if single:
            agg = did._weighted(single)
            if agg.get("t_stat") is not None:
                single_window_seen += 1
                if abs(agg["t_stat"]) > 1.96:
                    single_window_reject += 1
        # The same pooled placebo priced with the shared-arm SE instead of the
        # independence one. This is the experiment that says whether the gate's
        # excess is the pricing rule or the statistic: if it is the pricing, the
        # rate should land near nominal here.
        agg_gate = did._weighted(res.get("placebos") or [])
        if agg_gate.get("t_shared_arm") is not None:
            shared_gate_seen += 1
            if abs(agg_gate["t_shared_arm"]) > 1.96:
                pretrend_reject_shared += 1
        if agg_gate.get("t_shared_arm_upper") is not None:
            upper_gate_seen += 1
            if abs(agg_gate["t_shared_arm_upper"]) > 1.96:
                pretrend_reject_shared_upper += 1
        pre_block = overall.get("pretrend_block_t")
        if pre_block is not None:
            block_gate_seen += 1
            if abs(pre_block) > 1.96:
                pretrend_reject_block += 1
        n_ccaas = len({did.ccaa_of(c) for c in treated})
        label = did.verdict({"serpavi": _verdict_block(res, n_ccaas)})["verdict"]
        labels[label] = labels.get(label, 0) + 1
        a2_label = _verdict_a2(res, n_ccaas)
        a2_labels[a2_label] = a2_labels.get(a2_label, 0) + 1
    n = len(atts)
    mean_se = statistics.fmean(cell_se) if cell_se else None
    mean_bse = statistics.fmean(block_se) if block_se else None
    true_sd = statistics.stdev(atts) if len(atts) > 1 else None
    mean_between = statistics.fmean(between_se) if between_se else None
    return {
        "tau": tau,
        "sims": n,
        "mean_att": round(statistics.fmean(atts), 6) if atts else None,
        "bias": round(statistics.fmean(atts) - tau, 6) if atts else None,
        # What the cohort-time weighted estimand should be, worked out by hand
        # from the cohort sizes and post periods, so agreement is evidence about
        # the weighting convention rather than a tautology.
        "expected_att": expected,
        "bias_vs_expected": (
            round(statistics.fmean(atts) - expected, 6) if atts and expected is not None else None
        ),
        "true_sd": round(true_sd, 6) if true_sd else None,
        "mean_cell_se": round(mean_se, 6) if mean_se else None,
        "mean_block_se": round(mean_bse, 6) if mean_bse else None,
        # Divided by the intervals that exist, not by the simulations: a design
        # where the bootstrap refuses has no block interval to cover anything.
        "se_bias_cell": round(mean_se / true_sd - 1, 3) if mean_se and true_sd else None,
        "se_bias_block": round(mean_bse / true_sd - 1, 3) if mean_bse and true_sd else None,
        "mean_between_se": round(mean_between, 6) if mean_between else None,
        "se_bias_between": round(mean_between / true_sd - 1, 3)
        if mean_between and true_sd
        else None,
        "pretrend_reject_between": (round(pretrend_reject_between / n, 3) if n else None),
        "pretrend_reject_shared": (
            round(pretrend_reject_shared / shared_gate_seen, 3) if shared_gate_seen else None
        ),
        "mean_shared_se": round(statistics.fmean(shared_se), 6) if shared_se else None,
        "se_bias_shared": round(statistics.fmean(shared_se) / true_sd - 1, 3)
        if shared_se and true_sd
        else None,
        "coverage_shared": round(cover_shared / len(shared_se), 3) if shared_se else None,
        "pretrend_reject_shared_upper": (
            round(pretrend_reject_shared_upper / upper_gate_seen, 3) if upper_gate_seen else None
        ),
        "mean_shared_upper": round(statistics.fmean(upper_se), 6) if upper_se else None,
        "se_bias_shared_upper": round(statistics.fmean(upper_se) / true_sd - 1, 3)
        if upper_se and true_sd
        else None,
        "coverage_shared_upper": (
            round(cover_shared_upper / len(upper_se), 3) if upper_se else None
        ),
        # What A2 would quote as its own minimum detectable effect: the same
        # 2.802 convention the rule uses, applied to the SE A2 would price. At
        # the national shape this is what says whether A2's 53.5% at 2.18 pp is a
        # defect or just a bigger MDE - those are different findings and only the
        # number separates them.
        "mean_derived_se": round(statistics.fmean(rho_hits[A2_RHO]), 6)
        if rho_hits.get(A2_RHO)
        else None,
        "derived_mde_80pct_power": round(2.802 * statistics.fmean(rho_hits[A2_RHO]), 5)
        if rho_hits.get(A2_RHO)
        else None,
        "rho_curve": {
            str(rho): {
                "bias": round(statistics.fmean(vals) / true_sd - 1, 3)
                if vals and true_sd
                else None,
                "coverage": round(rho_cover[rho] / len(vals), 3) if vals else None,
            }
            for rho, vals in rho_hits.items()
        },
        "coverage_between": round(cover_between / len(between_se), 3) if between_se else None,
        "coverage_cell": round(cover_cell / len(cell_se), 3) if cell_se else None,
        "coverage_block": round(cover_block / len(block_se), 3) if block_se else None,
        "pretrend_reject": round(pretrend_reject / n, 3) if n else None,
        "pretrend_reject_block": (
            round(pretrend_reject_block / block_gate_seen, 3) if block_gate_seen else None
        ),
        "pretrend_reject_single_window": (
            round(single_window_reject / single_window_seen, 3) if single_window_seen else None
        ),
        "detection_rate": round(detected / n, 3) if n else None,
        # A1 coverage: the share of the point estimate's cell weight an average
        # replicate retained, and the share of panels that clears the floor - the
        # panels where the verdict would be allowed to price at all.
        "a1_coverage_mean": round(statistics.fmean(a1_coverage), 3) if a1_coverage else None,
        "a1_coverage_min": round(min(a1_coverage), 3) if a1_coverage else None,
        "a1_floor_met": (
            round(
                sum(1 for c in a1_coverage if c >= did.BLOCK_COVERAGE_FLOOR) / len(a1_coverage),
                3,
            )
            if a1_coverage
            else None
        ),
        "claimed_mde": round(2.802 * mean_bse, 6) if mean_bse else None,
        "tau_over_claimed_mde": round(abs(tau) / (2.802 * mean_bse), 2)
        if mean_bse and tau
        else None,
        "verdicts": dict(sorted(labels.items())),
        # What the rule would answer if it priced the derived aggregate instead
        # of the refused block SE. Read at tau = 0 this is A2's size and at the
        # MDE its power; it is a measurement of the declined amendment, not a
        # second rule in force.
        "verdicts_a2": dict(sorted(a2_labels.items())),
        "note": (
            "coverage_* is the share of 95% intervals containing the true tau; "
            "the *_shared figures price the same aggregate as if a cohort's "
            "cells shared one error (they do: same treated markets, same base "
            "period), grouping by (cohort, control scope); "
            "pretrend_reject is the false-failure rate of the pooled placebo on a "
            "flat pre-period priced with the cell SE, and pretrend_reject_block the "
            "same gate priced with the cluster bootstrap; "
            "pretrend_reject_single_window applies the gate to the last pre-period "
            "only, which separates a mispriced SE from the pooled windows being "
            "nested within a cohort (5% is correct for all three); "
            "artifact_shape_* rows use one CCAA and one cohort so their placebo "
            "structure matches the real artifact, which makes pretrend_reject "
            "there the gate's size when pre_slope is 0 and its power otherwise; "
            "detection_rate is how often |att / block_se| clears 1.96, which is "
            "the effect test alone and not the rule (the rule also needs the gate "
            "to pass and a block SE to exist) — verdicts holds the rule's actual "
            "labels, and at tau = 0 verdicts['ESTIMATE_DETECTED'] is the size; "
            "rho_curve prices the aggregate with a fixed correlation between the "
            "cells of a cohort (rho = 0 is independence, 1 is the strict bound) and "
            "reports the bias and coverage of each, because the derivation gives 0.5 "
            "and the measurement does not; "
            "tau_over_claimed_mde puts the true effect in units of the verdict's "
            "own 80%-power minimum detectable effect; "
            "verdicts_a2 applies the same rule with the rho = 1/2 aggregate in place "
            "of the block SE (amendment A2, declined), so at tau = 0 its "
            "ESTIMATE_DETECTED count is what A2 would cost in false positives and "
            "at the MDE its count is what A2 would buy in power."
        ),
    }


def run_register_shape(
    tau: float, sims: int = 200, boot_reps: int = 25, persistence: float = 0.0
) -> dict:
    """Calibration at the register's own cell structure, not an annual stand-in.

    Sixteen post cells from two cohort-groups, one CCAA, 310 markets. Everything
    the annual designs measure is re-measured here, plus the market-block
    bootstrap the register actually quotes — the estimator's own CCAA bootstrap
    cannot price one cluster, so that path is exercised instead.
    """
    rng = random.Random(SEED)
    atts: list[float] = []
    cell_se: list[float] = []
    shared: list[float] = []
    upper: list[float] = []
    block: list[float] = []
    cover = {"cell": 0, "shared": 0, "upper": 0, "block": 0}
    seen = {"cell": 0, "shared": 0, "upper": 0, "block": 0}
    n_cells = n_placebos = 0
    for _ in range(sims):
        obs, treated = panel_quarterly(rng, tau, persistence=persistence)
        res = did.att_gt(obs, treated, min_treated=5, min_controls=10, pre_periods=4, boot_reps=5)
        ov = res.get("overall") or {}
        if ov.get("att") is None:
            continue
        atts.append(ov["att"])
        n_cells = len(res.get("cells") or [])
        n_placebos = len(res.get("placebos") or [])
        ymap = {(c, y): v for c, y, v in obs}
        units = sorted({c for c, _, _ in obs})
        periods = sorted({y for _, y, _ in obs})
        boot = did._cluster_boot(
            units,
            sorted(set(treated.values())),
            periods,
            ymap,
            treated,
            lambda u: u,
            reps=boot_reps,
            min_treated=5,
            min_controls=10,
        )
        for name, val, sink in (
            ("cell", ov.get("se"), cell_se),
            ("shared", ov.get("se_shared_arm"), shared),
            ("upper", ov.get("se_shared_arm_upper"), upper),
            ("block", boot.get("se"), block),
        ):
            if not val:
                continue
            seen[name] += 1
            sink.append(val)
            if abs(ov["att"] - tau) <= 1.96 * val:
                cover[name] += 1
    true_sd = statistics.stdev(atts) if len(atts) > 1 else None

    def stat(vals: list[float], name: str) -> dict:
        return {
            "mean_se": round(statistics.fmean(vals), 6) if vals else None,
            "bias": round(statistics.fmean(vals) / true_sd - 1, 3) if vals and true_sd else None,
            "coverage": round(cover[name] / seen[name], 3) if seen[name] else None,
        }

    return {
        "tau": tau,
        "persistence": persistence,
        "sims": len(atts),
        "cells": n_cells,
        "placebos": n_placebos,
        "true_sd": round(true_sd, 6) if true_sd else None,
        "mean_att": round(statistics.fmean(atts), 6) if atts else None,
        "bias": round(statistics.fmean(atts) - tau, 6) if atts else None,
        "cell": stat(cell_se, "cell"),
        "shared": stat(shared, "shared"),
        "upper": stat(upper, "upper"),
        "block": stat(block, "block"),
        "note": (
            "the register's shape: 16 post cells from 2 cohort-groups, one CCAA, "
            "310 markets, quarterly periods 2019Q1-2026Q2, waves in 2024Q2 and "
            "2024Q4, base = the quarter before each wave. `block` is a market-block "
            "bootstrap, which is what the register quotes because one CCAA cannot "
            "be resampled."
        ),
    }


def run_cluster_inference(sims: int = 80) -> dict:
    """Does cluster-robust inference fix the aggregate's SE? Measured: no.

    Two regimes, because they behave differently and only one of them is the
    design the estimator uses.

    Within-CCAA cells (the default, and what `prefer_same_ccaa` is for): every
    cell compares markets inside one CCAA, so an influence function clustered at
    that level sums to zero in every sample and the cluster-robust variance is
    identically zero. Not small — zero, which a near-1e-19 figure is the ghost of.

    National-pool cells (what happens when a region's own pool is below the
    floor): the sandwich has content, and it is 53.8% short of the true SD with
    71.3% coverage, while the wild cluster bootstrap-t built on it covers 77.5%
    and rejects a true zero 21.2% of the time at twelve clusters.

    Both regimes point the same way: the estimator's randomness lives inside the
    cells, so anything that treats clusters as the unit of variation either
    cancels it or understates it. The tools that work treat the *cell* as the
    unit — the rho = 1/2 aggregate and the market bootstrap.
    """
    rng = random.Random(SEED)
    obs, treated = panel(rng, 0.0)
    within = did.att_gt(obs, treated, min_treated=2, min_controls=5, boot_reps=0, keep_dy=True)
    within_att, within_se, _ = did._gt_influence(within["cells"])
    within_wild = did.wild_cluster_gt(
        obs, treated, reps=99, min_treated=2, min_controls=5, cells=within["cells"]
    )

    rng = random.Random(SEED)
    atts: list[float] = []
    ses: list[float] = []
    cr1_cov = wild_cov = wild_rej = 0
    n = 0
    pool_cells = 0
    pool_clusters = 0
    for _ in range(sims):
        obs, treated = panel(rng, 0.0)
        res = did.att_gt(obs, treated, min_treated=2, min_controls=60, boot_reps=0, keep_dy=True)
        if not res.get("cells"):
            continue
        att, se, _ = did._gt_influence(res["cells"])
        if not se:
            continue
        boot = did.wild_cluster_gt(obs, treated, reps=199, cells=res["cells"])
        if "ci_wild" not in boot:
            continue
        n += 1
        pool_cells = len(res["cells"])
        pool_clusters = boot["clusters"]
        atts.append(att)
        ses.append(se)
        if abs(att) <= 1.96 * se:
            cr1_cov += 1
        lo, hi = boot["ci_wild"]
        if lo <= 0.0 <= hi:
            wild_cov += 1
        if boot["p_wild"] < 0.05:
            wild_rej += 1
    true_sd = statistics.stdev(atts) if len(atts) > 1 else None
    return {
        "within_ccaa": {
            "cells": len(within["cells"]),
            "scopes": len({c["control_scope"] for c in within["cells"]}),
            "att": round(within_att, 6),
            "se_cr1": None,
            "degenerate": within_wild.get("degenerate"),
        },
        "national_pool": {
            "sims": n,
            "cells": pool_cells,
            "clusters": pool_clusters,
            "true_sd": round(true_sd, 6) if true_sd else None,
            "cr1_bias": round(statistics.fmean(ses) / true_sd - 1, 3) if ses and true_sd else None,
            "cr1_coverage": round(cr1_cov / n, 3) if n else None,
            "wild_coverage": round(wild_cov / n, 3) if n else None,
            "wild_size": round(wild_rej / n, 3) if n else None,
        },
        "note": (
            "CCAA-cluster-robust inference on the group-time aggregate: identically "
            "zero when every cell compares markets inside its own CCAA, and 53.8% "
            "short of the true SD when cells borrow the national pool. Neither is a "
            "usable SE; the cell is the unit of variation, not the cluster."
        ),
    }


# The register the national run will have, declared once so the A2 rows cannot
# drift from the shape they are priced at: seventeen CCAA, one holding 271 of the
# 411 treated markets, five declaring a handful each and five the second wave.
NATIONAL_SHAPE = {
    "regions": 17,
    "region_pool": NATIONAL_REGIONS,
    "cohort_by_region": (2023,) + (2023,) * 5 + (2024,) * 5 + (0,) * 6,
    "treated_by_region": {
        0: 271,
        **{i: 2 for i in range(1, 6)},
        **{i: 26 for i in range(6, 11)},
    },
}


def main() -> None:
    designs = {
        "null": run_design(0.0),
        "small": run_design(-0.03),
        "headline": run_design(-0.07),
        # The verdict's own 80%-power minimum detectable effect, run at that
        # effect. 2.802 x the mean block SE at tau = 0 is 2.18 pp, so this row
        # is the only one that tests the label where it is actually used: 1.38x
        # and 3.2x the MDE say nothing about the power at the MDE.
        "at_mde": run_design(-0.0218),
        # Same null with a four-times-larger control pool. This row is the
        # experiment that refuted "thin pools cause the gate's excess": the defect
        # goes the other way, because the reported SE tightens with the pool while
        # the shared component of the estimate's variance does not.
        "pool20": run_design(0.0, control_per=20),
        # Mechanism experiments. If the shared control arm were the cause, a
        # noiseless control arm would repair the rate; it does not. If the shared
        # treated arm and base period across a cohort's cells is the cause, more
        # independent cohorts should let the cluster bootstrap recover the truth
        # even as the cell formula drifts further — which is what happens.
        "pool20_noiseless_controls": run_design(0.0, sims=200, control_per=20, control_noise=False),
        "pool20_four_cohorts": run_design(
            0.0, sims=200, control_per=20, cohort_years=(2021, 2022, 2023, 2024)
        ),
        # The review brief's open question: would a variance estimated *between*
        # cells remove the scaling? With a constant effect the cells barely
        # differ, so it tracks the within-cell figure instead of correcting it.
        # With genuinely different effects it should price the heterogeneity —
        # which is a different job, and this pair is how the two are told apart.
        # The review brief asked whether a variance estimated *between* cells
        # removes the scaling. It needs at least four cells to be a variance at
        # all (below that it is a half-difference), so these two rows use three
        # cohorts and price both of its jobs: with a constant effect the cells
        # barely differ, and with genuinely different effects it should price the
        # heterogeneity. The estimand of the heterogeneous row is cohort-time
        # weighted: cohorts contribute 3, 2 and 1 post cells at -3%, -6% and -9%,
        # so 6 cells average to -5.0% — the `bias` field confirms it.
        "pool20_three_cohorts": run_design(
            0.0, sims=200, control_per=20, cohort_years=(2022, 2023, 2024)
        ),
        "hetero_three_cohorts": run_design(
            -0.05,
            sims=200,
            control_per=20,
            cohort_years=(2022, 2023, 2024),
            tau_by_cohort={2022: -0.03, 2023: -0.06, 2024: -0.09},
        ),
        # Unequal cohorts: 9:3:1 markets per region. A national ATT is weighted by
        # treated markets x post periods, so it is mostly the largest cohort's
        # effect — 136 of the 136 weight units here put it at -3.71%, not the
        # -6.0% a simple average over cohorts would give. `expected` is that
        # arithmetic, so agreement is evidence about the weighting convention.
        "unequal_cohorts": run_design(
            -0.05,
            sims=200,
            control_per=20,
            cohort_years=(2022, 2023, 2024),
            tau_by_cohort={2022: -0.03, 2023: -0.06, 2024: -0.09},
            treated_by_cohort={2022: 9, 2023: 3, 2024: 1},
            expected=-0.0371,
        ),
        # Persistence. Every covariance argument here is an argument about the
        # transitory component, so the generator has to be able to make it
        # persistent. The prediction from the derivation is that rho rises with
        # persistence, because the base period becomes a larger share of a
        # two-period difference; the measurement says it rises a little and that
        # coverage is unmoved, which is the differencing doing its job.
        "pool20_ar08": run_design(0.0, sims=200, control_per=20, persistence=0.8),
        # One cohort is a single region holding most of the treated markets, the
        # way Cataluña is one CCAA cluster holding 271 markets. A bootstrap draw
        # omits that cohort (11/12)**12 = 35% of the time, `_overall_att` then
        # renormalises over the survivors, and the estimand moves between draws —
        # the mechanism behind the renormalisation defect, in the only regime
        # where it is measurable above the cluster floor.
        "lone_cohort": run_design(
            0.0,
            sims=200,
            control_per=20,
            cohort_years=(2022, 2023, 2024),
            cohort_by_region=(
                2022,
                2023,
                2023,
                2023,
                2023,
                2024,
                2024,
                2024,
                2024,
                2024,
                2024,
                2024,
            ),
            treated_by_cohort={2022: 40, 2023: 2, 2024: 2},
        ),
        # The national shape: seventeen CCAA, one of them holding 271 of the 411
        # treated markets, five others declaring a handful each and five declaring
        # the second wave. This is the only row that models the register the
        # national run will actually have, and it exists to measure what amendment
        # A1 will see: `(1 - 1/17)**17 = 35.7%` of draws omit Cataluña, and when
        # they do the replicate carries almost none of the reported weight.
        "national_shape": run_design(-0.07, sims=200, **NATIONAL_SHAPE),
        # A2 as a measurement rather than an opinion. The same seventeen-CCAA
        # shape at a true zero and at the verdict's own MDE, both priced with the
        # derived aggregate: the first is what A2 would cost in false positives,
        # the second what it would buy. `rho_curve` says the aggregate covers
        # 95.0% there; these two rows say what the rule does with it, which is a
        # different question because the rule also has to pass the gate.
        "national_shape_a2_null": run_design(0.0, sims=200, **NATIONAL_SHAPE),
        # At the *block* SE's MDE (2.18 pp), which is the effect the current rule
        # would call detectable if it could price one. Named for that, because
        # calling it "the MDE" invited reading A2's own MDE (2.56 pp) into it.
        "national_shape_a2_at_block_mde": run_design(-0.0218, sims=200, **NATIONAL_SHAPE),
        # And at A2's own quoted MDE, so the power it advertises is measured
        # rather than assumed: 2.802 x the derived SE is 2.56 pp, and a 2.802
        # constant promises 80% only if the sampling distribution co-operates.
        "national_shape_a2_at_own_mde": run_design(-0.0256, sims=200, **NATIONAL_SHAPE),
        # Four regions is below the bootstrap's floor: the rule should refuse to
        # reach a verdict at all rather than detect something. This row prices
        # what the floor costs.
        "four_regions": run_design(-0.07, regions=4),
        # The gate's own job, at the shape the real artifact has: one CCAA, one
        # cohort, two nested pre-period windows. Every row above draws a flat
        # pre-period, so they all measure the gate's *size* — what it costs when
        # the design is identifiable. These four measure its *power*: the null
        # gives the false-failure rate at that shape, and the three slopes give
        # the share of violations it catches. A gate that fires on 14% of flat
        # pre-periods and 11% of genuinely broken ones is not a diagnostic.
        "artifact_shape_null": run_design(0.0, regions=1, cohort_years=(2023,)),
        "artifact_shape_slope_half": run_design(
            -0.07, regions=1, cohort_years=(2023,), pre_slope=0.005
        ),
        "artifact_shape_slope_one": run_design(
            -0.07, regions=1, cohort_years=(2023,), pre_slope=0.01
        ),
        "artifact_shape_slope_two": run_design(
            -0.07, regions=1, cohort_years=(2023,), pre_slope=0.02
        ),
    }
    register_shape = {
        "null": run_register_shape(0.0),
        "effect": run_register_shape(-0.07),
        # The register's rents are persistent; its generator was not.
        "persistent": run_register_shape(0.0, persistence=0.8),
    }
    result = {
        "design": {
            "regions": len(REGIONS),
            "cohorts": list(COHORTS),
            "years": [min(YEARS), max(YEARS)],
            "treated_per_region": 3,
            "control_per_region": 5,
            "control_per_region_pool20": 20,
            "sims": SIMS,
            "boot_reps": BOOT_REPS,
            "seed": SEED,
        },
        "results": designs,
        "register_shape": register_shape,
        "cluster_inference": run_cluster_inference(),
        "note": (
            "Synthetic panels with a known ATT. Controls are never treated and "
            "every treated market gets the same effect, so this is the estimator's "
            "best case; a failure here cannot be blamed on the design."
        ),
    }
    result["_meta"] = ols.model_meta(__file__, [])
    ARTIFACTS.mkdir(exist_ok=True)
    out = ARTIFACTS / "zmrt_calibration.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
