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
  rent, wild_p=0.001, and pre-leads the artifact labels `mixed_pretrends` — 1 of
  7 above |t| = 1.96, not flat). This
design generalizes it to every declaring CCAA.

## Treatment register

`zmrt_municipios.parquet`: one row per (codigo, trimestre, boe_id). Built from
the pinned Catalonia BOE resolutions. The snapshot keeps the historical
resolution-quarter labels, which agree with the quarters of legal effect for
these two waves. That is not the same as the first full quarter in force:
wave 1 was resolved 2024-03-14
and in force on 2024-03-16, so it is `2024Q1` in this register and `2024Q2` in
the Incasòl register's own `effective_quarter` column. Wave 2 (declared
3T2024, published 2024-10-09) agrees at `2024Q4` because the resolution fell
in Q4 anyway. Declared-quarter vs effective-quarter is a disclosed
sensitivity, not a silent choice — though it cannot be *run* on the current
register, which keeps only the quarter label.

Verified offline on the two pinned Catalonia resolutions: 271 municipalities,
counts match the Catalonia table (140 + 131). The `2024Q1–2024Q4` range label
covers two waves, not four quarters.

Known coverage: Catalonia 271, and that is all the pinned register holds.
Other CCAA designate from 2025-2026; `make fetch` rebuilds only the pinned
Catalonia snapshot. For research, `scripts/fetch_zmrt_national.py --boe-dir DIR
--output FILE` reads the expanded set of local BOE XMLs and preserves
partial-municipality scopes without writing the pinned snapshot. The national
total is **not known here** — earlier drafts of this note said "~317",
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
  style), which kept most of Design A's pre-leads below |t| = 1.96 without
  making them flat (1 of 7 above the line; the artifact says `mixed`).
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
   demand, which contaminates a next-door control and biases the comparison
   towards zero. Implemented two ways, both reported: the within-comarca FE
   specification (Catalan Design D) and a pair of control scopes — neighbours
   only versus other comarcas only. Neither reproduces the bias the threat
   predicts; the sensitivity battery has the numbers.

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

Audit status, in two halves that are easy to confuse. The *artifact* is gated:
`zmrt_national` and `zmrt_calibration` both sit in `scripts/audit_claims.py`'s
freshness list (48/48), the register figures are pinned as claims (1283/1283 hold
across the ledger), and the calibration numbers are pinned by
`tests/test_zmrt_calibration.py` — a test that fails when the artifact moves,
which protects the same thing from the other side. Four of the register readings
are also on the *public* claim ledger, as reconciliation bridges on
`C6_catalonia_rent_cap`.

The *document* is only partly gated. It is still outside `make audit-docs`:
measured with that gate's own extractor, this note carries **over 900 numeric
tokens, more than 400 of them distinct**, so covering it through that gate means
pinning or allowlisting them one at a time — and an allowlist spanning a whole
document checks nothing. (The bounds are deliberate: an exact census would have
to be edited on every prose change, which is how a number stops being read. A
test enforces that the counts have not dropped below what is claimed here.) What
exists instead is a deliberately narrower contract,
`tests/test_zmrt_national_doc.py`: **69 hand-listed figures** — the ones an
argument depends on, out of the 400-odd distinct values this file contains — plus
table checks against the artifacts: the spillover battery, the base-quarter
battery, the two matching comparisons, the aggregate-SE family, the calibration
batteries, the ρ family's ranges and the A2 table. Each cell is resolved from the
artifact and required to appear in the prose, so an artifact that moves, or a
sentence edited to a different number, fails a gate rather than waiting for a
reviewer to notice. The A2 rows are matched whole rather than as bare numbers,
because `8 of 200` was satisfied by any stray 8 until a reviewer showed it. The
hand-listed count is asserted against the pin list itself, so this paragraph
cannot overstate its own coverage.
Everything else remains reviewer-checked, and every limit above
is a measured number rather than a plausible one — an earlier version of this
paragraph claimed 122 tokens with 39 unmatched, borrowed from a review instead of
computed, which is exactly the failure the gate exists to catch.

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

**Spillover, measured in the direction the threat predicts.** If a capped
market's displaced demand lifts rents next door, a next-door control is
contaminated and the ATT shrinks towards zero. So the comparison is rebuilt with
the control pool defined by comarca, and the prediction is directional: the
same-comarca row should be the *smallest* in magnitude.

| Sample | Control pool | ATT | t | thinnest cell |
| --- | --- | --- | --- | --- |
| all active | within CCAA (headline) | −6.83% | −12.87 | 42 |
| all active | same comarca only | **−7.23%** | −13.34 | 37 |
| all active | other comarcas only | −7.17% | −12.23 | 10 |
| balanced | within CCAA | −7.56% | −13.44 | 25 |
| balanced | same comarca only | −7.74% | −13.29 | 23 |
| balanced | other comarcas only | −7.56% | −13.44 | 25 |

The next-door comparison is the *largest* of the three, not the smallest, so
contamination is not what the estimate is made of — the fall the threat predicts
does not appear. Two caveats keep that from being a clean pass. The
outside-comarca row rests on ten controls in its thinnest cell against the
baseline's 42, so it is the weakest evidence of the three. And in the balanced
sample the outside-comarca pool cannot clear the floor at all, so that row falls
back to all controls and simply equals the baseline — `scopes` is one entry long,
identical to the headline row. That is a check that could not run, not a check
that passed, which is why the balanced-row comparison carries no information and
the full-sample one does the work.

The fixed-effects version agrees. Adding comarca×quarter FE to the TWFE
regression (Catalan Design D) moves the coefficient from −5.79% to **−5.73%**
(t −8.01), identified off the 26 comarcas that hold both treated and untreated
markets (193 treated). In the balanced sample it moves −6.31% (t −7.77) over 17
mixed comarcas. Absorbing the local shock leaves the estimate where it was.

That specification now carries its own placebo, which is the pre-trend the pooled
one cannot see. The same fit runs on pre-treatment quarters only, with the cap
dated four quarters early and only the first wave flagged: **+1.12% (t 1.77)**
on the full sample, +1.09% (t 1.61) balanced. It passes at 5%, and its sign is
the useful part — a positive local pre-trend attenuates a negative ATT rather
than manufacturing one, so the within-comarca estimate is if anything
conservative. The margin is thin (1.77 against 1.96) and this is now the weakest
residual in the register block, so it is reported rather than rounded into a
pass. It is not a lone number either: the group-time placebo cell that dates the
same cohort four quarters early gives +2.65% with SE 1.49%, which is t 1.77 as
well. Two estimators, one magnitude.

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
the estimate the harmless way. Second, the panel thins the control pool to 25 markets per cell, against a
per-cell pool of 42–159 unbalanced (the 56 in the table above is a sample total,
not a pool), so it is not a nested comparison.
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
| SERPAVI median | +0.12% (t 0.40) | +0.36% (t 1.30) | +0.58% (t 1.90) | +0.79% (**t 2.40**) |
| SERPAVI P25 | −0.31% (t −0.70) | −0.91% (**t −2.18**) | −0.68% (t −1.65) | −0.24% (t −0.53) |
| SERPAVI P75 | +1.05% (**t 3.27**) | +1.14% (**t 3.63**) | +1.22% (**t 3.85**) | +0.99% (**t 2.74**) |
| IPVA | −0.34% (**t −3.28**) | +0.05% (t 0.49) | +0.03% (t 0.28) | −0.08% (t −0.89) |

