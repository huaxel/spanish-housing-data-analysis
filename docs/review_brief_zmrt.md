# Independent review brief: national ZMRT staggered DiD (roadmap 1a)

Status: **SECOND PASS DONE (2026-11); the national run still needs a networked
fetch and a licence decision.** Prepared 2026-11. Same protocol as the milestone-5 brief
(`docs/review_brief.md`): read-only, attack the analysis, cite file+line for
every objection, distinguish "wrong" from "under-disclosed".

First-pass outcome: `SOUND-WITH-CAVEATS` on the arithmetic, `OVERCLAIMED` in
four sentences. 122 figures checked, six wrong and all small; both register
coefficients reproduced independently to 6 dp. Nine findings were fixed in
code and prose (aggregate SE, the retraction built on it, the pre-growth
difference SE, three `verdict()` branches, the undisclosed event-study
pre-leads, `n_ccaa`, the within-CCAA fallback, "~317"). Disposition table and
the list of what is still open: `docs/explorations/zmrt_national.md` §
"Independent review".

Second-pass outcome: the arithmetic held and the *calibration section* was
`OVERCLAIMED` — sixteen findings, most of them numerical errors that flattered
the instrument, plus one real gap: the synthetic generator never violated
parallel trends, so every gate rate in the note was a false-failure rate and the
gate's power had never been measured. That is now measured at the artifact's own
shape (15.7% false failures, 13.0% / 20.3% / 37.0% power at 0.5 / 1 / 2 pp per
year), and the register's flat placebo is described as weak evidence rather than
a pass. The advertised 80%-power MDE is also now tested at the MDE: honest for
the effect test (78.7%), 9 pp optimistic for the rule (70.7%). It also closed
the first pass's open question about *why* the cell SE is narrow: a cohort's
cells share their error, and the sharing has a known size — ρ = ½, because a cell
differences the same markets against a shared base period. (The earlier answer,
an arbitrary upper bound at +18.8% to +57.7%, was replaced by that derivation.)
So the register's precision claim is now t ≈ −6, |t| between 4,5 and 12,9, and
the gate's over-rejection is identified as that pricing rule. The
within-group correlation then turned out to be derivable rather than fitted: a
cell differences the same markets against a shared base period, so two cells of a
cohort share one noise draw against each one's two, i.e. ρ = ½. Measured, that
member sits within −8,4% to +4,3% of the true SD with 90–96% coverage, and on the
register it gives 1,17 pp against the market bootstrap's 1,07 pp — two
independent routes agreeing. A third pass has already answered the brief's remaining suggestion — the wild
cluster bootstrap-t — with a negative result worth knowing before it is proposed
again: at the CCAA level the cluster-robust variance is identically zero when
cells compare markets inside their own CCAA, and 53,8% short of the true SD when
they borrow the national pool (wild coverage 77,5%, size 21,2%). The estimator's
variation is within-cell, so the cell is the unit. The generator's markets can
now be persistent too, and at the register's shape that matters: with an AR(1)
component at 0,8 the ρ = ½ derivation falls to 88,5% coverage while the market
bootstrap rises to 98,5%, Estimating the parameter from the register then took
the sting out of it — the residual after market and quarter effects has a lag-one
autocorrelation of −0,006 (SE 0,02), so the sample is in the iid regime where both
legs hold and 0,8 is the stress case that identifies the robust one. Within-comarca
fixed effects are now in, both as FE (comarca×quarter: −5,73%, t −8,01, against
−5,79% for plain TWFE) and as a control-scope battery, and they falsify the
spillover threat rather than confirming it: the next-door control produces the
largest ATT of the three scopes, and the balanced sample's outside-comarca pool
cannot clear the control floor and falls back to all controls, which is a check
that could not run. Its local placebo is in as well — the
same fit on pre-treatment quarters with the cap dated four quarters early —
at +1,12% (t 1,77), passing at 5% and pointing the harmless way, with the
group-time placebo cell at that same fake date reproducing the t exactly. The cohort
renormalisation inside the block bootstrap is no longer merely admitted: each
replicate is scored against the point estimate's cell weights, and on the
twelve-cluster synthetic panel of the national shape the mean coverage is 62,6%
with every draw losing at least one cohort — so the cluster route cannot price
the reported estimand there at all, which is a second reason (independent of the
CR1 cancellation) to keep it out of the verdict. That measurement has since been
acted on rather than filed: **amendment A1** prices a block SE for the verdict
only when its replicates carried at least 0,90 of the reported estimand's weight
on average, and refuses one whose coverage was never recorded. It was written
before the national data existed, and it wants the reviewer's eye rather than a
second opinion from me — its effect is that a twelve-cluster national design
lands `DIRECTIONAL_ONLY` whatever the point estimate says, so if it is wrong it is
wrong in a way that visibly suppresses a result. Re-running the calibration says
how total that is: `ESTIMATE_DETECTED` is now reached in **none** of the eighteen
calibrated designs, against 70,7% at the advertised MDE before the amendment. The
rule's priced branch — the block bootstrap — is refused at every shape measured
here. **That
is the accepted position, not a pending question** (decision recorded 2026-11): a
design whose cohorts are its clusters cannot price its own variance, and the rule
says so rather than borrowing an SE from a different estimand. The rejected
alternative is on the record too — pricing the verdict with the market bootstrap,
calibrated at 95,5% coverage at the register's shape — so a future reviewer can
see what was declined and why, not just that something was — and here the record
has moved since the decision. Measured on the seventeen-CCAA shape the national
run will have, the market bootstrap covers 73,5% of panels, while the derived
aggregate at ρ = ½ covers **95,0%** at −6,9% bias: the only route that holds
nominal coverage at that shape. Pricing the verdict with it is amendment A2, and
A2 was declined at a moment when no route held at any shape. One now holds at
one, so a reviewer should treat A2 as re-openable on evidence rather than settled
by assumption; changing the rule is the review gate's call, not a silent edit.

