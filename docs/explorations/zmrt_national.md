# National ZMRT register and cross-regional staggered DiD (design note)

Status: **smoke-tested on a Catalonia-only register; the national run waits on
`make fetch`.** The treatment register is built
(`scripts/fetch_zmrt_national.py` → `zmrt_municipios.parquet`, 271 municipios,
one CCAA) and every estimator below runs end-to-end, so the note now carries
estimates as well as the identification argument — but they are a pipeline
check on one region, and the pre-registered verdict is `DIRECTIONAL_ONLY`.
Reviewed independently 2026-11; the reviewers' confirmed defects are fixed and
the rest are listed under "Independent review".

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
assignment: quarter of the resolution date (`fecha_disposicion`). That is not
the same as the first full quarter in force, and the difference is worth
stating because the two are easy to confuse: wave 1 was resolved 2024-03-14
and in force on 2024-03-16, so it is `2024Q1` in this register and `2024Q2` in
the Incasòl register's own `effective_quarter` column. Wave 2 (declared
3T2024, published 2024-10-09) agrees at `2024Q4` because the resolution fell
in Q4 anyway. Declared-quarter vs effective-quarter is a disclosed
sensitivity, not a silent choice — though it cannot be *run* on the current
register, which keeps only the resolution date.

Verified offline on the two pinned Catalonia resolutions: 271 municipalities,
counts match the Catalonia table (140 + 131). The `2024Q1–2024Q4` range label
covers two waves, not four quarters.

Known coverage: Catalonia 271, and that is all the pinned register holds.
Other CCAA designate from 2025-2026; those resolutions fetch on `make fetch`
and the total is **not known here** — earlier drafts of this note said "~317",
which no artifact, claim or script supports and which contradicts the 310
*ámbitos* the claim audit records. Treat any national total as unverified
until the MIVAU consolidated publication is fetched.

## Outcome

SERPAVI municipal median rent (ALQM2_LV_M_VC, €/m²/month, vivienda
colectiva), pinned 2011–2024. The 2025 and 2026 MIVAU publications are PDF
summaries; the machine-readable database is still 2011–2024 (see the
"Outcome-data correction" in `docs/roadmap.md`), so the annual window ends in
2024 and wave-1 cohorts have one post year. The lever for a second post year is
a `fetch_ipva.py` refresh, not the next SERPAVI vintage.
Annual grain; treatment timing is quarterly, so first-treated-year = year of
the effective quarter (a 2024Q4 designation is "treated" in annual 2025).

## Design

Cohort cells are keyed by **(year, CCAA)**, not by year alone. A year-keyed
cohort that spans two regions cannot be priced against within-region controls at
all — `_cell` needs one CCAA in the group — so every cell of that cohort
silently drops to the national pool, which is the specification this note
rejects on placebo grounds. On a sample that is one CCAA (the smoke test) the
two constructions are identical; the artifact is byte-identical apart from the
new `group_ccaas` label, which is how that equivalence is checked.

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
combinations): SERPAVI is negative in 6/6 specs, range −1.36% to −1.16%,
median −1.26%; IPVA splits 3/3 between ~0% (within-Cataluña scopes) and
−0.52% (all-controls scopes), median −0.26%. (These are converted from log
points like every other figure here: −1.37% was the raw coefficient read as a
percentage, which this document elsewhere warns against.) On this sample the minimum-control
axis is not binding (the control groups are far above every threshold), so the
curve's only real axis is the control scope — stated rather than presented as
six independent checks.

Mechanism check (treated split at median 2019→2022 rent growth, within-CCAA
controls): SERPAVI −1.09% in the slow half vs −1.23% in the fast half,
difference −0.14% (t −0.52); IPVA −0.03% vs +0.03%, difference +0.07%
(t 0.71). The difference's SE covers the two treated arms only: both halves
price the same control markets over the same (b, t), so the control mean
cancels and adding the two SEs would count it twice. Right direction on the outcome where the cap binds, no separation —
the same honest "mechanism right-signed but indistinguishable" verdict the
terrain design earned, and a target for the national run's extra power.