Every cell is reported, and each is `100·(exp(β) − 1)`. An earlier version of
this table used a dash wherever a lead existed but was not significant, which in
a table whose point is that the leads are *not* all flat reads as suppression:
the median's two smallest positive leads were the ones left out.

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
| g − 1 (pre-registered) | −6.83% (t −6.64) | +0.33% (t 0.31) | −7.56% (t −6.55) | +1.50% (t 1.42) |
| g − 2 | −8.37% (t −6.89) | +0.36% (t 0.34) | −9.36% (t −7.82) | **+2.78% (t 2.95)** |
| g − 3 | −6.72% (t −4.97) | +0.46% (t 0.52) | −6.29% (t −4.32) | +0.44% (t 0.47) |
| g − 4 | −7.85% (t −5.70) | −0.97% (t −1.04) | −5.98% (t −5.04) | **−1.68% (t −2.00)** |

Both columns of each sample are `100·(exp(att) − 1)`: the artifact stores the
post ATT pre-converted as `pct` but the placebo aggregate only as a raw log
point, and an earlier version of this table converted the first and not the
second.

Every t in that table is the market-block bootstrap, not the cell SE. The
placebo aggregate is built by the same `_weighted` call as the post ATT, so its
cell SE carries the same independence assumption; the calibration section below
shows that repricing it does *not* change how often the gate fires, so the
bootstrap is used here for consistency with the estimate rather than as a fix. No monotone signature: the estimate wobbles
between −6.7% and −9.4% across the two samples rather than decaying towards zero,
and every base period in every sample keeps |t| above 4. The anticipation
hypothesis is therefore not supported — but the point estimate is genuinely
base-sensitive at the 1–2 pp level, and "the register says −6.83%" should be
read as "−6% to −9% depending on where the base is set".

This paragraph was first written the other way, and the correction is worth
recording. On the cell SE the balanced panel appeared to fail its placebo at
the pre-registered base (+1.50%, t +2.3), and that was published here as a
retraction. On the honest SE the same cell is t +1.4 and it passes. What
survives is narrower: the balanced panel fails *with* the effect at g − 2
(+2.78%, t 2.95) — which is the base where it also reports its largest effect,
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
| shared cohort arm, ρ = ½ (derived) | 2 groups | 1.17 | −6.0 | −9.0% to −4.7% |
| shared cohort arm, ρ = 1 (bound) | 2 groups | 1.56 | −4.5 | −9.6% to −3.9% |
| cell SE (ρ = 0) | 16 cells | 0.55 | −12.9 | −7.9% to −5.7% |

The last three rows are one family, from the assumption that a cohort's cells are
independent (ρ = 0) to the assumption that they are one draw (ρ = 1). Between
them sits ρ = ½, which is not a free parameter: a cell differences the same
markets against a shared base period, so two cells of a cohort share exactly one
noise draw against each cell's own two. Measured on synthetic panels, the three
land at 8.7–29.3% *under* the true SD with 84–91% coverage, within −8.4% to
+4.3% with 90–96%, and 1.4–22.1% over with 94–98%.

Two independent routes then agree on the register: the derived ρ = ½ figure is
1.17 pp (t −6.0) and resampling whole markets gives 1.07 pp (t −6.6), a 10% gap
between a closed form and a bootstrap that never speak to each other. So the
honest claim is **t ≈ −6, |t| between 4.5 and 12.9**, not −12.9 and not a
bracket that reaches zero. The effect is large, negative and distinguishable
from zero at every point in the family; the two-decimal precision was the
optimistic end.

That agreement used to be inherited from annual stand-ins. It is now measured on
this artifact's own structure: `register_shape` rebuilds 310 synthetic markets
over 2019Q1–2026Q2 with waves in 2024Q2 and 2024Q4, which reproduces the sixteen
post cells and six placebo cells exactly. There the cell SE is 53.4% short of the
true SD and its interval covers **64.5%**, the derived figure is −1.5% with
**94.0%** and the market bootstrap +4.7% with **95.5%**. The two legs the claim
rests on both hold on the shape it is made about.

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

That matching was still cohort-level, one band around each cohort's *median*
pre-growth, so a market at the edge of its cohort's distribution was priced
against a counterfactual drawn from the middle of it. The brief asked for it
market by market; the battery now runs both. Each treated market is compared only
with controls in its own bin of two-year pre-growth, width equal to the band, and
bins are weighted by the treated markets they hold so a bin of one cannot outvote
a bin of forty:

| Band (log points) | Cohort median | Market by market | Bins | Treated dropped | Placebo t |
| --- | --- | --- | --- | --- | --- |
| 0.10 | −5.81% (t −10.46) | −6.68% (t −13.26) | 63 | 115 | −0.22 |
| 0.20 | −6.57% (t −12.64) | −7.04% (t −14.08) | 48 | 51 | +0.68 |
| 0.40 | −6.66% (t −12.77) | −6.34% (t −12.66) | 32 | 21 | −0.65 |

Every band moves by under a point, every placebo passes, and the balanced sample
behaves the same way (−7.36 / −7.74 / −7.18, placebos inside 1.64). So the caliper
was not doing quiet work: the selection story the matching was introduced to fix
is answered at the market level too. The honest cost is the `treated_dropped`
column. At a tenth of a log point 115 treated markets have no stratum with three
controls in it, and dropping them is the price of the comparison rather than a
detail — which is why it is published beside the estimate instead of behind it,
and why the wider bands are the ones to quote.

Taken together: the register says the cap moved filed rents by −6% to −8%, with
−5.8% the most conservative defensible figure once controls are matched and
−9.4% the largest the base period will give. The sign, the order of magnitude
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
| block SE replicates carried < 0.90 of the reported weight, or the coverage was never recorded | `DIRECTIONAL_ONLY` (amendment A1) |

Current smoke-test verdict: **`DIRECTIONAL_ONLY`** — treated CCAA clusters 1
< 2, so cluster inference is not available. Recording the rule now means the
national result cannot choose its own standard after the fact; the branch
tests pin each path.

Every `ESTIMATE_DETECTED` and `ESTIMATE_NULL` verdict also carries a
`precision` block — the 95% exclusion half-width (`1.96 × se`) and the
minimum detectable effect at 80% power (`2.802 × se`), plus which standard
error was used — always the CCAA block, because a missing block SE is
`DIRECTIONAL_ONLY` and never reaches this block. A null is
therefore reported as a bound ("effects beyond ±X% are excluded") rather than
as an absence, the same standard `explorations/panel_saiz.py` applies to its
null. Both the bound and the rule itself are measured against synthetic panels
with a known effect in the calibration section below. The block SE now arrives
carrying its own caveat: `block_weight_mean`, `block_weight_min` and
`block_cohort_drops` travel inside `precision`, so a reader sees that the SE
prices replicates which renormalised over the cohorts they kept. The threshold is
deliberately *not* applied to the verdict — tightening a pre-registered rule after
measuring the number it acts on is the post-hoc standard the pre-registration
exists to prevent.

