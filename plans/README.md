# Housing data pipeline improvement plans

Prepared 2026-12-01 against `c2042dc`. The first three findings were selected for planning. Implementation and review status are tracked below; no commit, merge, push, or publication has been performed.

| Plan | Priority | Effort | Execution order | Status |
|---|---|---|---|---|
| [001 — Enforce release-gate order](001-order-release-gates.md) | P1 | S | First | DONE — approved, uncommitted in isolated worktree |
| [002 — Require freshness inputs](002-require-freshness-inputs.md) | P1 | M | After 001, by recommendation | DONE — approved for baseline, uncommitted in isolated worktree |
| [003 — Stage Europe refresh](003-stage-europe-refresh.md) | P2 | M | After 001, by recommendation | DONE — approved, uncommitted in isolated worktree |

001 removes a race in the release verification workflow. It is not a source-code dependency of 002 or 003; those plans can proceed independently in separate worktrees. If executed in parallel, the advisor maintains this index. Mark each plan IN PROGRESS, DONE, BLOCKED (with reason), or REJECTED (with rationale) as appropriate.

## Execution review

- **001 APPROVE (2026-12-01):** `advisor/001-order-release-gates`, worktree `/home/juan/projects/housing-data-analysis-advisor-001`. Only `Makefile` and `tests/test_make_gates.py` changed. The original Makefile failed two regression cases; the revised version passed all three. Review also reran `make lint`, `make test` (1117 passed, 119 skipped), and `git diff --check`. The network-backed release gate was not run. Changes are uncommitted and have not landed on `main`.

- **002 APPROVE for baseline (2026-12-01):** `advisor/002-require-freshness-inputs`, worktree `/home/juan/projects/housing-data-analysis-advisor-002`. Review reran all 14 focused tests, `make lint`, `make test` (1128 passed, 119 skipped), and `git diff --check`. A controlled fixture exercised the actual audit entry point with complete, omitted, partial, and changed hashes. The data-backed audit was not run; the isolated worktree has no pinned marts or built artifacts. **Before integrating with the user's existing Wild AR changes**, reconcile `EXPECTED_DATA_INPUTS["artifacts/wild_ar_bust.json"]` with the extra `explorations/iv_migration.py` hash that the modified producer emits on the main worktree. The isolated registry deliberately matches `c2042dc`; no producer, artifact, or code on `main` was changed.

- **003 APPROVE (2026-12-01):** `advisor/003-stage-europe-refresh`, worktree `/home/juan/projects/housing-data-analysis-advisor-003`. Only `scripts/build_europe.py` and `tests/test_europe_refresh.py` changed. Review verified staging and publication fault cases, 44 focused tests, `make lint`, `make test` (1127 passed, 119 skipped), and `git diff --check`. The read-only Europe checker accepted an isolated copy of the actual pinned snapshot (297 country-years and 20 national completion rows), without changing the manifest or mart hashes. No live refresh was run. Publication assumes a single writer and is not crash-atomic; ordinary replacement errors roll back, and incomplete rollback reports retained backup paths. Changes remain uncommitted and have not landed on `main`.

**Integration rehearsal:** Independently loaded Plan 002's audit code with the current main checkout as its read-only data and producer root. The only contract adjustment was in memory: the Wild AR expected-input tuple was taken from the live producer declaration and adds `explorations/iv_migration.py`. All 48 registered freshness checks passed against the actual local artifacts. This verifies the reconciliation, not a landed integration or a full `make audit` run. No source, pins, or artifacts changed.

## Baseline and deferred findings

- Advisor baseline: 27 focused pytest tests, Ruff lint and format checks, chart provenance, `scripts/build_europe.py --check`, and `git diff --check` passed. Full fetch/build/audit and deployment were not run.
- Backup/restore safety is actionable but not selected for this batch.
- Repeated mart hashing is not worth a standalone project at roughly 1.5 seconds for the entire freshness check on this checkout. Do not absorb it into 002 without a measured reason.
- A Europe room-use comparison and a Barcelona census case study remain product options, not prerequisites for these repairs.
