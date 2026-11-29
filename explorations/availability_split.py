"""EXPLORATORY: what share of the stock is not a home, and is it one problem or two?

Question that started this: `/deficit/` already prices the accounting gap
(households minus stock change) at 600k-734k for 2021-25, i.e. 2.3-2.8% of the
26.6M dwellings. But 30.4% of the stock is not anybody's primary home. The site
has always said "stock is not availability" as a caveat; this probe measures the
distance instead of repeating it.

Recorded answer, province cross-section (Censo 2021 use x 2025 valor tasado):

  non-principal share 8,087,092 / 26,623,708 = 30.4%   (Censo 2021)
  corr(price, non-primary share of total) = -0.67
  corr(price, tourist share of total)     = +0.40   <- opposite sign
  corr(price, non-tourist residual)       = -0.70

Watch the denominators, they are not the same column: `share_no_principal`
is non-primary over TOTAL stock, while `share_turistica_no_princ` is tourist
over NON-PRIMARY stock. Multiplying them gives tourist as a share of total.
Comparing the raw columns directly produces nonsense (Las Palmas: 19.9% and
24.6% looked like "tourist exceeds non-primary"; it does not).

So "non-primary" is at least two populations: tourist-let dwellings sit where
prices are high; the rest sits where prices are lowest (Teruel 56%, Cuenca 51%,
Zamora 51%, against Madrid 13.9%, Bizkaia 13.6%).

Falsification attempts, recorded because two of them changed the claim:

  - Municipal grain, Censo 2021 use x 2024 rent (n=2,274): vacancy share -0.44,
    and *census sporadic use* -0.17 -- both negative. That is NOT a
    contradiction: "used sporadically" is a census second-home category, not
    tourist-registered stock, so the province-level tourist sign flip is simply
    not what these two columns measure. Do not read the pair as one population.
  - The municipal tourist test does exist, elsewhere: artifacts/vut_rent_overlap
    .json levels_2024 has Spearman **+0.206** (n=2,555, 95.3% of stock matched)
    for tourist share vs annual rent level, and +0.22 on same-sample changes.
    Same sign as the province figures here, on a different measure (rank vs
    Pearson, rent level vs valor tasado). It is pinned by its own claims; this
    probe does not re-pin it.
  - 2011 -> 2021 province vacancy ordering persists (r=+0.70, n=52) even though
    the two vintages use different instruments (census declaration vs electricity
    consumption), so the geography is not a 2021 artefact. Dispersion did widen
    a lot (2011 range 5.0-23.0%, 2021 6.1-43.7%).

Claim this supports, in the site's own register: tourist-registered dwellings are
located where prices and rents are high (province r=+0.40 vs price; municipal
Spearman +0.21 vs rent, from vut_rent_overlap), while census vacancy and
sporadic use are located where they are low (-0.44 and -0.17 vs rent). Nothing
here is a causal or an availability-at-a-price claim.

Writes artifacts/availability_split.json.
"""

from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import MARTS_DB, ROOT  # noqa: E402

OUTPUT = ROOT / "artifacts/availability_split.json"
YEAR_PRICE = 2025
YEAR_RENT = 2024

NATIONAL = """
select
  sum(viviendas) filter (where tipo = 'Total') as todas,
  sum(viviendas) filter (where tipo = 'Vivienda principal') as principal,
  sum(viviendas) filter (where tipo = 'Vivienda no principal') as no_principal
from censo2021_viviendas where banda = 'Total'
"""

PROVINCES = f"""
with np as (
  select cpro,
         sum(viviendas) filter (where tipo = 'Total') as todas,
         sum(viviendas) filter (where tipo = 'Vivienda principal') as principal,
         sum(viviendas) filter (where tipo = 'Vivienda no principal') as no_principal
  from censo2021_viviendas where banda = 'Total' group by 1)
select p.cpro, p.provincia, np.todas, np.principal, np.no_principal,
       100.0 * m.share_no_principal as pct_no_principal,
       100.0 * m.share_no_principal * m.share_turistica_no_princ as pct_turistica,
       100.0 * m.share_no_principal * (1 - m.share_turistica_no_princ) as pct_residual,
       m.eur_m2_libre as price, m.viv_por_1000_hab,
       100.0 * np.no_principal / np.todas as census_pct_no_principal,
       m.poblacion, m.viv_turisticas, m.viviendas_total
from np
join mart_provincia_anual m on m.cpro = np.cpro and m.anyo = {YEAR_PRICE}
join dim_territorio p on p.cpro = np.cpro
where m.share_no_principal is not null and m.share_turistica_no_princ is not null
  and m.eur_m2_libre is not null
order by pct_no_principal desc
"""