The trade is measured, so nobody has to argue it from premises. The rule has been
run both ways on the same national panels, with the derived aggregate everywhere
the block bootstrap stood: it reaches `ESTIMATE_DETECTED` in 8 of 200 panels at a
true zero (4,0%, under the 5% the threshold promises), in 130 of 200 at −2,18 pp
and in 152 of 200 at its own 2,56 pp MDE — 60% wider than the 1,60 pp the refused
block SE would have quoted, and 76,0% where the 2.802 constant promises 80%.

The pre-trend gate is the second half of what A2 changes, and the first version
of this measurement got that wrong by leaving the gate block-priced: the failure
count is 49 of 200 under the block gate against 11 under the derived one, because
the gate's false-failure rate is 24,5% block, 9,5% cell and 5,5% derived. So A2
does not only price the estimate, it stops rejecting 38 panels for a reason that
lives in the bootstrap's renormalisation rather than in the pre-period. The
decision is therefore two questions rather than one: is a nominally sized verdict
with a 2,56 pp MDE worth more than a rule that makes no precision claim, and is a
gate that fails 5,5% of flat panels better than one that fails 24,5%? The matching caliper
applied market by market is in too: controls drawn only from the treated market's
own bin of two-year pre-growth give −6,68 / −7,04 / −6,34% across bands against
the cohort-median −5,81 / −6,57 / −6,66%, placebos passing, at the cost of
dropping up to 115 treated markets to the thinnest stratum. Full disposition
table in the same section of the note.

One item below is now known to be unanswerable on the current data rather than
merely unanswered: the timing sensitivity (declaration quarter vs
`fecha_disposicion`) cannot run, because the register keeps only the resolution
date. The cohort-key problem — a year in which two CCAAs designate disabled the
within-CCAA control rule for that whole cohort — is fixed: cells are keyed by
(year, CCAA) and the single-CCAA artifact is unchanged apart from a new
`group_ccaas` label. The matching specification now carries its own placebo, and the
block bootstrap refuses below ten clusters instead of reporting an SE that
shrinks as clusters are removed. A second pass should start from what is still
open — within-comarca FE, the matching caliper, and the cohort renormalisation
inside the bootstrap — and from the national run itself. It should also take
the measured calibration
(`explorations/zmrt_calibration.py`) as an
input rather than re-deriving it, including its corrections from the second
review: the estimator is unbiased and slightly narrow, the quoted MDE is honest
for the effect test (78,7% at exactly that effect) and 9 pp optimistic for the
rule (70,7%, because the gate takes its cut), and the pre-trend gate fires at 10%
instead of 5% whether priced by the cell SE or the cluster bootstrap. It fires at
15,7% at the one-CCAA, two-window shape this brief's subject actually has, where
it catches 13% of half-a-point-per-year violations and 20% of one-point ones — so
the register's flat placebo is weak evidence rather than a pass, and the
one-window variant (9,7%) buys its size by being nearly powerless. The pool-size
experiment answers the obvious follow-up in the other
direction: four times the control pool drives the cell SE to −19,4% of the true
SD and the rule's size to 10% at a true zero effect (12,7% for the bare |t|), so
the defect scales with the pool and the national register (hundreds of controls
per cell) is the worst case, not the best. If any of those numbers is itself wrong, that is the
finding. The between-cell variance was the obvious candidate and is now measured: it is
worse than the cell SE under a constant effect (−25,4%) and exact under genuine
heterogeneity (+0,4%), while the cluster bootstrap is the mirror image (−8,9% /
+41,1%). Since nothing in the data says which regime a given panel is in, both are
reported and the wider interval is quoted. What remains open is smaller and
sharper: why the gate still sits at 7% with the bootstrap pricing and three
cohorts, and whether a two-way cluster on market and base period beats both
one-way forms. A noiseless control arm does not help, so the sharing is in the
treated arm and the base period, not the controls.

## Verdict requested

