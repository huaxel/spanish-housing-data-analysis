"""Cross-regional staggered ZMRT DiD on SERPAVI municipal rents (annual).

First proof for roadmap direction 1a. Treatment register:
data/processed/zmrt_municipios.parquet (all-CCAA BOE ZMRT declarations).
Outcome: SERPAVI municipal median rent ALQM2_LV_M_VC (EUR/m2/month,
vivienda colectiva), 2011-2024 pinned (2025 edition pending fetch).

Design: TWFE DiD, y = log rent, D = ever-treated x post, unit FE (municipio)
+ CCAA x year FE via alternating projections, CR1V clustered by municipio,
Rademacher wild-cluster bootstrap-t (seed fixed). Event study around the
first treated year, reference k = -1. Runs on whatever the register contains
(Catalonia-only today = pipeline smoke test; full register after make fetch).

Annual grain convention: a designation effective in quarter Q of year Y is
treated from year Y if Q <= Q3, else from Y+1 (a Q4 designation has no full
treated year before Y+1 in annual data).

Writes artifacts/zmrt_national.json. Design note: docs/explorations/zmrt_national.md.
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pyarrow.parquet as pq  # noqa: E402

from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import PROCESSED, RAW  # noqa: E402

ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"
SEED = 20261127
WILD_REPS = 999
# SERPAVI collective-dwelling rents: P25, median, P75 (EUR/m2/month).
RENT_MEASURES = {
    "serpavi_p25": "ALQM2_LV_25_VC",
    "serpavi": "ALQM2_LV_M_VC",
    "serpavi_p75": "ALQM2_LV_75_VC",
}
MIN_PRE_OBS = 4  # active market: >= 4 of 5 annual rent obs in 2019-2023
# Resampling 4-9 clusters returns a smaller SE the fewer clusters are left, so
# below this the bootstrap refuses rather than reporting a number that reads as
# precision. Spain has 17 CCAA, so a national run is unaffected.
MIN_BOOT_CLUSTERS = 10
# Pre-registered amendment A1 (2026-11, recorded before the national run, and
# therefore before any national data exists to see): a block SE is only priced
# for the verdict when its replicates carry at least this share of the reported
# estimand's weight on average. The reason is measured, not aesthetic - at the
# twelve-cluster synthetic shape of the national design the mean coverage is
# 0.626 and every draw drops a cohort, so the bootstrap prices draws of a
# slightly different estimand (`_target_weight_covered`). At 0.90 the floor
# leaves a design with many balanced cohorts able to price its own variance
# while refusing one whose clusters double as cohorts.
BLOCK_COVERAGE_FLOOR = 0.90
# Below this the between-cell variance is a difference of a few numbers, not a
# variance; report nothing rather than a figure that looks like inference.
MIN_BETWEEN_CELLS = 4


def first_treated_year(trimestre: str) -> int:
    year, q = int(trimestre[:4]), int(trimestre[-1])
    return year if q <= 3 else year + 1


def load_treatment() -> dict[str, int]:
    t = pq.read_table(PROCESSED / "zmrt_municipios.parquet")
    treated: dict[str, int] = {}
    for r in t.to_pylist():
        y = first_treated_year(r["trimestre"])
        if r["codigo"] not in treated or y < treated[r["codigo"]]:
            treated[r["codigo"]] = y
    return treated


def load_rent_panel(measure: str) -> dict[tuple[str, int], float]:
    t = pq.read_table(RAW / "parquet" / "serpavi_municipal.parquet")
    panel: dict[tuple[str, int], float] = {}
    for r in t.to_pylist():
        if r["medida"] != measure or r["valor"] is None or r["valor"] <= 0:
            continue
        panel[(r["codigo"], int(r["anyo"]))] = math.log(r["valor"])
    return panel


def load_ipva_panel() -> dict[tuple[str, int], float]:
    """INE IPVA municipal rent index (log) — secondary outcome, 2011–2024."""
    t = pq.read_table(RAW / "parquet" / "ipva_municipal.parquet")
    panel: dict[tuple[str, int], float] = {}
    for r in t.to_pylist():
        if (
            r["nivel"] != "municipio"
            or r["medida"] != "indice"
            or not r["codigo_ine"]
            or r["valor"] is None
            or r["valor"] <= 0
        ):
            continue
        panel[(r["codigo_ine"], int(r["anyo"]))] = math.log(r["valor"])
    return panel


# Verified against the pinned SERPAVI raw (province code -> province name).
CPRO_TO_CCAA = {
    "01": "País Vasco",
    "02": "Castilla-La Mancha",
    "03": "Comunidad Valenciana",
    "04": "Andalucía",
    "05": "Castilla y León",
    "06": "Extremadura",
    "07": "Baleares",
    "08": "Cataluña",
    "09": "Castilla y León",
    "10": "Extremadura",
    "11": "Andalucía",
    "12": "Comunidad Valenciana",
    "13": "Castilla-La Mancha",
    "14": "Andalucía",
    "15": "Galicia",
    "16": "Castilla-La Mancha",
    "17": "Cataluña",
    "18": "Andalucía",
    "19": "Castilla-La Mancha",
    "20": "País Vasco",
    "21": "Andalucía",
    "22": "Aragón",
    "23": "Andalucía",
    "24": "Castilla y León",
    "25": "Cataluña",
    "26": "La Rioja",
    "27": "Galicia",
    "28": "Madrid",
    "29": "Andalucía",
    "30": "Región de Murcia",
    "31": "Navarra",
    "32": "Galicia",
    "33": "Asturias",
    "34": "Castilla y León",
    "35": "Canarias",
    "36": "Galicia",
    "37": "Castilla y León",
    "38": "Canarias",
    "39": "Cantabria",
    "40": "Castilla y León",
    "41": "Andalucía",
    "42": "Castilla y León",
    "43": "Cataluña",
    "44": "Aragón",
    "45": "Castilla-La Mancha",
    "46": "Comunidad Valenciana",
    "47": "Castilla y León",
    "48": "País Vasco",
    "49": "Castilla y León",
    "50": "Aragón",
    "51": "Ceuta",
    "52": "Melilla",
}


# Filled by `_register_panel`: the register knows each market's comarca, and the
# spillover sensitivity needs it while cells are being built.
COMARCA_OF: dict[str, str] = {}


def ccaa_of(codigo: str) -> str:
    return CPRO_TO_CCAA.get(codigo[:2], codigo[:2])


def comarca_of(codigo: str) -> str:
    """The market's comarca, or its CCAA when the register does not map it."""
    return COMARCA_OF.get(codigo) or ccaa_of(codigo)


def two_way_demean(
    values: list[float],
    unit_ids: list[str],
    time_ids: list[str],
    max_iter: int = 80,
    tol: float = 1e-11,
) -> list[float]:
    n = len(values)
    res = values[:]
    u_groups: dict[str, list[int]] = defaultdict(list)
    t_groups: dict[str, list[int]] = defaultdict(list)
    for i in range(n):
        u_groups[unit_ids[i]].append(i)
        t_groups[time_ids[i]].append(i)
    for _ in range(max_iter):
        max_shift = 0.0
        for idxs in u_groups.values():
            m = sum(res[i] for i in idxs) / len(idxs)
            max_shift = max(max_shift, abs(m))
            for i in idxs:
                res[i] -= m
        for idxs in t_groups.values():
            m = sum(res[i] for i in idxs) / len(idxs)
            max_shift = max(max_shift, abs(m))
            for i in idxs:
                res[i] -= m
        if max_shift < tol:
            break
    return res


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def _var(xs: list[float]) -> float | None:
    """Sample variance (ddof=1); None below two observations."""
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def _cell(
    units: list[str],
    group: list[str],
    t: int,
    b: int,
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    min_controls: int,
    prefer_same_ccaa: bool,
    horizon: int | None = None,
    exclude_group: bool = False,
    keep_dy: bool = False,
    local_of=None,
    local_mode: str = "off",
) -> dict | None:
    """One 2x2 cell: ATT(g,t) from outcome changes between b and t.

    `horizon` is the year through which controls must be untreated; it defaults
    to t but placebo cells pass the base year so a cohort cannot be its own
    control in the pre-period.
    """
    treat_dy = [ymap[(c, t)] - ymap[(c, b)] for c in group if (c, t) in ymap and (c, b) in ymap]
    n_treated_distinct = len({c for c in group if (c, t) in ymap and (c, b) in ymap})
    hz = t if horizon is None else horizon
    in_group = set(group) if exclude_group else set()
    eligible = [
        c
        for c in units
        if (treated.get(c) is None or treated[c] > hz)
        and c not in in_group
        and (c, t) in ymap
        and (c, b) in ymap
    ]
    scope = "all"
    # Spillover sensitivity. The threat is that a cap moves rents in the markets
    # beside it, so a control next door is contaminated and the ATT is biased
    # towards zero. "same" compares a treated market only with its neighbours
    # (contaminated controls, so the ATT should shrink if the threat bites);
    # "outside" compares only with markets in other comarcas (clean controls).
    # The pair brackets the threat instead of asserting it away.
    if local_of is not None and local_mode in ("same", "outside") and group:
        group_local = {local_of(c) for c in group}
        if local_mode == "same":
            local = [c for c in eligible if local_of(c) in group_local]
        else:
            local = [c for c in eligible if local_of(c) not in group_local]
        if len(set(local)) >= min_controls:
            eligible = local
            scope = f"comarca:{local_mode}"
    if local_mode == "off" and prefer_same_ccaa and group:
        group_ccaa = {ccaa_of(c) for c in group}
        if len(group_ccaa) == 1:
            only = group_ccaa.pop()
            local = [c for c in eligible if ccaa_of(c) == only]
            if len(set(local)) >= min_controls:
                eligible = local
                scope = f"ccaa:{only}"
    # Size floors count distinct markets, not rows. A cluster bootstrap resamples
    # whole regions, so a market drawn twice appears twice in `group` and
    # `eligible`; counting duplicates would let a resampled cohort clear a floor
    # its real markets cannot (measured: a quarter of the draws on a synthetic
    # panel of the national shape).
    if len(set(eligible)) < min_controls:
        return None
    ctrl_dy = [ymap[(c, t)] - ymap[(c, b)] for c in eligible]
    if not treat_dy or not ctrl_dy:
        return None
    mt, mc = _mean(treat_dy), _mean(ctrl_dy)
    vt, vc = _var(treat_dy), _var(ctrl_dy)
    att = mt - mc
    # The two arms are kept apart because differences between cells that share
    # one control pool cancel the control-arm variance while the cell SEs each
    # carry it. Combining whole SEs then double-counts the shared arm.
    se2_treated = (vt or 0.0) / len(treat_dy)
    se2_control = (vc or 0.0) / len(ctrl_dy)
    se2 = se2_treated + se2_control
    se = math.sqrt(se2) if se2 > 0 else None
    extra = {}
    if keep_dy:
        # Only the wild cluster bootstrap asks for these: it resamples the
        # unit-level changes, so the arms have to survive the aggregation. Off by
        # default, which keeps every artifact byte-identical.
        extra = {
            "dy_treated": treat_dy,
            "dy_control": ctrl_dy,
            "treated_units": [c for c in group if (c, t) in ymap and (c, b) in ymap],
            "control_units": eligible,
        }
    return {
        "att": att,
        "se": se,
        "se2_treated": se2_treated,
        "se2_control": se2_control,
        "n_treated": len(treat_dy),
        "n_controls": len(ctrl_dy),
        "n_treated_distinct": n_treated_distinct,
        "n_controls_distinct": len(set(eligible)),
        "control_scope": scope,
        "group_ccaas": sorted({ccaa_of(c) for c in group}),
        **extra,
    }


