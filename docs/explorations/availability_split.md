# What the non-primary housing stock is made of

Censo 2021 classifies **30.4%** of the dwelling stock (**8,087,092** dwellings,
of 26,623,708) as non-principal. That label is not a synonym for empty and not a
measure of supply. Two populations sit inside it with opposite geographies:

- **tourist-registered dwellings** (INE VTE, 2024) sit where the valuation price
  is high;
- the **rest** of the non-principal stock sits where the price is low and where
  the population is shrinking.

The vacancy figure usually quoted (Censo 2021, electricity consumption,
**3,828,307** dwellings) is a subset of this stock, not a synonym for it.

## Definitions, and the denominator trap

`share_no_principal` is non-principal over **total** stock.
`share_turistica_no_princ` is tourist-registered over **non-principal** stock.
The split below multiplies them, so both series are shares of total stock and
they sum to the non-principal share. Comparing the two published ratios
directly makes tourist stock look larger than the park that contains it.

That multiplication is checked on every run against the published counts in the
same mart (`100 × viv_turisticas / viviendas_total`): they agree to under
**0.01 pp**, and the count-based correlation is identical. The largest
tourist/non-principal ratio in the cross-section is **0.246**, far from the
boundary where the construction would break.

## What the cross-section shows

Fifty provinces with a published 2025 valuation price. Correlations are
descriptive; none of them is causal or an availability-at-a-price measure.

| Pair | Unweighted | Rank | Weighted by stock | Weighted by population |
|---|---|---|---|---|
| tourist share vs price | **+0.397** | +0.454 | +0.299 | +0.212 |
| residual share vs price | **−0.700** | −0.715 | −0.710 | −0.714 |

The asymmetry matters. The residual leg is robust to weighting and slightly
stronger; the tourist leg is carried by small provinces, so it describes the
average province rather than where most dwellings or people are. Municipal
grain behaves differently — there tourist share vs rent is **+0.216**
unweighted on the municipalities with a positive census total (**2,358** of
the 2,555 paired) and strengthens to **+0.279** when weighted by dwellings — so
the fragility is a province-grain property, not a property of the finding.

At municipal grain, with **2,274** municipalities that publish a SERPAVI rent
for 2024: vacancy share vs rent **−0.442** (**−0.527** weighted by dwellings),
and census sporadic use **−0.165**. Sporadic use is a second-home category, not
tourist-registered stock; the tourist test at that grain lives in
[the tourist-and-rents note](vut_rent_overlap.md) (**+0.206**, 2,555
municipalities) and is claimed there.

## Four independent checks

1. **Construction** — the ratio split equals the published counts (above).
2. **Snapshot month** — the tourist measure is a single August snapshot, and
   August is when tourist dwellings peak in cheap coastal towns. Recomputing
   2024 levels from each published month gives **+0.214** (February),
   **+0.206** (August) and **+0.198** (November) on an identical sample of
   2,555 municipalities; the peak month is the weakest, the opposite of the
   artefact concern.
3. **Direction** — if tourist stock raised rents, an earlier increase should
   predict a later one. Between 2020–22 and 2023–24 it does not: municipalities
   where tourist stock fell still grew rents **+5.21%** (median) against
   **+5.43%** where it rose, net rank correlation **−0.023**.
4. **Demography** — population change 2011–2021, census-aligned, does not use
   the price series: residual share **−0.713** (**−0.688** population-weighted)
   and tourist share **+0.446** (**+0.178** weighted). **31** of the 50
   provinces lost population in that window.

Vintage persistence: 2011 and 2021 vacancy order the provinces almost the same
(**+0.697**), despite different instruments (census declaration versus
electricity consumption), so the geography is not a 2021 artefact.

## Limitations

- Price is **valor tasado** (valuation base), not transaction prices. No
  independent provincial price series exists in this repository, so the
  province result cannot be re-identified with another dependent variable.
- Provinces are unweighted unless stated; the weighting columns exist precisely
  because that choice changes the tourist reading.
- The tourist measure is INE's register estimate, not licences, and it is
  single-month (see check 2).
- Nothing here establishes direction between tourist use and prices. The
  timing test finds no leading relationship, which is not evidence of no
  effect: licences and under-registration are not observed.

## Reproduce

`make analysis` runs `explorations/availability_split.py`, which writes
`artifacts/availability_split.json` (git-ignored) and is registered for
freshness. `make audit` pins the numbers above as claims.
