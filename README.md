# Spanish housing: prices vs built stock vs people

**Core question:** how has the evolution of Spanish housing prices related to
the amount of housing stock built and to population / household growth —
nationally and by CCAA/provincia, 2001–2025?

**What the data shows.** Prices fell 36% in 2007–13 while the housing stock
grew in every region; they recovered through 2013–19 while the 20–34 cohort
shrank from 9.0M to 7.6M; and in 2021–25 they rose ~36% against rising rates
while households grew faster than dwellings in every region (0.24–0.87 net
dwellings per net new household over 2021–24). Households outran dwellings at the end of
the period — but both counts are net, and the dwellings-per-household ratio
includes second homes and vacant units, so it describes stock, not usable or
available homes. Everything here is descriptive; no causal claim is retained
(a commissioned design was withdrawn after independent review).

**Live explorer:** [vivienda.juanbenjumea.me](https://vivienda.juanbenjumea.me/).
The repository holds the Evidence explorer (DuckDB + Parquet), a reproducible
pipeline with pinned inputs, and an evidence-backed account of coverage and
limitations. Causal estimation and price forecasting are extensions, not v1.

## Start here

- [Vivienda en Europa](evidence/pages/europa.md) — EU comparisons of purchase prices, income, rent, living conditions and supply. `make europe-refresh` fetches and pins the inputs; `make europe` rebuilds offline.

- [Project plan](docs/project_plan.md)
- [Roadmap: causal, comparative, parcel-level](docs/roadmap.md) — three ambitious directions with first proofs and kill criteria (fetchers scaffolded: `fetch_zmrt_national.py`, `fetch_eurostat_nuts2.py`, `fetch_cadastre_all_capitals.py`)
- [Auditing other people's housing claims](docs/claim_audits.md) — quote verbatim, restate, recompute from pinned data; every "al día" figure and one national headline, checked (`make audit`)
- [Methods and interpretation](docs/methods.md)
- [Sources](docs/sources.md)
- [Reproducible setup](docs/reproducibility.md)
- [Data dictionary](docs/data_dictionary.md)
- [Exploration 01: boom-bust vs tightening](docs/explorations/boom_bust_vs_tightening.md)
- [Hypothesis 01: absorption ratio vs prices](docs/explorations/absorption_hypothesis.md) — verdict: descriptor, not a huge predictor
- [Panel: absorption with demand controls](docs/explorations/panel_adjusted.md) — adjusted description (CCAA + year FE, clustered SEs); attenuation is the finding
- [Quarterly credit timing](docs/explorations/panel_quarterly.md) — no mortgage lead once year effects are correctly absorbed (the old L3/L5/L6 shape was transform artifact); mortgage-rate changes co-move with appraisal growth within years (2022–24 inflation cycle — descriptive, not causal); supply unobservable at this frequency
- [Identification memo](docs/explorations/identification.md) — what a causal extension would take (scoping only: migration shift-share first, Saiz GIS second)
- [IV: migration exposure → prices](docs/explorations/iv_migration.md) — commissioned design A, **rejected on independent read** (exclusion fails; repaired flow design also rejected on inference grounds); kept as a documented negative result, removed from synthesis
- [Tourist intensity panel](docs/explorations/panel_tourist.md) — municipal null: tourist changes don't track price/rent accelerations (wild-p 0.49–0.96)
- [**Independent review brief**](docs/review_brief.md) — milestone-5 package (scope, reproduction, adversarial questions, disclosed limitations); **review completed; IV design rejected**
- [Saiz GIS probe](docs/explorations/saiz_gis_probe.md) — design B feasibility: full 52-provincia developable-land series, 2.6 GB / ~2 min from public Copernicus DEM; the memo's "data not in reach" was wrong
- [Land constraint vs the migration→price gradient](docs/explorations/panel_saiz.md) — null with precision: premise and direct-price checks null, mechanism right-signed but indistinguishable (high τ 0.41 vs low 0.32)
- [Terrain null survives the grain change](docs/explorations/panel_saiz_municipal.md) — municipal rerun (310 municipios, real starts/completions, 0.00–1.00 constraint spread): still null; Madrid leg can't deliver the replication (priced municipios span 0.00–0.25) and its one association is a centrality gradient in terrain clothing; design B left unbuilt
- [Affordability: years of income for 90 m²](docs/explorations/affordability.md)
- [Young-adult squeeze: collapse, refill, two household surges](docs/explorations/young_squeeze.md)
- [Credit cycle: the bust's other half](docs/explorations/credit_cycle.md)
- [Madrid vs Valencia: scarcity vs composition](docs/explorations/madrid_vs_valencia.md)
- [Housing access: stock is not availability; averages are not household burdens](docs/housing_access.md) — explorer `/acceso/`, separate vintages, arithmetic sensitivity checks and national EU-SILC burden marginals
- [Purchase scenarios: cash access and mortgage debt service](docs/purchase_scenarios.md) — explorer `/compra/`, explicit hypothetical inputs, no observed borrower claims
- [Model uncertainty: effect sizes, approximate ranges and zero-null tests](docs/uncertainty.md) — explorer `/incertidumbre/`, no bootstrap intervals invented
- [Physical-stock pilot: cadastral polygons, dates and areas](docs/cadastre_stock.md) — explorer `/stock/`, Sevilla capital plus Málaga/Granada/Córdoba capitals and Sevilla province; parcel-grouped records, explicit spatial coverage and no availability inference
- [Synthesis: the answer in one place](docs/synthesis.md)
- [Madrid capital vs corona: the south never recovered](docs/explorations/madrid_municipios.md)
- [Censo Anual probe](docs/explorations/censo_anual_probe.md)
- [SERPAVI probe](docs/explorations/serpavi_probe.md)
- [SERPAVI rents](docs/explorations/serpavi.md)
- [Reference band: what a municipal rent reference can discriminate](docs/explorations/serpavi_reference_band.md) — the published median/P25/P75 band is wide, structural rather than sampling noise, and usually overlapping its neighbours'
- [Tourist rents: municipal and provincial cross-sectional associations](docs/explorations/tourist_rents.md)
- [Provincial absorption panel](docs/explorations/panel_provincial.md) — 50 provinces × 2002–2025 (Censo Anual extension): negative everywhere, wild-robust nowhere — SERPAVI finds a weak BCN municipal cross-sectional association (0.16) and finds a positive provincial level association (Spearman 0.53), confounded with coastal demand — municipal rent-vs-sale wedge: DIBA cross-validated (Pearson 0.825), Barcelona yield 3.6% vs corona 4.6% median; rent-vacancy negative on ranks (−0.507) — municipal rents 2011–2024 nationwide (2,555 municipios at 2024), validated vs DIBA; highest-value data candidate
- [Catalonia rent-control zones: staggered DiD evaluation](docs/explorations/catalonia_rent_control.md) — explorer `/politica/`, Wave 1 vs not-yet-treated Wave 2 and vs never-treated active markets, wild-cluster p-values, event-study pre-trend failures disclosed (contract magnitudes anchored on Design A/D)
- [ES/PT/IE/EL housing cycle: Eurostat NUTS-2 comparison](docs/explorations/eurostat_comparison.md) — roadmap 3: HPI/permits/population, API-verified dimensions, Greece has no HPI
- [All-provincial-capitals cadastral stock](docs/explorations/cadastre_all_capitals.md) — roadmap 4a: 52-capital INSPIRE layer, per-capital stock/era summary, hard wrong-municipality guard
- [National ZMRT register + cross-regional staggered DiD](docs/explorations/zmrt_national.md) — roadmap 1a: all-CCAA BOE zone declarations → `zmrt_municipios.parquet`, DiD on SERPAVI/IPVA municipal rents; design note with smoke-test record, [review brief](docs/review_brief_zmrt.md) open
- [Public claim ledger](evidence/pages/afirmaciones.md) — explorer `/afirmaciones/`, eight load-bearing public claims reconciled against pinned marts, with definition bridges that explain why the same question yields different numbers
- [Distributional microsimulation on ECV 2025](evidence/pages/microsimulacion.md) — explorer `/microsimulacion/`, six static first-round scenarios (bono joven, targeted subsidy, −5% cap, 30% effort shield) over quintiles, aggregated cells only (no microdata released)
- [How many tourist dwellings are there, officially?](docs/explorations/vut_stock.md) — INE's experimental estimate from platform listings: 341,001 tourist dwellings (1.28% of census dwellings) in May 2026, with large local differences and explicit coverage limits
- [The two-group stock split, projected to 2040](docs/explorations/proh_households.md) — INE's own household projection (+2.11M households) puts 68% of growth in four CCAA and reproduces the lean-stock/fat-stock split (r −0.32, n=17); reported as an external input, not a forecast
- [Two official rent series, one divergence](docs/explorations/ipva_rent_index.md) — INE's IPVA vs SERPAVI at municipal grain: in the 2019–2024 matched sample the two tax-based measures broadly agree on the ordering of rent increases, but the median SERPAVI rise is nearly twice the IPVA rise
- [Valor de Referencia probe](docs/explorations/valor_referencia_probe.md) — all-municipio MBR/MBC modules, PDF-only, parked (reopens with design B)
- [Construction probe](docs/explorations/construction_probe.md) — licencias/ECB flows, app/PDF access with coverage gaps, parked
- [viv/1000 flatness is a two-group accident](docs/explorations/ratio_ccaa.md) — national ratio +7.8% hides a split: scarcity CCAA falling (−30 Madrid/Cataluña) vs overstock rising (+100–130 interior); price cross −0.39 (n=17, directional) — provincial population 2021–2025 reachable as static CSV; closes the 56945 block (2025 national = mart exact)
- [Barcelona: burdened metropolis, stretched corona](docs/explorations/barcelona_municipios.md)

## Setup and verification

Python 3.11+, `uv`, and `make` are required. Node/npm only for the Evidence app.

```bash
uv sync --group dev
make gates   # lint -> fetch -> build -> analysis -> verify -> audit -> test
```

`make gates` is not cheap: `fetch` hits 26 INE endpoints and re-pins every
raw byte, and `build` rebuilds the marts — together about 20 minutes on a
warm checkout, with `analysis` a few minutes more. Every published number is
re-checked on the way (claims, freshness, doc numbers, tests). CI runs the offline subset only (`make lint` + `make test`); run
the full gate locally before release.

Then, for the Evidence dev dashboard (Node/npm required):

```bash
make evidence-install
make evidence-dev
# open http://localhost:3000/ — Nacional, CCAA, comparisons, municipios
```

Starting dev automatically exports the existing DuckDB marts into Evidence's
browser-queryable data. After rebuilding the marts, restart dev to refresh it.
`/comparar/` compares two communities (or the national benchmark) over a shared,
inclusive year range. Inverted year selections are ordered automatically;
missing observations stay missing.
`/municipios/` drills into Madrid (valor tasado + population, 2005–2025)
and Barcelona (sale, rent, burdens, 2007–2024) with multi-municipality
selectors; the two metros use different sources and are read separately.
`/perfil/` brings census population/stock, rental history, standalone ADRH
income and the existing rent-income proxy into one code-keyed municipal profile. Each indicator keeps
its year and scope; missing values are not backfilled or replaced by regional
means. See [profile methods and coverage](docs/municipal_profile.md).
`/deficit/` compares household growth with completions and net stock growth
over calendar-year windows. Incomplete completions remain subtotals, not
exact gaps or missing-home counts; see [explainer methods](docs/deficit_explainer.md).
`/comparar-municipios/` compares two municipalities one measure at a time,
using only common published years and exposing excluded years; census context
remains a separate snapshot. It does not rank affordability or harmonize markets.
Key charts in `/reportaje/`, `/perfil/`, `/deficit/` and the municipal comparator
include collapsible
evidence panels: definition, coverage, pinned source versions, resolved SQL,
and CSV/JSON downloads of the current selection (not rounded chart labels).
`make evidence-build` produces a static site in `evidence/build/`.
See [reproducible setup](docs/reproducibility.md#evidence-explorer) for details.
For a focused check of a published number, use the project-local
[`audit-chart-evidence` skill](.agents/skills/audit-chart-evidence/SKILL.md).

The lightweight static alternative remains available via `make dashboard`
at port 8091 (binds to all interfaces).

`data/` artefacts are git-ignored and pinned by `data/input_manifest.json`
(SHA-256). Never edit `data/raw` by hand — re-run `make fetch`.

## Components

| Component | Current role |
| --- | --- |
| INE IPV (quality-adjusted index, base 2025) | Price *trend* by CCAA, 2007–; no provincial grain |
| MIVAU Estimación del Parque de Viviendas | Dwelling *counts* by provincia, 2001–2025, principal/no-principal |
| INE Padrón → ECP | Population to 2021 (provincia) / 2025 (CCAA); hogares 2021+; seam quantified |
| MIVAU valor tasado | Appraised €/m² *levels* (prov + CCAA), complement to IPV trend |
| INE ECV renta | Mean net household income (CCAA) → affordability in years of income |
| INE Hipotecas + Transmisiones | Mortgage volumes/tickets + transaction liquidity (credit cycle) |
| INE Turísticas (VTE) | Registered tourist dwellings, Dec snapshots from 2020 |
| ECP edad/tamaño + Censo 2011 | 20–34 cohort, 1-person households; 2011 vacancy/vintage splits |
| Municipios (Madrid + Barcelona) | Valor tasado + padrón (Mad); sale/rent/burdens via DIBA (BCN) |
| Padrón extranjeros (1998–2022) | Foreign stocks by provincia → `padron_extranjeros`; Bartik shares base |
| INE EM inmigración (2008–2021) | Foreign/Spanish inflows by provincia → `migra_anual`; demand-side data layer |
| INE IPC general (base 2021) | Monthly CPI, CCAA + Nacional → `ipc_anual`; deflator for real-terms levels |
| Evidence marts | `mart_ccaa_anual`, `mart_provincia_anual` + `dim_territorio` + `muni_*` |

Annual pre-2021 households (ECH) and the Censo 2021 anchor check are queued
sources — see [project plan](docs/project_plan.md). Missing cells stay missing.
All municipal €/m² are nominal unless stated; Madrid in 2025 euros: capital
−7.5%, Fuenlabrada −28.4%, Getafe −30.3%, Parla −38.1% real (2007–25).

## License

Code in this repository is released under the [MIT License](LICENSE). Data
retained from third-party publishers (INE, INE Portugal, MIVAU, Diputació de
Barcelona, datos.comunidad.madrid, Eurostat, ECB, Destatis, CSO Ireland)
remains © its publishers and is subject to their terms; see
[Sources](docs/sources.md) for terms and attribution.
