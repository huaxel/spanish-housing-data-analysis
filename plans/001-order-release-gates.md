# Plan 001: Enforce release-gate order under parallel Make

> Execute step by step only after authorization. Start with `git status --short` and `git diff --stat c2042dc..HEAD -- Makefile tests/test_make_gates.py`. Compare the excerpts below with the live tree, including uncommitted changes. Do not overwrite pre-existing work. Report the result for the advisor to update the index. Do not commit, push or deploy without explicit authorization.

## Status

P1 · S effort · LOW risk · bug / tooling · no dependencies · planned at `c2042dc`, 2026-12-01.

## Why this matters

The full release gate promises `lint → fetch → build → analysis → rental-registers → proh-households → verify → audit → test`. Without dependency edges, parallel Make can verify a partly rebuilt tree, or run analysis before newly fetched data are built. This also applies to an inherited parallel `MAKEFLAGS`. Direct calls to individual targets must retain their current behavior.

## Current state

- `Makefile:217–222`: `gates: lint fetch build analysis rental-registers proh-households verify audit test`. These are siblings; GNU Make 4.4.1 on the advisor machine does not serialize them under `-j`. The `.PHONY` list at line 1 omits `gates`.
- `Makefile:92–105`: build writes data consumed by verify, including regenerated provenance. The comments at lines 217–221 document that sidecars must also be rebuilt between the two.
- `Makefile:173–177`: `analysis` uses `scripts/run_analysis.py` for its own parallelism; ordering the aggregate must not change this. `tests/test_run_analysis.py:37–82` provides the example of asserting real producer/consumer order rather than relying on comments.
- `.github/workflows/ci.yml:11–19`: offline CI is `uv sync --group dev`, `make lint`, `make test`; network-backed `make gates` is a release operation, not a local test fixture.

## Scope and Git workflow

Only `Makefile` and new `tests/test_make_gates.py`. Use a clean isolated checkout if an executor is dispatched. Do not touch fetchers, inputs, docs, analysis worker counts, build products, or CI configuration. Do not run network-backed gates against the user's live tree.

## Steps and tests

1. Add an offline execution fixture using `tmp_path`: load the real Makefile into a temporary copy and append test-only overriding recipes for the nine stages and `.PHONY` declarations. Append a no-op `audit-docs` override because `audit` depends on it. Override rather than duplicate the production `gates` target. Each stub records `start` and `end` in a common log and sleeps briefly between them. Use `subprocess.run(["make", "-j8", "gates"], cwd=tmp_path, ...)`, with a short timeout and controlled `MAKEFLAGS`. Assert the exact interleaved start/end sequence. Add a case where build fails after recording start; assert a nonzero exit and no starts after build. Match existing `tmp_path`/pytest conventions. **Verify:** `uv run python -m pytest -q tests/test_make_gates.py` should initially fail on the parallel test, without a real fetch.
2. Add `gates` to `.PHONY`. Replace sibling prerequisites with one recipe that invokes each stage through `$(MAKE)` sequentially and stops on the first failure. Prefer one `$(MAKE) <stage>` recipe line per stage; separate invocations preserve the recursive Make jobserver and expose which stage failed. Do not introduce global `.NOTPARALLEL`, a minimum Make version bump, or prerequisite edges on public standalone targets. **Verify:** the focused tests now pass; a single-stage invocation in the same fixture logs only that requested stage (plus any documented prerequisite).
3. Run `make lint`, `make test`, and `git diff --check`; all must exit zero for a clean baseline. If the workspace already records unrelated failures, report exact output without fixing them. Review a dry run in an isolated checkout if useful; real `make gates` remains a maintainer release check, not an acceptance requirement for this orchestration-only change.

## Done criteria

The success, failure, and standalone cases pass; stage order is visibly the same as the documented release contract; no source inputs or artifacts changed; only the two scoped files differ.

## STOP conditions and maintenance

Stop if the live gate already has ordering machinery, test stubs would execute a real stage, or fixing the order requires undocumented changes to another target. Stop on repeated focused failures rather than relaxing exact order. When adding a stage, update both the ordered recipe and the expected fixture sequence. Keep stage-internal parallelism separate from the release gate.
