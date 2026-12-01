# Plan 003: Stage and validate a Europe refresh before replacing live files

> Execute only after authorization. Start with `git status --short` and `git diff --stat c2042dc..HEAD -- scripts/build_europe.py tests/test_europe_refresh.py`. Compare the live excerpts, including uncommitted changes. Work in a disposable checkout or use temporary fixture roots. Do not commit, push, deploy, refresh against the user's live tree, or move production pins. Report completion for the advisor to update the index.

## Status

P2 · M effort · MED risk · bug / data integrity · no code dependency (recommended after 001; independent of 002) · planned at `c2042dc`, 2026-12-01.

## Why this matters

A Europe refresh currently writes new Eurostat files and pins before the later completions and ECB requests and before checking whether the assembled mart builds. A failure can leave a partly updated input snapshot and the previous mart. Validate an entire candidate before publication and restore the old bytes on ordinary handled publication failures. This is not a request for a general manifest service or a crash-atomic multi-file store.

## Current state

- `scripts/build_europe.py:47–66,88–123`: the three refresh functions collect/parse inputs and then write each group to `RAW/europe`, calling `manifest.record` per file. `main():215–229` calls `refresh()`, `refresh_completions()`, `refresh_mortgage_rates()` before `expected_rows()`, `expected_completions()` and `write_mart()`.
- `scripts/build_europe.py:69–85,126–152`: offline builders enforce current SHA/URL pins. Spain completion input is `fetch_mivau_terminadas.pinned_rows()`; `scripts/fetch_mivau_terminadas.py:238–249` reads and validates two existing MIVAU CSV pins. It is not a Europe refresh write target.
- `scripts/build_europe.py:155–191`: mart publication already stages a DuckDB in an output-adjacent temporary directory before `staging.replace(output)`. `check_mart()` at lines 194–206 compares row content, not DuckDB bytes. `tests/test_europe.py` exercises synthetic sidecar reads/writes; use pytest `tmp_path` and deterministic fixtures, no real network.
- `src/spanish_housing/manifest.py:33–50`: preserves `snapshot_date`, `sha256` and `sources`; serializes with `indent=2, ensure_ascii=False, sort_keys=True` and a trailing newline. Maintain the schema, source URL / publisher / accessed fields, and unrelated entries. The committed data window and all parsers stay unchanged. `make europe` is offline build, `make europe-refresh` fetches and pins, and `scripts/build_europe.py --check` is read-only.

## Scope and Git workflow

Only `scripts/build_europe.py` and new `tests/test_europe_refresh.py`. Out of scope: generic manifest refactor, analysis gate changes, fetcher or estimator changes, versioned directory swaps, data redistribution, production snapshots, frontend or deployment changes. Use an isolated checkout for implementation. Python 3.11+; avoid newer-only stdlib APIs.

## Steps and tests

1. Separate downloading/decoding from publication. Replace the three eager write paths with helpers that return complete candidate payloads and metadata keyed by the existing destination paths. Preserve existing timeout/header behavior and validate with existing `decode`, `PARSERS`, and `annual_rates`. Factor assembly into shareable functions: offline `expected_rows`/`expected_completions` enforce existing file pins, then call the same assembly used by refresh. The refresh path assembles from candidate bytes and verified existing MIVAU inputs only. Do not call `manifest.record` for staging. **Verify:** add `tmp_path` tests injecting a failure in each source group and in final row assembly (including a failed Spain pinned read); existing files, pins, and mart remain byte-identical and no new live destinations appear. `uv run python -m pytest -q tests/test_europe_refresh.py tests/test_europe.py` passes.
2. Build the candidate mart in scratch on the destination filesystem, then run `check_mart` on that candidate. Build the candidate manifest from a copy of the previous manifest, update only Europe input SHA-256 values and source metadata, and keep normal snapshot-date/serialization semantics. Check the original manifest has not changed before publication; define a single-writer precondition for this scoped operation, not a claim about concurrent writers. Only after every validation succeeds replace the Europe raw inputs, manifest, and mart. Stage replacements alongside their destinations, preserve old bytes (or absence), and roll back writes made by this invocation if an ordinary publication error is raised. Emit an explicit recovery error if rollback itself fails. Do not claim multi-file crash or power-loss atomicity. **Verify:** inject a failing mid-publication replacement; after rollback every original byte and missing destination is restored. On success verify only intended pins changed, unrelated pins survive, and mart content passes `check_mart` against the new snapshot. Test a disk/build error while still staging as a separate case.
3. Run `make lint`, `make test`, `git diff --check`, and the focused suite including `tests/test_europe_completions.py` and `tests/test_europe_mortgages.py`. Expect zero exits against a clean baseline. If the archived local snapshot is available, `uv run python scripts/build_europe.py --check` should still verify its **297 country-years and 20 completion rows** without writing. Do not run `make europe-refresh` on production data to prove the success path; the test uses real DuckDB in a temporary directory with fake payloads.

## Done criteria

All download, parse, pinned-Spain validation, and staging failures leave old state unchanged. A simulated ordinary publication error rolls back, and successful fixture refresh leaves raw bytes, pins, and mart consistent. Offline build/check behavior is preserved. No production input, artifact, or out-of-scope file is changed.

## STOP conditions and maintenance

Stop if the destination does not permit same-filesystem staging, a new parser or schema appears necessary, a concurrent writer is detected during the operation, or rollback cannot restore original bytes. Report these instead of retrying against production. When adding a European source, include its candidate download, decoder, manifest entry and publication target in the same staged path. Crash-safe and concurrent multi-writer publication is a separate design if ever needed.