def _weighted(rows: list[dict]) -> dict:
    wsum = sum(r["n_treated"] for r in rows)
    est = sum(r["n_treated"] * r["att"] for r in rows) / wsum
    # Cells are NOT independent groups: every cell of a cohort reuses the same
    # treated units and base period, and every cell in a sample reuses the same
    # control pool. Treating them as independent understates the aggregate SE,
    # measured at about half on the register sample (`register_sensitivity`),
    # where resampling whole markets gives the pay-this-price figure. `var` is
    # the independence assumption, kept for continuity; `var_treated` and
    # `var_control` are the arms separately, so a difference between two cells
    # that share a control pool can drop the control arm instead of counting it
    # twice (`att_by_pregrowth`).
    var = var_treated = var_control = 0.0
    for r in rows:
        w = (r["n_treated"] / wsum) ** 2
        var += w * (r["se"] or 0.0) ** 2
        var_treated += w * r.get("se2_treated", (r["se"] or 0.0) ** 2)
        var_control += w * r.get("se2_control", 0.0)
    # Between-cell variance: each cell as its own cluster of the weighted mean,
    # V = G/(G-1) * sum_i w_i^2 (att_i - est)^2. It prices exactly what the sum
    # above assumes away — cells that share markets and a base period cannot
    # average each other's error down — at the cost of counting genuine
    # effect heterogeneity as noise. Measured on synthetic panels
    # (explorations/zmrt_calibration.py): the worst of the three under a
    # constant effect (-25.4% / -20.5% / -12.1% of the true SD against the cell
    # SE's -20.9% / -19.4% / -8.7%) and exact under genuine heterogeneity
    # (+0.4%), where the cell SE is -20.9% and the cluster bootstrap +41.1%.
    var_between = 0.0
    # Four cells is the floor: with two, G/(G-1) * sum w^2 (att_i - est)^2 is
    # just the half-difference between them, which reads as a variance and is
    # not one. The annual outcomes here have two placebo cells, and reporting a
    # t of -4.1 off their disagreement would be an artefact of the arithmetic.
    if len(rows) >= MIN_BETWEEN_CELLS:
        g = len(rows)
        for r in rows:
            w = r["n_treated"] / wsum
            var_between += (w * (r["att"] - est)) ** 2
        var_between *= g / (g - 1)
    # Shared-arm variance: the same cells, priced as if the error of a cohort's
    # cells were common rather than independent. It is, and the design says so —
    # every cell of a cohort reuses the same treated markets and the same base
    # period, so their treated means move together. Grouping by (cohort, control
    # scope) and square-summing the group's total weight is the algebra of that
    # assumption; `max` within the group takes the most informative cell as the
    # size of the shared error, which makes this an upper bound rather than an
    # estimate.
    #
    # How much of that error is shared by two cells is not a free parameter. A cell
    # differences the same markets against a shared base period, so two cells of a
    # cohort have each the covariance of one noise draw against the variance of
    # two: rho = 1/2. Expressed on the aggregate, the cells' own variances are
    # summed as they are and the cross terms are halved.
    #
    # Measured against a known true SD (explorations/zmrt_calibration.py):
    #   se                 -8.7% to -29.3%, coverage 84-91%
    #   se_shared_arm       -8.4% to +4.3%, coverage 90-96%   (rho = 1/2)
    #   se_shared_arm_upper +1.4% to +22.1%, coverage 94-98%   (rho = 1)
    # On the register the derived figure is 1.17 pp against the market bootstrap's
    # 1.07 pp, which is two independent routes to the same answer. Both are
    # reported and neither is used by `verdict()`: switching the rule's pricing is
    # a pre-registration decision, not a code improvement. Pricing the pre-trend
    # gate this way takes its false-failure rate from 10-15.7% to 0-4%.
    var_shared = var_shared_upper = 0.0
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r.get("g"), r.get("control_scope")), []).append(r)
    for group in groups.values():
        pairs = [(r["n_treated"] / wsum, r["se"] or 0.0) for r in group]
        for i, (wi, si) in enumerate(pairs):
            var_shared += wi * wi * si * si
            var_shared_upper += wi * wi * si * si
            for j, (wj, sj) in enumerate(pairs):
                if i == j:
                    continue
                var_shared += 0.5 * wi * wj * si * sj
                var_shared_upper += wi * wj * si * sj
    se = math.sqrt(var) if var > 0 else None
    se_between = math.sqrt(var_between) if var_between > 0 else None
    se_shared = math.sqrt(var_shared) if var_shared > 0 else None
    se_shared_upper = math.sqrt(var_shared_upper) if var_shared_upper > 0 else None
    return {
        "att": est,
        "se": se,
        "se2_treated": var_treated,
        "se2_control": var_control,
        "se_between_cells": se_between,
        "t_between_cells": est / se_between if se_between else None,
        "se_shared_arm": se_shared,
        "t_shared_arm": est / se_shared if se_shared else None,
        "se_shared_arm_upper": se_shared_upper,
        "t_shared_arm_upper": est / se_shared_upper if se_shared_upper else None,
        "t_stat": est / se if se and se > 0 else None,
        "cells": len(rows),
        "weight": wsum,
    }


def _gt_influence(
    cells: list[dict],
    cluster_of=None,
    treated_dy: list[list[float]] | None = None,
    control_dy: list[list[float]] | None = None,
) -> tuple[float, float | None, dict[str, float]]:
    """Aggregate ATT and its cluster-robust SE by linearisation.

    The aggregate is a weighted mean of cell means, and a market appears in every
    cell of its cohort, so the cells cannot be treated as independent. Summing
    each market's influence over the cells it enters, then over its cluster, gives
    the CR1 variance of the estimator itself — overlapping arms included, which is
    the thing the ad-hoc aggregations have to approximate.

    `treated_dy` / `control_dy` override the observed changes, which is how the
    wild bootstrap resamples them without rebuilding the cells.
    """
    if not cells:
        return 0.0, None, {}
    key = cluster_of or ccaa_of
    wsum = sum(c["n_treated"] for c in cells)
    att = 0.0
    psi: dict[str, float] = defaultdict(float)
    for index, c in enumerate(cells):
        t_dy = treated_dy[index] if treated_dy is not None else c["dy_treated"]
        c_dy = control_dy[index] if control_dy is not None else c["dy_control"]
        if not t_dy or not c_dy:
            continue
        weight = c["n_treated"] / wsum
        mt = _mean(t_dy)
        mc = _mean(c_dy)
        # The estimate is recomputed from whatever changes are in hand, not read
        # off the cell: the bootstrap resamples them, and reading `c["att"]` would
        # hold the resampled estimate fixed while its SE moved.
        att += weight * (mt - mc)
        for u, dy in zip(c["treated_units"], t_dy, strict=True):
            psi[u] += weight * (dy - mt) / len(t_dy)
        for u, dy in zip(c["control_units"], c_dy, strict=True):
            psi[u] -= weight * (dy - mc) / len(c_dy)
    by_cluster: dict[str, float] = defaultdict(float)
    for u, v in psi.items():
        by_cluster[key(u)] += v
    g_count = len(by_cluster)
    if g_count < 2:
        return att, None, dict(by_cluster)
    var = (g_count / (g_count - 1)) * sum(v * v for v in by_cluster.values())
    # A within-cluster estimator has no between-cluster variance: if every cell
    # compares markets inside one cluster, that cluster's influence sums to zero
    # for each drawn sample and the variance is identically 0, not merely small.
    # The tolerance separates that exact zero from rounding dust.
    if var <= 1e-20:
        return att, None, dict(by_cluster)
    return att, math.sqrt(var), dict(by_cluster)


def wild_cluster_gt(
    obs: list[tuple[str, int, float]],
    treated: dict[str, int],
    reps: int = WILD_REPS,
    min_treated: int = 5,
    min_controls: int = 10,
    prefer_same_ccaa: bool = True,
    pre_periods: int = 4,
    seed: int = SEED,
    cluster_of=None,
    cells: list[dict] | None = None,
) -> dict:
    """Wild cluster bootstrap-t for the group-time aggregate.

    The block bootstrap needs ten clusters and refuses below that, which is the
    wrong answer for a national run with a handful of designating CCAAs: it
    declines to price anything exactly when precision matters most. The wild
    bootstrap does not resample clusters, it flips the sign of every residual in a
    cluster (Rademacher weights) and recomputes the estimate and its
    cluster-robust SE, so six clusters are enough for it to have something to say.

    The null imposed is ATT = 0: the treated arm is shifted by minus the estimate,
    residuals are taken within arm, and both arms get the same draw so the null
    survives resampling. Reported: the estimate, its linearised CR1 SE, the
    percentile-t interval, and the bootstrap p-value against zero.
    """
    if cells is None:
        res = att_gt(
            obs,
            treated,
            min_treated=min_treated,
            min_controls=min_controls,
            prefer_same_ccaa=prefer_same_ccaa,
            pre_periods=pre_periods,
            boot_reps=0,
            keep_dy=True,
        )
        cells = res.get("cells") or []
    if not cells:
        return {"error": "no estimable group-time cells"}
    att, se, by_cluster = _gt_influence(cells, cluster_of)
    clusters = len(by_cluster)
    if not se:
        local = sorted(
            {c["control_scope"] for c in cells if c["control_scope"].startswith("ccaa:")}
        )
        if len(local) == len({c["control_scope"] for c in cells}):
            return {
                "att": att,
                "se_cr1": None,
                "clusters": clusters,
                "degenerate": "within-cluster",
                "note": (
                    "every cell compares markets inside one CCAA, so the estimator "
                    "has no between-cluster variation and a cluster-robust SE at that "
                    "level is identically zero — not small, zero. Price within-cell "
                    "variation instead (`se`, or the rho = 1/2 aggregate), or resample "
                    "markets. The wild bootstrap only has content for cells that "
                    "borrow the national control pool."
                ),
            }
        return {
            "att": att,
            "se_cr1": None,
            "clusters": clusters,
            "note": f"{clusters} clusters: a cluster-robust SE needs at least 2",
        }
    t_obs = att / se
    # Residuals with the null imposed: the treated arm shifted to the control mean
    # has the same within-arm deviations as the observed arm, so the residuals are
    # the deviations from each arm's own mean.
    resid_t = [[dy - _mean(c["dy_treated"]) for dy in c["dy_treated"]] for c in cells]
    resid_c = [[dy - _mean(c["dy_control"]) for dy in c["dy_control"]] for c in cells]
    key = cluster_of or ccaa_of
    unit_cluster = {}
    for c in cells:
        for u in c["treated_units"]:
            unit_cluster[u] = key(u)
        for u in c["control_units"]:
            unit_cluster[u] = key(u)
    ids = sorted(by_cluster)
    rng = random.Random(seed)
    t_star: list[float] = []
    for _ in range(reps):
        flips = {g: (1.0 if rng.random() < 0.5 else -1.0) for g in ids}
        t_dy = [
            [flips[unit_cluster[u]] * r for u, r in zip(c["treated_units"], rt, strict=True)]
            for c, rt in zip(cells, resid_t, strict=True)
        ]
        c_dy = [
            [flips[unit_cluster[u]] * r for u, r in zip(c["control_units"], rc, strict=True)]
            for c, rc in zip(cells, resid_c, strict=True)
        ]
        att_s, se_s, _ = _gt_influence(cells, cluster_of, t_dy, c_dy)
        if not se_s:
            continue
        t_star.append(att_s / se_s)
    if len(t_star) < 20:
        return {
            "att": att,
            "se_cr1": se,
            "clusters": clusters,
            "note": f"only {len(t_star)} usable draws",
        }
    t_star.sort()
    extreme = sum(1 for t in t_star if abs(t) >= abs(t_obs))
    q_lo = t_star[int(0.025 * len(t_star))]
    q_hi = t_star[int(0.975 * len(t_star))]
    return {
        "att": att,
        "se_cr1": round(se, 6),
        "t_cr1": round(t_obs, 2),
        "clusters": clusters,
        "reps": len(t_star),
        "p_wild": round((extreme + 1) / (len(t_star) + 1), 4),
        "ci_wild": [round(att - q_hi * se, 6), round(att - q_lo * se, 6)],
        "note": (
            "wild cluster bootstrap-t imposed at ATT = 0, Rademacher weights by "
            "cluster; se_cr1 linearises the aggregate so a market entering several "
            "cells is not counted as independent draws"
        ),
    }