Audit status: the *artifact* is gated — `zmrt_national` sits in
`scripts/audit_claims.py`'s freshness list (47/47) and six of its values are
pinned as claims. The *document* is not: `docs/explorations/zmrt_national.md`
is excluded from `make audit-docs` for the reasons in
`scripts/audit_doc_numbers.py`, and no claim pins the four annual outcomes or
any register figure, so a wrong edit here passes the gate. Of 122 result-like
numbers in this note, 39 match no claim. Adding it to `COVERED_DOCS` needs an
allowlist per number; until then treat prose here as reviewer-checked, not
gate-checked.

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

| Sample and estimator | ATT | t | sample |
| --- | --- | --- | --- |
| SERPAVI annual, group-time ATT (the smoke test) | −1.16% | placebo t −1.37 | 140 treated / 322 control markets, of 2 119 in the panel |
| Register, all active markets, group-time ATT | −6.83% | −12.9 | 254 treated / 56 control markets (310 units) |
| Register, all active markets, TWFE | −5.79% | −8.3 | 310 units |
| Register, balanced over 2023Q1–2026Q2, group-time ATT | −7.56% | −13.4 | 213 treated / 25 control markets (238 units) |
| Register, balanced, TWFE | −6.03% | −7.2 | 238 units |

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
unchanged. The effect is not a composition artifact. Two caveats now attach to
it. First, the balanced filter conditions on reporting in every quarter of
2023Q1–2026Q2, and whether a landlord files in 2024–26 is plausibly affected by
the cap, so this is selection on a post-treatment variable even when it moves
the estimate the harmless way. Second, the panel thins the control pool to 25
markets per cell, against 56–159 unbalanced, so it is not a nested comparison.
Taken together the balanced number is a robustness note, not a second vote.

**An outcome check, which bounds how a national SERPAVI number may be read.**
In the one region where both exist, the same policy measures −7.6% on filed
contract rents and −1.2% on annual SERPAVI reference rents. Two explanations
fit that 5× gap and this artifact cannot separate them: the measurement (SERPAVI
dilutes twice, annually — a March designation leaves a calendar-year average
carrying pre-treatment months — and by construction, since a mean reference
rent per m² is smoother than the mean of newly filed contracts), and the sample
(310 active markets here against 2 119 in the annual panel, with a different
treated base: 254 against 140). The measurement story is the more plausible
one and it is *not* tested; the two legs differ in grain, sample and estimator
at once.

So the honest statement is conditional, and an earlier draft of this note made
it unqualified: **if** the national run reproduces the gap on comparable
samples, **then** a national SERPAVI estimate will sit well below what the cap
did to filed rents, and a small national coefficient would not be evidence the
policy did little. There is no national estimate yet and no sentence here
should be read as reporting one. `DIRECTIONAL_ONLY` in the smoke test is a
statement about clusters, not about whether anything happened.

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

A third fact, which this note previously left out while claiming to report it.
The group-time placebos above are one diagnostic; the TWFE event study reports
its own pre-leads, and they are not flat:

| Outcome | k = −5 | k = −4 | k = −3 | k = −2 |
| --- | --- | --- | --- | --- |
| SERPAVI median | — | — | +0.58% (t 1.90) | +0.79% (**t 2.41**) |
| SERPAVI P25 | — | −0.92% (**t −2.18**) | — | — |
| SERPAVI P75 | +1.05% (**t 3.27**) | +1.14% (**t 3.63**) | +1.22% (**t 3.85**) | +0.99% (**t 2.74**) |
| IPVA | −0.34% (**t −3.28**) | — | — | — |

For P75 every lead is significantly *positive*: treated markets sat above their
own pre-treatment path for four years, so the −0.72% post figure is measured
against an elevated base — and P75 is also the margin whose group-time placebo
fails (t −3.90). For SERPAVI median the two leads are positive and not
monotone (+0.58% then +0.79%, against a reference of zero at k = −1), which is
a level pattern rather than a trend, and it points the same way as the group-time
placebo at k = −2 once the two are read together (−0.25%, t −0.81, is the change
from k = −2 up to the base). The IPVA lead at k = −5 is negative and the post
IPVA coefficient is the mis-signed +1.18% the estimator choice fixed; both are
what a CCAA×year FE absorbing the treated group's own shock looks like.

