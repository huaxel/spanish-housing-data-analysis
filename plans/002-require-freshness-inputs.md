# Plan 002: Verify model freshness against required inputs

> Execute only after authorization. Start with `git status --short` and `git diff --stat c2042dc..HEAD -- scripts/audit_claims.py src/spanish_housing/model_freshness.py tests/test_model_freshness.py`. Check the live excerpts and preserve existing uncommitted work. Report completion for the advisor to update the index. Do not commit, push or deploy without authorization.

## Status

P1 · M effort · MED risk · bug / verification · no code dependency (recommended after 001) · planned at `c2042dc`, 2026-12-01.

## Why this matters

The freshness gate accepts the artifact's own statement of which data to check. A missing `data_sha`, an empty object, or an incomplete mapping can pass if the code hashes match. The gate must know what each producer should have pinned before it trusts an artifact. This is a gate defect, not evidence that existing results are stale.

## Current state

- `scripts/audit_claims.py:30–216`: `MODEL_FRESHNESS` contains `(label, output JSON, estimator script)` triples. Some entries repeat the same output (`panel_tourist` appears twice); preserve existing semantics and do not require unique labels or change claim counts as part of this fix. The module opens `marts.duckdb` at import time (line 20), so new unit tests should import a pure helper instead.
- `scripts/audit_claims.py:243–270`: reads `_meta`, checks `script_sha`, `ols_sha` and the `tourist_inversion` helper hash. Then `for rel_data, want in (meta.get("data_sha") or {}).items():` validates only declared entries.
- `src/spanish_housing/ols.py:248–263`: `model_meta(script_path, data_paths)` emits `{script_sha, ols_sha, data_sha: {p: sha_file(...) ...}}`. Keep its output/schema and calculation unchanged. `explorations/iv_migration.py:167–169` pins `data/processed/marts.duckdb` and `artifacts/bartik_predicted.json`; `explorations/zmrt_calibration.py:949` intentionally emits `{}` because the data are synthetic. `scripts/invert_tourist.py:115–124` also pins a helper hash; preserve that check. The audit previously verified the current local outputs, not a clean clone without artifacts.
- The local worktree already has changes in OLS and several estimators. Read producer declarations to understand them; do not edit or revert those files. `tests/test_run_analysis.py:49–82` exemplifies a checked explicit dependency declaration.

## Scope and Git workflow

Only `scripts/audit_claims.py`, new `src/spanish_housing/model_freshness.py`, and new `tests/test_model_freshness.py`. No producers, hash algorithm, tracked JSON regeneration, source pins, deployment, or estimator logic. No broad cache optimization. Prefer an isolated worktree; use read-only asset access only when a consistent snapshot is available. The project requires Python 3.11+ and uses Ruff and pytest.

## Steps and tests

1. For each existing `MODEL_FRESHNESS` entry, read the estimator's actual metadata construction (`model_meta` or the explicit equivalent), resolve constants to repository-relative file paths, and compare the declaration against the producer's input use. Add an explicit expected-data tuple keyed by artifact path or carried in the existing registry entry. Do not derive this contract from current output JSON or from an inferred default of one mart. Repeated entries must agree. Include an explicit empty tuple for synthetic outputs that do not consume data. **Verify:** add an assertion exercised before the audit loop that coverage is exact (all registered artifacts, no extras), plus tests for a representative main-mart, two-input, and no-input entry where feasible without importing the data-backed audit module.
2. In `model_freshness.py`, add a small pure validation function taking the metadata mapping and expected paths. Reject a missing/non-dict `data_sha`, reject any missing or unexpected paths, and distinguish `{}` from a missing field even for an expected empty set. Compare sets before touching the filesystem; report missing and extra paths clearly. Once shape is valid, `check_freshness()` must verify the hashes using its existing missing/changed-file behavior and retain all code checks, including `wild_grid_sha`. Either leave hash reads in the existing audit loop or pass a hash callback to the tested helper; do not duplicate or change SHA semantics. **Verify:** `uv run python -m pytest -q tests/test_model_freshness.py` exits zero with absent/null/list/empty/partial/extra, valid empty, valid complete and changed-content cases (use temp files or a stub digest reader).
3. Run `make lint`, `make test`, and `git diff --check`. All must pass on a clean baseline. If the correct pinned marts/artifacts are already available, also run `uv run python -c 'from scripts.audit_claims import check_freshness; raise SystemExit(bool(check_freshness()))'` and expect zero failures. Do not regenerate artifacts just to silence an unrelated mismatch; record a missing or stale baseline explicitly. Full `make audit` is a release follow-up if it would otherwise regenerate outputs.

## Done criteria

An attribute-complete artifact succeeds; an omitted required input fails even when every supplied hash matches; synthetic output must explicitly declare an empty map. A real changed input still fails. Code and helper freshness checks and estimator outputs are unchanged. Only the scoped files differ.

## STOP conditions and maintenance

Stop if a producer selects inputs dynamically in a way that cannot be described by a static contract, if producer and current audit require different dependencies and intent is unclear, or if a valid existing artifact would require regeneration or scope expansion. Do not claim that dependency-set validation discovers transitive code dependencies. Future additions to a producer's direct inputs must update its audit contract; keep the two declarations reviewable.
