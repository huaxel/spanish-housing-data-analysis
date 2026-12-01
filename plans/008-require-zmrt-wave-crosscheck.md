# Plan 008: Require the Catalonia wave reference before accepting an estimator snapshot

P1 · S · low risk · correctness / tests · independent. Planned at `3da5668`, 2026-12-01.

**Handoff:** Use an isolated `advisor/008-zmrt-wave-crosscheck` checkout. Run `git status --short` and `git diff --stat 3da5668..HEAD -- scripts/fetch_zmrt_national.py tests/test_zmrt_national.py`. Those two files alone are in scope. Compare the live CLI and fixture to the excerpts below; stop on conflicting edits. Do not fetch, change pins, run a live rebuild, stage, commit, push or deploy. Report verification to the advisor for the index.

## Why and current state

`scripts/fetch_zmrt_national.py:297–315` compares the two Catalonia BOE code sets to `PROCESSED / "catalonia_rent_control.parquet"`. With no reference, it currently prints `crosscheck skipped` and returns. `main():356–374` calls that helper, then proceeds to compare or write the estimator file. Thus a standalone rebuild on a partly provisioned checkout can replace an estimator snapshot without independently checking its wave assignments. This is not a finding that existing data are wrong. `Makefile:69–71` already runs the reference producer before the estimator snapshot producer on a normal fetch.

| Mode | Missing reference | Present but mismatched reference |
|---|---|---|
| Default build, `--offline`, default `--check` (no `--boe-dir`) | Nonzero; do not write | Nonzero; do not write |
| `--boe-dir DIR --output FILE` or `--boe-dir DIR --check` | Allow scratch processing, explicitly report that the wave cross-check was **not performed** | Nonzero; do not write |

A present but unreadable/invalid reference is **not** a missing reference. Never convert a read error or a mismatch into a warning. A scratch success with the cross-check skipped is not estimator approval.

## Steps and checks

1. **Characterize the contract at the CLI.** Extend the existing `register_cli` fixture in `tests/test_zmrt_national.py:1239–1283` only if necessary. It already creates two synthetic Catalonia XMLs, one partial designation, a reference Parquet, and temporary output paths. Call `run()` once for a baseline, save its bytes, then unlink **only the temporary reference**. Parameterize default build, `--offline`, and `--check` to assert refusal naming the missing reference and byte-for-byte preservation of the old output; include a no-prior-output case to prove none is created. For scratch check and output, capture the explicit skip message; the partial scope must remain present in scratch output, and estimator bytes must not change. With reference present, deliberately swap wave assignments in the fixture (same counts, different codes); both estimator and scratch writes must fail and any existing destinations remain byte-identical. Use a malformed reference case to ensure errors aren't silently ignored.

   **Verify:** `uv run python -m pytest -q tests/test_zmrt_national.py -k wave_crosscheck` selects the named new tests. The missing-required-reference cases should fail against baseline for the expected reason. No real data or network.

2. **Make the requirement explicit at the one decision point.** Pass a required keyword-only mode such as `required=args.boe_dir is None` to `crosscheck_catalonia`. In required mode raise `SystemExit` with the missing file and the name of the reference producer, before any compare/write; for scratch only, report the skipped check. Preserve set comparison by wave and existing refusal of partial scopes on the estimator path. Do not catch broad exceptions, substitute an existing estimator file as its own reference, or filter out a mismatching municipality. Keep `_write_table`'s staged replace and estimator column order intact. Update CLI/module help in the same file to describe the two modes.

   **Verify:** `uv run python -m pytest -q tests/test_zmrt_national.py -k 'wave_crosscheck or fetch_default or expanded_register'` exits 0. Existing successful default and scratch cases must still run. If a consistent local snapshot is available, `uv run python scripts/fetch_zmrt_national.py --check` should print `crosscheck OK` and exit 0 without writing. Do not run that script without `--check` outside the synthetic fixture.

## Done and maintenance

`make lint`, `make test`, `git diff --check` all exit 0; `git status --short` lists only the scoped paths. Setup if needed: `uv sync --group dev` in the disposable checkout only. No standalone typecheck gate. Do not run `make gates` to provision this test. Stop if missing references are part of a documented *estimator* workflow that must continue, if scratch data can flow to `OUT_PARQUET`, or if a fix appears to require changing wave timing, input files or eligibility policy. A future additional estimator wave needs an explicit reference/check of its own; this plan verifies only the two existing Catalonia waves.