**Amendment A1 (2026-11), recorded before the national run.** That last sentence is
now the older reading. The rule was amended while the national data did not exist:
a block SE is priced for the verdict only when its replicates carried at least
**0.90** of the reported estimand's weight on average, and a block SE with no
recorded coverage is refused outright, the same way a missing placebo is. Two
reasons make it a tightening rather than a loosening. The measured drift is not
small — 62.6% mean coverage at the twelve-cluster national shape, every draw
losing a cohort — so the SE the rule was acting on was partly the variance of a
different estimand. And the direction of the error is known: that drift is what
made the resampled SE run far above Monte-Carlo truth in the calibration, so
using it was not conservative, it was noisy in a way nobody had priced. The floor
leaves a design whose clusters are not its cohorts able to price its own variance,
and refuses one whose clusters double as cohorts — which is the position the
national register may well be in, since a region that designates alone is a
cohort of one.

That last clause can be turned into a forecast instead of a worry, because it
needs only a cluster count. Spain has **17 CCAA**, and a bootstrap draw omits any
given region with probability `(1 − 1/17)^17 = 35.7%`, i.e. it appears in 64.3% of
draws. A region that designates alone therefore disappears from 35.7% of draws —
and if it is the region holding
most of the treated markets, those draws carry a small fraction of the reported
weight, well under the 0.90 floor. So the floor is cleared only by draws that keep
the largest designating region *and* enough of the others: the national run's
expected verdict is `DIRECTIONAL_ONLY`, whatever the point estimate turns out to
be. That is arithmetic on the cluster count, not a simulation result, and it is
the answer before the fetch rather than after it. If the national register turns
out to have many designating regions of similar size, the forecast weakens in
proportion — which is exactly what the recorded coverage will show, and why it is
recorded rather than assumed.

**Measured, not only derived: the national shape.** The arithmetic above says
what the floor will do; `national_shape` in the calibration battery now runs it —
seventeen CCAA, Cataluña holding 271 of the 411 treated markets, five other
regions declaring a handful each and five declaring the second wave, 200 panels.
Three results, the third of which the forecast did not anticipate.

- **The estimand is fine.** Mean ATT −6.98% against a −7% truth: nothing about the
  national shape biases the point estimate.
- **A1's coverage, measured: 70.2%** of the reported weight per replicate on
  average — identical in all 200 panels, because it is a property of the cluster
  and cohort geometry rather than of the data. The 0.90 floor is met in **none**
  of them, so the verdict prints `DIRECTIONAL_ONLY` 151 times and
  `NOT_IDENTIFIABLE_PRETREND` 49 times, and never an estimate label.
- **The cluster route is worse here than the SE it was meant to repair.** Block
  coverage is **73.5%** against the cell SE's **87%**, with the block SE
  understating the true SD by **41.8%** against the cell's **22.8%**. At the
  national shape, then, the block bootstrap does not merely fail to price the
  design; it is the least reliable of the two.

That last line matters beyond this note: it is a third, independent reason to keep
the cluster route out of the verdict, alongside the CR1 cancellation and the A1
refusal, and it is measured on the shape the national run will actually have
rather than inferred from twelve-cluster batteries.

**And one route does hold at that shape.** The same 200 panels price the
aggregate six ways:

| Pricing | vs true SD | Coverage |
| --- | --- | --- |
| cell SE (ρ = 0) | −22.8% | 87.0% |
| ρ = ¼ | −14.5% | 91.5% |
| **ρ = ½ (derived)** | **−6.9%** | **95.0%** |
| ρ = 1 (bound) | +6.7% | 95.5% |
| between-cell | −56.5% | 53.5% |
| market-block bootstrap | −41.8% | 73.5% |

The derived aggregate is the only route that holds nominal coverage at the shape
the national run will have — and it is not the route the rule prices, because the
verdict's priced SE is the block bootstrap. A1 was argued from a measurement in
which no route held; at the national shape one does.

Coverage is not the same question as what the rule would then *say*, so the rule
is applied to those same 200 panels twice: once as it stands, once with the
derived aggregate wherever the block bootstrap stood. As it stands it refuses 151
panels at τ = −7% (`DIRECTIONAL_ONLY` under A1); with the derived aggregate 189
are labelled `ESTIMATE_DETECTED`.

**Wherever the bootstrap stood is two places, and the first version of this
measurement said one.** The pre-trend gate is priced by the cluster bootstrap
too, and leaving that t in place while substituting only the effect SE yielded a
number that looked reassuring and was wrong: 49 gate failures under both readings,
which got written up here as "identifiability was never a pricing problem". It
is: the gate's false-failure rate on these flat panels is 9.5% priced by the
cell SE, 5.5% by the derived aggregate and 24.5% by the block bootstrap. A2
substitutes the derived gate too — the pooled placebo is the same aggregate under
another name, `t_shared_arm` — and the failure count falls from 49 to 11. The
correction is recorded rather than silently applied, because the arithmetic was
only wrong by one substitution and the conclusion it supported was wrong by a
lot.

| A2 measured on the national shape | Result |
| --- | --- |
| `ESTIMATE_DETECTED` at a true zero | 8 of 200 (4.0%) |
| `ESTIMATE_DETECTED` at −2.18 pp, the block SE's MDE | 130 of 200 (65.0%) |
| `ESTIMATE_DETECTED` at −2.56 pp, A2's own MDE | 152 of 200 (76.0%) |
| pre-trend failures, gate priced by ρ = ½ | 11 of 200, against 49 under the block gate |
| A2's own 80%-power MDE | **2.56 pp** |
| the refused block SE's MDE | 1.60 pp |

One reading caution: `mean_derived_se` in the artifact is not a second route
agreeing with `mean_shared_se`. The ρ = ½ aggregate of the cells *is* the
estimator's `se_shared_arm`, bit for bit, so the two columns are one computation
reported under two names — each is the right name in its own block, and treating
their agreement as corroboration would be a mistake.

So A2 does not buy its power with false positives — 4.0% against the 5% the
threshold promises, and 4.2% of the panels that pass the gate — and it does not
leave identifiability alone either: pricing
the gate at ρ = ½ is the second thing it changes, and the effect is to stop
rejecting 38 panels the block-priced gate was failing for a reason that lives in
the bootstrap's renormalisation rather than in the pre-period. What it costs is
resolution: the derived aggregate is 60% wider than the block bootstrap, so the
effect the old MDE called detectable is caught 65.0% of the time, and even at its
own 2.56 pp MDE the 2.802 constant delivers 76.0%, not 80%. **That is the trade
the review gate has to price: nominal size, a 2.56 pp MDE, and a gate that stops
failing panels it should pass — against a rule that currently makes no precision
claim at all.** The rule is unchanged, and the decision is recorded as the gate's
rather than taken here. If the national register turns
out to have many designating regions of similar size, the forecast weakens in
proportion — which is exactly what the recorded coverage will show, and why it is
recorded rather than assumed.

