# National ZMRT register and cross-regional staggered DiD (design note)

Status: **design + data pipeline — no estimates yet.** The treatment register
is built (`scripts/fetch_zmrt_national.py` → `zmrt_municipios.parquet`); the
outcome needs the SERPAVI 2025 edition. This note records the identification
argument before any number is produced, per the project rule that causal
designs get their own review.

## Question and estimand

What is the effect of ZMRT (zona de mercado residencial tensionado)
designation under Ley 12/2023 art. 18 on municipal rent growth? The cap binds
new habitual contracts in designated municipalities (rent cannot exceed the
reference band / previous contract), so the estimand is the average treatment
effect on the treated (ATT) of designation on log municipal median rent.

## Why this design and not the earlier ones

- The 2022 national 2% cap applied to every contract nationwide — no
  cross-section, absorbed by year FE. Not identifiable.
- The migration IV and Saiz terrain designs were rejected on their own
  grounds (see `identification.md`); they stay closed.
- ZMRT designation is the one policy margin in this law with genuine
  cross-sectional, staggered variation: 1T2024 → latest, across all
  declaring CCAA. The Catalonia-only DiD
  (`catalonia_rent_control.md`) proved the template works (Design A: −3.8%
  rent, wild_p=0.001, clean pre-trends vs not-yet-treated Wave 2). This
design generalizes it to every declaring CCAA.

## Treatment register

`zmrt_municipios.parquet`: one row per (codigo, trimestre, boe_id). Built from
the BOE quarterly resolutions (machine-readable XML, pinned by hash). Quarter
assignment: quarter of the resolution date (`fecha_disposicion`), matching the
Catalonia convention (wave 2 declared 3T2024, effective on publication
2024-10-09 → 2024Q4). Declared-quarter vs effective-quarter is a disclosed
sensitivity, not a silent choice. Verified offline on the two pinned Catalonia
resolutions: 271 municipalities, 2024Q1–2024Q4, counts match the Catalonia
table (140 + 131).

Known coverage as of this note: Catalonia 271; País Vasco, Navarra, Galicia,
Asturias, Cantabria, Baleares, Canarias and others from 2025–2026
resolutions (fetched on `make fetch`; total ~317 municipios declared).

## Outcome

SERPAVI municipal median rent (ALQM2_LV_M_VC, €/m²/month, vivienda
colectiva), 2011–2024 pinned; 2025 edition published (MIVAU, includes Navarra
for the first time) — fetch URL update in `fetch_serpavi.py` is the open task.
Annual grain; treatment timing is quarterly, so first-treated-year = year of
the effective quarter (a 2024Q4 designation is "treated" in annual 2025).

## Design

Staggered adoption DiD on the annual panel municipio × year:

- Treatment: ever-ZMRT by year; cohorts by effective quarter.
- Controls: never-ZMRT municipalities in the same CCAA (active rental markets:
  ≥ N published annual rent observations 2019–2023, as in the Catalonia
  design). Secondary spec: not-yet-treated as controls (Callaway–Sant'Anna
  style), which is what made the Catalonia Design A pre-trends clean.
- FE: municipio + CCAA×year. CR1V SEs clustered by municipio + Rademacher
  wild-cluster bootstrap (seed fixed), per repo convention.
- Event study around first-treated year; pre-trend flatness reported, not
  assumed.

## Threats, honestly

1. **Selection into designation.** Designated municipalities are
   high-price/high-growth — the Catalonia Designs B/C showed positive
   pre-trends vs never-treated controls (+2.06, +1.45 t), i.e. treated
   markets were rising faster before the cap. This is why the primary
   specification uses not-yet-treated / within-CCAA controls and why
   pre-trend failure is a kill criterion, not a footnote.
2. **Anticipation.** Landlords may have raised rents before the designation
   took effect (2023–2024). Event-study leads test this.
3. **Annual outcome vs quarterly treatment.** A designation late in year t
   has little time to act before annual t+1 rent; cohort-by-quarter
   heterogeneity is reported.