`SOUND` / `SOUND-WITH-CAVEATS (list)` / `OVERCLAIMED (list)` / `UNSUPPORTED (list)`
— one per section below, plus overall.

## What is being reviewed

| Path | Role |
| --- | --- |
| `docs/explorations/zmrt_national.md` | Design note: estimand, threats, kill criteria, smoke-test record |
| `scripts/fetch_zmrt_national.py` | Treatment register build (BOE XML → `zmrt_municipios.parquet`) |
| `explorations/zmrt_national.py` | Staggered DiD estimator (TWFE, CCAA×year FE, wild bootstrap) |
| `artifacts/zmrt_national.json` | Current output (Catalonia-only register, two outcomes) |
| `docs/roadmap.md` | Where this sits in the project |

## The claims under review (once the national register lands)

1. ZMRT designation changed municipal rent growth by β (ATT), estimated by
   staggered TWFE DiD on SERPAVI and IPVA outcomes.
2. The estimate is robust to control-group definition (not-yet-treated vs
   never-treated vs national controls).
3. Event-study pre-trends are flat; the smoke-test pre-lead at k=−2
   (SERPAVI t=2.41) is treated as a disclosed threat, not ignored.
4. The cap bites harder where pre-period rents grew faster (mechanism split
   at the median). Smoke test: right direction, t −0.29 — indistinguishable,
   reported as such rather than spun.
5. The effect is concentrated above the bottom of the distribution: P25
   −0.15% (flat placebos), median −1.16% (flat), P75 −0.72% (pre-trend fails,
   t −3.90). The median is the pre-specified headline; P25/P75 are presented
   as checks. Is that ordering defensible, or does reporting four outcomes
   invite carrying the convenient one?

## Specific attack surface for the reviewer

- **Treatment timing:** quarter = quarter of `fecha_disposicion`, not the
  declaration quarter (Catalonia wave 2 declared 3T2024, effective 2024Q4).
  Annual convention: Q4 designations count as treated from the next year.
  Is this defensible? Sensitivity: declaration-quarter assignment.
- **Estimator:** TWFE has been replaced as the headline by group-time ATT
  cells with not-yet-treated controls (Callaway–Sant'Anna style). The TWFE
  smoke test mis-signed the IPVA outcome (+1.18%) because all treated units
  share one CCAA, so the CCAA×year FE absorbs the treated group's own shock.
  Is the group-time construction right (base period g−1, never/not-yet
  controls, cohort-size weighting), and should TWFE be dropped entirely
  rather than reported beside it?
- **Outcome divergence, re-read:** SERPAVI (new-contract medians) is a stable
  −1.2% to −1.4% across control scopes; IPVA (whole-stock index) is ~0
  within Cataluña and −0.5% nationally. Is the flow-vs-stock reading
  defensible, or does it retro-fit the earlier (+1.18%) sign?
- **Inference:** the 2×2 cell SEs absorb unit-level noise only. A CCAA block
  bootstrap now exists but refuses when every treated market sits in one CCAA
  (the smoke test), which is the honest behaviour — on the national register
  it should engage; check that its draws include and exclude treated clusters
  and that the reported SE is not silently tiny. Is block-resampling by CCAA
  the right level, or should it be provincia/comarca?
- **Control scope (now empirically decided in the smoke test):** pre-period
  placebo cells are flat for within-CCAA controls (t −1.37, +1.21) but fail
  for the SERPAVI all-controls variant (−1.02%, t −6.82). Is it right to
  report within-CCAA as the headline and the all-controls figure as the
  rejected contrast, rather than reporting both symmetrically?
- **Selection:** designated municipalities are high-price/high-growth. Does
  CCAA×year FE + national controls suffice, or does the design need
  within-CCAA controls / matching on pre-trends?
- **Specification curve:** the artifact now reports all six
  scope × minimum-control combinations. On the Catalonia-only sample that is
  effectively two distinct estimates (the minimum-control axis never binds) —
  SERPAVI negative in 6/6, IPVA split 3/3. Is a curve whose axes do not bind
  informative, or does it need genuinely different specifications (matching
  on pre-trends, comarca clustering, alternative base years) to be worth
  reporting?
- **Power:** with annual outcomes ending 2024, wave-1 cohorts have one post
  year. Is the first national estimate even worth reviewing, or should the
  gate wait for IPVA/SERPAVI 2025?
- **Register completeness:** RESOLUTIONS in `fetch_zmrt_national.py` is a
  hand-maintained list; the MIVAU consolidated publication is the authority.
  What is the check that no quarter is missing?
- **Parser:** name matching relies on `muni_key` + aliases reused from the
  Catalonia fetcher; any wrong-code match would silently misassign treatment.
  The Catalonia cross-check guards 271 codes; non-Catalonia matches are
  unguarded — what assertion would catch a collision?

## Ground rules (same as milestone 5)

Read-only. No edits. Every objection cites a file and line. A finding the
project already discloses by name is not a discovery — judge whether the
disclosure is adequate. If a claim can't be checked from the repo alone, say
what is missing.