def _overall_rows(
    units: list[str],
    cohorts: list[int],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    min_treated: int,
    min_controls: int,
    prefer_same_ccaa: bool,
    base_lag: int = 1,
) -> list[dict]:
    """Post-period cells for a (possibly resampled) unit set."""
    rows: list[dict] = []
    for g, _ccaa, group in _cohort_groups(units, treated, cohorts):
        b = g - base_lag
        if b not in years:
            continue
        for t in [y for y in years if y >= g]:
            cell = _cell(units, group, t, b, ymap, treated, min_controls, prefer_same_ccaa)
            if cell is None or cell["n_treated_distinct"] < min_treated:
                continue
            # `_cell` knows its group's regions but not its cohort year, and the
            # bootstrap needs both to tell which (year, CCAA) cell a resample
            # kept.
            rows.append({**cell, "g": g})
    return rows


def _overall_att(
    units: list[str],
    cohorts: list[int],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    min_treated: int,
    min_controls: int,
    prefer_same_ccaa: bool,
    base_lag: int = 1,
) -> float | None:
    """Post-period cohort-weighted ATT over a (possibly resampled) unit set."""
    rows = _overall_rows(
        units,
        cohorts,
        years,
        ymap,
        treated,
        min_treated,
        min_controls,
        prefer_same_ccaa,
        base_lag,
    )
    if not rows:
        return None
    return _weighted(rows)["att"]


def _cohort_key(row: dict) -> tuple[int, tuple[str, ...]]:
    return (row["g"], tuple(row.get("group_ccaas") or []))


def _target_weight_covered(target: dict, rows: list[dict]) -> float | None:
    """Share of the full sample's cell weight a resample still carries.

    A cluster resample that loses the markets of one (year, CCAA) cohort leaves
    cells for the other cohorts, and `_weighted` renormalises over what is
    present. That is the right estimator for the resample, but the statistic it
    prices is then not quite the reported one: the missing cohort's effect stops
    being averaged in. This is the size of that gap, as a share of the weight
    the point estimate spends, so a bootstrap SE can be read knowing how much of
    it is sampling noise and how much is a different estimand.
    """
    total = sum(target.values())
    if not total:
        return None
    # Presence, not multiplicity: a cohort drawn twice carries double weight in
    # the replicate, which is what a cluster bootstrap is for, but it does not
    # make the missing cohort any less missing. So each cohort counts once.
    present = {_cohort_key(r) for r in rows}
    covered = sum(w for k, w in target.items() if k in present)
    return covered / total


def _overall_placebo(
    units: list[str],
    cohorts: list[int],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    min_treated: int,
    min_controls: int,
    prefer_same_ccaa: bool,
    pre_periods: int,
    base_lag: int = 1,
) -> float | None:
    """Pre-period placebo aggregate over a (possibly resampled) unit set.

    The pre-trend gate reads this aggregate, so it needs the same treatment as
    the post ATT: if the post estimate is priced with a cluster bootstrap, the
    statistic that decides whether the design is usable must be too. Measured
    over 300 flat synthetic panels, the cell-SE version of this gate fires on
    10% of draws instead of 5% (`explorations/zmrt_calibration.py`).
    """
    rows: list[dict] = []
    for g, _ccaa, group in _cohort_groups(units, treated, cohorts):
        b = g - base_lag
        if b not in years:
            continue
        for t in [y for y in years if b - pre_periods <= y < b]:
            cell = _cell(
                units,
                group,
                b,
                t,
                ymap,
                treated,
                min_controls,
                prefer_same_ccaa,
                horizon=b,
                exclude_group=True,
            )
            if cell is None or cell["n_treated_distinct"] < min_treated:
                continue
            rows.append(cell)
    if not rows:
        return None
    return _weighted(rows)["att"]


def _cohort_ccaas(
    units: list[str], treated: dict[str, int], cohorts: list[int]
) -> dict[int, list[str]]:
    """Which CCAAs each year's treated markets sit in."""
    return {g: sorted({ccaa_of(c) for c in units if treated.get(c) == g}) for g in cohorts}


def _cohort_groups(
    units: list[str], treated: dict[str, int], cohorts: list[int]
) -> list[tuple[int, str, list[str]]]:
    """Cells are (year, CCAA): one cohort per region that designates that year.

    A cohort keyed by year alone is the wrong grain. When two CCAAs designate in
    the same year, the group spans both, `_cell` cannot restrict to one region,
    and every cell of that cohort is silently priced against the national
    control pool — the specification this design rejects on placebo grounds.
    Splitting the cohort by CCAA keeps the within-CCAA comparison available
    whatever the national register turns out to contain. On a one-CCAA sample
    this is byte-identical to the year-keyed version, which the tests pin.
    """
    out: list[tuple[int, str, list[str]]] = []
    for g in cohorts:
        by_ccaa: dict[str, list[str]] = defaultdict(list)
        for c in units:
            if treated.get(c) == g:
                by_ccaa[ccaa_of(c)].append(c)
        for ccaa in sorted(by_ccaa):
            out.append((g, ccaa, by_ccaa[ccaa]))
    return out


def att_gt(
    obs: list[tuple[str, int, float]],
    treated: dict[str, int],
    min_treated: int = 5,
    min_controls: int = 10,
    prefer_same_ccaa: bool = True,
    pre_periods: int = 3,
    boot_reps: int = 200,
    seed: int = SEED,
    keep_dy: bool = False,
    local_of=None,
    local_mode: str = "off",
) -> dict:
    """Group-time ATT with not-yet-treated controls (Callaway–Sant'Anna style).

    For each cohort g and each post year t >= g, the base period is b = g - 1.
    Treated are units with first treated year exactly g; controls are units
    untreated through t (never-treated or treated after t). The cell estimate
    is the difference in mean outcome changes between the two groups, with a
    unit-level heteroskedasticity-robust variance:
        se^2 = var(dy_treated)/n_t + var(dy_control)/n_c

    Unlike TWFE, no cell ever uses an already-treated unit as a control, so
    the forbidden comparisons behind negative weighting cannot enter. Cells
    that fail the minimum-size rule are reported as skipped, not dropped
    silently.

    Pre-period placebo cells (t < g-1, up to `pre_periods` years back) use the
    reverse long difference y(b) - y(t) against controls untreated through b,
    so the pre-trend test is run with the same machinery as the headline
    estimate instead of a separate TWFE event study.

    Inference: cell SEs cover unit-level noise only; the overall ATT also gets
    a CCAA block bootstrap (resampling whole CCAA clusters, boot_reps draws,
    fixed seed) because markets within a CCAA share shocks that unit-level
    variances miss.

    With prefer_same_ccaa, a cell whose treated units all sit in one CCAA uses
    that CCAA's untreated markets as controls when there are enough of them;
    otherwise it falls back to all untreated units. Scope is reported per cell.
    """
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    cohorts = sorted({g for g in treated.values() if g in years})
    cells: list[dict] = []
    placebos: list[dict] = []
    skipped: list[dict] = []
    for g, ccaa, group in _cohort_groups(units, treated, cohorts):
        b = g - 1
        if b not in years:
            skipped.append({"g": g, "ccaa": ccaa, "reason": f"base year {b} absent"})
            continue
        for t in [y for y in years if y >= g]:
            cell = _cell(
                units,
                group,
                t,
                b,
                ymap,
                treated,
                min_controls,
                prefer_same_ccaa,
                keep_dy=keep_dy,
                local_of=local_of,
                local_mode=local_mode,
            )
            if cell is None or cell["n_treated_distinct"] < min_treated:
                skipped.append(
                    {
                        "g": g,
                        "ccaa": ccaa,
                        "t": t,
                        "reason": "treated/control base too small",
                    }
                )
                continue
            cells.append({"g": g, "t": t, "k": t - g, **cell})
        # Pre-period placebos: differential change from t up to the base year.
        for t in [y for y in years if g - pre_periods <= y < b]:
            # Controls must be untreated through the base period here.
            # _cell(units, group, b, t, ...) applies its control rule with
            # horizon b, i.e. controls must be untreated through the base year.
            cell = _cell(
                units,
                group,
                b,
                t,
                ymap,
                treated,
                min_controls,
                prefer_same_ccaa,
                horizon=b,
                exclude_group=True,
            )
            if cell is None or cell["n_treated_distinct"] < min_treated:
                continue
            placebos.append({"g": g, "t": t, "k": t - g, **cell})
    if not cells:
        return {
            "error": "no estimable group-time cells",
            "skipped": skipped,
            "cohort_ccaas": _cohort_ccaas(units, treated, cohorts),
        }

    cohort_ccaas = _cohort_ccaas(units, treated, cohorts)
    # Cells are (year, CCAA), so the within-CCAA rule now only falls back when
    # that region has too few untreated markets to compare against — never
    # because another region designated in the same year. Report the cells that
    # did fall back, since that is a real change in specification.
    fallback = sorted(
        {
            f"{c['g']}|{c['group_ccaas'][0] if c['group_ccaas'] else '?'}"
            for c in cells
            if c["control_scope"] == "all"
        }
    )

    event: dict[str, dict] = {}
    by_k: dict[int, list[dict]] = defaultdict(list)
    for r in cells:
        by_k[r["k"]].append(r)
    for k in sorted(by_k):
        event[str(k)] = _weighted(by_k[k])

    # CCAA block bootstrap of the overall ATT.
    rng = random.Random(seed)
    units_by_ccaa: dict[str, list[str]] = defaultdict(list)
    for c in units:
        units_by_ccaa[ccaa_of(c)].append(c)
    ccaa_ids = sorted(units_by_ccaa)
    treated_ccaas = {ccaa_of(c) for c in units if c in treated}
    draws: list[float] = []
    pre_draws: list[float] = []
    block_note = None
    if len(treated_ccaas) < 2:
        # A cluster bootstrap cannot price treatment variance when every
        # treated market sits in one CCAA (the Catalonia-only smoke test).
        block_note = f"single treated CCAA ({sorted(treated_ccaas)})"
    elif len(ccaa_ids) < MIN_BOOT_CLUSTERS:
        # Below this the resampling distribution is too lumpy to price variance,
        # and the SE collapses as clusters are removed: four province blocks on
        # the register sample returned 0.0039 against the market bootstrap's
        # 0.0107 — precision improving as information is destroyed. Refusing is
        # the honest answer; the caller reports DIRECTIONAL_ONLY instead.
        block_note = (
            f"{len(ccaa_ids)} clusters < {MIN_BOOT_CLUSTERS}: cluster bootstrap "
            "not priced at this level"
        )
    elif boot_reps and len(ccaa_ids) >= MIN_BOOT_CLUSTERS:
        # What the point estimate spends its weight on, so each draw can be
        # asked how much of that target it still carries.
        target = {_cohort_key(r): r["n_treated"] for r in cells}
        cover: list[float] = []
        for _ in range(boot_reps):
            picked = [ccaa_ids[rng.randrange(len(ccaa_ids))] for _ in range(len(ccaa_ids))]
            # Duplicated cluster members stay duplicated in the list, which is
            # how the bootstrap weights repeats; ids are unchanged for lookups.
            resampled = [u for cc in picked for u in units_by_ccaa[cc]]
            rows = _overall_rows(
                resampled,
                cohorts,
                years,
                ymap,
                treated,
                min_treated,
                min_controls,
                prefer_same_ccaa,
            )
            est = _weighted(rows)["att"] if rows else None
            if est is not None:
                draws.append(est)
                share = _target_weight_covered(target, rows)
                if share is not None:
                    cover.append(share)
            pre_est = _overall_placebo(
                resampled,
                cohorts,
                years,
                ymap,
                treated,
                min_treated,
                min_controls,
                prefer_same_ccaa,
                pre_periods,
            )
            if pre_est is not None:
                pre_draws.append(pre_est)
    overall = _weighted(cells)
    if block_note:
        overall["block_note"] = block_note
    if len(pre_draws) >= 20:
        m_pre = sum(pre_draws) / len(pre_draws)
        pre_se = math.sqrt(sum((d - m_pre) ** 2 for d in pre_draws) / (len(pre_draws) - 1))
        pre_att = _weighted(placebos)["att"] if placebos else None
        if pre_att is not None and pre_se > 0:
            overall["pretrend_block_se"] = pre_se
            overall["pretrend_block_t"] = pre_att / pre_se
            overall["pretrend_block_reps"] = len(pre_draws)
    if len(draws) >= 20:
        m = sum(draws) / len(draws)
        bse = math.sqrt(sum((d - m) ** 2 for d in draws) / (len(draws) - 1))
        overall["block_se"] = bse
        overall["block_t"] = overall["att"] / bse if bse > 0 else None
        overall["block_reps"] = len(draws)
        # A draw that drops a whole (year, CCAA) cohort renormalises the weights
        # over the cohorts it kept, so it prices a slightly different estimand.
        # Report the gap, and an SE computed only on draws that covered at least
        # 95% of the target weight, so the two can be compared instead of the
        # first being read as if it were pure sampling noise.
        if cover:
            overall["block_weight_min"] = round(min(cover), 3)
            overall["block_weight_mean"] = round(sum(cover) / len(cover), 3)
            overall["block_cohort_drops"] = sum(1 for c in cover if c < 1.0)
            tight = [d for d, c in zip(draws, cover, strict=False) if c >= 0.999]
            if len(tight) >= 20:
                mt = sum(tight) / len(tight)
                se_t = math.sqrt(sum((d - mt) ** 2 for d in tight) / (len(tight) - 1))
                overall["block_se_full_cohort"] = se_t
                overall["block_reps_full_cohort"] = len(tight)
    out = {
        "overall": overall,
        "event_time": event,
        "cells": cells,
        "placebos": placebos,
        "pretrend": _weighted(placebos) if placebos else None,
        "skipped": skipped,
        "cohorts": cohorts,
        "cohort_ccaas": cohort_ccaas,
    }
    if fallback and prefer_same_ccaa:
        out["national_pool_cells"] = fallback
        out["control_scope_note"] = (
            "the region's untreated market pool was below the floor for these "
            "cohort-years, so the cells use the national control pool"
        )
    return out


