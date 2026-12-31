# Boom-bust vs tightening: two Spanish housing regimes

Computed by `explorations/boom_bust_tightening.py` from the pinned marts
(raw output: `artifacts/exploration_01.json`, git-ignored). Descriptive
co-movements only — no causal claims.

## Nacional snapshots

| año | IPV | €/m² libre | viv/1000 hab | viv/hogar |
| --- | --- | --- | --- | --- |
| 2007 | 83.2 | 2,056 | 531.7 | — |
| 2013 | 53.5 | 1,495 | 543.6 | — |
| 2019 | 69.3 | 1,641 | 562.7 | — |
| 2021 | 73.3 | 1,658 | 563.9 | 1.436 |
| 2025 | 100.0 | 2,128 | 551.6 | 1.383 |

## Regime 1 — bust (2007–2013): prices fall, stock doesn't

Every CCAA added dwellings, yet IPV fell 23–46%. The quality-adjusted index
fell *further* than appraisal levels almost everywhere (Cataluña −45.5% vs
−29.2%) — consistent with composition shift toward cheaper stock/areas, not
just cheaper homes. Per-capita stock rose in 14/17 CCAA (overbuilding +
depopulation, extreme in Galicia +49 and Castilla y León +46 per 1,000) but
*fell* in Cataluña, Madrid and Balears: population kept growing there even
as prices collapsed. Steepest price falls hit the big demand-collapse
markets (Cataluña, Aragón, Madrid, −42 to −46%); thinnest falls the interior
(Extremadura −23%).

## Regime 2 — tightening (2021–2025): households outrun construction

**Every CCAA added fewer net dwellings than net households**
(0.24–0.87 net dwellings per net new household over 2021–24: stock from
end-2020 to end-2024, households from start-2021 to start-2025). Tightest:
Murcia (0.24), Comunitat Valenciana (0.25), Canarias (0.25), Cataluña (0.30) — gaps this small are
ties, not rankings (ECP household noise plus modelled stock flows swamp
second decimals). Loosest: Asturias
(0.87, on a small household increase). Nationally viv/hogar fell
1.44→1.38 and viv/1000 fell 564→552 while IPV rose ~36%. From 2021 each
viv/hogar point pairs stock at 31 December of the previous year with 1-January
households; 2011 and 2014–2020 keep their own reference dates.

The cross-section is suggestive but not mechanical: Balears (+€1,147/m²) and
Madrid (+€1,009) combined mid-range absorption (0.51/0.50) with high demand;
Extremadura (+€76) barely moved despite 0.60. Prices reflect *who wants to
live where and with what credit*, not just unit counts — the next layer is
household size/age structure (ECP age detail is already fetched in raw JSON)
and, for levels-vs-incomes, household incomes (ECV, now in the CCAA mart —
see the affordability note).

## Update: the overhang was one-fifth brand-new (`censo2011_vintage`)

2011 vacant stock by construction vintage: **22.3% built 2002–11** (768k
unsold boom flats), 29.4% from the 1960s–70s, the rest older. The bust
overhang was mostly *old* vacancy plus a new fringe — except in the boom
belt: Almería 45%, Toledo 42%, Guadalajara 39%, Alicante 33%, Castellón
29% of vacant stock brand-new. Where the cranes were, the overhang was
unsold product; elsewhere, structural vacancy.

## Update: splitting the per-capita ratio (numerator vs denominator)

`viv/1000` moves from both sides. Exact split, Nacional (construction
effect holds population at the base year; the two terms sum to Δ exactly):

| Window | Δ viv/1000 | construction | population |
| --- | --- | --- | --- |
| 2007–2013 | +11.9 | +35.1 (+1.59M dwellings) | −23.2 (+1.93M people) |
| 2021–2025 | −12.3 | +8.0 (+0.38M dwellings) | −20.3 (+1.74M people) |

The bust's per-capita "overhang" rose *despite* 1.9M more people, because
completions outran them. The tightening is the mirror: construction never
went negative (+380k), but 1.74M more people diluted it more than four to
one — the 2021–25 shortfall is arithmetically a denominator story, which is
why it fits every CCAA at once.

## Limits of this cut

- 2021–2024 absorption uses ECP households (resident, family dwellings) vs
  MIVAU stock (all dwellings incl. second/vacant): ratio <1 partly reflects
  household shrinkage (fewer people per home), not pure shortage.
- CCAA grain hides Madrid-city vs Meseta, coast vs interior dynamics.
- No income/credit variables yet — affordability proper is out of reach.
