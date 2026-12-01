# Plan 009: Declare the producer graph once

> Execute only after authorization. Start with `git status --short` and `git diff --stat 5fa0977..HEAD -- Makefile scripts/run_analysis.py scripts/audit_claims.py src/spanish_housing/model_freshness.py tests/test_run_analysis.py tests/test_make_gates.py tests/test_model_freshness.py`. Check the live excerpts and preserve existing uncommitted work. Report completion for the advisor to update the index. Do not commit, push or deploy without authorization.

## Status

P2 · L effort (split into three phases that each land on their own) · MED risk · architecture / verification · after 001 and 002 (both landed) · planned at `5fa0977`, 2026-12-01.

**Done on local `main`.** Phase A (`61aef14`) added the registry, Phase B (`198435f`) switched the analysis and freshness consumers, and Phase C (`a7fe663`) switched the sequential Make recipes. To inspect the commands without executing them, run `uv run python scripts/pipeline.py run <phase> --list`. The release gate retains its original order. The [plans index](README.md) records the checks and the missing pinned Eurostat input; no live fetch or full release gate was run.

## Why this matters

The repository records which script produces which file, what it reads, and how it is checked in at least four separate, hand-maintained places. A new estimator has to be registered in each one, and only a full local gate (about 20 minutes, never run in CI) notices when they disagree. They have already drifted. Plan 002's integration found that the Wild AR expected inputs were missing `explorations/iv_migration.py`. The Makefile carries two comments about order bugs a full run found (`build`: chart provenance and the ECV joint rebuild, 2026-11-28; `gates`: sidecars regenerated between `analysis` and `verify`, 2026-11-29). Commits such as "Re-pin the rebuilt sidecars after a full gate run" fix the same class of problem.

The goal is one declarative registry of steps. The run order, the analysis stages, and the freshness contract are derived from it. A consistency test fails offline, in CI, when any consumer disagrees with it.

## Baseline before Phase A

- `Makefile:14–90` (`fetch`), `92–102` (`build`), `104–150` (`verify`), `173` (`analysis`), `180–193` (`stock-rent`), `225–235` (`gates`). These are ordered lists of `uv run python <script> [--check]` lines. Some order constraints are known only from comments.
- `scripts/run_analysis.py:41–117`: there are hand-sorted stage lists (`INSTRUMENT`, `INDEPENDENT`, `DEPENDENT`, `DERIVED`, `LEDGER`). At `119–185`, `DEPENDENCIES` holds `(artifact, producer, consumers)` triples, and line 187 holds `STAGES`. `tests/test_run_analysis.py` proves the stages honour `DEPENDENCIES` and catches undeclared shared artifacts by scanning paths that scripts mention. Keep that scan: it is the only check on undeclared inputs.
- `scripts/audit_claims.py:30–210`: `MODEL_FRESHNESS` holds `(label, output JSON, producer)` triples, with repeated outputs allowed. At `221–380`, `EXPECTED_DATA_INPUTS` lists the declared inputs for each output. `check_freshness()` at line 400 asserts exact coverage through `src/spanish_housing/model_freshness.py`. The module opens `marts.duckdb` at import time, so tests must not import it.
- Producers stamp `data_sha` through `src/spanish_housing/ols.py:248 model_meta(script_path, data_paths)` or an explicit equivalent. Each producer passes its own literal list of paths, which is a fourth copy of the inputs.
- `tests/test_make_gates.py` pins the `gates` stage order using a stubbed Makefile.

## Design

Create a new pure module, `src/spanish_housing/pipeline.py`. It must not do any I/O at import time. It holds a tuple of frozen `Step` records with these fields: `script`, `phase` (`fetch`, `build`, `analysis`, `sidecar` or `verify-only`), `inputs` (repo-relative paths), `outputs`, `check` (whether `--check` exists and belongs in `verify`), and `freshness_label` (or `None`). Add pure helpers to compute topological stages, the producer of each path, and the expected inputs of each output. Keep the following unchanged:
- the existing data shapes (`STAGES`, `DEPENDENCIES`, `EXPECTED_DATA_INPUTS`);
- the hash semantics;
- the manifest format;
- each script's command-line flags.

*As built in Phase A:* each step is one command in one phase. `check` became separate `verify`-phase steps, because some verify commands are standalone scripts and a script can run in several phases (`build_ecv_joint.py` runs in fetch, build and verify). `freshness_label` became `freshness: ((label, output), …)`, so the registry names which output the gate pins, separately from unpinned outputs such as `bartik_predicted.json`. The province inventory runs in `fetch` and the registry records its feed dependency; most fetch steps and all verify steps do not declare file dependencies yet. The analysis edges now match the registry without exceptions, and `panel_tourist` is registered once. Phase B must preserve the existing barriers: plain longest-path layering would put independent estimators beside `bartik_predict` in stage 0, changing concurrency. Phase A checks edges and order rather than deriving stages.