def wild_p_single(
    d_dm: list[float], y_dm: list[float], clusters: list[str], t_stat: float
) -> float:
    rng = random.Random(SEED)
    groups: dict[str, list[int]] = defaultdict(list)
    for i, g in enumerate(clusters):
        groups[g].append(i)
    g_list = list(groups.values())
    g_count = len(g_list)
    denom = sum(v * v for v in d_dm)
    if denom <= 1e-12:
        return 1.0
    s_g = [sum(d_dm[i] * y_dm[i] for i in idxs) for idxs in g_list]
    dd_g = [sum(d_dm[i] * d_dm[i] for i in idxs) for idxs in g_list]
    c_scale = g_count / (g_count - 1)  # CR1S cluster-count correction
    extreme = 0
    for _ in range(WILD_REPS):
        v = [1.0 if rng.random() < 0.5 else -1.0 for _ in range(g_count)]
        num_star = sum(v[i] * s_g[i] for i in range(g_count))
        b_star = num_star / denom
        meat = sum((v[i] * s_g[i] - b_star * dd_g[i]) ** 2 for i in range(g_count))
        se_star = math.sqrt(c_scale * meat) / denom if meat > 0 else 0.0
        ts = b_star / se_star if se_star > 1e-12 else 0.0
        if abs(ts) >= abs(t_stat):
            extreme += 1
    return (extreme + 1) / (WILD_REPS + 1)


def spec_curve(
    obs: list[tuple[str, int, float]],
    treated: dict[str, int],
    control_scopes: tuple[bool, ...] = (True, False),
    min_controls_grid: tuple[int, ...] = (5, 10, 20),
    min_treated: int = 5,
) -> dict:
    """Specification curve over control scope x minimum control count.

    The review question is not "does one estimate survive" but "does the sign
    survive respecification". Every combination still uses not-yet-treated
    controls only; the grid varies the same-CCAA preference and the minimum
    control-group size (which changes which cells are estimable at all).
    """
    specs: list[dict] = []
    for scope in control_scopes:
        for min_c in min_controls_grid:
            res = att_gt(
                obs,
                treated,
                min_treated=min_treated,
                min_controls=min_c,
                prefer_same_ccaa=scope,
                boot_reps=0,
            )
            ov = res.get("overall") or {}
            if ov.get("att") is None:
                continue
            # Report the scope that the (possibly single) cell actually used.
            scopes = {c["control_scope"] for c in res.get("cells", [])}
            specs.append(
                {
                    "prefer_same_ccaa": scope,
                    "min_controls": min_c,
                    "att": ov["att"],
                    "se": ov.get("se"),
                    "t_stat": ov.get("t_stat"),
                    "cells": ov.get("cells"),
                    "scope_used": sorted(scopes),
                    "pretrend_att": (res.get("pretrend") or {}).get("att"),
                }
            )
    if not specs:
        return {"error": "no estimable specification"}
    atts = [x["att"] for x in specs]
    ordered = sorted(atts)
    mid = len(ordered) // 2
    median = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0
    return {
        "specs": specs,
        "n_specs": len(specs),
        "min_att": min(atts),
        "max_att": max(atts),
        "median_att": median,
        "share_negative": sum(1 for a in atts if a < 0) / len(atts),
    }


def att_by_pregrowth(
    obs: list[tuple[str, int, float]],
    treated: dict[str, int],
    pre_start: int = 2019,
    pre_end: int = 2022,
    min_treated: int = 5,
    min_controls: int = 10,
) -> dict:
    """Mechanism check: does the cap bite harder where rents rose faster?

    Treated units are split at the median pre-period log-rent growth
    (pre_start -> pre_end). Each half's post-period cohort-weighted ATT is
    computed with the same within-CCAA control rule; the difference between
    halves carries an independent-sample SE. A cap that binds on new-contract
    rents should show the stronger effect in the fast-growth half.
    """
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    cohorts = sorted({g for g in treated.values() if g in years})
    growth: dict[str, float] = {}
    for c in treated:
        if (c, pre_start) in ymap and (c, pre_end) in ymap:
            growth[c] = ymap[(c, pre_end)] - ymap[(c, pre_start)]
    if len(growth) < 2 * min_treated:
        return {"error": "too few treated units with pre-period growth"}
    ranked = sorted(growth.items(), key=lambda kv: kv[1])
    mid = len(ranked) // 2
    halves = {"slow": {c for c, _ in ranked[:mid]}, "fast": {c for c, _ in ranked[mid:]}}

    def half_att(members: set[str]) -> dict | None:
        rows: list[dict] = []
        for g, _ccaa, cohort in _cohort_groups(units, treated, cohorts):
            b = g - 1
            if b not in years:
                continue
            group = [c for c in cohort if c in members]
            for t in [y for y in years if y >= g]:
                cell = _cell(units, group, t, b, ymap, treated, min_controls, True)
                if cell is None or cell["n_treated_distinct"] < min_treated:
                    continue
                rows.append(cell)
        return _weighted(rows) if rows else None

    slow = half_att(halves["slow"])
    fast = half_att(halves["fast"])
    if slow is None or fast is None:
        return {"error": "a half has no estimable cell"}
    diff = fast["att"] - slow["att"]
    # Both halves price the same control markets over the same (b, t), so the
    # control mean is identical and cancels: only the two treated arms vary.
    # Adding the whole SEs instead would count the shared arm twice and make
    # the mechanism test look conservative when it is only noisy.
    diff_se = math.sqrt(fast["se2_treated"] + slow["se2_treated"])
    return {
        "slow": {**slow, "threshold": ranked[mid - 1][1]},
        "fast": {**fast, "threshold": ranked[mid][1]},
        "diff_fast_minus_slow": diff,
        "diff_se": diff_se,
        "diff_t": diff / diff_se if diff_se > 0 else None,
        "n_slow": len(halves["slow"]),
        "n_fast": len(halves["fast"]),
    }


