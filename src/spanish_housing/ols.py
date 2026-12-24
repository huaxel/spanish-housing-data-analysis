"""Minimal OLS + cluster-robust (CR1V) covariance in pure stdlib.

Small-panel helper for the adjusted-description explorer: no numpy/pandas
in this repo by design, and k stays tiny (year dummies + a few regressors
after within-CCAA demeaning), so Gauss-Jordan is plenty.
"""

from __future__ import annotations

from collections.abc import Callable
from operator import mul


def _copy(m: list[list[float]]) -> list[list[float]]:
    return [row[:] for row in m]


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Solve Ax = b by Gauss-Jordan with partial pivoting. Raises on singular."""
    n = len(a)
    m = [a[i][:] + [b[i]] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ValueError("singular design matrix")
        m[col], m[piv] = m[piv], m[col]
        piv_val = m[col][col]
        m[col] = [v / piv_val for v in m[col]]
        for r in range(n):
            if r != col and m[r][col] != 0.0:
                factor = m[r][col]
                m[r] = [rv - factor * cv for rv, cv in zip(m[r], m[col], strict=True)]
    return [m[i][n] for i in range(n)]


def invert(a: list[list[float]]) -> list[list[float]]:
    n = len(a)
    cols = [solve(_copy(a), [1.0 if i == j else 0.0 for i in range(n)]) for j in range(n)]
    # solve() returns columns of the inverse; transpose into rows.
    return [list(row) for row in zip(*cols, strict=True)]


def xtx(x: list[list[float]]) -> list[list[float]]:
    k = len(x[0])
    out = [[0.0] * k for _ in range(k)]
    for row in x:
        for i in range(k):
            for j in range(i, k):
                out[i][j] += row[i] * row[j]
    for i in range(k):
        for j in range(i):
            out[i][j] = out[j][i]
    return out


def wild_bootstrap_t(
    x: list[list[float]],
    y: list[float],
    clusters: list[str | int],
    j: int,
    reps: int = 4999,
    seed: int = 20261006,
) -> dict:
    """Wild cluster bootstrap-t (Rademacher, null-imposed) for beta[j].

    Restricted fit drops column j; bootstrap DGP is y* = X0 b0 + v_g e0 with
    Rademacher v_g per cluster; each replicate refits the full model and
    records t*_j = b*_j / se*_j (CR1V). Returns the observed t, the
    bootstrap two-sided p-value in the (count+1)/(reps+1) finite-rep form
    (strictly positive, mildly conservative), and the 2.5/97.5 percentiles
    of t*. Deterministic for a fixed seed."""
    import random

    rng = random.Random(seed)
    k = len(x[0])
    keep = [c for c in range(k) if c != j]
    x0 = [[row[c] for c in keep] for row in x]
    fit0 = ols_cluster(x0, y, clusters)
    b0 = fit0["beta"]
    fitted0 = predict(x0, b0)
    e0 = [yi - fh for yi, fh in zip(y, fitted0, strict=True)]
    groups: dict[str | int, list[int]] = {}
    for i, g in enumerate(clusters):
        groups.setdefault(g, []).append(i)
    keys = list(groups)
    full = ols_cluster(x, y, clusters)
    t_obs = full["beta"][j] / full["se"][j] if full["se"][j] > 1e-12 else 0.0

    n = len(x)
    bread = invert(xtx(x))
    wj = [sum(bread[j][m] * x[i][m] for m in range(k)) for i in range(n)]
    g_count = len(groups)
    c_scale = (g_count / (g_count - 1)) * ((n - 1) / (n - k)) if g_count > 1 and n > k else 1.0
    group_items = list(groups.values())
    Z_g = [[sum(wj[i] * x[i][m] for i in idxs) for m in range(k)] for idxs in group_items]
    xty0 = xty(x, fitted0)
    s0_g = [[sum(x[i][m] * e0[i] for i in idxs) for m in range(k)] for idxs in group_items]
    q_g = [sum(wj[i] * fitted0[i] for i in idxs) for idxs in group_items]
    r_g = [sum(wj[i] * e0[i] for i in idxs) for idxs in group_items]

    t_stars = []
    for _ in range(reps):
        v = [1.0 if rng.random() < 0.5 else -1.0 for _ in keys]
        xty_star = [
            xty0[m] + sum(v[grp_idx] * s0_g[grp_idx][m] for grp_idx in range(g_count))
            for m in range(k)
        ]
        beta_star = [sum(bread[r][m] * xty_star[m] for m in range(k)) for r in range(k)]
        v_jj = (
            sum(
                (
                    q_g[grp_idx]
                    - sum(Z_g[grp_idx][m] * beta_star[m] for m in range(k))
                    + v[grp_idx] * r_g[grp_idx]
                )
                ** 2
                for grp_idx in range(g_count)
            )
            * c_scale
        )
        se_star = (v_jj**0.5) if v_jj > 1e-24 else 0.0
        t_stars.append(beta_star[j] / se_star if se_star > 1e-12 else 0.0)
    t_stars.sort()
    # (count+1)/(reps+1): the standard finite-rep bootstrap p — strictly
    # positive and mildly conservative (c/reps reports p=0.000 on a clean
    # rejection, overstating evidence). Fixed 2026-10-07 per repo review.
    p = (sum(1 for t in t_stars if abs(t) >= abs(t_obs)) + 1) / (reps + 1)

    def q(p_: float) -> float:
        return t_stars[min(reps - 1, int(p_ * reps))]

    return {
        "t_obs": round(t_obs, 3),
        "p": round(p, 4),
        "t_star_ci95": [round(q(0.025), 3), round(q(0.975), 3)],
        "reps": reps,
        "seed": seed,
    }


def predict(x: list[list[float]], beta: list[float]) -> list[float]:
    return [sum(b * xij for b, xij in zip(beta, row, strict=True)) for row in x]


def xty(x: list[list[float]], y: list[float]) -> list[float]:
    k = len(x[0])
    out = [0.0] * k
    for row, yi in zip(x, y, strict=True):
        for i in range(k):
            out[i] += row[i] * yi
    return out


def ols_cluster(x: list[list[float]], y: list[float], clusters: list[str | int]) -> dict:
    """OLS with CR1V cluster-robust covariance.

    V = c * bread @ meat @ bread, meat = sum_g s_g s_g' with scores
    s_g = X_g' e_g, c = G/(G-1) * (N-1)/(N-k). With one observation per
    cluster this coincides exactly with White HC1.
    """
    n, k = len(x), len(x[0])
    bread = invert(xtx(x))
    beta = solve(xtx(x), xty(x, y))
    resid = [yi - yh for yi, yh in zip(y, predict(x, beta), strict=True)]
    groups: dict[str | int, list[int]] = {}
    for i, g in enumerate(clusters):
        groups.setdefault(g, []).append(i)
    g = len(groups)
    meat = [[0.0] * k for _ in range(k)]
    for idx in groups.values():
        s = [0.0] * k
        for i in idx:
            for j in range(k):
                s[j] += x[i][j] * resid[i]
        for i in range(k):
            for j in range(k):
                meat[i][j] += s[i] * s[j]
    tmp = [[sum(bread[i][m] * meat[m][j] for m in range(k)) for j in range(k)] for i in range(k)]
    cov = [[sum(tmp[i][m] * bread[m][j] for m in range(k)) for j in range(k)] for i in range(k)]
    c = (g / (g - 1)) * ((n - 1) / (n - k)) if g > 1 and n > k else 1.0
    cov = [[v * c for v in row] for row in cov]
    ybar = sum(y) / n
    sst = sum((yi - ybar) ** 2 for yi in y)
    r2 = 1 - sum(e * e for e in resid) / sst if sst else 0.0
    return {
        "beta": beta,
        "se": [(cov[i][i] if cov[i][i] > 0 else 0.0) ** 0.5 for i in range(k)],
        "n": n,
        "k": k,
        "clusters": g,
        "r2": r2,
    }


def demean_by_unit(vals: list[float], units: list) -> list[float]:
    """Unit-demean a series (Frisch-Waugh first step for unit FE)."""
    means: dict = {}
    counts: dict = {}
    for v, u in zip(vals, units, strict=True):
        means[u] = means.get(u, 0.0) + v
        counts[u] = counts.get(u, 0) + 1
    for u in means:
        means[u] /= counts[u]
    return [v - means[u] for v, u in zip(vals, units, strict=True)]


def two_way_within(
    units: list,
    periods: list,
    y: list[float],
    cols: list[list[float]],
) -> tuple[list[float], list[list[float]], list[list[float]], list]:
    """Correct within transform for a two-way (unit + period) FE design.

    Partials out unit FE by demeaning y, every continuous column, AND the
    period dummies by unit (Frisch-Waugh). The period dummies must be
    demeaned too: regressing demeaned y on demeaned X plus RAW period
    dummies is a different model (it re-introduces unit means through the
    dummies) and biases the coefficients. Drops the first period; returns
    (y_dm, cols_dm, w_dm, kept_periods) where w_dm holds the demeaned
    dummies with no intercept (the demeaned intercept is identically zero).
    """
    y_dm = demean_by_unit(y, units)
    cols_dm = [demean_by_unit(c, units) for c in cols]
    kept = sorted(set(periods))[1:]
    counts: dict = {}
    hits: dict = {}
    for u, p in zip(units, periods, strict=True):
        counts[u] = counts.get(u, 0) + 1
        hits[(u, p)] = hits.get((u, p), 0) + 1
    w_dm = [
        [(1.0 if p == t else 0.0) - hits.get((u, t), 0) / counts[u] for t in kept]
        for u, p in zip(units, periods, strict=True)
    ]
    return y_dm, cols_dm, w_dm, kept


def sha_file(path: str) -> str:
    """SHA-256 of a file (freshness keys for model outputs)."""
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def model_meta(script_path: str, data_paths: list[str]) -> dict:
    """Freshness key stamped into model-output JSON.

    Records the hashes of the estimator script, this module, and the
    input database, so `scripts/audit_claims.py` can fail loudly when a
    committed result predates its code or data instead of passing on
    stale numbers. Data keys are repo-relative (portable across
    checkouts); they resolve against the repo root."""
    import os

    root = os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
    return {
        "script_sha": sha_file(script_path),
        "ols_sha": sha_file(os.path.join(os.path.dirname(__file__), "ols.py")),
        "data_sha": {p: sha_file(os.path.join(root, p)) for p in data_paths},
    }


def _mat_vec(m: list[list[float]], v: list[float]) -> list[float]:
    return [sum(row[j] * v[j] for j in range(len(v))) for row in m]


def _project(x: list[list[float]], y: list[float]) -> list[float]:
    """OLS fitted values of y on X (no SEs)."""
    return predict(x, solve(xtx(x), xty(x, y)))


def tsls(
    y: list[float],
    d: list[float],
    w: list[list[float]],
    z: list[list[float]],
    clusters: list[str | int],
) -> dict:
    """2SLS for y = D*tau + W*gamma with excluded instruments Z.

    Single endogenous regressor; W holds exogenous controls (include a
    constant / FE dummies explicitly). Cluster-robust (CR1V) SEs from 2SLS
    residuals with bread = inv(X'Pz X). With Z == [D] this reduces to OLS.
    """
    n = len(y)
    zw = [zi + wi for zi, wi in zip(z, w, strict=True)]
    x = [[di] + wi for di, wi in zip(d, w, strict=True)]
    zt_x = [
        [sum(a * b for a, b in zip(zr, xc, strict=True)) for xc in zip(*x, strict=True)]
        for zr in zip(*zw, strict=True)
    ]
    zt_y = [sum(a * b for a, b in zip(zr, y, strict=True)) for zr in zip(*zw, strict=True)]
    bread = invert(zt_x)
    beta = _mat_vec(bread, zt_y)
    resid = [yi - yh for yi, yh in zip(y, predict(x, beta), strict=True)]
    k = len(x[0])
    groups: dict[str | int, list[int]] = {}
    for i, g in enumerate(clusters):
        groups.setdefault(g, []).append(i)
    g = len(groups)
    meat = [[0.0] * k for _ in range(k)]
    for idx in groups.values():
        s = [0.0] * k
        for i in idx:
            for j in range(k):
                s[j] += zw[i][j] * resid[i]
        for i in range(k):
            for j in range(k):
                meat[i][j] += s[i] * s[j]
    tmp = [[sum(bread[i][m] * meat[m][j] for m in range(k)) for j in range(k)] for i in range(k)]
    # Exactly-identified IV sandwich: bread @ meat @ bread.T. The right
    # bread must be transposed because Z'X is nonsymmetric with controls
    # (fixed 2026-10-06 after independent review caught the missing .T).
    cov = [[sum(tmp[i][m] * bread[j][m] for m in range(k)) for j in range(k)] for i in range(k)]
    c = (g / (g - 1)) * ((n - 1) / (n - k)) if g > 1 and n > k else 1.0
    cov = [[v * c for v in row] for row in cov]
    return {
        "tau": beta[0],
        "se": (cov[0][0] if cov[0][0] > 0 else 0.0) ** 0.5,
        "beta": beta,
        "n": n,
        "k": k,
        "clusters": g,
    }


def first_stage_f(
    d: list[float],
    w: list[list[float]],
    z: list[list[float]],
    clusters: list[str | int],
) -> dict:
    """Cluster-robust Wald F on the excluded instruments in D ~ Z + W."""
    zw = [zi + wi for zi, wi in zip(z, w, strict=True)]
    fit = ols_cluster(zw, d, clusters)
    kz = len(z[0])
    bread = invert(xtx(zw))
    n, k = fit["n"], fit["k"]
    resid = [di - yh for di, yh in zip(d, predict(zw, fit["beta"]), strict=True)]
    groups: dict[str | int, list[int]] = {}
    for i, g in enumerate(clusters):
        groups.setdefault(g, []).append(i)
    meat = [[0.0] * k for _ in range(k)]
    for idx in groups.values():
        s = [0.0] * k
        for i in idx:
            for j in range(k):
                s[j] += zw[i][j] * resid[i]
        for i in range(k):
            for j in range(k):
                meat[i][j] += s[i] * s[j]
    g = len(groups)
    c = (g / (g - 1)) * ((n - 1) / (n - k)) if g > 1 and n > k else 1.0
    # Full sandwich first, then the top-left kz block (block-wise products
    # would drop the cross terms).
    tmp = [[sum(bread[i][m] * meat[m][j] for m in range(k)) for j in range(k)] for i in range(k)]
    vfull = [
        [sum(tmp[i][m] * bread[m][j] for m in range(k)) * c for j in range(k)] for i in range(k)
    ]
    vz = [[vfull[i][j] for j in range(kz)] for i in range(kz)]
    delta = fit["beta"][:kz]
    try:
        wald = _mat_vec(invert(vz), delta)
        f = sum(di * wi for di, wi in zip(delta, wald, strict=True)) / kz
    except ValueError:
        f = 0.0
    return {"F": round(f, 2), "kz": kz, "clusters": g, "n": n}


def _wald_sub_design(
    x: list[list[float]], clusters: list[str | int], k_sel: int
) -> Callable[[list[float]], float]:
    """Prepare repeated CR1V Wald F tests of the first k_sel coefficients."""
    n, k = len(x), len(x[0])
    normal = xtx(x)
    bread = invert(normal)
    groups: dict[str | int, list[int]] = {}
    for i, g in enumerate(clusters):
        groups.setdefault(g, []).append(i)
    g = len(groups)
    c = (g / (g - 1)) * ((n - 1) / (n - k)) if g > 1 and n > k else 1.0

    if k_sel == 1:
        # The one-instrument AR Wald only needs the first coefficient's variance:
        # bread[0] . X row gives one cluster-score weight per observation, so the
        # k x k meat matrix and its repeated inversion collapse to a dot product.
        bread0 = bread[0]
        weights = [sum(map(mul, bread0, row)) for row in x]
        group_index = {key: gi for gi, key in enumerate(groups)}
        gidx = [group_index[g] for g in clusters]
        cols = [tuple(row[m] for row in x) for m in range(k)]

        def statistic_one(y: list[float]) -> float:
            xty_y = [sum(map(mul, col, y)) for col in cols]
            beta = [sum(map(mul, row, xty_y)) for row in bread]
            resid = [yi - sum(map(mul, row, beta)) for yi, row in zip(y, x, strict=True)]
            scores = [0.0] * g
            for weight, ri, gi in zip(weights, resid, gidx, strict=True):
                scores[gi] += weight * ri
            vz = c * sum(score * score for score in scores)
            return beta[0] * beta[0] / vz if vz > 1e-24 else 0.0

        return statistic_one

    def statistic(y: list[float]) -> float:
        beta = solve(normal, xty(x, y))
        resid = [yi - yh for yi, yh in zip(y, predict(x, beta), strict=True)]
        meat = [[0.0] * k for _ in range(k)]
        for idx in groups.values():
            score = [0.0] * k
            for i in idx:
                for j in range(k):
                    score[j] += x[i][j] * resid[i]
            for i, si in enumerate(score):
                for j in range(i, k):
                    meat[i][j] += si * score[j]
        for i in range(k):
            for j in range(i):
                meat[i][j] = meat[j][i]
        # Only the selected covariance block is used, but the dot products
        # must still span all k regressors (including the controls).
        tmp = [
            [sum(bread[i][m] * meat[m][j] for m in range(k)) for j in range(k)]
            for i in range(k_sel)
        ]
        vz = [
            [sum(tmp[i][m] * bread[m][j] for m in range(k)) * c for j in range(k_sel)]
            for i in range(k_sel)
        ]
        delta = beta[:k_sel]
        try:
            wald = _mat_vec(invert(vz), delta)
            return sum(di * wi for di, wi in zip(delta, wald, strict=True)) / k_sel
        except ValueError:
            return 0.0

    return statistic


def ar_ci(
    y: list[float],
    d: list[float],
    w: list[list[float]],
    z: list[list[float]],
    clusters: list[str | int],
    lo: float,
    hi: float,
    steps: int = 101,
    f_crit: float = 10.0,
) -> dict:
    """Anderson-Rubin confidence set for tau (single endogenous regressor).

    Inverts the cluster-robust Wald test of excluded instruments in
    e(b0) = y - D*b0 on [Z, W]: keeps b0 with F < f_crit. Default critical
    value is a placeholder — calibrate by wild bootstrap for the real
    application (F( kz, G-1 ) quantiles are optimistic with few clusters).
    Returns the grid and the acceptance mask (possibly disjoint/empty).
    """
    kz = len(z[0])
    grid, keep = [], []
    if steps <= 0:
        return {"grid": grid, "keep": keep, "kz": kz, "f_crit": f_crit}
    x = [zi + wi for zi, wi in zip(z, w, strict=True)]
    wald = _wald_sub_design(x, clusters, kz)
    for s in range(steps):
        b0 = lo + (hi - lo) * s / (steps - 1) if steps > 1 else lo
        e = [yi - di * b0 for yi, di in zip(y, d, strict=True)]
        f = wald(e)
        grid.append(round(b0, 4))
        keep.append(f < f_crit)
    return {"grid": grid, "keep": keep, "kz": kz, "f_crit": f_crit}


def wild_ar_ci(
    y: list[float],
    d: list[float],
    w: list[list[float]],
    z: list[list[float]],
    clusters: list[str | int],
    lo: float,
    hi: float,
    steps: int = 29,
    reps: int = 299,
    seed: int = 20261007,
    alpha: float = 0.05,
) -> dict:
    """Wild-cluster-bootstrap-calibrated Anderson-Rubin set for tau.

    Replaces ar_ci's placeholder cutoff: at each grid b0, the null-imposed
    model e(b0) = y - D*b0 is fit on the exogenous controls W alone
    (restricted fit), bootstrap DGP e* = W*g0 + v_g*r0 with Rademacher v_g
    per cluster, and the 1-alpha quantile of the bootstrapped cluster-robust
    Wald statistics becomes that grid point's critical value. Keeps b0 when
    the observed Wald falls below it. Deterministic for a fixed seed.
    Cost is steps*(1+reps) Wald fits — keep the grid coarse."""
    import random

    rng = random.Random(seed)
    kz = len(z[0])
    groups: dict[str | int, list[int]] = {}
    for i, g in enumerate(clusters):
        groups.setdefault(g, []).append(i)
    keys = list(groups)
    x = [zi + wi for zi, wi in zip(z, w, strict=True)]
    grid, keep, crits = [], [], []
    if steps > 0:
        wald = _wald_sub_design(x, clusters, kz)
        restricted_normal = xtx(w)
    for s in range(steps):
        b0 = lo + (hi - lo) * s / (steps - 1) if steps > 1 else lo
        e = [yi - di * b0 for yi, di in zip(y, d, strict=True)]
        f_obs = wald(e)
        g0 = solve(restricted_normal, xty(w, e))
        fit0 = predict(w, g0)
        r0 = [ei - fh for ei, fh in zip(e, fit0, strict=True)]
        f_stars = []
        for _ in range(reps):
            v = {g: 1.0 if rng.random() < 0.5 else -1.0 for g in keys}
            e_star = [fh + v[clusters[i]] * r0[i] for i, fh in enumerate(fit0)]
            f_stars.append(wald(e_star))
        f_stars.sort()
        crit = f_stars[min(reps - 1, int((1 - alpha) * reps))]
        grid.append(round(b0, 4))
        crits.append(round(crit, 3))
        keep.append(f_obs < crit)
    inside = [b for b, k in zip(grid, keep, strict=True) if k]
    return {
        "grid": grid,
        "keep": keep,
        "crit_95": crits,
        "set": [min(inside), max(inside)] if inside else [],
        "kz": kz,
        "reps": reps,
        "seed": seed,
    }