4. **SERPAVI measures tax-deposited contracts** (new/rolling), not all
   listings; the cap binds contract rents, which is exactly the measured
   margin — but coverage gaps (small municipios) restrict the sample.
5. **Spillovers**: non-ZMRT municipalities in the same CCAA may absorb
   demand. Within-comarca FE (Catalonia Design D) is the sensitivity.

## First proof and kill criteria

First proof: run the design on Catalonia-only data that is already pinned
(271 treated, annual SERPAVI 2011–2024) as a pipeline smoke test, then on the
full national register once the 2025–2026 BOE resolutions and SERPAVI 2025 are
fetched. Observable result: ATT on log rent with wild-cluster p, event-study
pre-leads, and a sensitivity table across control definitions.

Kill criteria (any one stops the direction): event-study pre-leads fail in
all control specifications; ATT flips sign across control definitions; fewer
than ~50 non-Catalonia treated municipalities have SERPAVI coverage.

## Smoke-test record (2026-11, Catalonia-only register, annual outcomes)

Pipeline verified end-to-end on pinned data (register = 271 Catalonia
municipios, 2024Q1–2024Q4; outcomes SERPAVI 2011–2024 and IPVA 2011–2024;
999-rep wild bootstrap, seed 20261127):

| Outcome | TWFE β | ATT(g,t), within-CCAA | pre-trend placebo | ATT(g,t), all controls | pre-trend placebo |
|---------|-------:|----------------------:|------------------:|-----------------------:|------------------:|
| SERPAVI median rent (log) | −0.0067 (wild_p 0.181) | −0.0116 (se 0.0032, 322 ctrl) | −0.0033 (t −1.37) | −0.0137 (se 0.0017, 1,969 ctrl) | −0.0102 (t −6.82) |
| IPVA rent index (log) | +0.0117 (wild_p 0.009) | +0.00003 (se 0.0015, 20 ctrl) | +0.0014 (t 1.21) | −0.0052 (se 0.0006, 598 ctrl) | +0.0002 (t 0.29) |

Block bootstrap: refused on this sample by design — all treated markets sit in
one CCAA, so a cluster bootstrap cannot price treatment variance
(`block_note: single treated CCAA`). It becomes meaningful on the national
register, where several CCAAs carry cohorts.

Distributional margins (within-CCAA controls): the median is the
pre-specified headline outcome, and the P25/P75 columns are checks that the
artifact now runs alongside it.

| SERPAVI margin | ATT(g,t) | pre-trend placebo |
| --- | --- | --- |
| P25 | −0.15% | −0.19% (t −0.59) ✓ |
| median | −1.16% | −0.33% (t −1.37) ✓ |
| P75 | −0.72% | −1.09% (t −3.90) ✗ |

Reading: the bottom of the distribution barely moves — a cap on new-contract
rents has little to bite on cheap segments; the middle falls cleanly; the top
falls but its pre-trend fails, so that number is not usable on this sample.
The P75 placebo failure is exactly the contamination pattern the
all-controls variant shows, and is reported rather than dropped.

Specification curve (control scope × minimum control group 5/10/20, six
combinations): SERPAVI is negative in 6/6 specs, range −1.37% to −1.16%,
median −1.27%; IPVA splits 3/3 between ~0% (within-Cataluña scopes) and
−0.52% (all-controls scopes), median −0.26%. On this sample the minimum-control
axis is not binding (the control groups are far above every threshold), so the
curve's only real axis is the control scope — stated rather than presented as
six independent checks.

Mechanism check (treated split at median 2019→2022 rent growth, within-CCAA
controls): SERPAVI −1.10% in the slow half vs −1.24% in the fast half,
difference −0.14% (t −0.29); IPVA −0.03% vs +0.03%, difference +0.07%
(t 0.29). Right direction on the outcome where the cap binds, no separation —
the same honest "mechanism right-signed but indistinguishable" verdict the
terrain design earned, and a target for the national run's extra power.