def run_outcome(panel: dict[tuple[str, int], float], treated: dict[str, int], label: str) -> dict:
    # Active markets: >= MIN_PRE_OBS annual rent obs in 2019-2023.
    pre_counts: dict[str, int] = defaultdict(int)
    for code, anyo in panel:
        if 2019 <= anyo <= 2023:
            pre_counts[code] += 1
    active = {c for c, n in pre_counts.items() if n >= MIN_PRE_OBS}
    # CCAA x year FE absorb CCAA-level shocks, so controls may come from any
    # CCAA; keep every active market, require a minimal treated base.
    ccaa_treated: dict[str, int] = defaultdict(int)
    for code in active:
        if code in treated:
            ccaa_treated[ccaa_of(code)] += 1
    keep_ccaa = set(ccaa_treated)
    n_treated_active = sum(ccaa_treated.values())
    if n_treated_active < 30:
        return {
            "label": label,
            "error": f"treated base too small: {n_treated_active} active treated",
        }
    obs = [(c, y, v) for (c, y), v in sorted(panel.items()) if c in active]
    if not obs:
        return {"label": label, "error": "no panel after filters"}

    units = [c for c, _, _ in obs]
    times = [f"{ccaa_of(c)}:{y}" for c, y, _ in obs]
    y_raw = [y for _, _, y in obs]
    d_raw = [1.0 if (c in treated and y >= treated[c]) else 0.0 for c, y, _ in obs]

    y_dm = two_way_demean(y_raw, units, times)
    d_dm = two_way_demean(d_raw, units, times)
    x = [[v] for v in d_dm]
    fit = ols.ols_cluster(x, y_dm, units)
    beta, se = fit["beta"][0], fit["se"][0]
    t_stat = beta / se if se > 1e-12 else 0.0
    wild_p = wild_p_single(d_dm, y_dm, units, t_stat) if len(set(units)) >= 10 else None

    # Event study: k = year - first treated year, reference k = -1.
    es_cols: dict[int, list[float]] = {}
    for k in range(-5, 4):
        if k == -1:
            continue
        es_cols[k] = [1.0 if (c in treated and y - treated[c] == k) else 0.0 for c, y, _ in obs]
    es = {}
    for k, col in sorted(es_cols.items()):
        col_dm = two_way_demean(col, units, times)
        if sum(v * v for v in col_dm) < 1e-12:
            es[str(k)] = {"beta": None, "se": None, "t": None, "note": "no variation"}
            continue
        fk = ols.ols_cluster([[v] for v in col_dm], y_dm, units)
        b, s = fk["beta"][0], fk["se"][0]
        es[str(k)] = {
            "beta": round(b, 5),
            "se": round(s, 5),
            "t": round(b / s, 3) if s > 1e-12 else None,
        }

    n_treated = len({c for c in units if c in treated})
    return {
        "label": label,
        "n_obs": len(obs),
        "n_munis": len(set(units)),
        "n_treated_munis": n_treated,
        # Named for what they count: the sample spans many CCAAs, the treated
        # markets sit in a few. A plain `n_ccaa: 1` read as a Catalonia-only
        # sample when the control pool was all-Spain.
        "n_ccaa_treated": len(keep_ccaa),
        "ccaa_treated": sorted(keep_ccaa),
        "n_ccaa_sampled": len({ccaa_of(c) for c in active}),
        "treated_years": sorted(set(treated.values())),
        "did": {
            "beta": round(beta, 5),
            "pct_approx": round((math.exp(beta) - 1.0) * 100.0, 2),
            "se_cr1v": round(se, 5),
            "t_cr1v": round(t_stat, 3),
            "wild_p": round(wild_p, 4) if wild_p is not None else None,
        },
        "event_study": es,
        "n_treated_ccaas": len({ccaa_of(c) for c in active if c in treated}),
        "att_gt": att_gt(obs, treated),
        "att_gt_all_controls": att_gt(obs, treated, prefer_same_ccaa=False),
        "att_by_pregrowth": att_by_pregrowth(obs, treated),
        "spec_curve": spec_curve(obs, treated),
        "seed": SEED,
        "wild_reps": WILD_REPS,
    }


def _register_panel() -> dict:
    """Quarterly Incasòl panel plus the unit sets and timing it needs.

    Split out of `run_register_outcome` so the sensitivity battery prices the
    same sample instead of a re-derived one: two samples chosen by two code
    paths would make every comparison between them suspect.
    """
    path = PROCESSED / "catalonia_rent_control.parquet"
    if not path.exists():
        return {"error": "register not built"}
    rows = pq.read_table(path).to_pylist()
    qidx: dict[str, int] = {}
    for r in rows:
        lab = r["quarter_label"]
        if lab not in qidx:
            qidx[lab] = int(r["quarter_idx"])
    q1_2024, q2_2024, q4_2024 = qidx.get("2024Q1"), qidx.get("2024Q2"), qidx.get("2024Q4")
    if q1_2024 is None or q2_2024 is None or q4_2024 is None:
        return {"error": "2024 quarters absent"}

    panel: dict[tuple[str, int], float] = {}
    wave_of: dict[str, int] = {}
    for r in rows:
        wave_of[r["codi"]] = int(r["wave"])
        v = r["lloguer_eur"]
        if v is None or v <= 0:
            continue
        panel[(r["codi"], int(r["quarter_idx"]))] = math.log(v)

    # Active market: rent observed in the base quarter and in >= 12 of the
    # 20 quarters before it (2019Q1-2023Q4), so a cell cannot rest on a
    # municipality that only reports on and off.
    pre_q = [
        qidx[f"{y}Q{q}"] for y in range(2019, 2024) for q in (1, 2, 3, 4) if f"{y}Q{q}" in qidx
    ]
    pre_counts: dict[str, int] = defaultdict(int)
    for code, qi in panel:
        if qi in pre_q:
            pre_counts[code] += 1
    active = {c for c, n in pre_counts.items() if n >= 12 and (c, q1_2024) in panel}
    if not active:
        return {"error": "no active markets"}

    treated: dict[str, int] = {}
    for code in active:
        wave = wave_of.get(code, 0)
        if wave == 1:
            treated[code] = q2_2024
        elif wave == 2:
            treated[code] = q4_2024
    # Cell composition changes: as wave 2 becomes treated the control pool
    # falls from ~160 to ~46 markets, so a balanced panel over the event window
    # is the honest check that the estimate is not a composition effect.
    window = [f"{y}Q{q}" for y in range(2023, 2027) for q in (1, 2, 3, 4) if f"{y}Q{q}" in qidx]
    window_q = {qidx[lab] for lab in window}
    seen: dict[str, int] = defaultdict(int)
    for code, qi in panel:
        if qi in window_q:
            seen[code] += 1
    balanced = {c for c, n in seen.items() if n == len(window_q) and c in active}
    # Comarca lookup, published for the spillover sensitivity.
    comarca_map = {r["codi"]: r["comarca"] for r in rows if r.get("comarca")}
    COMARCA_OF.update(comarca_map)
    return {
        "panel": panel,
        "treated": treated,
        "active": active,
        "balanced": balanced,
        "window": window,
        "pre_q": pre_q,
        "qlabel": {v: k for k, v in qidx.items()},
        # Needed for the within-comarca sensitivity: the spillover threat is that
        # a cap in one market moves rents in the markets beside it.
        "comarca": comarca_map,
    }


def _register_obs(pack: dict, units_keep: set[str]) -> list[tuple[str, int, float]]:
    """Observations for one unit set, on the quarterly index grid."""
    lo = pack["pre_q"][0]
    return [
        (c, qi, v) for (c, qi), v in sorted(pack["panel"].items()) if c in units_keep and qi >= lo
    ]


def _att_and_placebo(
    units: list[str],
    cohorts: list[int],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    base_lag: int = 1,
    min_treated: int = 5,
    min_controls: int = 10,
    prefer_same_ccaa: bool = True,
    pre_periods: int = 4,
    boot_reps: int = 0,
    seed: int = SEED,
    local_of=None,
    local_mode: str = "off",
) -> dict:
    """Post ATT and pre-period placebo aggregate for one base period.

    `base_lag` = 1 is the pre-registered design (base period g-1). Larger lags
    move the base away from the designation and are the anticipation check: if
    landlords filed or renewed early in the quarter before a wave, the base
    period is inflated and the ATT is biased away from zero, so the estimate
    should shrink towards zero as the base moves back.

    With `boot_reps`, whole markets are resampled and both aggregates are
    recomputed, so the reported `t_boot` / `placebo_t_boot` do not rest on the
    independence assumption the cell SEs make.
    """

    def _build(subset: list[str]) -> tuple[list[dict], list[dict]]:
        post: list[dict] = []
        pre: list[dict] = []
        for g, _ccaa, group in _cohort_groups(subset, treated, cohorts):
            b = g - base_lag
            if b not in years:
                continue
            for t in [y for y in years if y >= g]:
                cell = _cell(
                    subset,
                    group,
                    t,
                    b,
                    ymap,
                    treated,
                    min_controls,
                    prefer_same_ccaa,
                    local_of=local_of,
                    local_mode=local_mode,
                )
                if cell is None or cell["n_treated_distinct"] < min_treated:
                    continue
                post.append({**cell, "g": g, "t": t, "k": t - g})
            for t in [y for y in years if b - pre_periods <= y < b]:
                cell = _cell(
                    subset,
                    group,
                    b,
                    t,
                    ymap,
                    treated,
                    min_controls,
                    prefer_same_ccaa,
                    horizon=b,
                    exclude_group=True,
                )
                if cell is None or cell["n_treated_distinct"] < min_treated:
                    continue
                pre.append({**cell, "g": g, "t": t, "k": t - g})
        return post, pre

    rows, placebo = _build(units)
    out: dict = {"base_lag": base_lag}
    if not rows:
        out["error"] = "no estimable cells at this base period"
        out["placebo"] = _weighted(placebo) if placebo else None
        return out
    overall = _weighted(rows)
    out.update(
        {
            "att": round(overall["att"], 6),
            "pct": round(100 * (math.exp(overall["att"]) - 1), 2),
            "se": round(overall["se"], 6) if overall["se"] else None,
            "t": round(overall["t_stat"], 2) if overall["t_stat"] else None,
            "n_treated": sum(r["n_treated"] for r in rows),
            "cells": len(rows),
            "scopes": sorted({r["control_scope"] for r in rows}),
            "min_controls": min(r.get("n_controls_distinct", r["n_controls"]) for r in rows),
            "placebo": _weighted(placebo) if placebo else None,
        }
    )
    if boot_reps:
        # The cell-level SEs treat the six-odd post cells as independent draws,
        # which they are not: one cohort reuses its own markets and base period,
        # and every cell reuses the control pool. Resampling whole markets puts
        # a price on both aggregates (post and placebo) from the data instead.
        rng = random.Random(seed)
        post_draws: list[float] = []
        pre_draws: list[float] = []
        for _ in range(boot_reps):
            picked = [units[rng.randrange(len(units))] for _ in units]
            post_rows, pre_rows = _build(picked)
            if post_rows:
                post_draws.append(_weighted(post_rows)["att"])
            if pre_rows:
                pre_draws.append(_weighted(pre_rows)["att"])
        for label, draws in (("se_boot", post_draws), ("placebo_se_boot", pre_draws)):
            if len(draws) < 20:
                out[label] = None
                continue
            m = sum(draws) / len(draws)
            out[label] = round(math.sqrt(sum((d - m) ** 2 for d in draws) / (len(draws) - 1)), 6)
        if out.get("se_boot"):
            out["t_boot"] = round(overall["att"] / out["se_boot"], 2)
        pre_point = (out.get("placebo") or {}).get("att")
        if out.get("placebo_se_boot") and pre_point is not None:
            out["placebo_t_boot"] = round(pre_point / out["placebo_se_boot"], 2)
        out["boot_reps"] = len(post_draws)
    return out


def _cluster_boot(
    units: list[str],
    cohorts: list[int],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    cluster_of,
    reps: int = 200,
    min_treated: int = 5,
    min_controls: int = 10,
    prefer_same_ccaa: bool = True,
    seed: int = SEED,
) -> dict:
    """Block bootstrap of the overall ATT over whatever `cluster_of` defines.

    The reported cell SEs cover unit-level noise only. Market-level blocks
    reprice the same variation the cells already use; provincial blocks also
    carry the shared shock of markets in one province. Fewer than two clusters
    means no resampling, which is reported rather than silently substituted by
    the unit-level SE.
    """
    groups: dict[str, list[str]] = defaultdict(list)
    for u in units:
        groups[cluster_of(u)].append(u)
    ids = sorted(groups)
    if len(ids) < MIN_BOOT_CLUSTERS:
        return {
            "clusters": len(ids),
            "note": f"{len(ids)} clusters < {MIN_BOOT_CLUSTERS}: not priced",
        }
    rng = random.Random(seed)
    draws: list[float] = []
    for _ in range(reps):
        picked = [ids[rng.randrange(len(ids))] for _ in ids]
        resampled = [u for c in picked for u in groups[c]]
        est = _overall_att(
            resampled,
            cohorts,
            years,
            ymap,
            treated,
            min_treated,
            min_controls,
            prefer_same_ccaa,
        )
        if est is not None:
            draws.append(est)
    if len(draws) < 20:
        return {"clusters": len(ids), "note": f"only {len(draws)} usable draws"}
    m = sum(draws) / len(draws)
    se = math.sqrt(sum((d - m) ** 2 for d in draws) / (len(draws) - 1))
    point = _overall_att(
        units, cohorts, years, ymap, treated, min_treated, min_controls, prefer_same_ccaa
    )
    return {
        "clusters": len(ids),
        "reps": len(draws),
        "se": round(se, 6),
        "att": round(point, 6) if point is not None else None,
        "t": round(point / se, 2) if point is not None and se > 1e-12 else None,
    }