The honest summary is not "flat on both outcomes". It is: the group-time
placebo aggregate is flat and does not distinguish cohorts, the TWFE leads are
not flat for P75 (dangerous sign) or P25 (−0.92%, t −2.18), and a single pooled
test cannot arbitrate between them. `verdict()` now lists any individual placebo
cell above 1.96 in `pretrend_cells` so the pooled number is not the only thing a
reader sees.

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

| Base quarter | All active markets | Placebo | Balanced | Placebo |
| --- | --- | --- | --- | --- |
| g − 1 (pre-registered) | −6.83% (t −6.6) | +0.33% (t 0.3) | −7.56% (t −6.6) | +1.49% (t 1.4) |
| g − 2 | −8.37% (t −6.9) | +0.36% (t 0.3) | −9.36% (t −7.9) | **+2.74% (t 3.0)** |
| g − 3 | −6.72% (t −5.0) | +0.46% (t 0.5) | −6.29% (t −4.3) | +0.43% (t 0.5) |
| g − 4 | −7.85% (t −5.7) | −0.97% (t −1.0) | −5.98% (t −5.1) | **−1.70% (t −2.0)** |

Every t in that table is the market-block bootstrap, not the cell SE. The
placebo aggregate is built by the same `_weighted` call as the post ATT, so its
cell SE carries the same independence assumption; the calibration section below
shows that repricing it does *not* change how often the gate fires, so the
bootstrap is used here for consistency with the estimate rather than as a fix. No monotone signature: the estimate wobbles
between −6.7% and −8.4% rather than decaying towards zero, and every base
period keeps |t| above 4. Both samples, all four bases. The anticipation
hypothesis is therefore not supported — but the point estimate is genuinely
base-sensitive at the 1–2 pp level, and "the register says −6.83%" should be
read as "−6% to −8% depending on where the base is set".

This paragraph was first written the other way, and the correction is worth
recording. On the cell SE the balanced panel appeared to fail its placebo at
the pre-registered base (+1.49%, t +2.3), and that was published here as a
retraction. On the honest SE the same cell is t +1.4 and it passes. What
survives is narrower: the balanced panel fails *with* the effect at g − 2
(+2.74%, t 3.0) — which is the base where it also reports its largest effect,
−9.36%, so the two cannot be separated — and fails *against* it at g − 4. The
unbalanced sample is flat at all four bases. Using an understated SE to retract
a robustness check is the same error as using it to claim precision, in the
opposite direction.

**Cluster level.** The brief asked whether cell SEs are silently tiny. They are.
Resampling whole markets 200 times, the overall ATT's SD is 1.07 pp, so
t = −6.6 and the 95% interval is [−8.8%, −4.9%] — against the 0.55 pp, t = −12.9
the cell SEs implied. The gap is not a bug: the 16 cells reuse the same control
markets and the same two cohorts, so the aggregate is far less independent than
the variance sum `Σ w²·se²` assumes. The cell SE understates by roughly half.

| Blocks | Clusters | SE (pp) | t | 95% interval |
| --- | --- | --- | --- | --- |
| market | 310 | 1.07 | −6.6 | −8.8% to −4.9% |
| provincia | 4 | refused | — | — |
| CCAA | 1 | refused | — | — |

Province is the finest level Catalonia offers here, and four clusters cannot be
resampled credibly. This table first reported the province SE (0.39 pp,
t −18.2) as "not used", which was the wrong call: an SE that shrinks as
information is destroyed is not a number that belongs in a table for a reader
to pick up, and 4 clusters is short under any rule of thumb. The bootstrap now
refuses below a floor of 10 blocks and says so in the artifact, and
`verdict()` treats a missing block SE as `DIRECTIONAL_ONLY` rather than falling
back to the cell t. Spain has 17 CCAA, so a national run clears the floor. Until
then the market-level figure is the conservative one and it is the one to
quote. Note this weakens the precision claim, not the sign: the interval still
excludes zero by 4.9 pp.