Audit status: these figures are provisional pipeline output from
`artifacts/zmrt_national.json`, deliberately outside `make audit-docs` until
the national estimate passes review and gets a claim group (see the comment
in `scripts/audit_doc_numbers.py`).

Read (revised same session, after adding pre-period placebo cells): the
within-CCAA specification is the defensible one, and the pre-trend test says
so — it is flat on both outcomes (−0.33%, t −1.37; +0.14%, t 1.21), while the
SERPAVI all-controls variant fails its own placebo at −1.02% (t −6.82), i.e.
Cataluña rents were diverging from the national pool before designation. The
all-controls number therefore does not isolate the cap; the within-region
comparison does. On that comparison the smoke-test reading is: SERPAVI −1.16%
(cap moves new-contract rents), IPVA ~0 (stock index barely moves), both with
flat placebos.

Read (earlier, after replacing TWFE with group-time ATT): the
earlier SERPAVI/IPVA sign divergence was **a TWFE artifact, not a measurement
difference**. All 271 treated municipios sit in one CCAA, so with CCAA×year FE
the treated group largely defines its own FE cell and the TWFE coefficient is
attenuated or mis-signed. Group-time ATT cells use only not-yet-treated units
as controls (never-treated municipios and untreated Cataluña markets; an
already-treated control is impossible by construction), which yields a stable
negative SERPAVI estimate across both control scopes and an IPVA estimate near
zero within Cataluña (−0.5% nationally). That pattern is coherent — a cap on
new-contract rents moves the flow (SERPAVI) and barely moves a whole-stock
index (IPVA). Still not a finding: one post year, thin within-region IPVA
controls (20), 2×2 standard errors that do not absorb CCAA shocks, a
Catalonia-only register, and the review gate ahead.

## Outcome grain and timing: the register check (2026-11)

"Threats" names the outcome grain as make-or-break: SERPAVI is annual and is a
municipal reference rent, while designations land mid-year. Catalonia is the
one place where the policy's own register exists beside it, so
`run_register_outcome()` runs the **same** group-time ATT on the quarterly
Incasòl deposit register (`catalonia_rent_control.parquet`): wave 1 treated
from 2024Q2 (in force 16 March 2024), wave 2 from 2024Q4, controls are
not-yet-treated Catalan municipios, base quarter 2024Q1, 2019Q1–2026Q2. The
outcome is log monthly rent, so every figure below is log points converted to
percent (`att_pct` in the artifact; reading the raw ATT as a percentage
overstates it by ~0.25 pp at this magnitude).

| Sample and estimator | ATT | t | markets |
| --- | --- | --- | --- |
| SERPAVI annual, group-time ATT (the smoke test) | −1.16% | placebo t −1.37 | 271 |
| Register, all active markets, group-time ATT | −6.83% | −12.9 | 310 |
| Register, all active markets, TWFE | −5.79% | −8.3 | 310 |
| Register, balanced over 2023Q1–2026Q2, group-time ATT | −7.56% | −13.4 | 238 |
| Register, balanced, TWFE | −6.03% | −7.2 | 238 |

Three readings, all needed. The `t` column for the register rows is the
cell-level standard error; the sensitivity section below shows it is roughly
half the honest one, so read those rows as sign and size, not as precision.

**An implementation check.** On one sample this harness's ATT (−6.8%) and its
TWFE (−5.8%) sit in the same family as the repo's independently written
Catalan designs on the same register (Design A −3.79%, Design D −5.30%). They
do not agree exactly and should not: one is a cohort-time weighted ATT, the
other a single coefficient that admits already-treated comparisons. Agreement
in sign and order of magnitude is the point — a new estimator that produced a
different world would be a bug, not a discovery.