If the national run lands on `ESTIMATE_NULL` with a wide bound, that is
a statement about what this design cannot see, not about the policy.

## Calibration: does the instrument measure what it claims? (2026-11)

Every interval in this note, and the whole five-branch verdict rule, was argued
rather than measured. `explorations/zmrt_calibration.py` measures them: 300
synthetic panels per design — 200 for the four rows that carry extra computation
— with a known ATT, 12 CCAA, staggered cohorts in 2023 and 2024, never-treated
controls, unit effects, a common trend and iid noise. Controls are never treated
and every treated market gets the same effect in every row but one, so these are
the estimator's **easy cases**: a failure here cannot be blamed on the design,
and a pass does not license the hard cases below. The exception is the
`hetero_three_cohorts` row, which prices what happens when the cohorts differ on
purpose. Every design draws from one seed, so the rows are paired panels rather
than independent experiments — which is why `bias` and `true_sd` repeat down the
table, and is variance reduction, not three confirmations. A 200-draw row puts a
±2 pp band on a rate near 10%; none of the rates below carries its interval, and
that is the one place where this note asserts about a measurement rather than
reporting one.
(`artifacts/zmrt_calibration.json`, under the freshness gate.)

| True effect | Bias | True SD | Mean cell SE | Mean block SE | Coverage (cell / block) | Pre-trend gate fires |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | −0.0003 | 0.00797 | 0.00728 | 0.00777 | 91% / 91% | **10%** |
| −3.0% | −0.0003 | 0.00797 | 0.00728 | 0.00777 | 91% / 91% | **10%** |
| −7.0% | −0.0003 | 0.00797 | 0.00728 | 0.00777 | 91% / 91% | **10%** |

The readings that follow: the point estimate, the MDE, the gate, the variance
estimators, and then the gate's power at the shape this note actually uses.

**The estimator is unbiased and its intervals are slightly narrow.** Bias is
0.03 pp. A nominal 95% interval contains the true effect 91% of the time; the
cell SE understates the true SD by 9% and the market/CCAA bootstrap by 3%. Both
figures are wrong in the same direction, both by less than the design's own
sloppiness elsewhere, and the bootstrap is the better of the two — which is why
this note quotes it wherever it exists.

**The MDE label is honest for the effect test and optimistic for the rule.** The
verdict reports `2.802 × se` as the 80%-power minimum detectable effect, which is
2.18 pp here. Run at exactly that effect, the effect test clears |t| ≥ 1.96 in
78.7% of panels — so 2.802 is not a marketed number. The *rule* reached
`ESTIMATE_DETECTED` in 70.7% of panels before amendment A1, because it also
required the pre-trend gate to pass, and the gate fails on 10% of flat
pre-periods; the nine-point gap was the gate's false-failure rate taking its cut.
**Under A1 the rule reaches that label in none of them**, and this is the most
consequential number in the section: every calibrated design is twelve clusters
with one cohort per cluster, so the block SE's replicates never carry the 0.90 of
reported weight the amendment requires, and the rule lands `DIRECTIONAL_ONLY`
(270 of 300) or on the pre-trend gate (30). The |t| test still fires 78.7% of the
time at the advertised MDE — that measurement is untouched and is what
`detection_rate` reports — but a statistic is not a verdict. Reading A1 honestly
therefore means accepting that **this design, at any shape the calibration
covers, can currently produce no priced verdict at all**. That is accepted rather
than pending: a design whose cohorts are its clusters cannot price its own
variance, and the rule reports that instead of borrowing an SE from a different
estimand. What was declined is recorded next to what was adopted — pricing the
verdict with the market bootstrap, which the register's own battery calibrates at
95.5% coverage — so the choice can be re-argued from evidence rather than
rediscovered.

The national run therefore still has an output, and it is worth saying what it
is: the point estimate, its t, the event study, the whole sensitivity battery,
and a verdict reading `DIRECTIONAL_ONLY` with the coverage that produced it. The
label is the least informative object in that package, which is what a
pre-registered rule is for once it has learned it cannot price the number it
would have to act on. (1.38× the MDE is detected 94.7% of the time by the test
and 85.0% by the rule; 3.2× it, 100% and 90.0%.)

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

| Controls per region | Cell SE vs true SD | Block SE vs true SD | Coverage (cell/block) | Gate (cell) | \|t\| test size at τ = 0 |
| --- | --- | --- | --- | --- | --- |
| 5 | −8.7% | −2.5% | 91% / 91% | 10.0% | 9.0% |
| 20 | −19.4% | −10.6% | 88% / 87% | 13.7% | **12.7%** |

Two further experiments locate the mechanism, and the first one refuted the
explanation that wrote itself: if the shared *control* arm were the culprit, a
noiseless control arm should repair the rate. It does not.

| Design | Cell SE vs true SD | Block SE vs true SD | Coverage (cell/block) | Gate |
| --- | --- | --- | --- | --- |
| 5 controls, 2 cohorts | −8.7% | −2.5% | 91% / 91% | 10.0% |
| 20 controls, 2 cohorts | −19.4% | −10.6% | 88% / 87% | 13.7% |
| 20 controls, noiseless control arm | −10.8% | −2.7% | 91% / 92% | 13.0% |
| 20 controls, 4 independent cohorts | −29.3% | −6.6% | 86% / 90% | 11.0% |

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
want many treated CCAAs for exactly that reason. The bootstrap is not immune to
the same problem, only later to it: it is 2.5% optimistic with five controls per
region and 10.6% with twenty, because a precise cell makes the missing shared
component larger relative to the cell's own noise. An earlier version of this
sentence said 13% at the rule's floor of two; no field in the artifact produces
13%, and the two-control case refuses to price an SE at all.

The cost of getting this wrong is not confined to the pre-trend gate. At 20
controls the *effect* test's size reaches 10% at a true zero effect, against a
nominal 5% — an over-rejecting effect test is the failure mode this project
exists to avoid.

**Does a better variance estimator fix it?** Partly, and the way it fails is the
interesting part. The review brief asked whether a variance estimated *between*
cells — each cell as a cluster, `G/(G-1) · Σ w²(att_i − est)²` — would remove the
scaling. Three cohorts, 20 controls each. Since cells are keyed by (year, CCAA)
that is **24** post cells — six cohort-periods × four regions — 18 of which are
same-τ region twins differing only by sampling noise. An earlier version of this
paragraph said six, written before the cohort renormalisation; the estimand is
unaffected, because multiplying every cohort's cell count by the same four
preserves the 3:2:1 weights that put the true effect at −5.0%.