**Matching on pre-growth.** Designated municipalities are fast-growing, so an
unmatched control group prices the cap against a slower counterfactual. Keeping
only untreated markets within a band of the cohort's own two-year pre-growth
(median growth at the base quarter):

| Band (log points) | All active markets | t | Controls/cell | Placebo | Balanced |
| --- | --- | --- | --- | --- | --- |
| 0.10 | −5.81% | −10.5 | 35 | −0.49% (t −0.7) | −6.76% |
| 0.20 | −6.57% | −12.6 | 48 | −0.03% (t −0.0) | −7.18% |
| 0.40 | −6.66% | −12.8 | 54 | +0.36% (t 0.5) | −7.69% |

Tightening the control pool to a tenth of a log point moves the estimate from
−6.83% to −5.81% and still clears |t| = 10. Selection on pre-growth accounts
for about 1 pp of a 7 pp effect, so the effect is not selection — but the
headline is the upper end of what matching supports, not the middle.

The placebo column exists because a reviewer pointed out that the one
specification introduced to fix selection was the one specification never tested
against the design's own kill criterion. It now carries the same matched
controls and the same reverse long difference as the headline placebos. Two
things came out of adding it. The first version matched placebo cells on the
*reversed* difference, taking the covariate from the swapped t/b arguments, and
it duly manufactured a pre-trend of +3.10% (t 4.06) at exactly the sensitivity
the conservative reading depends on. That was a bug, not a finding, and it is
why the covariate is now computed from the base period explicitly (`pre_base`)
rather than from whatever the loop happens to pass. Matched correctly, the tight
calipers are flat, so the conservative −5.81% is licensed by a placebo that
passes. The one cell that does not is the balanced sample at band 0.40
(+1.58%, t 2.4), which nobody should be quoting.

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
null. Both the bound and the rule itself are measured against synthetic panels
with a known effect in the calibration section below. If the national run lands on `ESTIMATE_NULL` with a wide bound, that is
a statement about what this design cannot see, not about the policy.

## Calibration: does the instrument measure what it claims? (2026-11)

Every interval in this note, and the whole five-branch verdict rule, was argued
rather than measured. `explorations/zmrt_calibration.py` measures them: 300
synthetic panels per design with a known ATT, 12 CCAA, staggered cohorts in 2023
and 2024, never-treated controls, unit effects, a common trend and iid noise.
Controls are never treated and every treated market gets the same effect, so
this is the estimator's **best case** — a failure here cannot be blamed on the
design, and a pass here does not license the hard cases below.
(`artifacts/zmrt_calibration.json`, under the freshness gate.)

| True effect | Bias | True SD | Mean cell SE | Mean block SE | Coverage (cell / block) | Pre-trend gate fires |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | −0.0003 | 0.00797 | 0.00728 | 0.00777 | 91% / 91% | **10%** |
| −3.0% | −0.0003 | 0.00797 | 0.00728 | 0.00777 | 91% / 91% | **10%** |
| −7.0% | −0.0003 | 0.00797 | 0.00728 | 0.00777 | 91% / 91% | **10%** |

Five readings.

**The estimator is unbiased and its intervals are slightly narrow.** Bias is
0.03 pp. A nominal 95% interval contains the true effect 91% of the time; the
cell SE understates the true SD by 9% and the market/CCAA bootstrap by 3%. Both
figures are wrong in the same direction, both by less than the design's own
sloppiness elsewhere, and the bootstrap is the better of the two — which is why
this note quotes it wherever it exists.

**The MDE claim is honest.** The verdict reports `2.802 x se` as the 80%-power
minimum detectable effect; that comes to 2.18 pp here, and a true effect 1.38x
that size is detected 95% of the time, 3.2x it 100%. So the bound a null would
carry is not marketed.

**The pre-trend gate fires twice as often as its nominal rate, and repricing it
does not fix that.** On panels whose pre-period is flat by construction, the
pooled placebo exceeds |t| = 1.96 in 10% of draws, not 5%. Three measurements
locate it:

| Gate | P(fail) on a flat pre-period |
| --- | --- |
| pooled placebo, cell SE | **10%** |
| pooled placebo, cluster bootstrap SE | **10%** |
| one window per cohort (nearest the base), cell SE | **7%** |

Two explanations came to mind and both were tested; the second was wrong in an
instructive direction. The first — that the gate was mispriced — is ruled out by
the table above. The second was that the regional control pools were too thin
(five markets per region in this generator), and quadrupling them makes
everything *worse*, not better:

| Controls per region | Cell SE vs true SD | Block SE vs true SD | Coverage (cell/block) | Gate (cell) | Effect test size at τ = 0 |
| --- | --- | --- | --- | --- | --- |
| 5 | −8.7% | −2.5% | 91% / 91% | 10.0% | 7.3% |
| 20 | −19.4% | −10.6% | 88% / 87% | 13.7% | **10.0%** |

Two further experiments locate the mechanism, and the first one refuted the
explanation that wrote itself: if the shared *control* arm were the culprit, a
noiseless control arm should repair the rate. It does not.

| Design | Cell SE vs true SD | Block SE vs true SD | Coverage (cell/block) | Gate |
| --- | --- | --- | --- | --- |
| 5 controls, 2 cohorts | −8.7% | −2.5% | 91% / 91% | 10.0% |
| 20 controls, 2 cohorts | −19.4% | −10.6% | 88% / 87% | 13.7% |
| 20 controls, noiseless control arm | −10.8% | −2.7% | 91% / 91% | 13.0% |
| 20 controls, 4 independent cohorts | −29.3% | −6.6% | 86% / 91% | 11.0% |

Removing the control arm's noise halves the SE bias and leaves the gate at
13.0%, so the control arm is not the cause. Adding independent cohorts moves the
two instruments apart in opposite directions: the cell formula drifts further
(−29.3%) while the cluster bootstrap closes on the truth (−6.6%) and the gate
falls to 11.0%.

That is the whole story, and it is one sentence: **the cell SE is a within-cell
variance, and the aggregate treats a cohort's cells as independent draws when
they share the same markets and the same base period.** The gap therefore widens
with the number of pooled cells and with the precision of each cell — which is
why a bigger pool hurts. The cluster bootstrap captures the sharing, so it
converges as the number of independent groups grows, and the national run should
want many treated CCAAs for exactly that reason: at the rule's floor of two, the
bootstrap itself is 13% optimistic here.

The cost of getting this wrong is not confined to the pre-trend gate. At 20
controls the *effect* test's size reaches 10% at a true zero effect, against a
nominal 5% — an over-rejecting effect test is the failure mode this project
exists to avoid.

**Does a better variance estimator fix it?** Partly, and the way it fails is the
interesting part. The review brief asked whether a variance estimated *between*
cells — each cell as a cluster, `G/(G-1) · Σ w²(att_i − est)²` — would remove the
scaling. Three cohorts, 20 controls each, so there are six cells to estimate it
from:

| Design | Cell SE vs true | Between-cell SE vs true | Block SE vs true | Coverage (cell / between / block) |
| --- | --- | --- | --- | --- |
| constant effect | −20.9% | **−25.4%** | −8.9% | 87% / 84% / 92% |
| effects differ (−3%, −6%, −9%) | −20.9% | **+0.4%** | +41.1% | 87% / 94% / 99% |

The between-cell estimator is not a better default: with a constant effect it is
*worse* than the cell SE, because the cells barely differ and their dispersion is
the within-cell noise again, not the shared component. Where it does work it is
exact — when the cohorts genuinely differ, the dispersion it measures is real, and
it lands within half a per cent. The cluster bootstrap is the mirror image:
decent under a constant effect (−8.9%), badly conservative when effects differ
(+41.1%), because it cannot tell heterogeneity from noise either.