**A composition check, which the estimate survives and which is less clean than
it looks.** Control cells thin from 159 markets to about 46 as wave 2 becomes
treated, so an unbalanced panel could manufacture the trend. Restricting to the
238 markets that report in every quarter of the event window makes the estimate
*larger*, not smaller (−7.56% against −6.83%), and leaves the TWFE essentially
unchanged. The effect is not a composition artifact. But the balanced panel is
not pre-trend clean at the pre-registered base period (+1.49%, t +2.3; the full
sample's is +0.33%, t +0.5) — see the sensitivity section below. So the larger
balanced figure is a robustness note, not a second vote: it may not be cited as
corroboration of the unbalanced −6.83%.

**An outcome check, which bounds how the national number may be read.** The
same policy in the same region measures −7.6% on filed contract rents and
−1.2% on annual SERPAVI reference rents. That gap is not statistical noise; it
is the measurement. SERPAVI dilutes twice over: annually (a March designation
leaves a calendar-year average carrying pre-treatment months) and by
construction (a mean reference rent per m² is smoother than the mean of newly
filed contracts). The national SERPAVI estimate is therefore a **lower bound**
on what the policy did to filed rents, and `DIRECTIONAL_ONLY` in the smoke test
is a statement about clusters, not about whether anything happened.

Two disclosures, and the second is where the composition check earns its
place.

The horizon profile grows in the unbalanced panel (−4.6% at k = 0 to −12.0% at
k = 7), consistent with the repo's Catalan event study, so the effect is not a
one-quarter blip.

The pre-period placebos are the sharper issue. In the unbalanced panel, wave 2
shows a *negative* pre-trend at k = −4 (−5.2%, t −2.1, on 41 control markets) —
exactly the shape that would manufacture a negative post estimate. Balanced,
that cell falls to −1.8% (t −0.9) and the rest of wave 2 sits between −2.8% and
+1.8%. What remains significant is the opposite sign: wave 1 four quarters
before treatment is +4.7% (t +3.1), i.e. treated markets were rising *faster*
than controls before the cap. A pre-trend that runs against the result makes
the −7.6% conservative; a pre-trend that runs with it would be fatal, and that
is the one the unbalanced panel carried. Reading the pre-trends as "flat" would
have missed both facts.

## Sensitivity: base period, cluster level, matching (2026-11)

`register_sensitivity()` answers the three questions the review brief left
unchecked, on the same active-market panel the headline figure uses
(`register_quarterly.sensitivity` in the artifact). The point of the exercise is
that each axis *binds*: the earlier specification curve varied two knobs that
never changed anything on a single-CCAA sample.

**Base period.** A quarter before a wave goes live is when contracts are filed
or renewed to get in ahead of the cap, which would inflate the base and pull the
ATT away from zero. If that is what the 2024Q1 base holds, the estimate must
shrink as the base moves back.

| Base quarter | All active markets | Placebo t | Balanced | Placebo t |
| --- | --- | --- | --- | --- |
| g − 1 (pre-registered) | −6.83% | +0.5 | −7.56% | **+2.3** |
| g − 2 | −8.37% | +0.5 | −9.36% | **+4.4** |
| g − 3 | −6.72% | +0.9 | −6.29% | +0.8 |
| g − 4 | −7.85% | −1.9 | −5.98% | **−3.2** |

No monotone signature: the estimate wobbles between −6.7% and −8.4% rather than
decaying towards zero, and every base period keeps |t| above 10. The
anticipation hypothesis is therefore not supported — but the point estimate is
genuinely base-sensitive at the 1–2 pp level, and "the register says −6.83%"
should be read as "−6% to −8% depending on where the base is set". The balanced
panel fails the placebo at three of four base periods, mostly *with* the result
(a positive pre-trend makes −9% conservative) except at g − 4. That is the
balanced panel's problem, not the headline's.

**Cluster level.** The brief asked whether cell SEs are silently tiny. They are.
Resampling whole markets 200 times, the overall ATT's SD is 1.07 pp, so
t = −6.6 and the 95% interval is [−8.8%, −4.9%] — against the 0.55 pp, t = −12.9
the cell SEs implied. The gap is not a bug: the 16 cells reuse the same control
markets and the same two cohorts, so the aggregate is far less independent than
the variance sum `Σ w²·se²` assumes. The cell SE understates by roughly half.

| Blocks | Clusters | SE (pp) | t | 95% interval |
| --- | --- | --- | --- | --- |
| market | 310 | 1.07 | −6.6 | −8.8% to −4.9% |
| provincia | 4 | 0.39 | −18.2 | −7.5% to −6.1% |
| CCAA | 1 | refused | — | — |

Province is the finest level Catalonia offers here, and four clusters cannot be
resampled credibly — the draws are too lumpy and the SE too small, so it is
reported and not used. On a national register with several treated CCAAs the
CCAA block engages instead. Until then the market-level figure is the
conservative one and it is the one to quote. Note this weakens the precision
claim, not the sign: the interval still excludes zero by 4.9 pp.

**Matching on pre-growth.** Designated municipalities are fast-growing, so an
unmatched control group prices the cap against a slower counterfactual. Keeping
only untreated markets within a band of the cohort's own two-year pre-growth
(median growth at the base quarter):

| Band (log points) | All active markets | Controls/cell | Balanced |
| --- | --- | --- | --- |
| 0.10 | −5.81% | 35 | −6.76% |
| 0.20 | −6.57% | 48 | −7.18% |
| 0.40 | −6.66% | 54 | −7.69% |

Tightening the control pool to a tenth of a log point moves the estimate from
−6.83% to −5.81% and still clears |t| = 10. Selection on pre-growth accounts
for about 1 pp of a 7 pp effect, so the effect is not selection — but the
headline is the upper end of what matching supports, not the middle.

Taken together: the register says the cap moved filed rents by −6% to −8%, with
−5.8% the most conservative defensible figure once controls are matched and
−8.4% the largest the base period will give. The sign, the order of magnitude
and the flow-versus-stock comparison against SERPAVI all survive; what does not
survive is quoting a two-decimal number with a ±0.5 pp interval.

## Pre-registered verdict (fixed before the national run)

`verdict()` in `explorations/zmrt_national.py` reads the diagnostics and
returns one of five labels, mechanically:

| Condition | Verdict |
| --- | --- |
| no estimable headline cell | `NO_DATA` |
| headline pre-trend placebo fails (\|t\| > 1.96) | `NOT_IDENTIFIABLE_PRETREND` |
| fewer than 2 treated CCAAs | `DIRECTIONAL_ONLY` |
| ≥ 2 treated CCAAs, flat placebo, \|t\| ≥ 1.96 | `ESTIMATE_DETECTED` |
| ≥ 2 treated CCAAs, flat placebo, \|t\| < 1.96 | `ESTIMATE_NULL` |

Current smoke-test verdict: **`DIRECTIONAL_ONLY`** — treated CCAA clusters 1
< 2, so cluster inference is not available. Recording the rule now means the
national result cannot choose its own standard after the fact; the branch
tests pin each path.

Every `ESTIMATE_DETECTED` and `ESTIMATE_NULL` verdict also carries a
`precision` block — the 95% exclusion half-width (`1.96 × se`) and the
minimum detectable effect at 80% power (`2.802 × se`), plus which standard
error was used (CCAA block, or cell-level as a labelled fallback). A null is
therefore reported as a bound ("effects beyond ±X% are excluded") rather than
as an absence, the same standard `explorations/panel_saiz.py` applies to its
null. If the national run lands on `ESTIMATE_NULL` with a wide bound, that is
a statement about what this design cannot see, not about the policy.

## Independent review

Before any estimate merges into synthesis or an explorer page, this design
gets the same independent read as milestone 5 (`docs/review_brief.md`):
reviewer attacks the design, not the code; verdict SOUND / SOUND-WITH-CAVEATS /
OVERCLAIMED / UNSUPPORTED.