PERSISTENCE = """
with v11 as (
  select cpro, sum(vacant_2011) as v, sum(dwellings_2011) as d
  from muni_all where anyo = 2011 and vacant_2011 is not null group by 1),
v21 as (
  select provincia_cod as cpro,
         sum(valor) filter (where medida = 'Viviendas vacías') as v,
         sum(valor) filter (where medida = 'Viviendas totales') as d
  from censo2021_intensidad group by 1)
select 100.0 * v11.v / v11.d as s11, 100.0 * v21.v / v21.d as s21
from v11 join v21 using (cpro)
"""

# Census-aligned demographic change: the stock geography is Censo 2021, so the
# window that produced it is 2011-2021. Used only to check the reading that the
# residual sits where people are leaving, not as a driver of anything.
POPULATION = """
select cpro,
       100.0 * (max(case when anyo = 2021 then poblacion end)
                - max(case when anyo = 2011 then poblacion end))
             / max(case when anyo = 2011 then poblacion end) as pop_growth
from mart_provincia_anual
where anyo in (2011, 2021)
group by 1
"""

MUNICIPAL = f"""
with i as (
  select municipio, provincia_cod,
         sum(valor) filter (where medida = 'Viviendas totales') as tot,
         sum(valor) filter (where medida = 'Viviendas vacías') as vac,
         sum(valor) filter (where medida = 'Viviendas de uso esporádico') as esp
  from censo2021_intensidad
  where municipio not ilike 'Resto%' group by 1, 2),
m as (
  select municipio, cpro, rent_eur_m2, poblacion
  from muni_all where anyo = {YEAR_RENT} and rent_eur_m2 is not null)
select 100.0 * i.vac / i.tot as pct_vacia, 100.0 * i.esp / i.tot as pct_esporadico,
       m.rent_eur_m2, m.poblacion, i.tot
from i join m on m.cpro = i.provincia_cod and m.municipio = i.municipio
where i.tot > 0
"""


def corr(rows, i, j):
    return round(st.correlation([r[i] for r in rows], [r[j] for r in rows]), 3)


def ranks(values):
    """Average ranks, so tied values do not bias the rank correlation."""
    order = sorted(range(len(values)), key=lambda k: values[k])
    out = [0.0] * len(values)
    i = 0
    while i < len(values):
        j = i
        while j + 1 < len(values) and values[order[j + 1]] == values[order[i]]:
            j += 1
        mid = (i + j) / 2
        for k in range(i, j + 1):
            out[order[k]] = mid
        i = j + 1
    return out


def weighted_corr(xs, ys, ws):
    """Pearson correlation with case weights (as on ranks, it is rank-weighted)."""
    sw = sum(ws)
    mx = sum(w * x for w, x in zip(ws, xs, strict=True)) / sw
    my = sum(w * y for w, y in zip(ws, ys, strict=True)) / sw
    num = sum(w * (x - mx) * (y - my) for w, x, y in zip(ws, xs, ys, strict=True))
    den = (
        sum(w * (x - mx) ** 2 for w, x in zip(ws, xs, strict=True))
        * sum(w * (y - my) ** 2 for w, y in zip(ws, ys, strict=True))
    ) ** 0.5
    return round(num / den, 3)


def rank_corr(rows, i, j, weights=None):
    """Rank correlation, optionally weighted by a per-row column."""
    xs, ys = ranks([r[i] for r in rows]), ranks([r[j] for r in rows])
    ws = weights if weights is not None else [1.0] * len(rows)
    return weighted_corr(xs, ys, ws)


