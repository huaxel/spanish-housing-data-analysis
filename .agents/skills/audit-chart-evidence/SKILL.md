---
name: audit-chart-evidence
description: "Explicitly audit the evidence behind one Spanish Housing dashboard chart or published number. Trace its query, source pins, denominator and coverage, then independently recompute a selected value. Not for cosmetic chart edits."
disable-model-invocation: true
---

# Audit chart evidence

Work from the repository root. Start with one chart and one consequential value or comparison. Audit read-only by default: don't refresh inputs, overwrite an existing build, or deploy just to check a number.

1. **Find what the reader is seeing.** Locate the page in `evidence/pages/`, its chart, and the bound SQL. Record the route, chart, selector values, geography, period, and unit. If there's an `EvidencePanel`, check that it uses the chart's query and trace its `files` to `data/input_manifest.json`. For claims affected by preprocessing, follow `evidence/sources/` to the producing script or mart. If a link in the chain is missing, report it rather than inferring it.
2. **Check the meaning, not just the binding.** Independently recompute the selected value from the relevant inputs or pre-ratio columns. Check the denominator population, year alignment, grain, conversions, and suppression rules that matter for this chart. Use a boundary or missing case if it could change the conclusion. For example, `perfil-proxy` annualizes monthly median rent and divides it by same-year mean annual household income; it is not a tenant overburden rate, and the standalone income series cannot fill a missing matched year. Say whether you recomputed from raw data or an existing mart.
3. **Run checks at the right level.** `uv run python scripts/export_chart_provenance.py --check` checks the generated declarations, and `uv run python -m pytest -q tests/test_chart_provenance.py` checks the panel contract. Neither proves the statistic. When auditing a pinned local input, compare its actual SHA-256 with the manifest, not just its published label. To verify UI/export behavior, use the relevant `make evidence-smoke-*` target against an isolated build or a known matching local site; see `docs/reproducibility.md` for prerequisites. A smoke check against the same query proves agreement with that query, not that the query is correct. If a clean rebuild is needed, use the documented `make evidence-build` workflow in an isolated checkout with pinned inputs; don't substitute a refresh or claim fresh build evidence from an existing mart.
4. **Report the evidence.** Give the selected value and independent result, the source/version and denominator, checks actually run, and any unverified boundary (raw-to-mart lineage, build, browser, or coverage). Distinguish an incorrect value from missing evidence.