def _matched_att(
    units: list[str],
    cohorts: list[int],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    base_lag: int = 1,
    band: float = 0.20,
    pre_span: int = 8,
    min_treated: int = 5,
    min_controls: int = 10,
    pre_periods: int = 4,
) -> dict:
    """ATT with controls matched on pre-period growth (coarsened exact).

    Designated municipalities are high-price and high-growth, so an unmatched
    control group prices treatment against a slower-moving counterfactual. Each
    cohort keeps only untreated markets whose log-rent growth over the two
    years before the base period sits within `band` log points of the cohort
    median. This is the specification-curve axis that can actually bind, and it
    carries its own pre-period placebos: this is the one specification introduced
    to fix selection on pre-growth, so it is the one that most needs the design's
    own kill criterion applied to it.
    """

    def _cell_matched(
        group: list[str], centre: float, t: int, b: int, pre_base: int, p: int, horizon: int
    ) -> dict | None:
        """Matched 2x2 cell; `t`/`b` swap for placebos, `pre_base` never does.

        The matching covariate is growth from `p` to `pre_base`, which is the
        cohort's own base period. Deriving it from the `t`/`b` arguments would
        silently match placebo cells on the reverse difference and empty the
        control group — the bug this parameter exists to prevent.
        """
        treat_dy = [ymap[(c, t)] - ymap[(c, b)] for c in group if (c, t) in ymap and (c, b) in ymap]
        ctrl: list[float] = []
        for c in units:
            if c in group or (treated.get(c) is not None and treated[c] <= horizon):
                continue
            if (c, t) not in ymap or (c, b) not in ymap or (c, p) not in ymap:
                continue
            if (c, pre_base) not in ymap:
                continue
            if abs((ymap[(c, pre_base)] - ymap[(c, p)]) - centre) <= band:
                ctrl.append(ymap[(c, t)] - ymap[(c, b)])
        if len(treat_dy) < min_treated or len(ctrl) < min_controls:
            return None
        mt, mc = _mean(treat_dy), _mean(ctrl)
        vt, vc = _var(treat_dy), _var(ctrl)
        se2 = (vt or 0.0) / len(treat_dy) + (vc or 0.0) / len(ctrl)
        return {
            "t": t,
            "att": mt - mc,
            "se": math.sqrt(se2) if se2 > 0 else None,
            "n_treated": len(treat_dy),
            "n_controls": len(ctrl),
        }

    rows: list[dict] = []
    placebos: list[dict] = []
    for g, _ccaa, group in _cohort_groups(units, treated, cohorts):
        b = g - base_lag
        p = b - pre_span
        if b not in years or p not in years:
            continue
        g_pre = [ymap[(c, b)] - ymap[(c, p)] for c in group if (c, b) in ymap and (c, p) in ymap]
        if len(g_pre) < min_treated:
            continue
        g_pre.sort()
        mid = len(g_pre) // 2
        centre = g_pre[mid] if len(g_pre) % 2 else 0.5 * (g_pre[mid - 1] + g_pre[mid])
        for t in [y for y in years if y >= g]:
            cell = _cell_matched(group, centre, t, b, b, p, horizon=t)
            if cell is None:
                continue
            rows.append({**cell, "g": g, "k": t - g, "centre": centre})
        for t in [y for y in years if b - pre_periods <= y < b]:
            cell = _cell_matched(group, centre, b, t, b, p, horizon=b)
            if cell is None:
                continue
            placebos.append({**cell, "g": g, "k": t - g, "centre": centre})
    if not rows:
        return {"band": band, "error": "no estimable matched cells"}
    overall = _weighted(rows)
    out: dict = {
        "band": band,
        "att": round(overall["att"], 6),
        "pct": round(100 * (math.exp(overall["att"]) - 1), 2),
        "se": round(overall["se"], 6) if overall["se"] else None,
        "t": round(overall["t_stat"], 2) if overall["t_stat"] else None,
        "cells": len(rows),
        "mean_controls": round(sum(r["n_controls"] for r in rows) / len(rows), 1),
        # The thinnest cell, not the average: a specification whose worst cell has
        # ten controls is not comparable to one whose worst has 150.
        "min_controls": min(r.get("n_controls_distinct", r["n_controls"]) for r in rows),
        "placebo": None,
    }
    if placebos:
        pre = _weighted(placebos)
        out["placebo"] = {
            "att": round(pre["att"], 6),
            "pct": round(100 * (math.exp(pre["att"]) - 1), 2),
            "se": round(pre["se"], 6) if pre["se"] else None,
            "t": round(pre["t_stat"], 2) if pre["t_stat"] else None,
            "cells": pre["cells"],
        }
    return out


def _bin_cells(
    group: list[str],
    units: list[str],
    treated: dict[str, int],
    ymap: dict[tuple[str, int], float],
    growth: dict[str, float],
    bin_fn,
    t: int,
    b: int,
    min_controls: int,
    per_bin_floor: int,
    horizon: int,
) -> tuple[list[dict], int]:
    """Per-bin 2x2 comparisons for one cohort window.

    Returns the estimable bins and the number of treated markets whose own bin
    held too few controls to price them. Treated markets are compared only with
    controls that share their bin, which is what makes this exact matching inside
    a coarse stratum rather than a distance caliper.
    """
    by_bin: dict[int, list[str]] = defaultdict(list)
    for c in units:
        if c in group or (treated.get(c) is not None and treated[c] <= horizon):
            continue
        if c not in growth or (c, t) not in ymap or (c, b) not in ymap:
            continue
        by_bin[bin_fn(growth[c])].append(c)
    if sum(len(v) for v in by_bin.values()) < min_controls:
        return [], 0

    want: dict[int, list[str]] = defaultdict(list)
    for c in group:
        if c in growth and (c, t) in ymap and (c, b) in ymap:
            want[bin_fn(growth[c])].append(c)

    rows: list[dict] = []
    dropped = 0
    for key, members in sorted(want.items()):
        ctrl = by_bin.get(key) or []
        if len(ctrl) < per_bin_floor:
            dropped += len(members)
            continue
        treat_dy = [ymap[(c, t)] - ymap[(c, b)] for c in members]
        ctrl_dy = [ymap[(c, t)] - ymap[(c, b)] for c in ctrl]
        vt, vc = _var(treat_dy), _var(ctrl_dy)
        se2 = (vt or 0.0) / len(treat_dy) + (vc or 0.0) / len(ctrl_dy)
        rows.append(
            {
                "t": t,
                "bin": key,
                "att": _mean(treat_dy) - _mean(ctrl_dy),
                "se": math.sqrt(se2) if se2 > 0 else None,
                "se2_treated": (vt or 0.0) / len(treat_dy),
                "se2_control": (vc or 0.0) / len(ctrl_dy),
                "n_treated": len(treat_dy),
                "n_controls": len(ctrl_dy),
            }
        )
    return rows, dropped


def _matched_att_marketwise(
    units: list[str],
    cohorts: list[int],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    band: float = 0.20,
    pre_span: int = 8,
    min_treated: int = 5,
    min_controls: int = 10,
    per_bin_floor: int = 3,
    pre_periods: int = 4,
    base_lag: int = 1,
) -> dict:
    """Coarsened exact matching market by market, not at the cohort median.

    `_matched_att` gives every control one band around the *cohort median*
    pre-growth, so a market whose own growth sits at the edge of the cohort
    distribution is priced against a counterfactual from the middle of it. Here
    the two-year pre-growth is cut into bins of width `band` and a treated market
    is compared only with controls in its own bin — the coarsening that
    "coarsened exact matching" names. Treated markets whose bin holds fewer than
    `per_bin_floor` controls are dropped and counted, because dropping them is
    the price of the comparison rather than something to hide.

    Bins are rows of the aggregate, weighted by the treated markets they hold, so
    a bin that holds one market cannot outvote a bin that holds forty.
    """

    def _bin(x: float) -> int:
        return int(math.floor(x / band))

    rows: list[dict] = []
    placebos: list[dict] = []
    dropped = 0
    for g, _ccaa, group in _cohort_groups(units, treated, cohorts):
        b = g - base_lag
        p = b - pre_span
        if b not in years or p not in years:
            continue
        growth = {
            c: ymap[(c, b)] - ymap[(c, p)] for c in units if (c, b) in ymap and (c, p) in ymap
        }
        for t in [y for y in years if y >= g]:
            kept, n_drop = _bin_cells(
                group,
                units,
                treated,
                ymap,
                growth,
                _bin,
                t,
                b,
                min_controls,
                per_bin_floor,
                horizon=t,
            )
            dropped += n_drop
            rows.extend({**r, "g": g, "k": t - g} for r in kept)
        for t in [y for y in years if b - pre_periods <= y < b]:
            kept, _ = _bin_cells(
                group,
                units,
                treated,
                ymap,
                growth,
                _bin,
                b,
                t,
                min_controls,
                per_bin_floor,
                horizon=b,
            )
            placebos.extend({**r, "g": g, "k": t - g} for r in kept)
    if not rows:
        return {"band": band, "mode": "market", "error": "no estimable matched cells"}
    overall = _weighted(rows)
    out: dict = {
        "band": band,
        "mode": "market",
        "att": round(overall["att"], 6),
        "pct": round(100 * (math.exp(overall["att"]) - 1), 2),
        "se": round(overall["se"], 6) if overall["se"] else None,
        "t": round(overall["t_stat"], 2) if overall["t_stat"] else None,
        "cells": len(rows),
        "bins": len({(r["g"], r["k"], r["bin"]) for r in rows}),
        "mean_controls": round(sum(r["n_controls"] for r in rows) / len(rows), 1),
        "min_controls": min(r["n_controls"] for r in rows),
        # The markets the matching could not place, per cell on average. A
        # market-wise caliper that silently drops the high-growth tail would look
        # like a clean specification while measuring a different sample.
        "treated_dropped": dropped,
        "placebo": None,
    }
    if placebos:
        pre = _weighted(placebos)
        out["placebo"] = {
            "att": round(pre["att"], 6),
            "pct": round(100 * (math.exp(pre["att"]) - 1), 2),
            "se": round(pre["se"], 6) if pre["se"] else None,
            "t": round(pre["t_stat"], 2) if pre["t_stat"] else None,
            "cells": pre["cells"],
        }
    return out


def _spillover_att(
    units: list[str],
    years: list[int],
    ymap: dict[tuple[str, int], float],
    treated: dict[str, int],
    mode: str,
) -> dict:
    """The aggregate ATT with controls drawn from a comarca-defined pool.

    `baseline` is the within-CCAA rule the headline uses; `same` restricts to the
    treated markets' own comarcas and `outside` excludes them. If displaced demand
    inflates neighbouring rents, `same` is the contaminated comparison and should
    come out smaller in magnitude than both.
    """
    kwargs = {}
    if mode != "baseline":
        kwargs = {"local_of": comarca_of, "local_mode": mode}
    res = _att_and_placebo(
        units,
        sorted({g for g in treated.values() if g in years}),
        years,
        ymap,
        treated,
        base_lag=1,
        boot_reps=0,
        **kwargs,
    )
    return {
        "att": res.get("att"),
        "pct": res.get("pct"),
        "se": res.get("se"),
        "t": res.get("t"),
        "cells": res.get("cells"),
        "scopes": res.get("scopes"),
        "min_controls": res.get("min_controls"),
    }


