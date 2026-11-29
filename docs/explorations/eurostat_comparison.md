# ES/PT/IE/EL housing cycle: Eurostat NUTS-2 comparison (roadmap 3)

Status: **fetcher and analysis written and unit-tested offline; the series
fetch on `make fetch`.** No cross-country number is quoted here yet.

## What it is

`scripts/fetch_eurostat_nuts2.py` pulls three annual series for Spain,
Portugal, Ireland and Greece from the Eurostat JSON-stat API;
`explorations/eurostat_comparison.py` aggregates NUTS-2 regions to country
level, indexes each series to 2010 = 100, and reports the
boom–bust–tightening arc per country (`artifacts/eurostat_comparison.json`).

| Layer | Dataset | Verified dimensions |
| --- | --- | --- |
| House price index | `prc_hpi_a` | `purchase=TOTAL`, `unit=I15_A_AVG`; national only |
| Building permits (dwellings) | `sts_cobp_a` | `indic_bt=BPRM_DW`, `cpa2_1=CPA_F41001`, `s_adj=NSA`, `unit=NR` |
| Population, 1 January | `demo_r_d2jan` | `unit=NR`, `age=TOTAL`, `sex=T`; NUTS-2 |

## Verified against the live API (2026-11)

The dimension codes were checked against the API rather than assumed, and
three guesses were wrong: building permits need `CPA_F41001` (not `F41001`),
the HPI unit is `I15_A_AVG` (not `I15`), and `prc_hpi_a` carries a
`purchase` dimension. Greece's geo code is `EL`, and **Greece reports no HPI
to Eurostat at all** (both `EL` and `GR` return an empty category), so the
price leg covers ES/PT/IE and Greece enters only through permits and
population. A `geo=ES` filter returns only the country aggregate, so the
fetch drops geo filters and the analysis keeps ES/PT/IE/EL prefixes.

## Comparability rules

- NUTS-2 rows are summed per country/year; 2-character country rows are used
  only where the dataset publishes no regional detail (`prc_hpi_a`). Summing
  both levels would double count, and a unit test pins that.
- Indices are rebased to 2010 = 100 (falling back to the earliest available
  year when 2010 is absent), so levels are never compared across different
  index definitions.
- Eurostat permits and population are *sources* differences from INE
  viviendas terminadas and Padrón/ECP: the comparison is a same-methodology
  contrast across countries, not a splice of Spanish series.

## What it is not

No causal claim, no forecast. A country-level cycle comparison cannot say
whether Spain built too much or too little: it can only show whether Spain's
arc looks like its peers' under one harmonised definitional choice.