def build() -> dict:
    con = duckdb.connect(str(MARTS_DB), read_only=True)
    try:
        todas, principal, no_principal = con.execute(NATIONAL).fetchone()
        assert principal + no_principal == todas, "census tipos must partition the stock"

        provinces = con.execute(PROVINCES).fetchall()
        assert all(abs(r[3] + r[4] - r[2]) < 1 for r in provinces), "province partition broken"
        # row layout: 0 cpro, 1 provincia, 2 todas, 3 principal, 4 no_principal,
        # 5 pct_no_principal, 6 pct_turistica, 7 pct_residual, 8 price, 9 viv/1000,
        # 10 census_pct_no_principal, 11 poblacion, 12 viv_turisticas,
        # 13 viviendas_total
        # The split multiplies two published ratios. Check that against the
        # published counts before trusting it: if the mart ever stopped
        # publishing a consistent ratio, the multiplication would drift
        # silently and every number below would inherit the error.
        from_counts = [
            100.0 * r[12] / r[13] if r[12] is not None and r[13] else None for r in provinces
        ]
        assert all(v is not None for v in from_counts), "tourist counts missing"
        gap = max(abs(a - r[6]) for a, r in zip(from_counts, provinces, strict=True))
        assert gap < 0.01, f"ratio split and published counts diverge by {gap:.3f} pp"
        persistence = con.execute(PERSISTENCE).fetchall()
        municipal = con.execute(MUNICIPAL).fetchall()
        population = dict(con.execute(POPULATION).fetchall())
    finally:
        con.close()

    assert all(r[0] in population and population[r[0]] is not None for r in provinces), (
        "population change missing for a province in the cross-section"
    )
    national = {
        "todas": todas,
        "principal": principal,
        "no_principal": no_principal,
        "pct_no_principal": round(100.0 * no_principal / todas, 2),
    }
    # Does the split's geography line up with demographic change? If the residual
    # stock sat in growing provinces, the "prices are low there because people
    # are leaving" reading would be wrong and the page would need to drop it.
    pop = [population[r[0]] for r in provinces]
    weights = [r[11] for r in provinces]
    demography = {}
    for name, idx in (("residual", 7), ("tourist", 6)):
        values = [r[idx] for r in provinces]
        demography[name] = round(st.correlation(values, pop), 3)
    demography["price"] = round(st.correlation([r[8] for r in provinces], pop), 3)
    # population-weighted versions: weight each province by its 2025 population so
    # the result describes where people are, not the average province.
    demography["residual_w"] = weighted_corr(ranks([r[7] for r in provinces]), ranks(pop), weights)
    demography["tourist_w"] = weighted_corr(ranks([r[6] for r in provinces]), ranks(pop), weights)
    out = {
        "national": national,
        "province_count": len(provinces),
        # Construction bound: no province may have tourist stock above the park
        # that contains it, or the split would be meaningless there.
        "max_tourist_fraction_of_non_primary": round(max(r[6] / r[5] for r in provinces), 4),
        "correlations": {
            "price_vs_total_non_primary": corr(provinces, 8, 5),
            "price_vs_tourist_non_primary": corr(provinces, 8, 6),
            "price_vs_residual_non_primary": corr(provinces, 8, 7),
            "vacancy_2011_vs_2021": corr(persistence, 0, 1),
            "municipal_rent_vs_vacancy": corr(municipal, 2, 0),
            "municipal_rent_vs_sporadic": corr(municipal, 2, 1),
            "price_vs_tourist_from_counts": round(
                st.correlation(from_counts, [r[8] for r in provinces]), 3
            ),
            "population_growth_vs_residual": demography["residual"],
            "population_growth_vs_tourist": demography["tourist"],
            "population_growth_vs_price": demography["price"],
        },
        "municipal_n": len(municipal),
        "persistence_n": len(persistence),
        "weighting": {
            "why": (
                "An unweighted province correlation gives Teruel and Madrid the same "
                "say. Province figures therefore also report a rank correlation and "
                "the same pair weighted by stock or population, so a relationship "
                "that only holds among small provinces is visible instead of hidden."
            ),
            "province_tourist": {
                "pearson": corr(provinces, 8, 6),
                "spearman": rank_corr(provinces, 8, 6),
                "weighted_dwellings": rank_corr(provinces, 8, 6, [r[2] for r in provinces]),
                "weighted_population": rank_corr(provinces, 8, 6, [r[11] for r in provinces]),
            },
            "province_residual": {
                "pearson": corr(provinces, 8, 7),
                "spearman": rank_corr(provinces, 8, 7),
                "weighted_dwellings": rank_corr(provinces, 8, 7, [r[2] for r in provinces]),
                "weighted_population": rank_corr(provinces, 8, 7, [r[11] for r in provinces]),
            },
            "municipal_vacancy": {
                "spearman": rank_corr(municipal, 2, 0),
                "weighted_dwellings": rank_corr(municipal, 2, 0, [r[4] for r in municipal]),
            },
            "municipal_sporadic": {
                "spearman": rank_corr(municipal, 2, 1),
                "weighted_dwellings": rank_corr(municipal, 2, 1, [r[4] for r in municipal]),
            },
        },
        "population_growth": {
            "window": "2011-2021, census-aligned",
            "provinces_declining": sum(1 for r in provinces if population[r[0]] < 0),
            "residual": demography["residual"],
            "tourist": demography["tourist"],
            "price": demography["price"],
            "residual_weighted_population": demography["residual_w"],
            "tourist_weighted_population": demography["tourist_w"],
        },
        "provinces": [
            {
                "cpro": r[0],
                "provincia": r[1],
                "pct_no_principal": round(r[5], 2),
                "pct_turistica": round(r[6], 2) if r[6] is not None else None,
                "pct_residual": round(r[7], 2) if r[7] is not None else None,
                "price_eur_m2": r[8],
                "viv_por_1000_hab": r[9],
                "census_2021_pct_no_principal": round(r[10], 2),
            }
            for r in provinces
        ],
        "notes": (
            "Descriptive cross-section, not causal and not availability at a price. "
            "Unweighted correlations give every province or municipality the same say; "
            "the weighting block re-runs them with stock and population weights, where "
            "the tourist leg weakens noticeably while the residual and census legs hold. "
            "Share columns have different denominators: non-primary is over total "
            "stock, tourist is over non-primary stock, so the split multiplies them. "
            "That multiplication is checked against the published counts on every run "
            "(they agree to under 0.01 pp) and the count-based correlation is reported "
            "beside it, so a denominator change in the mart cannot pass unnoticed. "
            "Non-primary is a census use classification; 2021 vacancy is measured by "
            "electricity consumption, 2011 by census declaration. Census sporadic use "
            "is a second-home category, not tourist-registered stock: the municipal "
            "tourist-vs-rent test lives in the vut_rent_overlap artifact "
            "(levels_2024 Spearman +0.206, n=2,555) and is already claimed there."
        ),
        "_meta": ols.model_meta(__file__, ["data/processed/marts.duckdb"]),
    }
    out["_meta"].update({"price_year": YEAR_PRICE, "rent_year": YEAR_RENT})
    assert out["province_count"] > 40, "province cross-section too small to correlate"
    return out


def main() -> None:
    out = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    # Deliberately NOT manifest.record(): this is an exploration, artifacts/ is
    # gitignored, and a pinned hash for a missing file breaks fresh clones.
    c, n = out["correlations"], out["national"]
    print(
        f"national: {n['no_principal']:,} / {n['todas']:,} non-primary ({n['pct_no_principal']}%)"
    )
    print(
        f"corr(price, non-primary) = {c['price_vs_total_non_primary']:+.3f}; "
        f"tourist {c['price_vs_tourist_non_primary']:+.3f}; "
        f"residual {c['price_vs_residual_non_primary']:+.3f}"
    )
    print(
        f"municipal (n={out['municipal_n']}): rent vs vacancy "
        f"{c['municipal_rent_vs_vacancy']:+.3f}, vs sporadic "
        f"{c['municipal_rent_vs_sporadic']:+.3f}"
    )
    print(
        f"2011->2021 vacancy persistence r={c['vacancy_2011_vs_2021']:+.3f} "
        f"(n={out['persistence_n']})"
    )
    top = out["provinces"][:3]
    leaders = ", ".join(f"{p['provincia']} {p['pct_no_principal']}%" for p in top)
    print(f"highest non-primary: {leaders}")
    print(f"-> {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