def register_sensitivity(pack: dict) -> dict:
    """The review brief's unchecked attack surfaces, executed on one sample.

    `docs/review_brief_zmrt.md` asks the reviewer three things the artifact did
    not answer: whether the base period is defensible, whether CCAA is the
    right resampling level, and whether a specification axis that actually
    varies changes the answer. They are answered here on the same active-market
    panel the headline figure uses.
    """
    if "error" in pack:
        return {"error": pack["error"]}
    panel, treated = pack["panel"], pack["treated"]
    ymap = dict(panel)
    years = sorted({qi for _, qi in panel})
    cohorts = sorted({g for g in treated.values() if g in years})
    qlabel = pack["qlabel"]

    boot_reps = 200

    def _battery(units_keep: set[str]) -> dict:
        units = sorted(units_keep)
        return {
            "n_units": len(units),
            "n_treated": sum(1 for c in units if c in treated),
            "base_period": {
                str(lag): _att_and_placebo(
                    units, cohorts, years, ymap, treated, base_lag=lag, boot_reps=boot_reps
                )
                for lag in (1, 2, 3, 4)
            },
            "cluster": {
                "market": _cluster_boot(units, cohorts, years, ymap, treated, lambda c: c),
                "provincia": _cluster_boot(units, cohorts, years, ymap, treated, lambda c: c[:2]),
                "ccaa": _cluster_boot(units, cohorts, years, ymap, treated, ccaa_of),
            },
            "matching": {
                str(band): _matched_att(units, cohorts, years, ymap, treated, band=band)
                for band in (0.10, 0.20, 0.40)
            },
            # The same coarsening applied market by market rather than at the
            # cohort median, which is what the brief asked for: a market at the
            # edge of its cohort's pre-growth distribution is compared with
            # controls in its own stratum instead of the cohort's middle.
            "matching_marketwise": {
                str(band): _matched_att_marketwise(units, cohorts, years, ymap, treated, band=band)
                for band in (0.10, 0.20, 0.40)
            },
            # Spillover: the threat is that non-ZMRT markets beside a capped one
            # absorb its demand, so a next-door control is contaminated and the
            # ATT shrinks towards zero. "same" uses only those neighbours (so the
            # threat, if real, pushes the estimate down) and "outside" uses only
            # markets in other comarcas (clean controls). The pair brackets it.
            "spillover": {
                mode: _spillover_att(units, years, ymap, treated, mode)
                for mode in ("baseline", "same", "outside")
            },
        }

    return {
        "full": _battery(pack["active"]),
        "balanced": _battery(pack["balanced"]),
        "cohorts": [qlabel.get(g, str(g)) for g in cohorts],
        "note": (
            "base_period moves the base quarter back from g-1 (pre-registered) to "
            "g-4; matching is coarsened exact on two-year pre-growth; cluster levels "
            "are market, province (first two digits of the municipality code) and "
            "CCAA. A single-CCAA sample cannot resample CCAA, which is reported "
            "rather than replaced by the unit-level SE."
        ),
    }


def estimate_persistence() -> dict:
    """How persistent is a register market's rent, really?

    The calibration has to make the transitory component of its synthetic rents
    persistent, because the register's are, and until now that parameter was a
    guess (AR(1) at 0.8). This estimates it from the data the register check
    already uses: log rents, two-way within transformed (market and quarter), so
    what is left is the transitory component the covariance argument is about.

    The window stops at the last pre-treatment quarter. Including treated quarters
    would fold the cap into the residual and report the persistence of a series
    the estimator is trying to explain, which is the wrong object.

    Two-way demeaning is by alternating market and quarter means rather than a
    dummy-variable regression: the panel is unbalanced, and three passes are
    enough for the residual to be orthogonal to both (the transformation is a
    projection).
    """
    path = PROCESSED / "catalonia_rent_control.parquet"
    if not path.exists():
        return {"error": "register not built"}
    rows = pq.read_table(path).to_pylist()
    qidx: dict[str, int] = {}
    for r in rows:
        qidx.setdefault(r["quarter_label"], int(r["quarter_idx"]))
    pre = {qidx[f"{y}Q{q}"] for y in range(2019, 2024) for q in (1, 2, 3, 4) if f"{y}Q{q}" in qidx}
    base = qidx.get("2024Q1")
    if base is not None:
        pre.add(base)

    y: dict[tuple[str, int], float] = {}
    for r in rows:
        v = r["lloguer_eur"]
        qi = int(r["quarter_idx"])
        if v is None or v <= 0 or qi not in pre:
            continue
        y[(r["codi"], qi)] = math.log(v)
    if not y:
        return {"error": "no pre-treatment observations"}

    markets = sorted({c for c, _ in y})
    quarters = sorted({t for _, t in y})
    resid = dict(y)
    for _ in range(3):
        by_market: dict[str, list[float]] = defaultdict(list)
        for (c, _t), v in resid.items():
            by_market[c].append(v)
        mean_m = {c: sum(v) / len(v) for c, v in by_market.items()}
        resid = {(c, t): v - mean_m[c] for (c, t), v in resid.items()}
        by_quarter: dict[int, list[float]] = defaultdict(list)
        for (_c, t), v in resid.items():
            by_quarter[t].append(v)
        mean_q = {t: sum(v) / len(v) for t, v in by_quarter.items()}
        resid = {(c, t): v - mean_q[t] for (c, t), v in resid.items()}

    # Lag-one autocorrelation over consecutive quarters a market actually reports.
    num = den = 0.0
    pairs = 0
    per_market: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for (c, t), v in resid.items():
        nxt = resid.get((c, t + 1))
        if nxt is None:
            continue
        per_market[c].append((v, nxt))
        num += v * nxt
        den += v * v
        pairs += 1
    if not den:
        return {"error": "no consecutive pairs"}
    rho = num / den
    # Market-clustered SE on the slope of eps_t on eps_{t-1} through the origin.
    scores: dict[str, float] = {}
    for c, obs in per_market.items():
        scores[c] = sum(x * (u - rho * x) for x, u in obs)
    groups = len(scores)
    var = 0.0
    if groups > 1 and den:
        var = (groups / (groups - 1)) * sum(v * v for v in scores.values()) / (den * den)
    return {
        "rho_quarterly": round(rho, 3),
        "se": round(math.sqrt(var), 3) if var > 0 else None,
        "pairs": pairs,
        "markets": len(markets),
        "quarters": len(quarters),
        "window": "2019Q1-2024Q1, log rent, market and quarter effects removed",
        "note": (
            "the calibration's synthetic markets use this AR(1) coefficient; at "
            "0.8 the rho = 1/2 derivation covers 88.5% instead of 94.0% at the "
            "register's shape, so the value matters"
        ),
    }


def _within_comarca_fit(
    sample: list[tuple[str, int, float]],
    comarca_of: dict[str, str],
    date_of: dict[str, int],
) -> dict:
    """TWFE with municipality FE + comarca x quarter FE on one sample.

    The Catalan Design D specification. Absorbing comarca x quarter means a cap
    in one market cannot be credited with a rent movement it shares with the
    markets beside it, so the coefficient is identified only off comarcas that
    hold both capped and uncapped markets — reported rather than assumed.

    `date_of` is the treatment date to *test*, not necessarily the real one:
    the placebo passes an earlier date on a pre-treatment sample, which is how
    the same FE structure becomes a pre-trend check.
    """
    if not sample:
        return {"beta": None, "pct": None, "reason": "no observations in sample"}
    units = [c for c, _, _ in sample]
    cq_times = [f"{comarca_of.get(c, c)}|{qi}" for c, qi, _ in sample]
    y_cq = two_way_demean([v for _, _, v in sample], units, cq_times)
    d_cq = two_way_demean(
        [1.0 if (c in date_of and qi >= date_of[c]) else 0.0 for c, qi, _ in sample],
        units,
        cq_times,
    )
    by_comarca: dict[str, set[str]] = defaultdict(set)
    for c, _, _ in sample:
        by_comarca[comarca_of.get(c, c)].add("treated" if c in date_of else "control")
    mixed = {k for k, v in by_comarca.items() if len(v) == 2}
    treated_in_mixed = {c for c in set(units) if c in date_of and comarca_of.get(c, c) in mixed}
    if len(mixed) < 2 or len(treated_in_mixed) < 5:
        return {
            "beta": None,
            "pct": None,
            "reason": (
                f"{len(mixed)} comarcas contain both treated and untreated markets "
                f"and {len(treated_in_mixed)} treated markets sit in them: not enough "
                "within-comarca variation to identify the coefficient"
            ),
        }
    fit = ols.ols_cluster([[v] for v in d_cq], y_cq, units)
    beta, se = fit["beta"][0], fit["se"][0]
    return {
        "beta": round(beta, 6),
        "pct": round(100 * (math.exp(beta) - 1), 2),
        "se": round(se, 6),
        "t": round(beta / se, 2) if se > 1e-12 else None,
        "mixed_comarcas": len(mixed),
        "treated_in_mixed": len(treated_in_mixed),
        "n_obs": len(sample),
    }


