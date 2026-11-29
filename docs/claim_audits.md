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
6. **Separate verdict from implication.** Reproducing an arithmetical figure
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

## Limits

- Only claims the pinned data can decide. This is not a general fact-checking
  service, and it will not adjudicate a claim whose source data is not pinned
  — it will say so and name what would decide it.
- Quotes age. Each record carries its access date, and a claim superseded by a
  later publication is a new record, not an edit.
- The verdict is about arithmetic and definitions. Where the interesting
  dispute is causal (does rent control reduce supply?), the audit is silent by
  construction; that question belongs to `docs/explorations/zmrt_national.md`.

## Adding a claim

Copy a record in `RECORDS`, quote the sentence, keep URL and access date, and
add one check per number. Keep `caveats` for what the verdict does not cover.
The artifact lands in `artifacts/external_claims.json` (git-ignored, rebuilt by
`make audit`).