So the answer to the brief is: no single variance estimator is right, because the
question "is the dispersion between cells error or signal?" is not answerable from
the data. What is defensible is to report both and quote the **wider** interval
whenever they disagree materially, which is the price of not knowing — on the
register that means the market bootstrap (1.07 pp) over the between-cell figure
(0.75 pp) over the cell SE (0.55 pp). `se_between_cells` is reported alongside
`se` and `block_se` for exactly that comparison, and only when there are at least
four cells: with two it is the half-difference between them rather than a
variance, which on the annual outcomes would have produced a pre-trend t of −4.14
for SERPAVI against the pooled −1.37. That artefact is why the guard exists.

One more thing fell out. With three cohorts the gate priced by the bootstrap
fires on 7.0% of flat panels rather than 10.0%, and the four-cohort design on
11.5% — so part of the excess in the headline row is a two-cohort artefact of
this generator rather than a property of the test. On the evidence available the
honest summary of the gate is: 7–13% depending on design, against a nominal 5%.

What this means outside the note. The national register's control pools are
hundreds of markets, an order of magnitude past the 20 that already break the
formula, so its cell SE will be badly optimistic — which is why the register
section above quotes the market bootstrap (1.07 pp against the cell SE's 0.55 pp)
rather than the cell figure, and why every t here comes from the bootstrap
wherever one exists. The bootstrap is better and it is not a cure: it is 2.5%
optimistic with five controls and 13% with two cohorts at twenty. Precision in
this design should be read as an upper bound on precision, and the MDE as a
lower bound on what the design can detect.

One piece of the excess is the pooled statistic rather than the variance. A
cohort contributes two placebo windows that share the same base period and nest
inside each other, and the aggregate treats them as independent draws: gating on
one window per cohort drops 10% to 7% at five controls.

Two things follow, and the second is the reassuring one.

What a marginal failure *means* changes. A national run whose pooled placebo
lands at |t| = 2.1 is more likely a clean design mislabelled than a real
pre-trend, so the pooled statistic cannot carry the identification argument on
its own — which is why the artifact reports per-cell placebos
(`pretrend_cells`) and why the section above reads them cell by cell.

And the error runs in the safe direction. An over-rejecting *gate* withholds a
verdict it could have issued; it does not invent an effect. The failure mode the
project actually fears — a design that claims a cap worked when it did not —
would be an over-rejecting *effect* test, and that one is measured at 6.3% in
the null row above against a nominal 5%. The gate is biased towards
`NOT_IDENTIFIABLE_PRETREND`, which is the label that costs the author, not the
reader.

`verdict()` now prices the gate with the cluster bootstrap whenever the design
can afford one, and reports which was used (`pretrend_test`). That is for
consistency with the estimate it gates, not because it repairs the rate: it
does not. The threshold stays at 1.96 — widening it until 10% became 5% after
seeing the measurement is exactly the post-hoc standard the pre-registration
exists to prevent. The rate is disclosed instead, here and in the roadmap.

**The cluster floor is total, not gradual.** With four regions the bootstrap
refuses every time, `ESTIMATE_DETECTED` is never reachable (265 of 300 runs end
`DIRECTIONAL_ONLY`, the other 35 on the pre-trend gate), and the estimator's
true SD doubles to 0.0148 — the information really is thinner. Refusing is the
honest answer, but it is worth knowing that a small-sample national run would
produce no verdict at all rather than a weak one.

What this does **not** cover, and the national run must: absent or late
never-treated controls, more than two cohorts, markets entering and leaving the
panel, anticipation, and the outcome measurement itself. The calibration prices
the machinery; Spain is not in it.

## Independent review

Before any estimate merges into synthesis or an explorer page, this design
gets the same independent read as milestone 5 (`docs/review_brief.md`):
reviewer attacks the design, not the code; verdict SOUND / SOUND-WITH-CAVEATS /
OVERCLAIMED / UNSUPPORTED.

**First pass, 2026-11** (`docs/review_brief_zmrt.md`), two read-only reviewers,
one on estimator and inference, one on whether the prose matches the artifacts.
Verdict: **SOUND-WITH-CAVEATS on the arithmetic, OVERCLAIMED in four sentences.**
122 result-like figures checked, six wrong and all small; the register's
coefficients reproduced independently to 6 dp. What was actually broken, and
what happened to it:

| Finding | Disposition |
| --- | --- |
| The aggregate SE treated the cells as independent; the market bootstrap says it is ~2× too small | Fixed in the code comment and measured in `register_sensitivity`; every t in this note that rests on an aggregate is now the bootstrap one where it exists |
| The same understated SE was used to *retract* the balanced panel | Withdrawn above; the balanced panel passes at the pre-registered base |
| `att_by_pregrowth`'s difference SE counted the shared control mean twice | Fixed: the control arm cancels, only the treated arms vary (−1.09% vs −1.23%, t −0.52) |
| `verdict()` raised `KeyError` instead of `NO_DATA` when `att_gt` returned an error | Fixed, with a test |
| A missing pre-trend was reported as "pre-trend flat" | Fixed: an untestable pre-trend is `NOT_IDENTIFIABLE_PRETREND` |
| No block SE fell back to the cell t while keeping the cluster label | Fixed: `DIRECTIONAL_ONLY` |
| The pooled placebo cannot see a cohort moving with the effect | `pretrend_cells` now lists any placebo cell above 1.96; the rule itself is unchanged, because adding a test after seeing which cell fails is the post-hoc standard pre-registration exists to stop |
| The TWFE event-study pre-leads were in the artifact and in no document, though this note promised them | Reported above |
| `n_ccaa: 1` read as a Catalonia-only sample when the control pool was all-Spain | Renamed to `n_ccaa_treated` / `n_ccaa_sampled` (1 and 17) |
| `prefer_same_ccaa` silently fell back to national controls whenever a cohort spanned two CCAAs — i.e. for every year in which two regions designate at once, which the national register will be full of | Fixed at the cause: cells are keyed by **(year, CCAA)** (`_cohort_groups`), so each region keeps its own untreated markets and the comparison never degrades because somewhere else also capped rents. `national_pool_cells` now reports the cells that fall back for the honest reason — the region's own pool was below the floor |
| The matching specification had no placebo — the one spec introduced to fix selection was the one never tested against the kill criterion | Added, and it earned its keep within the hour: the first version matched on the reversed difference and manufactured a +3.10% (t 4.06) pre-trend. Corrected, the tight calipers are flat, so −5.81% is licensed |
| The block bootstrap engaged at 4 clusters and returned an SE *below* the cell SE (0.39 pp) — precision improving as information is destroyed | Refuses below 10 blocks and says so; `verdict()` treats a missing block SE as `DIRECTIONAL_ONLY`. Resampled duplicates no longer clear size floors the real markets cannot (`n_treated_distinct` / `n_controls_distinct`) |
| "~317 declared" had no artifact behind it | Removed |
| Spec-curve range and mechanism halves were quoted in log points as percentages | Corrected |

Still open, and named rather than fixed:

- **The caliper is 0.10–0.40 log points of two-year growth**, i.e. 10–40 pp of
  cumulative growth, which is coarser than "coarsened exact" suggests, and the
  cohort is matched at its *median* pre-growth rather than market by market.
- **Cluster resampling still over-corrects above the floor.** Ten or more blocks
  get a priced SE, but on synthetic panels of the national shape the resampled
  SE ran ~59% above a Monte-Carlo truth whenever whole cohorts dropped out of
  some draws: `_overall_att` silently renormalises over the surviving cohorts,
  so the estimand moves between draws. The floor and the distinct-market floors
  stop the worst of it; the renormalisation is still there.
- **Small-cluster behaviour is refused, not fixed.** Below the floor the
  bootstrap declines to price variance rather than reporting an SE that shrinks
  as clusters are removed. The better tool is a wild-cluster bootstrap-t, which
  already exists for the TWFE path and is not wired into the group-time
  aggregate.
- **Within-comarca FE**, named as the spillover sensitivity at the top of this
  note, is implemented nowhere.
- **Power.** Wave-1 cohorts have one post year on SERPAVI. The reviewers both
  asked whether the first national estimate is worth reviewing at all; the
  pre-registered rule answers it with a bound rather than a promise, and
  `mde_80pct_power` carries the number.