def run_register_outcome() -> dict:
    """Same group-time ATT on the Incasòl deposit register, at quarter grain.

    The national run's outcome is annual SERPAVI, which the design note names
    as a make-or-break threat: designations land mid-year and SERPAVI is a
    municipal reference rent, not the rent actually filed. Catalonia is the one
    place where both exist, so this variant runs the identically specified
    estimator on the quarterly register the policy's own evaluations use
    (`catalonia_rent_control.parquet`), with wave 1 treated from 2024Q2 and
    wave 2 from 2024Q4. It is a grain and outcome check, not a second estimate
    of the national effect, and it stays outside `verdict()`.

    The repo's own Catalan designs use TWFE on this register
    (`explorations/catalonia_rent_control.py`, Design A -3.79% on 2019Q1-
    2024Q3). Reporting both estimators on the same sample is the point: a
    group-time ATT and a TWFE coefficient differ under staggered timing, and a
    large gap is information about the design, not noise to hide.
    """
    pack = _register_panel()
    if "error" in pack:
        return {"label": "Incasòl register (quarterly)", "error": pack["error"]}
    treated, active, balanced, window = (
        pack["treated"],
        pack["active"],
        pack["balanced"],
        pack["window"],
    )

    def _estimate(units_keep: set[str]) -> dict:
        obs = _register_obs(pack, units_keep)
        att = att_gt(
            obs,
            treated,
            min_treated=5,
            min_controls=10,
            prefer_same_ccaa=True,
            pre_periods=4,
        )
        # The repo's Catalan designs report TWFE, so compute the same sample's
        # TWFE coefficient with municipality and quarter FE for comparison.
        units = [c for c, _, _ in obs]
        times = [f"{qi}" for _, qi, _ in obs]
        y_raw = [v for _, _, v in obs]
        d_raw = [1.0 if (c in treated and qi >= treated[c]) else 0.0 for c, qi, _ in obs]
        y_dm = two_way_demean(y_raw, units, times)
        d_dm = two_way_demean(d_raw, units, times)
        fit = ols.ols_cluster([[v] for v in d_dm], y_dm, units)
        beta, se = fit["beta"][0], fit["se"][0]
        # Within-comarca FE (the Catalan Design D specification), plus its
        # placebo: the same FE structure on pre-treatment quarters only, with the
        # cap dated four quarters before it happened and only the first wave
        # flagged. If pre-trends run through the comarca rather than the market,
        # the fake coefficient is where they show up.
        comarca_of = pack.get("comarca") or {}
        twfe_comarca = _within_comarca_fit(obs, comarca_of, treated)
        twfe_comarca_placebo: dict = {}
        first_wave = min(treated.values()) if treated else None
        if first_wave is not None:
            fake = {c: first_wave - 4 for c, g in treated.items() if g == first_wave}
            twfe_comarca_placebo = _within_comarca_fit(
                [row for row in obs if row[1] < first_wave], comarca_of, fake
            )
            twfe_comarca_placebo["placebo_date"], twfe_comarca_placebo["true_first_wave"] = (
                first_wave - 4,
                first_wave,
            )
        overall = att.get("overall")
        return {
            "n_units": len(units_keep),
            "n_treated": sum(1 for c in units_keep if c in treated),
            "att_overall": overall,
            # The outcome is log rent, so the ATT is log points: report the
            # percentage explicitly rather than leave it to be misread.
            "att_pct": (round(100 * (math.exp(overall["att"]) - 1), 2) if overall else None),
            "placebos": att.get("placebos"),
            "cells": [
                {**c, "pct": round(100 * (math.exp(c["att"]) - 1), 2)}
                for c in att.get("cells") or []
            ],
            "twfe": {
                "beta": round(beta, 6),
                "pct": round(100 * (math.exp(beta) - 1), 2),
                "se": round(se, 6),
                "t": round(beta / se, 2) if se > 1e-12 else None,
            },
            "twfe_comarca": twfe_comarca,
            "twfe_comarca_placebo": twfe_comarca_placebo,
        }

    full = _estimate(active)
    return {
        "label": "Incasòl register (quarterly)",
        "n_active": len(active),
        "n_treated_active": len(treated),
        **full,
        "balanced": {**_estimate(balanced), "window": [window[0], window[-1]]},
        "sensitivity": register_sensitivity(pack),
        "note": (
            "Group-time ATT and TWFE on the same quarterly register sample; "
            "the modular repo design (catalonia_rent_control.py) reports TWFE. "
            "`balanced` restricts to markets reporting in every quarter of the "
            "event window, where the control pool does not thin out. "
            "`sensitivity` moves the base period, the resampling cluster and the "
            "control matching rule on both samples."
        ),
    }


def run() -> dict:
    treated = load_treatment()
    outcomes = {
        key: run_outcome(
            load_rent_panel(measure),
            treated,
            f"SERPAVI {key.split('_')[-1] if key != 'serpavi' else 'median'} rent (EUR/m2/mo)",
        )
        for key, measure in RENT_MEASURES.items()
    }
    outcomes["ipva"] = run_outcome(load_ipva_panel(), treated, "IPVA municipal rent index (log)")
    return {
        **outcomes,
        "register_quarterly": run_register_outcome(),
        # The calibration has to assume how persistent a market's rent is. This is
        # the estimate rather than the assumption.
        "persistence": estimate_persistence(),
        "n_treated_register": len(treated),
        "verdict": verdict(outcomes),
    }


def verdict(outcomes: dict, headline: str = "serpavi") -> dict:
    """Pre-registered verdict from the diagnostics, applied mechanically.

    The rule is fixed before the national run so the result cannot choose its
    own standard afterwards:

    - no estimable cell, or no att_gt block  -> NO_DATA
    - pre-trend placebo fails, or is missing -> NOT_IDENTIFIABLE_PRETREND
    - fewer than 2 treated CCAAs, or no      -> DIRECTIONAL_ONLY
      usable CCAA block SE
    - the block SE's replicates carried      -> DIRECTIONAL_ONLY
      under BLOCK_COVERAGE_FLOOR of the reported weight (amendment A1)
    - otherwise, |t| on the within-CCAA ATT  -> ESTIMATE_DETECTED / ESTIMATE_NULL

    Two branches are deliberately strict. A pre-trend that cannot be tested is
    not a pre-trend that passed, so a missing placebo is a failure rather than
    a pass with a reassuring reason string. And the reported t must come from
    the CCAA block bootstrap: when too few draws survive, the answer is
    DIRECTIONAL_ONLY, not a cell-level t wearing a cluster label.

    The pooled placebo is a single test and cannot see a cohort whose pre-period
    moved in the direction of the effect, so any placebo cell above 1.96 is
    reported under `pretrend_cells` for the reader to weigh. That is disclosure,
    not a change to the rule: adding a test after seeing which cell fails would
    be the post-hoc standard the pre-registration exists to prevent.

    Amendment A1 (2026-11) is the one rule change made since, and it was made
    before the national data exists to act on: a block SE is only priced for the
    verdict when its replicates carried at least `BLOCK_COVERAGE_FLOOR` of the
    reported estimand's weight on average. It is a tightening in the same
    direction as the two branches above — an SE for an estimand that moves is not
    a price — and it was written down with the measurement that motivated it
    while the measurement was all there was.

    The consequence is accepted rather than pending: at the twelve-cluster shape
    of every calibrated design the block SE is refused, so `ESTIMATE_DETECTED`
    and `ESTIMATE_NULL` are reachable in principle and reached in none of them.
    A design whose cohorts are its clusters cannot price its own variance, and
    that is the answer this rule now gives instead of borrowing an SE from a
    different estimand (`docs/explorations/zmrt_national.md`, amendment A1).
    """
    block = outcomes.get(headline, {})
    if not block or "error" in block:
        return {"verdict": "NO_DATA", "reasons": ["headline outcome not estimable"]}
    att_gt_block = block.get("att_gt") or {}
    att = att_gt_block.get("overall")
    if not att or ("error" in att_gt_block):
        return {"verdict": "NO_DATA", "reasons": ["no estimable group-time cell"]}

    pre = att_gt_block.get("pretrend") or {}
    reasons: list[str] = []
    # The gate must be priced like the estimate it is gating: a cluster bootstrap
    # t when the design can afford one, the cell t only when it cannot, and the
    # choice is reported. On 300 flat synthetic panels the cell-SE gate fires on
    # 10% of draws against its nominal 5%; the block-SE gate is measured in the
    # same run.
    block_pre_t = att.get("pretrend_block_t")
    pre_t = block_pre_t if block_pre_t is not None else pre.get("t_stat")
    pre_kind = "block (CCAA)" if block_pre_t is not None else "cell (unit-level)"
    watch = [
        {
            "g": c["g"],
            "k": c["k"],
            "pct": round(100 * (math.exp(c["att"]) - 1), 2),
            "t": round(c["att"] / (c["se"] or 1e-12), 2) if c.get("se") else None,
        }
        for c in att_gt_block.get("placebos") or []
        if c.get("se") and abs(c["att"] / c["se"]) >= 1.96
    ]
    if pre_t is None:
        return {
            "verdict": "NOT_IDENTIFIABLE_PRETREND",
            "reasons": ["pre-trend placebo not estimable: nothing tests parallel trends"],
            "pretrend_cells": watch,
            "pretrend_test": pre_kind,
        }
    if abs(pre_t) > 1.96:
        reasons.append(f"pre-trend placebo fails (t {pre_t:.2f})")
        return {
            "verdict": "NOT_IDENTIFIABLE_PRETREND",
            "reasons": reasons,
            "pretrend_cells": watch,
            "pretrend_test": pre_kind,
        }

    treated_ccaas = block.get("n_treated_ccaas")
    if treated_ccaas is None or treated_ccaas < 2:
        n = treated_ccaas if treated_ccaas is not None else "unknown"
        reasons.append(f"treated CCAA clusters {n} < 2: cluster inference not available")
        return {
            "verdict": "DIRECTIONAL_ONLY",
            "reasons": reasons,
            "pretrend_cells": watch,
            "pretrend_test": pre_kind,
        }

    t = att.get("block_t") if att.get("block_se") else None
    if t is None:
        reasons.append("no usable CCAA block SE: cluster inference not available")
        return {
            "verdict": "DIRECTIONAL_ONLY",
            "reasons": reasons,
            "pretrend_cells": watch,
            "pretrend_test": pre_kind,
        }

    # Amendment A1. A block SE whose replicates renormalise onto whichever
    # cohorts they happened to draw is a SE for an estimand that moves, so it
    # cannot be the t the rule acts on. Unrecorded coverage is refused for the
    # same reason a missing placebo is: a fact nobody measured is not a fact
    # that passed.
    coverage = att.get("block_weight_mean")
    if coverage is None or coverage < BLOCK_COVERAGE_FLOOR:
        have = "unrecorded" if coverage is None else f"{coverage:.3f}"
        reasons.append(
            f"block SE prices a different estimand: replicates carried {have} of "
            f"the reported weight on average (floor {BLOCK_COVERAGE_FLOOR:.2f})"
        )
        return {
            "verdict": "DIRECTIONAL_ONLY",
            "reasons": reasons,
            "pretrend_cells": watch,
            "pretrend_test": pre_kind,
            "block_coverage": {
                "mean": coverage,
                "min": att.get("block_weight_min"),
                "cohort_drops": att.get("block_cohort_drops"),
                "floor": BLOCK_COVERAGE_FLOOR,
            },
        }

    # Precision, so a null is a bounded claim rather than an absence:
    # 95% exclusion half-width and the 80%-power minimum detectable effect.
    se = att["block_se"]
    bounds = {
        "ci95_half_width": round(1.96 * se, 5),
        "mde_80pct_power": round(2.802 * se, 5),
        "se_used": round(se, 5),
        "se_kind": "block (CCAA)",
    }
    # Disclosure, not a change to the rule. The block SE prices replicates that
    # renormalise over whatever cohorts they kept, so its draws are not all draws
    # of the reported estimand. How far they drifted is measured in `att_gt`
    # (`block_weight_*`); carrying it here means the number that decides the
    # verdict arrives with its own caveat instead of leaving a reader to find it
    # in the sensitivity block. The threshold is not applied to the verdict: a
    # rule tightened after seeing the measurement is the post-hoc standard the
    # pre-registration exists to prevent.
    if att.get("block_weight_mean") is not None:
        bounds["block_weight_mean"] = att["block_weight_mean"]
        bounds["block_weight_min"] = att.get("block_weight_min")
        bounds["block_cohort_drops"] = att.get("block_cohort_drops")
        bounds["block_se_estimand"] = (
            f"replicates carried {att['block_weight_mean']} of the reported weight "
            f"on average (floor {att.get('block_weight_min')}): the SE prices draws "
            "that renormalise over the cohorts they kept"
        )
    reasons.append(f"within-CCAA ATT t {t:.2f}, pre-trend flat, {treated_ccaas} treated clusters")
    return {
        "verdict": "ESTIMATE_DETECTED" if abs(t) >= 1.96 else "ESTIMATE_NULL",
        "reasons": reasons,
        "precision": bounds,
        "pretrend_cells": watch,
        "pretrend_test": pre_kind,
    }


def main() -> None:
    result = run()
    result["_meta"] = ols.model_meta(
        __file__,
        [
            "data/raw/parquet/serpavi_municipal.parquet",
            "data/processed/zmrt_municipios.parquet",
            "data/processed/catalonia_rent_control.parquet",
        ],
    )
    ARTIFACTS.mkdir(exist_ok=True)
    out = ARTIFACTS / "zmrt_national.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