| Design | Cell SE vs true | Between-cell SE vs true | Block SE vs true | Coverage (cell / between / block) |
| --- | --- | --- | --- | --- |
| constant effect | −20.9% | **−25.4%** | −8.9% | 87% / 84% / 92% |
| effects differ (−3%, −6%, −9%) | −20.9% | **+0.4%** | +41.1% | 87% / 94% / 98% |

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
register that means a bracket rather than one number — the market bootstrap
(1.07 pp) with the derived shared-arm figure (1.17 pp) and its ρ = 1 bound
(1.56 pp) above it, and the between-cell figure (0.75 pp) and cell SE (0.55 pp)
inside. That rule is a reporting
convention, not
code: `verdict()` prices with the block SE or refuses, and nothing in the
estimator takes a maximum over the three. "Materially" is also undefined, and the
rule's own coverage is unmeasured — so it is a way to present these intervals,
not a fourth interval with a calibration behind it. `se_between_cells` is reported alongside
`se` and `block_se` for exactly that comparison, and only when there are at least
four cells: with two it is the half-difference between them rather than a
variance, which on the annual outcomes would have produced a pre-trend t of −4.14
for SERPAVI against the pooled −1.37. That artefact is why the guard exists.

**What the national ATT will actually mean.** Every design above gives each
cohort the same number of markets, and with equal sizes every weighting
convention agrees — so the estimand's definition could not be tested. The
register is not like that: Cataluña's 271 markets against a six-market CCAA is a
45:1 skew, and the weight of a cell is treated markets × post periods. So
`unequal_cohorts` gives the three cohorts 9, 3 and 1 markets per region with
effects of −3%, −6% and −9%. A simple average over cohorts is −6.0%; the weights
are 108 : 24 : 4, which put the true estimand at **−3.71%**. The estimator lands
at −3.58%.

That is the whole reading: the ATT is cohort-time weighted, so **a national
figure is close to its largest designating region's effect** — 82% of the weight
in this design sits on the largest cohort, and the -6% and -9% cohorts are
almost invisible in the headline. Nothing about the estimator is wrong here; the
estimand is doing what it is defined to do. The thing that would be wrong is
quoting a national ATT as if it described the policy in Spain when it describes
Cataluña. If the national run wants a policy-wide number it needs the design to
say which one — a cohort-weighted ATT is the right answer to "what did the cap do
where it was strongest", not to "what did the cap do on average".

The bootstrap changes character as well: with 9:3:1 sizes it overstates the true
SD by 50.8% and covers 98%, the opposite direction from the equal-size designs.
"Slightly optimistic" was never a property of the bootstrap, and this row is the
proof.

**At the register's own shape.** Every design so far is annual, so its cells are
one per year; the register's are one per quarter and sixteen of them come from
two cohort-groups. That was the largest gap between the calibration and the
sample it certifies, and it is closed by giving the generator the register's
clock: `run_register_shape` builds 310 markets over 2019Q1–2026Q2 with waves
declared in 2024Q2 and 2024Q4, and reproduces the artifact cell for cell —
sixteen post cells (9 + 7) and six placebo cells at k = −2, −3, −4.

| Pricing | vs true SD | Coverage (nominal 95%) |
| --- | --- | --- |
| cell SE (ρ = 0) | **−53.4%** | **64.5%** |
| derived ρ = ½ | −1.5% | 94.0% |
| market-block bootstrap | +4.7% | 95.5% |
| ρ = 1 bound | +31.3% | 100% |

Three things follow. The cell SE on this sample is not "a bit optimistic": an
interval reported from it contains the truth two times in three, which is the
difference between a precision claim and a coin toss — and it is the *only* one
of the four that fails. The derived figure and the market bootstrap both hold at
the nominal rate, on the structure they are used for, and they are within 10% of
each other. And the bound is now 100% coverage: at sixteen nested cells a
cohort's cells really do behave close to one draw, which is why the discarded
cell-level t of −12.9 was never defensible.

That last run assumed iid noise, and the register's rents are not iid. So the
same shape is run again with a persistent market component (AR(1) at 0.8, over
the same 310 markets and 30 quarters), and **the agreement does not survive it**:

| Pricing | vs true SD | Coverage, iid | Coverage, persistent |
| --- | --- | --- | --- |
| cell SE | −53.4% / −60.8% | 64.5% | **55.5%** |
| derived ρ = ½ | −1.5% / −18.8% | 94.0% | **88.5%** |
| market bootstrap | +4.7% / +13.8% | 95.5% | **98.5%** |
| ρ = 1 bound | +31.3% / +8.0% | 100% | **97.5%** |

This is the derivation's own prediction coming true: with persistent noise the
base period is a larger share of a two-period difference, so the true correlation
sits above ½ and the closed form understates. Sixteen cells spanning nine and
seven quarters weight that shared base heavily, which is why the register's shape
is where it bites — the annual designs are nearly unmoved by the same parameter,
because one-year cells and fewer of them leave the differencing in charge.

Persistence was the assumption, and it is now estimated rather than assumed. On
this register — log rents, market and quarter effects removed, 2019Q1–2024Q1,
6 056 consecutive-quarter pairs across 484 markets — the transitory component has
a lag-one autocorrelation of **−0.006** (market-clustered SE 0.02). Two-way
demeaning biases that downwards by roughly 1/T, about 0.05 with twenty-one
quarters, so the honest reading is "indistinguishable from zero", not "negative".

That inverts the previous paragraph's conclusion, which is worth recording. The
ranking above holds *conditional on persistence*: at AR(1) 0.8 the bootstrap
survives (98.5%) and the closed form does not (88.5%). But the register's rents
are not persistent once the market and quarter effects are out, so the regime
this sample is actually in is the iid one, where **both legs hold** — 94.0% and
95.5% — and the closed form is a legitimate equal partner. What the 0.8 row buys
is the knowledge of which one to trust if that ever changes, and a reason to
quote the bootstrap first: 1.07 pp, t −6.6, and it is the leg that stays
calibrated when the assumption fails.

**Persistence, and what it does to the derivation.** Every covariance argument in
this section is an argument about the transitory component, and until now that
component was iid by construction. `persistence` makes it an AR(1), which turns
the derivation into a testable prediction: with persistent noise the base period
is a larger share of a two-period difference, so the true within-group
correlation should rise above ½.

| Shape | ρ = ½ coverage, iid | ρ = ½ coverage, AR(1) 0.8 | Best ρ under persistence |
| --- | --- | --- | --- |
| annual, 20 controls (`pool20_ar08`) | 93.3% | 95.0% | 0.75 |
| register's quarterly shape | 94.0% | **88.5%** | ≥ 1 |

Both halves of that are informative. On annual cells persistence is almost a
no-op — differencing removes most of what it adds — and the calibrated ρ creeps
from about 0.65 to 0.75. On the register's sixteen quarterly cells it is not a
no-op: ρ = ½ falls to 88.5% coverage and 18.8% short of the true SD, while the
market bootstrap climbs to 98.5%. The prediction was directional and it holds;
what it costs depends on how long the cells are, which is exactly what the
register's shape is for.

