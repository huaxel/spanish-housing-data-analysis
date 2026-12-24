"""Fast wild-bootstrap Anderson-Rubin confidence set for one instrument.

Algebraically equivalent to :func:`spanish_housing.ols.wild_ar_ci` when the
excluded instrument is a single column (the panel IV design). The Wald
statistic only needs the first coefficient's sandwich variance, so the full
k x k meat matrix and its repeated inversion are unnecessary. Cluster scores
reduce to one prepopulated weight per row, and the Rademacher draws, grid,
repetitions, seed and reported fields stay identical. Multiple instruments
delegate to the general implementation unchanged.
"""

from __future__ import annotations

import random
from operator import mul

from spanish_housing import ols


def wild_ar_ci_fast(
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
    """Return the same wild-cluster-bootstrap AR set as ``ols.wild_ar_ci``.

    Uses the single-instrument closed form for the CR1V Wald variance; other
    instrument counts keep the full-sandwich reference path.
    """
    kz = len(z[0])
    if kz != 1:
        return ols.wild_ar_ci(y, d, w, z, clusters, lo, hi, steps, reps, seed, alpha)

    rng = random.Random(seed)
    groups: dict[str | int, list[int]] = {}
    for i, g in enumerate(clusters):
        groups.setdefault(g, []).append(i)
    keys = list(groups)
    g_count = len(groups)
    n = len(y)
    k = len(w[0]) + 1
    x = [zi + wi for zi, wi in zip(z, w, strict=True)]
    normal = ols.xtx(x)
    bread = ols.invert(normal)
    c = (g_count / (g_count - 1)) * ((n - 1) / (n - k)) if g_count > 1 and n > k else 1.0
    bread0 = bread[0]
    wj = [sum(map(mul, bread0, row)) for row in x]
    group_index = {key: gi for gi, key in enumerate(keys)}
    gidx = [group_index[g] for g in clusters]
    cols = [tuple(row[m] for row in x) for m in range(k)]
    w_cols = [tuple(row[m] for row in w) for m in range(len(w[0]))]
    restricted_normal = ols.xtx(w)

    def beta_for(vec: list[float]) -> list[float]:
        xty = [sum(map(mul, col, vec)) for col in cols]
        return [sum(map(mul, row, xty)) for row in bread]

    def wald(vec: list[float]) -> float:
        beta = beta_for(vec)
        resid = [vi - sum(map(mul, row, beta)) for vi, row in zip(vec, x, strict=True)]
        wg = [0.0] * g_count
        for wi, ri, gi in zip(wj, resid, gidx, strict=True):
            wg[gi] += wi * ri
        vz = c * sum(v * v for v in wg)
        return beta[0] * beta[0] / vz if vz > 1e-24 else 0.0

    grid: list[float] = []
    keep: list[bool] = []
    crits: list[float] = []
    for s in range(steps):
        b0 = lo + (hi - lo) * s / (steps - 1) if steps > 1 else lo
        e = [yi - di * b0 for yi, di in zip(y, d, strict=True)]
        f_obs = wald(e)
        g0 = ols.solve(restricted_normal, [sum(map(mul, col, e)) for col in w_cols])
        fit0 = ols.predict(w, g0)
        r0 = [ei - fh for ei, fh in zip(e, fit0, strict=True)]
        f_stars = []
        for _ in range(reps):
            v = [1.0 if rng.random() < 0.5 else -1.0 for _ in keys]
            e_star = [fit0[i] + v[gidx[i]] * r0[i] for i in range(n)]
            f_stars.append(wald(e_star))
        f_stars.sort()
        crit = f_stars[min(reps - 1, int((1 - alpha) * reps))]
        grid.append(round(b0, 4))
        crits.append(round(crit, 3))
        keep.append(f_obs < crit)
    inside = [b for b, accepted in zip(grid, keep, strict=True) if accepted]
    return {
        "grid": grid,
        "keep": keep,
        "crit_95": crits,
        "set": [min(inside), max(inside)] if inside else [],
        "kz": kz,
        "reps": reps,
        "seed": seed,
    }
