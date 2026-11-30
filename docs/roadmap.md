# Roadmap: from descriptive evidence to causal, comparative, and parcel-level

Status: **ACTIVE — 1a pipeline smoke-tested on two outcomes (2026-11);
3 and 4a fetchers + analyses scaffolded, awaiting `make fetch` on a
networked machine.**
Destination in one sentence: become the reference observatory that answers
what happened in Spanish housing, why it happened, how Spain compares to its
European peers, and what the physical stock looks like at parcel level — all
with estimates that survive the project's own independent-review gate.

## Destination revision (2026-11, after the 1a build)

The rent-cap work is now the project's spine, and it names a sharper
destination: **the accountability infrastructure for Spain's rental policy** —
a pinned, reusable ZMRT register plus an evaluation whose verdict is fixed in
advance. Concretely:

1. **A reusable treatment register.** `zmrt_municipios.parquet` answers "which
   municipality was a ZMRT in which quarter" — a mapping that today lives
   scattered across BOE gazettes. The schema is documented in
   `docs/data_dictionary.md`, and `scripts/export_register.py` produces the
   tidy one-row-per-municipality CSV plus a metadata sidecar. **Publication is
   gated:** the exporter refuses to run without an explicit `--license`, and
   `make register-export LICENSE=…` is not part of any default target. That
   keeps release a decision — the README's "code license TBD — ask before
   reusing" still blocks the public-good half until it is made.
   **Recommendation on the record (2026-11, decision still the author's):**
   CC-BY-4.0 for the register and MIT for the code. The register's content is
   extracted facts from legal provisions, which fall outside copyright
   (TRLPI art. 13) and whose publisher asks only for attribution and no
   implied endorsement, so the licence covers the compilation alone; a
   share-alike term (ODbL, CC-BY-SA) would obstruct the mixed-licence reuse
   the register is meant to enable.
2. **A pre-registered verdict.** The evaluation's standard is fixed before the
   national run and executed by code (`verdict()` in
   `explorations/zmrt_national.py`): `NO_DATA` / `NOT_IDENTIFIABLE_PRETREND`
   / `DIRECTIONAL_ONLY` / `ESTIMATE_DETECTED` / `ESTIMATE_NULL`. If the
   national placebo stack fails across cohorts, the deliverable is the
   register plus a documented non-identification — still the step change,
   because reusable data plus an honest negative is what an accountability
   layer owes its readers.
3. **The standing service it seeds.** The claim ledger and the doc-number
   audit already give the machinery to replicate third-party housing claims
   against pinned data. That is the natural follow-on, not a parallel project.
   **First proof landed (2026-11):** `scripts/audit_external_claims.py` runs
   inside `make audit` and audits one hundred and seventeen published claims against
   the pinned marts — forty-nine `SUPPORTED`, sixteen `PARTIAL`, eleven
   `REFUTED`, forty-one `UNVERIFIABLE` — and declares the
   surface it can decide (`--coverage`, one row per pinned series: what settles
   it and what it refuses), so the service can be asked in advance whether a
   claim is auditable at all. Two things it
   established that arithmetic alone would not:
   - **Denominators.** "45 al día" (1T2026, 90 days) and "67 al día" (2025,
     365 days) are both right and not comparable; a Forbes headline level is
     1.000 off while its own percentage is right.
   - **Definitions.** The 94% rent rise everyone repeats reproduces exactly
     (13,54/6,97 €/m²) but measures asking prices over ten years nominal.
     Beside it, pinned contract rents rise 42,0% nominal and 15,0% real for
     2015–2024 — a sixth of the headline — and the Banco de España's tax
     series (+28,5% nominal, +10,8% real, 2015–2022) sits 2 points from our
     contract-rent equivalent. A correct number and a correct description are
     different claims.
   - **Both sides of the rent-cap argument are arithmetically right.** The
     government's balance (−3,7% / −3,3% / −6,4%, Incasòl deposits) reproduces
     to 0,1pp and so does the opposition outlet's (−19,7% contracts). What is
     not settled: the causal verb ("ha provocado" — our own DiD is
     `DIRECTIONAL_ONLY`), the baseline (+6,9% yoy into the first quarter
     compared), and one superlative that the pinned series refuses.
   The Catalan leg of the ZMRT scale claim (271 municipios) reproduces from
   the register while the national totals remain unfetchable here. Protocol
   and limits: `docs/claim_audits.md`. The rule that makes it a service: a
   third party being wrong never fails the gate — only a pinned-data
   regression does.

   **Eleven passes in, the cross-outlet pattern is itself a finding**
   (`docs/claim_audits.md`, "What eleven passes establish", its per-piece
   table pinned by test to the artifact): where the pinned register speaks,
   both sides of the Catalan rent argument are arithmetically right — the
   argument lives entirely on the numbers nobody publishes (the tenancy
   stock, the unsuppressed aggregate, rented-floor surface, the quarterly
   CPI, the Govern's counterfactual). And the failures that remain are not
   ideology but precision, window and scope: the same 1.140,89 € passes as
   «rondaría los 1.140» and fails as «es de 1.140»; the same −40,48% passes
   as a headline's «40%» and fails as a body's «40,2%»; two outlets print
   the same Govern saldo as 23.506 and 23.512 where the workbook says
   23.503. Care, not access, decides most verdicts.

   **The ledger now carries this direction's own curve, not just the claim.**
   `C6_catalonia_rent_cap` used to reconcile three Catalan designs; it carries
   eight readings of the same register — those three, plus the design note's
   group-time ATT (−6,83%), its balanced panel (−7,56%), the market-by-market
   matching (−7,04%, with the 51 treated markets that band costs named in the
   bridge text) and the within-comarca FE (−5,73%). Four of those are pinned in
   `audit_claims.py` against the artifact the note publishes, and a test
   re-derives them so a rebuilt run cannot leave the public page quoting the
   previous one. That is what a reconciliation bridge is for: a reader who sees
   −3,79% and −7,56% on the same claim can tell which specification each
   belongs to instead of trusting the author's pick.

The three directions below remain the work programme; this revision only
sharpens what they are for.

This roadmap covers directions 1, 3, and 4 from the ambition discussion.
Directions 2 (living pipeline) and 5 (decision tool) are explicitly deferred:
2 is infrastructure that all three selected directions will eventually need,
but none of them is blocked on it today; 5 depends on 1 landing a causal
estimate worth turning into a tool.

## What is already true (leverage)

- The independent-review gate works: milestone 5's read caught a real
  problem (the migration IV) and the project withdrew it. Every direction
  below must pass the same gate before merging into synthesis.
- The pipeline re-pins every raw byte (`make fetch` → `make gates`), so any
  new source is reproducible by default.
- 53 explorations map the negative space: terrain/Saiz is null at both
  grains, the migration shift-share IV fails exclusion, the tourist-demand
  panel is null. These stay closed unless a new design changes the estimand,
  not just the data.
- Catalonia's rent-control DiD (`docs/explorations/catalonia_rent_control.md`)
  is a working, robust quasi-experimental template — four designs, wild-cluster
  bootstrap, disclosed pre-trend failures. It is the model for direction 1.
- Cadastral INSPIRE feeds are proven at pilot scale (Sevilla capital + province,
  Málaga/Granada/Córdoba capitals) with validated geometry, barrio allocation,
  and explicit coverage limits (`docs/cadastre_stock.md`).
- Eurostat is already a source for EU-SILC housing conditions and GISCO LAU
  polygons; the fetch pattern exists, but no NUTS-2 comparative housing marts
  have been built yet.

## Direction 1: Causal — policy quasi-experiments

**Progress (2026-11):** `scripts/fetch_zmrt_national.py` builds the national
ZMRT register (`zmrt_municipios.parquet`) from BOE quarterly resolutions —
verified offline on the pinned Catalonia resolutions (271 municipios,
2024Q1–2024Q4, wave codes cross-checked against the pinned Catalonia table);
the 7 resolutions covering 2025–2026 fetch on `make fetch`. `explorations/zmrt_national.py`
runs the staggered DiD end-to-end. The estimator is group-time ATT with
not-yet-treated controls, **not** TWFE with CCAA×year FE: every treated
municipio in the smoke test sits in one CCAA, so those fixed effects absorb
the treated group's own shock and mis-sign IPVA (+1.18%). Smoke test on
Catalonia-only data: SERPAVI within-CCAA ATT −1.16% with a flat pre-period
placebo (−0.33%, t −1.37) and 6/6 negative cells across the specification
curve, but only one treated CCAA cluster, so the pre-registered verdict is
`DIRECTIONAL_ONLY` — underpowered as expected until the national register
lands. The named grain threat is now tested rather than acknowledged: the
same estimator run on the quarterly Incasòl register gives −7,56% on a balanced
panel (−6,83% unbalanced) where annual SERPAVI gives −1,16%. **If** the national
run reproduces that gap on comparable samples, a national SERPAVI estimate will
sit well below what the cap did to filed rents — but no national estimate exists
yet, and the two legs differ in grain, sample and estimator at once, so the
measurement explanation is plausible and untested. The register harness's TWFE
(−5,79%) sits between two of the repo's own Catalan TWFE designs on the same
register (A −3,79%, D −5,30%, B −6,19%); it brackets only if B counts, which the
design note does not claim. Design note: `docs/explorations/zmrt_national.md`.

**Review-brief attack surfaces, executed (2026-11):** `register_sensitivity()`
now answers three of them on the same sample instead of leaving them to the
reviewer, and each one binds. *Base period*: −6,0% to −9,4% across g − 1 to
g − 4 in the two samples with |t| > 4 on the market bootstrap everywhere and no
monotone decay, so
quarter-before filing is not manufacturing the result — but the point estimate
is base-sensitive at the 1–2 pp level. *Inference*: the cell SE (0,55 pp,
t −12,9) understates by about half because the 16 cells reuse the same controls
and cohorts; resampling whole markets gives 1,07 pp and a 95% interval of
−8,8% to −4,9%, while province blocks (4 clusters) are too lumpy to use and CCAA
blocks still refuse. The calibration then supplied the other end of the bracket:
pricing the shared cohort arm at ρ = ½ gives 1,17 pp — and that is not a fitted
knob: a cell differences the same markets against a shared base period, so two
cells of a cohort share one noise draw against each one's two. The market
bootstrap's 1,07 pp and the closed form's 1,17 pp are two independent routes to
the same answer, so the honest register claim is t ≈ −6 with |t| between 4,5 and
12,9 rather than the −12,9 the cell SE implied. The effect is large and negative
at every point in the family; the two-decimal precision was the optimistic end.
*Matching on pre-growth*: restricting controls to within
0,10 log points of the cohort's own two-year growth moves −6,83% to −5,81% at
t −10,5, so selection is worth about 1 pp of a 7 pp effect. Net effect on the
claim: sign and size survive, the two-decimal precision does not.

**Calibration measured (2026-11):** `explorations/zmrt_calibration.py` runs the
estimator and the verdict rule over synthetic panels with a known ATT (300 per
design, 200 for the four costlier rows), so the intervals stop being arithmetic
and become measurements. Easy case (never-treated controls, one effect size, two
cohorts): bias −0,03 pp, a nominal 95% interval covers 91% of the time, and the
2,18 pp MDE the verdict quotes is honest for the effect test — an effect of
exactly that size is detected 78,7% of the time. It is not honest for the rule,
which reached `ESTIMATE_DETECTED` 70,7% of the time there before amendment A1
(and reaches it never since — every calibrated shape is twelve clusters with one
cohort per cluster, so the block SE is now refused outright, and that is the
accepted position: a design whose cohorts are its clusters cannot price its own
variance). The declined alternative is measured, not assumed: at the
seventeen-CCAA national shape the block bootstrap covers 73,5% of panels, while
the derived aggregate at ρ = ½ covers 95,0% at −6,9% bias — the one route that
holds nominal coverage there. Pricing the verdict with it is amendment A2,
declined when no route held at any shape; the measurement now argues for
reopening it, which is the review gate's decision rather than a quiet edit, so
the rule is unchanged and the note carries the numbers). Run both ways on the
same panels with the derived aggregate everywhere the block bootstrap stood, A2
reaches `ESTIMATE_DETECTED` in 8 of 200 at a true zero (4,0%), in 130 of 200 at
−2,18 pp and in 152 of 200 at its own 2,56 pp MDE: a nominal verdict with a
coarser 2,56 pp resolution, and a pre-trend gate that fails 11 of 200 flat panels
instead of 49, because the gate is priced by the same aggregate and its
false-failure rate falls from 24,5% to 5,5%. The rule's own sentence still holds
below — the verdict never reaches `ESTIMATE_DETECTED` today because it also has to
pass the gate. The one number that is not nominal is the pre-trend gate: it fires
on 10% of genuinely flat panels, twice its 5% rate — and on 15,7% at the
one-CCAA, two-window shape the register check actually uses, where it catches
13% of half-a-point-per-year violations and 20% of one-point ones. That is the
finding that changes how the register result should be read: its flat placebo was
produced by an instrument with almost no power, which is why the base-period,
cluster-level and matching batteries carry the argument instead. The cause of the
10% excess is the variance bookkeeping, and three experiments replaced two
wrong guesses. Repricing the gate with the cluster bootstrap leaves the rate at
10%; a noiseless control arm halves the SE bias and leaves the gate where it was;
four independent cohorts push the two instruments apart, the cell formula to
−29,3% of the true SD while the bootstrap closes to −6,6%. So the defect is
structural and scales: the cell SE is a within-cell variance, the aggregate
treats a cohort's cells as independent draws when they share the same markets and
base period, and enlarging the pool or adding cells widens the gap. The
consequence lands on the national run, whose pools are hundreds of markets: its
cell SE will be badly optimistic, the bootstrap is 2,5%–10,6% optimistic
depending on how precise each cell is, and precision here should be read as an
upper bound — with as many treated CCAA as possible, since the bootstrap
converges on the truth only as their number grows. At 20 controls the rule
reaches `ESTIMATE_DETECTED` on 10% of true zeros and the bare |t| test on 12,7%,
against a nominal 5% — the failure mode the project exists to avoid. (The pooled placebo statistic adds one
piece: gating on one window per cohort instead of two nested ones drops 10% to
7%, and with three cohorts the block-priced gate sits at 7%.)

The brief's open question — would a variance estimated *between* cells fix it? —
is now answered, and the answer is that no single variance estimator is right,
because whether cell dispersion is error or signal cannot be read off the data.
With a constant effect the between-cell form is the worst of the three (−25,4% of
the true SD against the cell's −20,9%); with genuinely different cohort effects it
is exact (+0,4%, coverage 94%) while the cluster bootstrap becomes 41%
conservative. `se_between_cells` is therefore reported next to `se` and
`block_se` (only when there are at least four cells — with two it is a
half-difference, which on the annual outcomes would have turned SERPAVI's placebo
t of −1,37 into −4,14), and the wider interval is the one to quote. On the
register that ordering is cell 0,55 pp < between-cell 0,75 pp < bootstrap
1,07 pp, so the bootstrap stays the headline. Threshold left at 1,96 — moving it after seeing this would be exactly the
post-hoc standard the pre-registration exists to prevent. Below the cluster floor the rule
cannot reach a verdict at all (four regions: 265/300 `DIRECTIONAL_ONLY`), which
is the honest answer to thin information and worth knowing before the fetch.

**Independent review, first pass (2026-11):** two read-only reviewers took the
brief's attack surfaces. Verdict `SOUND-WITH-CAVEATS` on the arithmetic —
122 figures checked, six wrong and all small, both coefficients reproduced to
6 dp — and `OVERCLAIMED` in four sentences. The two that mattered were
structural rather than typographical: the aggregate SE was priced as if the
cells were independent (hence the ~2× understatement above), and the same
understated SE had been used to *retract* the balanced panel, which on the
honest SE passes at the pre-registered base. Both are fixed; the retraction is
withdrawn. `verdict()` also no longer reports a missing pre-trend as "flat",
no longer falls back to a cell-level t, and lists any individual placebo cell
above 1.96. The one item that blocked the national run is now fixed at the
cause rather than reported: cohorts are keyed by **(year, CCAA)**, so a year in
which several CCAA designate no longer collapses every cell of that cohort onto
the national control pool — the specification the design note rejects on placebo
grounds. The change is behaviour-preserving where it must be: on the
single-CCAA smoke test the artifact is byte-identical apart from the new
`group_ccaas` label. Within-comarca fixed effects, named as the spillover sensitivity, are now
implemented rather than listed, and they did not move the estimate: adding
comarca×quarter FE to the TWFE regression gives −5,73% (t −8,01, 26 mixed
comarcas) against −5,79% without, and rebuilding the comparison on a
comarca-defined control pool makes the next-door control the *largest* ATT of the
three scopes (−7,23% neighbours, −7,17% other comarcas, −6,83% within-CCAA
headline on the full sample) where the threat predicts it should be the smallest.
The one place the check could not run is the balanced sample, whose
outside-comarca pool cannot clear the control floor and silently falls back to all
controls — reported as a fallback rather than a pass. That specification now carries
its own placebo too — the same fit on pre-treatment quarters with the cap dated
four quarters early — and it lands at +1,12% (t 1,77): passing at 5%, and in the
direction that attenuates rather than manufactures the negative ATT, which the
group-time placebo cell at the same fake date independently reproduces (+2,65%,
t 1,77). The matching caliper is
answered at the level the brief asked for as well: compared market by market —
controls drawn only from the treated market's own bin of two-year pre-growth —
the register gives −6,68 / −7,04 / −6,34% across the three bands against the
cohort-median −5,81 / −6,57 / −6,66%, with every placebo passing, so the
selection story the matching was introduced to fix is answered at both grains.
The cost is published beside it: at a tenth of a log point 115 treated markets
have no stratum with three controls in it. The cohort renormalisation inside the
block bootstrap is measured rather than merely admitted (62,6% mean target-weight
coverage at the twelve-cluster shape, every draw losing a cohort) and then acted
on: **amendment A1**, recorded before the national run, prices a block SE for the
verdict only when its replicates carried at least 0,90 of the reported weight on
average, and refuses one whose coverage was never recorded. At the measured
twelve-cluster shape the national design therefore lands `DIRECTIONAL_ONLY`
whatever the point estimate says — which is the calibration's conclusion about the
cluster route written into the rule, rather than left to a footnote. Nothing on
the review's list is now simply open.

**Independent review, second pass (2026-11):** the arithmetic held, and the
*calibration* section came back `OVERCLAIMED` — sixteen findings, most of them
numbers that flattered the instrument (a "13% bootstrap optimism" that exists in
no field, six cells described where the design has 24, "300 panels per design"
for four 200-panel rows, "6.3%" where the artifact says 7,3%). The finding that
changes how the register result reads is different in kind: the synthetic
generator never violated parallel trends, so every gate rate in the design note
was a *false-failure* rate and the gate's power had never been measured. It is
now measured at the shape the register check actually has (one CCAA, two nested
windows): 15,7% false failures, and 13,0% / 20,3% / 37,0% power against
violations of 0,5 / 1 / 2 pp per year. A gate that catches half-a-point-per-year
drift less often than it flags a flat pre-period cannot license a result, so the
register's flat placebo is now described as weak evidence and the base-period,
cluster-level and matching batteries carry the argument. The advertised 80%-power
MDE was measured at the MDE too: honest for the effect test (78,7%) and 9 pp
optimistic for the rule (70,7%), because the gate takes its cut. Disclosure
rather than repair, in both cases: the threshold stays at 1,96 because moving it
after seeing the measurement is the post-hoc standard pre-registration exists to
stop.

The same pass answered the question the first one only disclosed: *why* the cell
SE is too narrow. A cohort's cells reuse the same treated markets and base
period, so their error is common — and how common is not a free parameter. A cell
differences the same markets against a shared base period, so its own variance is
twice the variance of one draw and the covariance between two cells of a cohort
is one draw: the correlation is ½, by algebra. `se_shared_arm` is that formula
(ρ = 1 on the cross terms is the accompanying bound). Measured, ρ = ½ sits within
−8,4% to +4,3% of the true SD with 90–96% coverage, where the cell SE is 8,7–29,3%
short with 84–91%; the bias rises monotonically along the whole measured curve,
so the derivation survives rather than being one lucky knob. The register reports
the family instead of a single interval, and the pre-trend gate's excess is
identified as a pricing rule rather than a property of the statistic: ρ = ½ takes
its false-failure rate from 15,7% to 7,3% and the bound to 4,3%, at the cost of
power (20,3% → 10,0% → 6,7%). The fields are reported and deliberately not wired
into `verdict()`: switching the rule's pricing is a pre-registration decision
with a measured cost, and it belongs to the national run's design, not to a code
change made after seeing the numbers.

**Then persistence, which breaks the tie.** The register's rents are serially
correlated and the generator's markets were iid, so the same shape was re-run
with an AR(1) market component at 0,8. On annual cells it is almost a no-op (the
calibrated ρ moves from about 0,65 to 0,75 and ρ = ½ still covers 95%). On the
register's sixteen quarterly cells it is not: ρ = ½ — the derivation this all
rested on — falls to **88,5% coverage** and 18,8% short of the true SD, while the
market bootstrap climbs to **98,5%**. The derivation's own prediction, since a
persistent base period is a larger share of a two-period difference. Then the parameter itself got
estimated instead of assumed: on the register — log rents, market and quarter
effects removed, 2019Q1–2024Q1, 6 056 pairs, 484 markets — the transitory
component has a lag-one autocorrelation of **−0,006** (SE 0,02), i.e. white noise
once the two effects are out. So the register sits in the *iid* regime, where
**both** legs hold (94,0% and 95,5%), and the 0,8 row is a stress case that
identifies which to trust if that ever changes: the market bootstrap (1,07 pp,
t −6,6) stays calibrated where the closed form does not.

**And the cluster route, priced and rejected.** The obvious fix for a national run
with a handful of designating CCAA — a wild cluster bootstrap-t at the CCAA level
— was implemented and measured, and it is the wrong shape for this estimator.
Where cells compare markets inside their own CCAA (the design's intent) each
cluster's influence sums to exactly zero, so a cluster-robust SE is identically
zero rather than small; where cells borrow the national pool the sandwich is
53,8% short of the true SD with 71,3% coverage, and the wild bootstrap-t on it
covers 77,5% while rejecting a true zero 21,2% of the time. The estimator's
randomness lives inside the cells, so the cell is the unit of variation: ρ = ½
and the market bootstrap are the interval, and this is now an argument rather
than a preference.

**Then the register's own shape**, which was the last thing the calibration could
not reach: 310 synthetic markets over 2019Q1–2026Q2, waves in 2024Q2 and 2024Q4,
sixteen post cells from two cohort-groups and six placebos — the artifact exactly.
There the cell SE is 53,4% short of the true SD and covers 64,5% of the time,
while the derived ρ = ½ figure covers 94,0% and the market bootstrap 95,5%. So
`t ≈ −6` is now certified on the structure it is claimed about, and the cell SE it
replaced would have been a coin toss dressed as precision.

Two more rows followed from making the synthetic cohorts unequal, which is the
register's real shape. **The estimand:** with cohorts holding 9, 3 and 1 markets
per region at effects of −3%, −6% and −9%, the cell weight (treated markets ×
post periods, 108 : 24 : 4) puts the truth at −3,71% and the estimator lands at
−3,58%. So a national ATT is cohort-time weighted and therefore close to its
largest designating region's effect — Cataluña's 271 markets against a
six-market CCAA — which is the right answer to "what did the cap do where it was
strongest" and the wrong one if quoted as the average effect. The national
report has to say which. **The renormalisation:** how much the bootstrap's
cohort renormalisation costs depends on how many clusters a cohort holds. Four
of twelve: (3/4)^12 = 3% of draws drop the cohort and the bootstrap is within a
few per cent. One of twelve — Cataluña as its own cluster — (11/12)^12 = 35%,
and the bootstrap then understates the true SD by 29,7% with 80% coverage and a
gate over-rejecting at 14,5%. That replaces the ~59% that used to sit here with
no artifact behind it, and it is pinned by a test. The artifact now also *counts*
it rather than inferring it: every replicate is scored against the point
estimate's cell weights, and on the twelve-cluster synthetic panel the mean
coverage is 62,6%, the floor 41,7%, with all 60 draws losing a cohort. At that
shape the bootstrap prices the reported estimand exactly zero times, which is a
reason to distrust it that does not depend on the CR1 arithmetic. The register's
own run refuses the cluster bootstrap outright, so no published number moved.

**Outcome-data correction (2026-11):** the "SERPAVI 2025" and "SERPAVI 2026"
publications are PDF summaries; the machine-readable database is still
2011–2024 (the pinned file, now covering all 52 provinces). So the annual
outcome window currently ends in 2024. The lever for a second post year is a
`fetch_ipva.py` refresh (INE municipal rent index runs to 2025 on re-fetch;
718 municipios, 120 of them ZMRT-treated) — add IPVA as a secondary outcome
in the DiD rather than waiting for the next SERPAVI database vintage.

**Goal:** estimate the effect of a specific Spanish housing policy on prices
or rents, with a design that survives independent review.

**Why now:** the project has the review machinery, the pipeline, and a proven
DiD template. The two earlier causal designs (migration IV, Saiz terrain) were
rejected on their own merits — policy quasi-experiments have built-in control
groups and clearer counterfactuals.

**Candidate designs, in order:**

| # | Policy | Treatment | Outcome | Data status |
|---|--------|-----------|---------|-------------|
| 1a | **Cross-regional staggered ZMRT DiD** (Ley 12/2023 art. 18) | ZMRT-designated municipalities, staggered 1T2024 → 3T2026, across all declaring CCAA (Catalonia, País Vasco, Navarra, Galicia, Asturias, Cantabria, Baleares, Canarias…) vs non-ZMRT municipalities in the same CCAA | SERPAVI municipal rents (annual, 2011–2025) | ZMRT list: MIVAU quarterly consolidated publication (fetch needed). SERPAVI 2011–2024 pinned; 2025 edition published (fetch needed) |
| 1b | Mortgage/eviction moratoria (2020–2022 COVID extensions) | Provinces with high vulnerable-renter exposure vs low | CGPJ LAU launches per capita (quarterly 2013–2026) | Launches pinned; exposure proxy needs building |
| 1c | SAREB asset sales (2013–) | Municipalities with high SAREB disposals vs low | Local prices, stock composition | Not fetched |
| 1d | Golden Visa changes (2024–2025) | High-foreign-buyer municipalities vs low | Prices at top end | padron_extranjeros pinned; price microdata needed |

**First proof (1a):** fetch the MIVAU consolidated ZMRT list (1T2024–latest
quarter) and the SERPAVI 2025 edition, build a municipality × quarter
treatment table, and run a staggered-adoption DiD (Callaway–Sant'Anna style,
CCAA×year FE, wild-cluster bootstrap) on SERPAVI municipal rent growth.
Observable result: a stable estimate with disclosed pre-trends and a
sensitivity table across control-group definitions, reviewed independently
before merging.

**Why not the 2022 national 2% cap:** it applied to every contract nationwide
— a national break with no cross-section, absorbed by year FE (same
objection the identification memo raises against national policy breaks).
The ZMRT designation is the cross-sectional margin of the same law.

**Kill criterion:** pre-trends fail in all specifications, the estimate
flips sign across control-group choices, or fewer than ~50 non-Catalonia
ZMRT municipalities have SERPAVI coverage (underpowered at municipal grain).
If 1a fails, try 1b before abandoning the direction.

**Uncertainty that would make or break it:** SERPAVI annual grain vs
quarterly treatment timing (designations land mid-year); whether enough
non-Catalonia ZMRT municipalities have SERPAVI rent series long enough to
identify a DiD; treatment anticipation in 2023.

## Direction 3: European comparative

**Goal:** place Spain's housing cycle in a European context using the same
methodology at NUTS-2 grain.

**Why now:** Eurostat publishes building permits, house price indices, and
population at NUTS-2 for 27 countries. Spain's boom-bust-tightening arc has
never been systematically compared to Portugal, Ireland, or Greece — the
countries with the most similar cycles.

**Scope:**

| Layer | Source | Grain | Status |
|-------|--------|-------|--------|
| House price index | Eurostat `prc_hpi_a` (`purchase=TOTAL`, `unit=I15_A_AVG`, annual) | national only | Not fetched |
| Building permits (dwellings) | Eurostat `sts_cobp_a` (`indic_bt=BPRM_DW`, `cpa2_1=CPA_F41001`, `s_adj=NSA`, `unit=NR`) | country + NUTS-2 | Not fetched |
| Population | Eurostat `demo_r_d2jan` (`unit=NR`, `age=TOTAL`, `sex=T`) | NUTS-2 | Not fetched |

All three are on the Eurostat JSON-stat API — the same pattern the repo
already uses for EU-SILC. **Verified 2026-11 against the live API:**
the real dimension codes are `CPA_F41001` / `I15_A_AVG` (not the guessed
`F41001` / `I15`), `prc_hpi_a` carries a `purchase` dimension, Greece's geo
code is `EL`, and **Greece reports no HPI to Eurostat at all** — the price
leg covers ES/PT/IE; Greece enters only via permits and population. This is
the roadmap's forecast failure mode, now a known limit rather than a
surprise: comparability is partial by source availability, and the write-up
must say so.

**Progress (2026-11):** the price and population legs are answered
provisionally from the live API through a read-only connector — Spain +80,6%
against Portugal +163,9% and Ireland +97,2% since 2015, with population +5,8% /
+9,6% / +16,3% and Greece absent from the price axis and shrinking in
population. The results are **not** manifest-pinned and must be replaced by
`make fetch`; method, cross-checks and the two obstacles that blocked more
(JSON-stat responses truncate in this reader; Eurostat's CSV projection is
refused outright) are recorded in `docs/explorations/eurostat_comparison.md`.

**First proof:** `scripts/fetch_eurostat_nuts2.py` (written, registered in
`make fetch`) pulls the three datasets above for ES/PT/IE/GR into
`eurostat_nuts2.parquet`; `explorations/eurostat_comparison.py` (written)
aggregates NUTS-2 to country level, indexes to 2010=100, and writes the
boom-bust-tightening headline per country. Observable result: a chart showing
Spain's cycle against the three comparators with the same definitions.

**Kill criterion:** Eurostat NUTS-2 coverage for the comparators doesn't
match Spain's grain closely enough — e.g., missing permits for Ireland or
price indices at the wrong geography — making the comparison misleading
rather than informative.

**Uncertainty:** definitional differences (Eurostat price indices vs INE IPV,
permits vs viviendas terminadas) may make the comparison descriptive rather
than precisely quantitative. That is acceptable for a first pass if disclosed.

## Direction 4: Cadastral microdata at national scale

**Goal:** scale the cadastral INSPIRE buildings pilot from 4 capitals + 1
province to all 8,131 Spanish municipalities.

**Why now:** the pilot proved the geometry pipeline, barrio allocation, and
coverage disclosure. The INSPIRE atom feeds are public per municipality.
The open question is cost and coverage: 8,131 feeds, each needing download,
parsing, validation, and pinning.

**Phases:**

| Phase | Coverage | Observable result |
|-------|----------|-------------------|
| 4a | All provincial capitals (52) + Madrid/Barcelona provinces | A `/stock/` page covering all capitals with the same validation as the pilot |
| 4b | All municipios in the 10 most populous provinces | Municipal physical-stock maps for ~60% of the population |
| 4c | All 8,131 municipios | National cadastral physical-stock layer |

**First proof:** `scripts/fetch_cadastre_all_capitals.py` (written,
registered in `make fetch`) loops all 52 province feeds, derives each
capital's archive URL from the feed's own enclosure link, resolves the 52
capital INE codes against the pinned SERPAVI reference (verified: 52/52,
e.g. 08→08019 Barcelona, 28→28079 Madrid), and reuses the pilot's GML parser.
Capital codes are `xx900`, except the single-municipality cities
(Ceuta/Melilla: `xx001`); a hard guard rejects any archive whose parsed INE
municipality is not the capital.

**Progress (2026-11):** the analysis layer exists —
`explorations/cadastre_all_capitals.py` summarises every capital's records,
dwellings, floor area, construction-era distribution and residential share
into `artifacts/cadastre_all_capitals.json`, with methods recorded in
`docs/explorations/cadastre_all_capitals.md`. Verified offline on the four
pinned Andalusian feeds: 168,305 records, 4/4 capitals, 0% failures, dwelling
counts in the census-consistent range. **A bug this verification caught:**
an earlier draft accepted `xx900` or `xx001` as the capital code and silently
parsed 14001 Adamuz as Córdoba — the guard above exists because of it. The
other 48 capitals need `make fetch`; the >30% kill criterion is printed by
the script itself.

**Kill criterion:** if more than ~30% of capital feeds fail validation
(malformed geometry, missing attributes, code crosswalk gaps), the per-municipal
approach is too brittle at scale and a bulk download (e.g., the national
Catastro CSV/ATOM archive) should be investigated instead.

**Uncertainty:** download volume and rate limits. The pilot used one feed;
8,131 feeds may need batching, backoff, and a manifest strategy for the raw
XML (pin by hash vs pin by URL+version — the GIS manifest decision from the
identification memo applies here too).

**Hard limit (carried from the pilot):** cadastral counts are property units,
not households or available homes. No vacancy, absorption, or price inference
from this layer alone.

## Sequencing and dependencies

```
Direction 1a (rent-cap replication) ─────────────────┐
Direction 3 first proof (4-country NUTS-2 mart) ────┼──→ all three pass review gate
Direction 4a (52 capital feeds) ────────────────────┘         ↓
                                              synthesis + explorer update
```

- Direction 1a is independent and can start immediately — all data is pinned.
- Direction 3 first proof is independent — new fetches but existing pipeline.
- Direction 4a is independent — new fetches but existing validation code.
- All three converge on the same gate: independent review before any claim
  enters synthesis or the explorer.
- Direction 2 (living pipeline) becomes relevant once any direction produces
  a result that should update with new data — revisit after the first proof
  of any direction succeeds.

## What stays closed

- Migration shift-share IV — rejected on exclusion grounds after independent
  read (`docs/explorations/iv_migration.md`).
- Saiz terrain instrument — null at both grains; reopen only with a
  terrain-vs-terrain matched design (`docs/explorations/identification.md`).
- Tourist-demand panel — null; no new design proposed.
- Valor de Referencia and construction-license probes — parked; reopen with
  a design that needs them, not before.

## Review gate for this roadmap

Each direction's first proof must pass the same independent-read process as
milestone 5 (`docs/review_brief.md`) before its results merge into
`docs/synthesis.md` or any explorer page. The roadmap itself should be
revisited after each first proof completes — a kill criterion met is a
finding, not a failure.