Do not add a workflow framework (Make pattern rules, dagster, doit, snakemake). Inputs list direct file dependencies only. Do not claim the registry discovers transitive code dependencies or reads made through SQL.

## Steps and tests

1. **Phase A: registry plus consistency, no behaviour change.** Build `pipeline.py` by transcribing the four current sources. Where they disagree, stop and record the disagreement rather than choosing a side (see STOP conditions). Add `tests/test_pipeline_registry.py`. It must parse the Makefile target bodies, import `run_analysis`, and read the `MODEL_FRESHNESS` and `EXPECTED_DATA_INPUTS` literals with `ast` so the marts are never opened. It asserts that:
   - every Makefile `fetch`, `build`, `analysis` and `verify` command maps to exactly one step and the reverse;
   - each derived topological order is consistent with the Makefile order;
   - the derived `run_analysis` stages and dependency edges equal the hand-written ones (as a set, and in stage order);
   - the derived expected inputs equal `EXPECTED_DATA_INPUTS` exactly.

   Prove that the test catches drift by temporarily deleting one input, one edge and one Makefile line; each change must make it fail. Revert those changes. **Verify:** `make lint`, `make test`, and `git diff --check`.
2. **Phase B: derive the analysis side.** Replace the literal stage lists and `DEPENDENCIES` in `run_analysis.py` with calls to the registry. The `--serial` and `--jobs` behaviour and the stage-0 instrument and last-stage ledger rules stay the same. `tests/test_run_analysis.py` must pass unchanged, including its path-mention scan. Then derive `MODEL_FRESHNESS` and `EXPECTED_DATA_INPUTS` in `audit_claims.py` from the registry, keeping repeated labels and claim counts. Change one representative producer, `explorations/panel_provincial.py`, to take its `data_paths` from `pipeline.inputs_of(__file__)`. Its emitted JSON must stay byte-identical for unchanged data. Leave the other producers on their literals; the Phase A test already pins them. **Verify:** focused tests, `make lint`, and `make test`. If pinned data is present, run `check_freshness()` and confirm all 48 checks still pass. Then run `make analysis` on a disposable copy and compare the output hashes with a serial run.
3. **Phase C: derive the Makefile lists.** Add a `scripts/pipeline.py run <phase>` entry point (and `--list` for a dry run) that runs the registry's steps in topological order with the same `uv run python` commands. Point `fetch`, `build`, `verify` and `stock-rent` at it. Keep `gates` as it is, so `tests/test_make_gates.py` passes unchanged. Fold the sidecar regeneration in `gates` (`rental-registers`, `proh-households`) into the derived order instead of keeping it as a comment-enforced extra stage. **Verify:** for each phase, the command list printed by `--list` must equal, order and all, the Makefile list being replaced (save the old list before editing). Then run `make lint` and `make test`. A full `make gates` is a release follow-up, not part of this plan.

Optional, not in scope: incremental rebuilds that skip steps whose recorded input hashes match. Propose this only after Phase C and only with a measured saving.

## Scope and Git workflow

- Phase A: new `src/spanish_housing/pipeline.py` and `tests/test_pipeline_registry.py`.
- Phase B: `scripts/run_analysis.py`, `scripts/audit_claims.py` (registry tables only, not claim tables), and one producer.
- Phase C: `Makefile` and new `scripts/pipeline.py`.

Each phase gets its own worktree and lands only after review. Do not regenerate tracked JSON, re-pin the manifest, fetch live data, or deploy. Coordinate `Makefile` edits with any open branch. The project uses Python 3.11+, Ruff and pytest.

## Done criteria

Adding an estimator means one `Step` entry plus its script. If that entry is missing, or the script reads a path that is not declared, `make test` fails offline. `run_analysis` stages, the freshness contract and the Makefile phase lists are derived from the registry, or checked against it until they are switched over. Outputs, hashes, claim counts and gate order are unchanged.

## STOP conditions and maintenance

Stop and report if any of the following happens:
- Two current sources disagree about a step's inputs or order and the intent is unclear. Plan 002's `iv_migration.py` case shows this happens.
- A producer picks its inputs dynamically in a way a static list cannot describe.
- A Makefile line depends on shell behaviour that the runner cannot reproduce exactly (environment exports, `cd`, pipes).
- Deriving the stages would change which scripts run concurrently in a way `--serial` comparison shows to be non-identical.

Phase A is worth landing alone. If B or C stalls, the consistency test still turns silent drift into a red CI run.