And 0.8 turns out to be a stress case, not the register's parameter. Estimated
from the register (`persistence` in `zmrt_national`): log rents with market and
quarter effects removed have a lag-one autocorrelation of **−0.006** (SE 0.02, 6 056
pairs, 484 markets), so the transitory component the covariance argument is about
is white noise once the two effects are out — a fixed-effects panel is persistent
in its levels and not in its residual. The realistic regime is therefore the iid
row, where both statistics are calibrated, and the AR(1) 0.8 row is what the
ranking would be if that changed. Reported this way the table does two jobs: it
certifies the number for this sample, and it names which estimator to trust
outside it.

**The cluster route, priced and rejected.** The review's remaining suggestion was
a wild cluster bootstrap-t, so that a national run with six designating CCAAs
gets an interval instead of a refusal. It is implemented
(`_gt_influence` linearises the aggregate, `wild_cluster_gt` resamples it) and
the measurement says it is the wrong shape:

| Regime | What the cluster-robust SE does | Coverage |
| --- | --- | --- |
| every cell within its own CCAA | **identically zero** — each cluster's influence sums to zero | n/a |
| cells borrowing the national pool | 53.8% short of the true SD | 71.3% (wild bootstrap-t: 77.5%, size 21.2%) |

The first row is algebra, not bad luck: a within-cluster comparison has no
between-cluster variance, so a cluster sandwich on it is zero in every sample.
The second row is the same fact seen from the other side — with pooled controls
the sandwich has content but still misses the within-cell sharing that the ρ = ½
model prices. So the national run's interval comes from the cell-level
statistics, and `verdict()` keeps refusing when those are unavailable rather than
substituting a cluster SE that would have produced a 21% false-positive rate.

**Which of them is the repair?** The bracket above says the independence form is
too narrow and the between-cell form is no better. A third pricing follows from
the structure, and it is not a free parameter. A cell differences the same
markets against a shared base period, so its own variance is `2σ²(1/n_t + 1/n_c)`
and the covariance between two cells of a cohort is `σ²(1/n_t + 1/n_c)` — exactly
half. Summing the aggregate with ρ = ½ on the cross terms is therefore *derived*,
not fitted, and the ρ = 1 endpoint is the same formula in the limit where a
cohort's cells are a single draw.

The ranges span the fourteen designs run at a true zero effect — the twelve-region
batteries, the four-region shape and the artifact's own one-CCAA shape — so each
column's worst case comes from a different design and the endpoints name it in the
text below. Designs with a pre-slope are excluded from the gate column because
their rate is power, not size.

| Within-group correlation | vs true SD | Coverage | Gate at τ = 0 |
| --- | --- | --- | --- |
| ρ = 0 (independence, what `se` does) | −8.7% to −30.1% | 82–91% | 10.0–18.0% |
| **ρ = ½ (derived)** | **−8.4% to +4.3%** | **90–96%** | 3.0–9.0% |
| ρ = 1 (bound) | +1.4% to +22.1% | 94–98% | 1.7–6.0% |

The endpoints belong to different designs and that is the honest reading: the
worst bias and the worst gate both come from `pool20_ar08` (a persistent panel
with twenty controls), the worst coverage from `unequal_cohorts`, and the best
gate from the flat null. An earlier version of this table quoted 84–91% and
10–15.7% for ρ = 0 and 3.0–10.0% / 1.7–4.3% for the others, which was the same
family of designs before `unequal_cohorts`, `pool20_ar08`, `four_regions` and
`artifact_shape_null` joined the battery — a range is only as current as the
designs it was computed over, which is why the scope is now stated and pinned.

The derivation survives its own test. The curve is also reported for every design
in the artifact (`rho_curve`), and the bias rises monotonically in ρ in all
fifteen — the points are not a search over a knob that happened to land, they are
one model with the parameter the algebra dictates. Where the pool is thin (five
controls) ρ = ½ gives +4.3% and 94.7% coverage; at twenty controls, −8.4% and
93.3%; at the artifact's own one-CCAA shape, −7.3% and 90.0%. It under-covers
slightly under a violated pre-trend (84.7%), which is the point estimate's bias
rather than the SE's.

Pricing the gate this way identifies its excess as a *pricing rule* rather than a
property of the statistic, though it does not repair it: at the artifact's own
shape the false-failure rate goes from **15.7%** to **7.3%** (ρ = ½) or **4.3%**
(ρ = 1), while the power against a 1 pp/yr violation falls from **20.3%** to
**10.0%** or **6.7%**. The gate can be made less often wrong or more often
right, not both, and no member of the family is a usable diagnostic at two
nested windows. That is why the fields are reported and not wired into
`verdict()`: switching the rule's pricing is a pre-registration decision with a
measured cost, not a code improvement.

One more thing fell out, and it is a caution rather than a result. Priced by the
bootstrap, the gate fires on 9.7% of flat panels with two cohorts, 7.0% with
three and 11.5% with four. Those are not a trend: a 200-draw row puts a ±2.1 pp
band on a 10% rate, so all three are one distribution — and the four-cohort row
is *higher* than the two-cohort row, which kills the "two-cohort artefact" story
an earlier version of this paragraph told. The honest summary is a range with its
resolution attached: roughly 7–16% across the designs run here, against a nominal
5%, with no design-specific ordering that survives its own sampling error.

What this means outside the note. The national register's control pools are
hundreds of markets, an order of magnitude past the 20 that already break the
formula, so its cell SE will be badly optimistic — which is why the register
section above quotes the market bootstrap (1.07 pp against the cell SE's 0.55 pp,
with a derived shared-arm figure at 1.17 pp and a bound at 1.56 pp) rather than
the cell figure, and why every t here comes from the bootstrap
wherever one exists. The bootstrap is better and it is not a cure: it is 2.5%
optimistic with five controls and 10.6% with twenty. Precision in
this design should be read as an upper bound on precision, and the MDE as a
lower bound on what the design can detect. Two properties of the national run
follow from the shape rather than from the estimator, and both are measured
below: its ATT will be cohort-time weighted and therefore close to its largest
designating region's effect, and if that region is its own bootstrap cluster the
bootstrap's renormalisation gets much worse than anything in this note.

One piece of the excess is the pooled statistic rather than the variance. A
cohort contributes two placebo windows that share the same base period and nest
inside each other, and the aggregate treats them as independent draws: gating on
one window per cohort drops 10% to 7% at five controls.

**The gate's power, at the shape this note actually uses.** Every design above
draws twelve CCAAs, so its pooled placebo aggregates 24 cells. The register check
this note reports has one CCAA, one cohort and two nested windows: two cells, and
a refused block SE. The gate's behaviour there is not the same, so
`artifact_shape_*` re-runs the calibration at that shape, injecting a known
differential pre-trend in the treated arm — the one thing no other row does,
because a flat pre-period can only measure a gate's size.

