# ES/PT/IE/EL housing cycle: Eurostat NUTS-2 comparison (roadmap 3)

Status: **price and population legs answered provisionally from the live API
(2026-11-29); not yet pinned through the fetch manifest.** The permits leg is
still unfetched. See "Provisional comparison" for exactly what is and is not
established.

## What it is

`scripts/fetch_eurostat_nuts2.py` pulls three annual series for Spain,
Portugal, Ireland and Greece from the Eurostat JSON-stat API;
`explorations/eurostat_comparison.py` aggregates NUTS-2 regions to country
level, indexes each series to 2010 = 100, and reports the
boom–bust–tightening arc per country (`artifacts/eurostat_comparison.json`).

| Layer | Dataset | Verified dimensions |
| --- | --- | --- |
| House price index | `prc_hpi_a` | `purchase=TOTAL`, `unit=I15_A_AVG`; national only |
| Building permits (dwellings) | `sts_cobp_a` | `indic_bt=BPRM_DW`, `cpa2_1=CPA_F41001_X_410014`, `s_adj=NSA`, `unit=THS` (thousands of dwellings, scaled to dwellings in the comparison) |
| Population, 1 January | `demo_r_d2jan` | `unit=NR`, `age=TOTAL`, `sex=T`; NUTS-2, one vintage per year (Portugal: NUTS 2024 from 2014, NUTS 2021 before) |

## Provisional comparison (2026-11-29, live API, not manifest-pinned)

`make fetch` cannot run in this environment, so the numbers below were read
directly from the Eurostat JSON-stat API through a read-only web connector.
That path truncates every response in its metadata tail, so only the `value`
object — which sits at the head — is recoverable. Three things make the
recovery trustworthy rather than hopeful:

- The 2015 base year lands at index 5 in all three countries with a value of
  exactly 100.00, which is what `unit=I15_A_AVG` requires; annual series with
  a known `sinceTimePeriod` make index ↔ year unambiguous.
- Portugal's 2025 value (263.85, i.e. +163.9% since 2015) matches howto.pt's
  independent reading of the same Eurostat index (100 → 263.9).
- Spain's 180.60 (+80.6%) matches Spanish press reporting of the same series
  ("un 81% entre 2015 y 2025… casi la mitad que en Portugal, 164%").

**House price index, 2015 = 100 (Eurostat `prc_hpi_a`, national):**

| | 2010 | trough | 2015 | 2025 | bust 2010→trough | recovery 2015→2025 |
| --- | --- | --- | --- | --- | --- | --- |
| Spain | 134.55 | 96.24 (2013) | 100 | 180.60 | −28.5% | +80.6% |
| Portugal | 107.36 | 93.09 (2013) | 100 | 263.85 | −13.3% | +163.9% |
| Ireland | 105.96 | 76.04 (2012) | 100 | 197.19 | −28.2% | +97.2% |
| Greece | — | — | — | — | no HPI reported | — |

**Population, 1 January (Eurostat `demo_r_d2jan`, national):**

| | 2015 | 2025 | change |
| --- | --- | --- | --- |
| Spain | 46.43 M | 49.13 M | +5.8% |
| Portugal | 10.40 M | 11.39 M | +9.6% |
| Ireland | 4.68 M | 5.44 M | +16.3% |
| Greece | 10.82 M | 10.37 M | −4.1% |

Read together, the three survivors of the euro-area housing bust diverge in
the tightening phase far more than they did in the bust itself. Spain and
Ireland fell almost identically (−28.5%, −28.2%) and Portugal barely a third
as much (−13.3%); but from 2015 Portugal's prices more than double Spain's
increase (+163.9% against +80.6%), and Portugal's population grows twice as
fast (+9.6% against +5.8%). Ireland sits between the two on prices with by far
the fastest population growth (+16.3%). Greece is the mirror image: population
down 4.1% and no price index at all, so it cannot be placed on this axis.

What this is not: it is not the analysis the module runs. The permits leg —
dwellings authorised per head, the supply side of the same comparison — needs
`sts_cobp_a`, whose relevant `cpa2_1`/`unit` codes sit in the truncated part of
the payload; Eurostat's CSV projection, which would sidestep that, is refused
outright by the connector. NUTS-2 grain is likewise unavailable here, and the
series are national. So the deliverable is two legs of three, national grain,
with a documented recovery method and two independent cross-checks — enough to
state the divergence, not enough to explain it.

Nothing here can be pinned to an artifact while the fetch cannot run, so
`tests/test_eurostat_comparison_doc.py` checks the arithmetic instead: every
percentage in the two tables must still follow from the index or level printed
beside it, and every figure the summary paragraph repeats must still be in its
table. That catches a row edited without its neighbour. It cannot tell you
whether Eurostat's figures are right — that is what the fetch is for.

To make any of this citable: run `make fetch` on a networked machine. That pins
all three datasets with manifest hashes, and `explorations/eurostat_comparison.py`
then writes the same comparison with the permits leg included. These provisional
figures should be replaced, not cited.

## Verified against the live API (2026-11)

The dimension codes were checked against the API rather than assumed, and
three guesses were wrong: building permits need `CPA_F41001_X_410014`
(residential buildings except residences for communities; plain
`CPA_F41001` returns no cells) with `unit=THS` (thousands of dwellings), the
HPI unit is `I15_A_AVG` (not `I15`), and `prc_hpi_a` carries a `purchase`
dimension. Greece's geo code is `EL`, and **Greece reports no HPI
to Eurostat at all** (both `EL` and `GR` return an empty category), so the
price leg covers ES/PT/IE and Greece enters only through permits and
population. A `geo=ES` filter returns only the country aggregate, so the
fetch drops geo filters and the analysis keeps ES/PT/IE/EL prefixes.

## Comparability rules

- NUTS-2 rows are summed per country/year from one complete NUTS vintage
  (Portugal: NUTS 2024 preferred, NUTS 2021 before 2014); each sum must equal
  the published national total or the comparison fails loudly. 2-character
  country rows are used only where the dataset publishes no complete regional
  detail (`prc_hpi_a`, early years). Summing both levels or overlapping
  vintages would double count, and unit tests pin both guards.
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
