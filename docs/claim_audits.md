# Auditing other people's housing claims

`scripts/audit_external_claims.py` is the outward-facing twin of
`scripts/audit_claims.py`. The internal audit pins *our* documents to *our*
data; this one takes a claim published elsewhere, quotes it verbatim, and
recomputes it from the pinned marts. It runs inside `make audit`.

The point is not to score debates. It is that a claim about Spanish housing
is usually arithmetic on a public series, and the series is already pinned
here — so the difference between "45 al día" and "67 al día" is a denominator
someone can check, not a matter of emphasis.

## Protocol

1. **Quote verbatim.** The sentence, not a paraphrase, with source, URL and
   access date. A claim you cannot quote is a claim you cannot audit.
2. **Restate as a proposition.** One sentence, in the source's own terms,
   listing every number it asserts. Ambiguity that survives the restatement
   goes in the caveats rather than being resolved in the auditor's favour.
3. **Name the pinned data.** The mart and column that decides it. If no
   pinned data decides it, the verdict is `UNVERIFIABLE` and the reason names
   the missing input — never a hand-wave.
4. **One check per asserted number**, with a tolerance you can defend. An
   exact integer from a discrete series gets tolerance 0; a share carried to
   one decimal gets the rounding it was printed with.
5. **Record the denominator.** "Al día" is meaningless without 365 vs 90 vs
   working days, and quarterly-vs-quarterly is not annual-vs-annual.
6. **Put the contrast beside it.** A `contrast_check` is a pinned measurement
   the source does not assert but a reader needs: paid contract rents behind an
   asking-price headline, real growth behind a nominal one. Contrasts never
   change a verdict — but they are this repo's own statements, so a mismatch is
   a regression, not a footnote.
7. **Separate verdict from implication.** Reproducing an arithmetical figure
   says nothing about whether the situation it describes is good, bad, or
   causal. Verdicts cover the sentence only.

Verdicts: `SUPPORTED` (every component reproduces), `PARTIAL` (some do),
`REFUTED` (none do), `UNVERIFIABLE` (pinned data cannot decide it; reason
recorded).

Two rules keep it a service rather than an opinion column:

- **A third party being wrong never fails the gate.** A `REFUTED` claim exits
  0 — publishing a correction is not a build error. Only a *context* check
  failing fails the gate, because that means the pinned data moved under a
  record, which is a regression in this repo.
- **No upgrades.** Nothing here converts a correct number into a causal or
  evaluative claim about rent control, evictions or supply.

## First pass (2026-11-29)

| Claim | Source | Verdict |
| --- | --- | --- |
| 2025: 24.540 lanzamientos, 18.317 LAU (74,6%), 4.346 hipotecarios, 1.877 otros | Antena 3 | `SUPPORTED` (5/5) |
| "67 al día en 2025" | Electomanía | `SUPPORTED` (67,23 on 365 days) |
| 1T2026: 4.005 lanzamientos, 44,5/día, −45,4% vs 1T2025 | Antena 3 | `SUPPORTED` (3/3) |
| "Los desahucios caen un 11% en 2025, hasta los 25.540" | Forbes España | `PARTIAL` (1/2) |
| "310 ámbitos en 4 CCAA … 271 en Cataluña, el 89% del total nacional" | Filtrent, citing BOE-A-2026-9175 | `UNVERIFIABLE` |
| "el precio medio del alquiler ha aumentado un 94% … de 6,97 a 13,54 €/m²" | Fotocasa | `SUPPORTED` (2/2) |
| "28,5% acumulado 2015–2022 (10,8% real)" | Banco de España, DO 2432 | `UNVERIFIABLE` |

What that pass actually established:

- **Both daily rates are right and they are not comparable.** 67 al día is
  24.540 over 365 calendar days; 44,5 al día is 4.005 over a 90-day quarter.
  Every outlet quoting one against the other is comparing an annual rate with
  a quarterly rate, and the −45,4% is a 1T-vs-1T comparison, not evidence
  about the year.
- **A national headline number is wrong.** Forbes' headline says 25.540 while
  its own body and the pinned series say 24.540 — the −11% change in the same
  headline is correct, so the error is the level, not the direction. This is
  the failure mode the audit is built to catch: a plausible number, one digit
  away, propagated by syndication.
- **The ZMRT national figures are not yet auditable here, and the register's
  Catalan leg is confirmed.** The pinned register holds 271 municipios in one
  CCAA, which reproduces the Catalan figure exactly; the national totals need
  the 7 BOE resolutions in `make fetch`. The quoted paragraph is also
  internally inconsistent — 271/310 is 87,4%, and the 89% implies 304, the
  figure other outlets give for April 2026.
- **"Lanzamientos" is not "desahucios de vivienda habitual".** The CGPJ series
  counts eviction acts across all property types, which the caveats record on
  every eviction claim regardless of verdict.

### The second pass: a number can be arithmetically right and still wrong as a description

The 94% that everyone repeats is the asking price on a portal, over ten years,
nominal. It reproduces exactly — 13,54/6,97 = 94,3%. Set beside the paid-rent
series the same window supports:

| Measure | 2015 → 2024 | Source |
| --- | --- | --- |
| Asking price, nominal (to Feb 2025) | +94,3% | Fotocasa index |
| Contract rent, nominal | +42,0% | SERPAVI, median province |
| Contract rent, real (IPC-deflated) | +15,0% | SERPAVI + national IPC |
| National CPI 2015 → 2025 | +26,8% | IPC |

So the headline is 2,2× the increase in rents actually paid, and the real
increase in paid rents is a sixth of it (15,0% against 94,3%). None of that is a refutation: the
verdict stays `SUPPORTED` because the sentence is true of the series it uses.
The contrast is the audit's actual output — "correct about asking prices" and
"describes the rental market" are different claims, and a headline cannot
borrow the credibility of the second while measuring the first.

The Banco de España's tax-based series (DO 2432) is the useful counterweight:
+28,5% nominal and +10,8% real for 2015–2022. Our pinned contract-rent series
gives +26,3% and +8,9% on the same window — about 2 points apart, which is
close enough to be reassuring and not close enough to be the same series. That
record stays `UNVERIFIABLE`, because the AEAT microdata behind it is not
pinned here; the contrast is recorded as corroboration, explicitly not as
verification.

## Limits

- Only claims the pinned data can decide. This is not a general fact-checking
  service, and it will not adjudicate a claim whose source data is not pinned
  — it will say so and name what would decide it.
- Quotes age. Each record carries its access date, and a claim superseded by a
  later publication is a new record, not an edit.
- The repo's rent marts measure contract rents; portal asking prices have no
  pinned series here, so a claim about *asking* prices can be checked for
  internal arithmetic but not reproduced.
- The verdict is about arithmetic and definitions. Where the interesting
  dispute is causal (does rent control reduce supply?), the audit is silent by
  construction; that question belongs to `docs/explorations/zmrt_national.md`.

## Adding a claim

Copy a record in `RECORDS`, quote the sentence, keep URL and access date, and
add one check per number. Keep `caveats` for what the verdict does not cover.
The artifact lands in `artifacts/external_claims.json` (git-ignored, rebuilt by
`make audit`).