| Design (1 CCAA, 1 cohort, 2 windows) | Pooled gate fires | Last-window gate fires |
| --- | --- | --- |
| flat pre-period (this note's shape) | **15.7%** | 9.7% |
| violated by 0.5 pp/yr | 13.0% | 9.0% |
| violated by 1 pp/yr | 20.3% | 9.3% |
| violated by 2 pp/yr | 37.0% | 16.0% |

Three readings, none reassuring. First, at this shape the gate is worse than the
twelve-CCAA rate: 15.7% of flat pre-periods fail it, and the cell SE is 23.4% too
tight (coverage 84.3%), because two nested windows share a base period and one
treated cluster means there is no cross-cluster information at all. Second, a
violation of half a percentage point per year is caught **less often than a flat
pre-period is flagged** (13.0% against 15.7%): at this shape the gate cannot
separate the two, which makes the flat placebo in the register section above weak
evidence rather than a pass. Only a violation of 2 pp/yr — larger than anything
plausible in a two-year window — lifts it to 37%, and even then it misses most
violations. Third, the one-window-per-cohort variant the review asked about is
not a fix: it keeps the size down (9.7%) by being nearly powerless, sitting at its
own false-failure rate all the way to 1 pp/yr (9.3%). It gates on the window
nearest the base, which under a linear violation is the least informative one.

What follows for the register check is a limit, not a correction. Its one placebo
number (pooled, t −1.37 on SERPAVI) was produced by an instrument that fails
15.7% of the time when nothing is wrong and catches 20.3% of real violations of
1 pp/yr.
The reason the section above rests on the base-period battery, the cluster-level
sweep and the matching run rather than on the placebo is that the placebo could
not have carried it. That is stated here at the strength the measurement
supports; the estimate's sign does not depend on it, and the sensitivity battery
does not either.

Two consequences for how a national verdict should be read, and the second is
the reassuring one.

What a marginal failure *means* changes. A national run whose pooled placebo
lands at |t| = 2.1 is more likely a clean design mislabelled than a real
pre-trend, so the pooled statistic cannot carry the identification argument on
its own — which is why the artifact reports per-cell placebos
(`pretrend_cells`) and why the section above reads them cell by cell.

And the error runs in the safe direction. An over-rejecting *gate* withholds a
verdict it could have issued; it does not invent an effect. The failure mode the
project actually fears — a design that claims a cap worked when it did not —
would be an over-rejecting *effect* test. The last column above is that test: at
a true zero effect it clears |t| ≥ 1.96 in 9.0% of panels with five controls per
region and 12.7% with twenty, against a nominal 5% — worse than the gate, and the
one number in this section that a reader should worry about. It is reported as
`detection_rate`, the bare statistic, because the *rule's* size can no longer be
measured: before amendment A1 it labelled 7.3% of null panels and 10.0% of the
twenty-control ones `ESTIMATE_DETECTED` (22 and 30 of 300), and now it labels
none of them, since the block SE it would act on is refused. Those two figures
are recorded and not recomputable from the artifact, which is why the column
carries the statistic instead of the label. An earlier version of this sentence
said 6.3%, which is in no field of the artifact. The gate is biased towards
`NOT_IDENTIFIABLE_PRETREND`, which is the label that costs the author, not the
reader.

`verdict()` now prices the gate with the cluster bootstrap whenever the design
can afford one, and reports which was used (`pretrend_test`). That is for
consistency with the estimate it gates, not because it repairs the rate: it
does not. The threshold stays at 1.96 — widening it until 10% became 5% after
seeing the measurement is exactly the post-hoc standard the pre-registration
exists to prevent. The rate is disclosed instead, here and in the roadmap.

**The cluster floor is total, not gradual.** With four regions the bootstrap
refuses every time and the estimator's true SD doubles to 0.0148 — the
information really is thinner (265 of 300 runs end `DIRECTIONAL_ONLY`, the other
35 on the pre-trend gate). Refusing is the honest answer, but it is worth knowing
that a small-sample national run would produce no verdict at all rather than a
weak one. Amendment A1 has since made that boundary softer in one direction and
harder in another: a design below the floor and a design above it now both end
`DIRECTIONAL_ONLY`, for different recorded reasons — too few clusters to resample,
or a resample whose replicates carried too little of the reported estimand.

What this does **not** cover, and the national run must: absent or late
never-treated controls, markets entering and leaving the panel, anticipation, and
the outcome measurement itself. Three gaps are worth naming because they are
invisible in the tables. **The persistence estimate is one number from one
window**: −0.006 over 2019Q1–2024Q1 after two-way demeaning, which is also the
window the cap does not touch. A treated window, or a longer one, could differ;
the generator's AR(1) is also a one-parameter stand-in for whatever the true
autocovariance looks like. What is measured is the residual's persistence, not
the levels'. **The
annual designs still use CCAA blocks**, so their bootstrap figures speak to a
different instrument than the register's; that one is no longer inherited, it is
measured twice. And **the calibration runs at `min_controls=5`, below the `10`
the national run uses**, which makes the real configuration less precise than the
certified one. The calibration prices the machinery; Spain is not in it.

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

**Second pass, 2026-11**, after four commits of estimator and calibration work.
Two read-only reviewers again: one on whether `zmrt_calibration.py` is a fair test
of what it claims, one on whether the prose still matches the artifacts.
Verdict: **the arithmetic held; the calibration section was OVERCLAIMED and this
note's own audit paragraph was wrong about itself.** Most of the findings were
numerical errors in the direction of flattering the instrument. The rows that
matter most are the last three: the gate's power had never been measured, and the
two claims it was propping up — that a flat placebo licenses the register result,
and that `2.802 × se` is the rule's 80% power — were the ones this note leaned
on.

| Finding | Disposition |
| --- | --- |
| "the bootstrap itself is 13% optimistic" — no field in either artifact is 13% | Corrected to 10.6% and to the design it comes from (twenty controls, two cohorts); 13% was a gate rate read as an SE bias |
| "six cells to estimate it from" — cells have been keyed by (year, CCAA) since the cohort renormalisation | Corrected to 24, with the note that the 3:2:1 weights survive the multiplication |
| "the effect test's size reaches 10% … measured at 6.3%" — the artifact has 7.3% there, and the column is the *rule's* size, not the bare test's | Corrected: 7.3% for the rule, 9.0% for the bare test, 12.7% at twenty controls |
| "300 synthetic panels per design" — four of the rows use 200 | Disclosed, with the ±2 pp band that follows for a 10% rate |
| "with three cohorts the gate fires on 7.0% … so part of the excess is a two-cohort artefact" — the four-cohort row is *higher*, at 11.5% | Withdrawn: the three figures are one distribution at that resolution |
| "clean pre-trends" for Catalonia Design A | Corrected: the artifact says `mixed_pretrends`, 1 of 7 leads above \|t\| = 1.96 |
| "No block SE fell back to the cell t" as a *current* description | The fallback was removed; the sentence describing it survived the removal |
| "What this does not cover … more than two cohorts" while three- and four-cohort rows are reported | Replaced with the three gaps that are real: constant cohort size, a bootstrap resampling a different unit than the register's, and `min_controls=5` against the run's 10 |
| Three figures quoted as `100·β` inside tables whose neighbours are log-converted | Converted; the event-study table now reports every cell rather than only the significant ones |
| "56–159 unbalanced" compared a sample total with a per-cell pool | Corrected to 42–159 per cell |
| This note's audit paragraph: "47/47", "no claim pins … any register figure", "122 result-like numbers, 39 unmatched" | Rewritten: 48/48, six register figures are pinned, and the extractor returns 447 tokens. The 122/39 pair was borrowed from a review rather than computed |
| "~59%" for the bootstrap's renormalisation error — no artifact, no test | Removed, and named as the next piece of work instead |
| A code comment asserting the between-cell SE was "the calibrated one of the two" | Corrected: it is the worst of the three under a constant effect |
| The generator never violated parallel trends, so the gate's *power* was unmeasured and every rate was a size | Fixed by construction — `pre_slope` — and measured at the artifact's own shape: 15.7% false failures, 13.0% / 20.3% / 37.0% power at 0.5 / 1 / 2 pp per year. The register's flat placebo is now described as weak evidence, which is what it is |
| The 80%-power MDE label had never been tested *at* the MDE | Measured: honest for the test (78.7%), 9 pp optimistic for the rule (70.7%) |
| "report both and quote the wider" read as an implemented rule | Marked as a reporting convention: `verdict()` prices with the block SE or refuses, and the wider-interval rule has no calibration behind it |
| Three coverage cells off by one point against the artifact — noiseless control arm 91% instead of 92%, four independent cohorts 91% instead of 90%, heterogeneous effects 99% instead of 98% | Corrected from `artifacts/zmrt_calibration.json`. Found by checking the calibration tables row by row rather than figure by figure; the note had quoted the older run |
| The ρ table's coverage and gate ranges — 84–91% / 10–15.7% for ρ = 0, 3.0–10.0% / 1.7–4.3% for the others | Recomputed over the fourteen τ = 0 designs the battery now holds: 82–91% / 10.0–18.0%, 3.0–9.0%, 1.7–6.0%. A range is only as current as the designs it was computed over, so the scope is now written down and pinned, and the endpoints are attributed to the designs that produce them |
| This note's "effect test size at τ = 0" column mixed two statistics | Split: the column now carries the bare \|t\| test (9.0% and 12.7%) from `detection_rate`, and the text records that the *rule's* size was 7.3% / 10.0% before amendment A1 and is now zero, because the rule refuses the SE it would act on |

Still open, and named rather than fixed:

- ~~**The cohort is matched at its *median* pre-growth rather than market by
  market.**~~ Closed: the battery runs both, and the market-by-market version
  moves the estimate by less than a point at every band with all placebos
  passing. What remains a caveat rather than a gap is the *width*: 0.10–0.40 log
  points of two-year growth is 10–40 pp of cumulative growth from `b − 8`
  quarters to the base — a cumulative change over two years, not an annual rate —
  so "coarsened exact" is doing less than the phrase suggests. Narrowing the bin
  does not buy precision, it buys dropped markets: 115 of the treated at 0.10.
- **Cluster resampling still over-corrects above the floor.** Ten or more blocks
  get a priced SE, but on synthetic panels of the national shape the resampled
  SE ran far above a Monte-Carlo truth whenever whole cohorts dropped out of some
  draws: `_overall_att` silently renormalises over the surviving cohorts, so the
  estimand moves between draws. The floor and the distinct-market floors stop the
  worst of it; the renormalisation is still there. How much it costs depends on
  one thing — how many clusters a cohort holds. With four of twelve the chance a
  draw drops the whole cohort is (3/4)^12 = 3%, and the bootstrap is a few per
  cent off (−2.5% to −10.6% across the designs above). With **one** of twelve it
  is (11/12)^12 = 35%, and `lone_cohort` — one region holding most of the treated
  markets, which is exactly Cataluña's position in the national register —
  measures the bootstrap understating the true SD by 29.7% with 80% coverage and
  the block-priced gate over-rejecting at 14.5%. That is the regime the national
  run lands in if a designating region is its own cluster. An earlier version of
  this bullet quoted ~59% from an ad-hoc run with nothing in the artifact behind
  it; that number is gone and this one is pinned by a test.
- **How much of the target weight a draw keeps is measured, not inferred.** The
  bullet above reasons about the chance a draw drops a cohort; the artifact now
  reports it. Each replicate is scored against the point estimate's cell weights
  — `block_weight_mean`, `block_weight_min`, `block_cohort_drops` — counting each
  (year, CCAA) cohort once, since a cohort drawn twice is the bootstrap doing its
  job while a cohort drawn never is the estimand quietly changing. On the
  twelve-cluster synthetic panel of the national shape the mean is **62.6%** of
  target weight, the minimum **41.7%**, and **60 of 60** draws dropped at least
  one cohort; `block_se_full_cohort`, an SE restricted to draws that kept every
  cohort, is offered only past 20 such draws and therefore never appears at that
  shape. So at twelve clusters the bootstrap prices the reported estimand
  exactly zero times — a second, arithmetic-independent reason to distrust the
  cluster route there, on top of the CR1 cancellation. Nothing in the register
  block moves: its own run refuses the cluster bootstrap outright (single treated
  CCAA, `block_note`), so this is instrumentation for the national run, where a
  region that designates alone is a cohort of one.
- **Small-cluster behaviour is refused, and the obvious fix does not work.** Below
  the floor the bootstrap declines to price variance rather than reporting an SE
  that shrinks as clusters are removed. It was wired up anyway —
  `_gt_influence` linearises the aggregate and `wild_cluster_gt` runs a wild
  cluster bootstrap-t on it — and the measurement says the whole cluster route is
  the wrong shape for this estimator. Two regimes, one cause:

  *Within-CCAA cells*, which is what `prefer_same_ccaa` is for and what the
  estimator does whenever a region has its own untreated markets: every cell
  compares markets inside one CCAA, so each cluster's influence sums to exactly
  zero in every sample and the cluster-robust variance is **identically zero** —
  the code now reports `degenerate: within-cluster` instead of a 1e-19 standard
  error. *National-pool cells*, when a region is too thin to be its own
  comparison: the sandwich has content and is **53.8% short** of the true SD with
  71.3% coverage, and the wild bootstrap-t built on it covers **77.5%** while
  rejecting a true zero **21.2%** of the time at twelve clusters. A 5% test that
  fires on a fifth of true nulls is worse than the cell SE it was meant to
  replace.

  The cause is the same in both: this estimator's randomness lives *inside* the
  cells. Anything that treats the CCAA as the unit of variation either cancels it
  or understates it. The tools that hold are the ones that treat the cell as the
  unit — the ρ = ½ aggregate (94–96%) and the market bootstrap (95.5% at the
  register's own shape) — and that is now an argument rather than a preference.
- ~~**Within-comarca FE**, named as the spillover sensitivity at the top of this
  note, is implemented nowhere.~~ Closed: FE, the ATT analogue on a
  comarca-defined control pool, and the local placebo are all in the register
  block, and all three say spillover is not manufacturing the estimate. The
  placebo is the weakest of them at t 1.77, which is the number to watch if the
  sample grows.
- **Power.** Wave-1 cohorts have one post year on SERPAVI. The reviewers both
  asked whether the first national estimate is worth reviewing at all; the
  pre-registered rule answers it with a bound rather than a promise, and
  `mde_80pct_power` carries the number.
