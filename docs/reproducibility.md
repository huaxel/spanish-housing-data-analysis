# Reproducible setup

## Core pipeline (no Node needed)

```bash
uv sync --group dev
make gates   # lint -> fetch -> build -> analysis -> rental-registers ->
             # proh-households -> audit -> verify -> test
```

The gate stages run in order even with parallel Make. `audit` regenerates the
external-claims JSON and DuckDB before `verify` checks them.

- `make fetch` — downloads all pinned sources into `data/raw`
  (+ Parquet mirrors). Re-running re-pins bytes in `data/input_manifest.json`.
  This is where the time goes: measured 2026-11-28, a full `make gates` took
  20 min 41 s end to end, of which `fetch` was roughly sixteen minutes
  (hundreds of requests to INE and the regional open-data portals); the
  `build` that follows took 13 s, `analysis` 3.6 min, `verify`+`audit`+`test`
  about a minute. Plan the wait around `fetch`, not around the estimators.
- `make build` — refuses to run on unpinned/changed inputs; writes
  `data/processed/marts.duckdb`, `mart_*.parquet`, `dim_territorio.parquet`,
  `coverage.json`. It then rebuilds the rent-income proxy and profile income,
  and finally the ECV joint estimate (offline, from the pinned archive): the
  proxy rewrite changes `housing_access.duckdb`, whose bytes that proof pins.
- `make rental-registers` and `make proh-households` — regenerate two DuckDB
  sidecars derived from the marts, between `analysis` and `verify`. The marts
  are not byte-stable, so `verify`'s `--check` fails on them after any
  `make build` unless they are rebuilt first (measured 2026-11-29: build then
  verify went red on both, and a fresh clone has neither file at all). They
  take seconds, not minutes.
- `make analysis` — re-runs the deterministic estimators whose outputs
  `make audit` requires (git-ignored `artifacts/` JSONs plus the committed
  `explorations/iv_results.json` / `panel_saiz_results.json` copies the
  audit freshness-checks). `bartik_predict` runs first: `iv_migration` +
  `panel_saiz` read its instrument. Required on a clean checkout (where
  `artifacts/` is absent) and after every `make build` (see below).
  Runtime depends on the host and the parallel lane count. `wild_ar_bust`
  and `iv_migration` were the historical hotspots; the single-instrument fast
  AR Wald path cuts the 29 x 299 wild-bootstrap grid from ~11 s to ~2 s on a
  loaded 32-thread host. Both modes write byte-identical artifacts: the staging in
  `scripts/run_analysis.py` only decides what may run concurrently, and the
  artifact edges it encodes are asserted in `tests/test_run_analysis.py`.
  Each estimator prints its own progress; `make analysis-serial` reruns them
  one at a time. Three steps run last and take seconds: the Catalonia
  rent-control event study (`explorations/catalonia_rent_control.py`), the
  ECV 2025 distributional microsimulation
  (`scripts/build_ecv_microsim.py`), and the public claim ledger
  (`scripts/build_claim_ledger.py`), which hashes both marts and the
  catalonia/panel_tourist/tourist_rents artifacts and so must see every
  producer above it.
- `make verify` — manifest hashes + mart integrity (51 territories, no null
  keys, IPV base identity via build). Warns when the manifest snapshot is
  older than 90 days (`MANIFEST_WARN_DAYS=` overrides) — upstream tables get
  revised, so a stale snapshot means `make fetch` may not reproduce bytes.
- `make backup` / `make restore FILE=` — timestamped tarball of `data/`
  (git-ignored, not redistributable) under `~/backups/spanish-housing`
  (`BACKUP_DIR=` or `BACKUP_FILE=` override the destination; `DATA_DIR=`
  overrides the data tree for testing). These are local, trusted archives:
  the staged DuckDB verification is a correctness check, not a security
  sandbox. `backup` writes a private (0600) temporary archive beside the
  destination and atomically replaces the previous one only after reading
  the finished archive end to end — the complete gzip stream through its
  CRC32/ISIZE trailer plus every member's contents — so an interrupted run
  leaves the last good backup byte-identical (disk space and a single
  writer are preconditions). `restore` validates the archive the same way,
  unpacks into a private staging directory preserving archived permission
  bits (masked to 0777, so no setuid/setgid and no widening of private
  files), re-runs `scripts/verify_data.py --data-dir` against the
  candidate, and only then swaps it in: the previous tree is moved to a
  named recovery directory (reported on success, deleted only by hand) and
  the candidate moved into place, with rollback on install failure. Restores
  assume a quiescent `data/` — writers must be stopped first — and need
  extra disk for the staged copy plus the recovery tree. Lock, staging and
  recovery live in a private archive-state directory (`artifacts/data-archive/`
  for the default in-repo `data/`, so they never appear in `git status`; a
  `.<data>.archive-state/` sibling for data trees outside the repo,
  derived from the resolved data path so aliases of one tree share a
  single lock); a flock on its `lock` file refuses concurrent
  backup/restore of the same data directory, and a symlinked lock path is
  refused. Before anything is created, chmod-ed or staged, both commands
  refuse a live tree that is a symlink (dangling links included), not a
  directory, or a mountpoint; a data directory that is the repository
  root or one of its ancestors; an archive state that would sit inside
  the live tree or behind a symlinked path component; and a state
  directory on a different filesystem from the live tree (the rename-based
  swap could not run). If interrupted between the two renames, move the
  recovery directory back manually. Paths are passed as environment data
  via target-specific `$(value ...)` exports (unset variables get
  Make-expanded trusted defaults, user overrides stay verbatim), never
  interpolated as shell code, so spaces, quotes and literal `$` in
  `BACKUP_DIR`/`BACKUP_FILE`/`FILE` are safe.
- `make audit` — every value claim in `scripts/audit_claims.py` (mart queries,
  committed model outputs, probes, and the catalonia/microsim/claim-ledger
  artifacts) re-checked, plus 36 model-freshness checks (each estimator output must postdate its script, `ols.py`, and the inputs it actually reads — `marts.duckdb` for the marts-based ones, the raw hipotecas/valor files for the quarterly panel, `bartik_predicted.json` for the IV + Saiz outputs, the committed terrain JSONs for the Saiz family); a green audit can no longer pass on stale model numbers; fails
  on drift. Add a claim whenever a doc states a quotable number. `make audit` also runs
  `make audit-docs`, which inverts the check for the narrative surface (synthesis + README):
  every result-like number there must match an audited claim or an explicit allowlist entry —
  the claims pin artifacts, the doc check pins the docs. Note:
  `marts.duckdb` is not byte-stable across rebuilds (container metadata
  drifts even with identical inputs), so every `make build` invalidates
  the six model freshness keys — run `make analysis` after a rebuild
  (their numbers must not move; if they do, the rebuild changed
  the data, not just the container).
- `make test` / `make lint` — ruff, plus the test suite. Most of it is offline
  parser/join-rule work, but the artifact pin tests need `make analysis` to have
  run: `artifacts/` is git-ignored, so on a fresh checkout those skip with the
  reason named rather than fail. A green run therefore says "nothing I could
  check moved", and the skip count is part of reading it — which is why the
  skips name the missing artifact instead of staying silent.

Record a reproduction with: checkout revision, `uv --version`, input-manifest
snapshot date, `coverage.json`, and test summary. `data/` is git-ignored by
design; the manifest (committed) is what makes a run auditable.

## Offline replay of a pinned snapshot (opt-in, private)

Use a **fresh disposable checkout** of the committed candidate revision, not
the development or serving checkout. Provision an independent, trusted copy
of the matching private `data/` snapshot. Keep `artifacts/` absent or empty;
do not import old analysis or external-claims artifacts. Do not use symlinks,
hard links, or bind mounts into any live tree. Use one writer and do not
change inputs during replay. Archive restore checks archive integrity, not
identity with the candidate revision. This recipe is not a sandbox for
untrusted code or data.

From the disposable checkout, prepare dependencies and an immutable reference
in a separate directory (replace the example path with a private absolute
path outside the checkout):

```bash
UV_OFFLINE=1 uv sync --locked --group dev  # populate the cache beforehand if needed
umask 077
REFERENCE_MANIFEST=$(mktemp /private/replay-references/input-manifest.XXXXXX)
git show HEAD:data/input_manifest.json > "$REFERENCE_MANIFEST"
chmod a-w "$REFERENCE_MANIFEST"
export REFERENCE_MANIFEST

UV_OFFLINE=1 uv run --locked --no-sync python scripts/replay_snapshot.py \
  --workspace "$PWD" --snapshot-manifest "$REFERENCE_MANIFEST" --check-only
```

Preflight requires byte equality between that reference, the Git blob and
the working manifest. It checks all pins and the checkout baseline; it does
not run a pipeline stage or create a missing data directory. Use
`--seed-manifest /private/replay-references/seeds.json` in both invocations
only for trusted additional inputs that are needed and are not already
covered by the committed reference or produced earlier in the replay. The
private JSON maps each canonical repo-relative path to an object with
`sha256` (the file's 64-character lowercase hex digest) and `consumers` (a
nonempty list of replay stage names or exact registry command names, e.g.
`["explorations/zmrt_national.py"]`). Record bytes with established provenance,
not whatever happens to be in the live checkout. Known inputs that need a pin
or an explicit seed on the Phase A snapshot are
`data/processed/sevilla_2021.duckdb`,
`data/processed/catalonia_rent_control.parquet`, and
`data/processed/zmrt_municipios.parquet` (all read by `analysis`). These are
**reused**, not regenerated by this recipe. They do not substitute for
mandatory publisher pins. `housing_access.duckdb` is different: its original
bytes must match the snapshot pin before `build` updates its rent-income table.

For acceptance, run the full replay with **network access independently denied
for the process and all its children**. For example, where Linux user/network
namespaces are supported, run the following in the disposable checkout, and
retain the namespace/interface/route evidence along with the replay log. If
the isolation command is not permitted, use a private container with
networking disabled (for example `--network=none`) or an equivalent enforced
egress block; do not run the acceptance replay without it. `UV_OFFLINE=1`
prevents uv from accessing the network, but does not isolate pipeline scripts.

```bash
readlink /proc/self/ns/net  # parent namespace, for comparison
unshare --user --map-root-user --net -- sh -ec '
  readlink /proc/self/ns/net
  ip -brief link
  ip route show
  ip -6 route show
  UV_OFFLINE=1 uv run --locked --no-sync python scripts/replay_snapshot.py \
    --workspace "$PWD" --snapshot-manifest "$REFERENCE_MANIFEST" --run
'
```

Replay stops on the first failing stage. It never runs `fetch`: the order is
lint → replay inputs → Europe → build → analysis → rental registers → PROH
households → audit → verify → test. As in `make gates`, audit generates the
external-claims artifact and sidecar before verify checks them.
The wrapper logs the Git revision, reference digest, installed package
versions and any seed digests. It checks working manifest metadata after
each stage and rehashes input and seed bytes after build and at the end. Only
build may change the hash/source entries for `housing_access.duckdb`,
`data/raw/parquet/ecv_joint_burden.parquet` and
`data/processed/ecv_joint_burden.duckdb` (it does not move `snapshot_date`,
since it fetches no publisher data); it verifies their updated pins against
scratch bytes. The existing checks verify logical contents and proofs;
physical DuckDB bytes are not expected to be deterministic. Keep the log,
stage outcomes, derived-pin delta, network-isolation evidence and test skip
count private. Do not copy the working manifest, chart provenance, claim
summaries or other generated outputs back into the source checkout.

**Real-data replay is blocked** for Phase A revision `36ca4a5` (manifest
SHA-256 `2c2f9dce28beb9bb29e8f1bdd9fe722cd1c422a128ca10ea1f151bf0bf5ec0b1`).
The committed manifest lacks `data/raw/eurostat/prc_hpi_a.json`,
`data/raw/eurostat/sts_cobp_a.json`, `data/raw/eurostat/demo_r_d2jan.json`,
and `data/raw/cadastre_sevilla_archive_sizes.json`. A cached mirror, seed,
or later live capture is not evidence for those historical bytes. The
synthetic CLI checks are not a replay of the published snapshot. For a later
qualified snapshot, require all analysis jobs and mandatory gates to run,
then repeat with one required capture removed and confirm that preflight
names the missing path and starts no stage.

## Clean-rebuild record (2026-10-06, rerun 20:15 UTC)

`data/` wiped (backup in `~/backups/spanish-housing/`) and `make gates`
rerun from empty: fetch → build → verify → audit (199/199) → test (52)
all green. marts byte-identical to the pre-wipe build (sha256 of
`mart_*.parquet` + `dim_territorio.parquet` match; 342 + 1,275 rows
unchanged), so the pipeline reproduced — not just ran. This run also
re-fetched and re-pinned all newer sources (Censo Anual 68521 static
CSV, SERPAVI 71 MB Excel, intensidad 59531 CSV): all reproduce
byte-identical and the newer mart tables (`serpavi_municipal` 716,889
rows, `censo2021_intensidad` 57,330 rows) are present.

The rerun caught one real (minor) flaw in the morning: the regenerated
manifest was not byte-identical to committed, only set-identical.
`manifest.record` appended one entry per fetch, so JSON byte order
silently followed fetch sequence. Fixed with `sort_keys=True` on write
(now deterministic and idempotent); the committed manifest is the sorted
form, so a same-day regeneration is byte-identical. This is the evidence
the pipeline reproduces, not just runs.

## Evidence explorer

```bash
make evidence-install   # npm ci in evidence/ (locked dependencies)
make evidence-dev       # dev server; open the printed URL
make evidence-build     # static build
make evidence-deploy    # publish to Cloudflare (see below)
```

### Reader-facing chart evidence

Key charts in `/reportaje/`, `/perfil/` and `/deficit/` have native collapsible
“¿De dónde sale este gráfico?” panels. Definitions and coverage stay beside
the chart; the SQL text and exported rows come from its actual reactive
Evidence Query. There is no second result calculation or manual claim/value
register. CSV/JSON exports select the declared columns, retaining source
precision, codes, nulls and true zeros. Context columns may accompany plotted
values. The vacancy-map download explicitly retains non-cartographed Resto
rows from the query; they are not allocated to municipalities.

`make chart-provenance` derives `evidence/components/provenance.generated.json`
from panel file declarations and the tracked input manifest. It ships only
referenced public-input metadata (source URLs, recorded access dates and
SHA-256 pins), not raw input contents or the full manifest. Observation years
come from the query/definition; access dates and the global manifest snapshot
are not observation years. These pages point to per-source versions instead
of repeating a potentially stale hardcoded snapshot date in their footers.
The manifest fingerprint is shown; pins identify bytes, not causal validity.

Build/dev entry points regenerate this metadata; `make lint` checks it without
requiring publisher files or Node. Missing pins, duplicate panel IDs, unknown
query bindings and stale generated metadata fail closed. This complements,
not replaces, the existing numeric audits and input verification: the generator
checks manifest declarations, not whether the raw files currently match them.
It does not refresh data or rerun estimators. Method links document the
preprocessing before the browser SQL, including sidecar derivation proofs.

CSV uses blank cells for nulls; JSON preserves typed `null` and original text.
CSV text cells that could be spreadsheet formulas receive a protective
apostrophe; JSON is the unmodified alternative. Import municipal codes as
text in spreadsheet software to avoid its automatic loss of leading zeros.
Downloads remain usable on mobile; no new package is required.

`make evidence-smoke-provenance` checks every panel in a real browser, changes
municipality/period/province selectors, saves both formats, and compares them
with the actual source-query expectations. An independent Python CSV parser
checks the round-trip after JSON/query comparisons; unrelated selectors cannot
silently leak into a download. Null-valued/suppressed, rentless and negative
cases are included. The test throttles downloads to respect Chromium's
rate limit, and never disables TLS or download security.

Implementation verification (2026-10-27): all 14 panels compiled in an
isolated strict build. Offline lint/tests, data verification and audits
passed. Browser checks opened panels by keyboard, changed selectors, and
matched 27 downloaded JSON datasets with real query results; an independent
Python CSV parser verified the corresponding CSV files. Mobile downloads and
expanded-panel width passed, as did the existing whole-site browser smoke.
Independent read-only review identified a missing direct CCAA Padrón input
pin for the regional stock/population chart; it was added with a regression
and the follow-up review found no important issues. These checks do not turn
arithmetic comparisons into causal estimates or missing data into evidence
of zero. No dataset refresh, estimator rerun, dev-service restart, commit,
push or deployment occurred for this panel implementation.

### Public deploy (Cloudflare Workers Static Assets)

`make evidence-deploy` publishes `evidence/build/` to the
`vivienda-explorer` worker (`evidence/wrangler.toml` + `worker.js`).
Four subtleties, all load-bearing:

- Wrangler: `evidence/package.json` pins an exact wrangler version in
  `devDependencies`, and `make evidence-install` (`npm ci` in
  `evidence/`) installs it. The install check and both deploy calls run
  `./node_modules/.bin/wrangler` directly with no npx, so a missing
  install cannot download a current release or fall back to a cached
  one; `evidence-deploy` checks it first and tells you to run
  `make evidence-install`.

- Credentials: wrangler prefers `CLOUDFLARE_API_TOKEN` over the OAuth
  login stored by `wrangler login`. The account token in this setup can
  read the account but has no `workers_scripts` scope, and that fails
  only *after* the asset upload ("No access to the specified service").
  `evidence-deploy` therefore checks the scope wrangler will use and
  refuses early; deploy with `env -u CLOUDFLARE_API_TOKEN` when the
  exported token is the narrow one.

- Build-input receipt: `make evidence-build` records a content receipt
  (`evidence/.evidence/build-receipt/receipt.json`, git-ignored, never
  served) binding `evidence/build/` to the SHA-256 of every direct input
  npm consumed — pages, components, sources, static, the npm/Evidence
  config files, `scripts/fix_build_meta.py`, and each DuckDB referenced by
  a `sources/*/connection.yaml` (resolved relative to the connection).
  The locked `evidence-build` wrapper invalidates the previous receipt
  before any build work can fail, the inputs are snapshotted just before
  npm runs, and `finish` runs only after npm and HTML postprocessing
  succeed, refusing any drift observed in between. `evidence-build-current`
  (run before deploy) is a read-only `check` that recomputes inputs and
  outputs and exits nonzero with the differing relative paths on mismatch;
  a missing or malformed receipt means rebuild. Regenerate a missing
  receipt with `make evidence-build` — there is no backfill that certifies
  old outputs. `evidence-deploy` runs one locked, strictly sequential
  pipeline (a single shell recipe, so `make -j` cannot reorder it):
  receipt freshness → `wasm-verify` → wrangler install check →
  credential preflight → `build-cf` staging copy → `wrangler deploy`. `BUILD_LOCK` is held through
  the upload (no recursive lock: the steps invoked inside are the lock-free
  targets themselves), so a second build cannot swap `evidence/build`
  between the wasm check and the staging copy — the exact wasm verified is
  the one staged — and a concurrent deploy cannot overwrite the shared
  `build-cf` mid-upload. The preflight runs before staging, so refused
  credentials leave any previous `build-cf` untouched. This assumes a
  single writer for data and build products; files
  rewritten externally mid-build fail on the observed changes rather than
  claiming arbitrary filesystem snapshot isolation. The receipt covers
  the dashboard's direct inputs, not the freshness of upstream estimators.

- DuckDB WASM blobs exceed the 25 MiB asset limit, so `worker.js`
  proxies `*.wasm` from pinned jsDelivr npm bytes, bound to the exact
  hashed request paths of the release being packaged. `make evidence-build`
  runs `scripts/wasm_release.py generate` after npm succeeds and before the
  build receipt is finalized, atomically writing the git-ignored
  `evidence/.evidence/wasm-paths.generated.mjs` (exact URL path → kind +
  SHA-256 + byte length, deterministic bytes; the sole `@duckdb/duckdb-wasm` version is
  derived from `evidence/package-lock.json`). `worker.js` imports that
  module and routes by exact key before any cache lookup, with a
  digest-namespaced cache key so query strings and legacy path-only entries
  are never trusted; an unknown or stale `duckdb-*.wasm` name gets a
  non-cacheable 404 — never current bytes under the wrong name, never the
  SPA fallback. Deploy gates: `make wasm-paths-check` is the local,
  network-free consistency check (fresh map must equal the generated
  module); `make wasm-verify` additionally enforces CDN SHA-256 byte
  identity with curl against the provisioned npm dist filenames
  (`dist/duckdb-<kind>.wasm`, not `dist/<kind>.wasm`; a nonzero curl exit
  is never accepted, even with
  output bytes) and `evidence-deploy` runs it after the receipt check and
  before the credential preflight and staging. Bump `@duckdb/duckdb-wasm`
  in `evidence/package-lock.json` and both gates regenerate/re-verify.
  An R2-bucket variant was tried
  and abandoned (jurisdictional shadowing); the bucket has been deleted.
- Smoke scripts assert shipped content only: dev renders
  query-inspector chrome (`'N records ...'`) that static builds omit.
- `make evidence-build` runs `scripts/fix_build_meta.py` afterwards:
  the Evidence template hardcodes `<html lang="en">` and is regenerated
  on every build, so the script repairs it to `es` and injects per-route
  meta descriptions post-build (idempotent; fails loudly if the build
  layout changes out from under it). Page `<title>`, `og:title` and
  `twitter:title` come from each page's frontmatter `title:`, which
  Evidence also renders as a visible `h1.title` directly above the
  authored `#` heading — so every page carries two `h1`s. That is
  template behaviour, kept as a deliberate kicker-plus-title layout;
  what the frontmatter title may not be is a data-series label, which
  is why the landing page once shipped `title: Nacional` (the
  `mart_ccaa_anual` series name) as its tab, search and social title.
  `tests/test_evidence_sources.py` fails if any page title is the
  series label again.
- `worker.js` serves WASM cache-first from `caches.default`, filled via
  `waitUntil`, but only for exact paths in the generated allowlist and only
  under digest-namespaced keys, so a dependency bump fills new keys and a
  stale hashed URL can never serve the wrong bytes (it gets a 404
  `no-store`). Only complete, un-ranged 200 GETs are cached as immutable
  and streamed through a fixed-length transform checked against the
  generated byte length, so the 33–38 MiB blobs never buffer whole on the
  128 MB isolate and a truncated CDN body errors mid-stream; HEAD gets a
  bodyless response with the full Content-Length (from cache headers when
  warm) and is never cached, and upstream failures/exceptions are uncached
  502 `no-store`. Hashed `/_app/immutable/` files get
  the same treatment with an immutable
  year (Static Assets defaults those to must-revalidate — a round trip on
  every repeat visit). Verified live on the workers.dev URL and the custom domain serving at the time.
- Bundle weight (measured 2026-10-07): each route ships a ~4.8 MB JS bundle
  (~2 MB gzip), near-identical across routes — Evidence architecture, not
  fixable from here. `DataTable` already scrolls horizontally
  (`overflow-x: auto`), so wide tables need no responsive treatment.
- Snapshot footers are generated, not hand-edited: pages end with
  `<SnapshotFooter coverage="…" doc="docs/…" />`, which reads
  `snapshot_date` from `evidence/components/provenance.generated.json`
  (written by `scripts/export_chart_provenance.py`). A data refresh needs
  no footer edit; new pages should use the component rather than writing
  the date into prose. The year *span* still lives in prose — the index
  H1 and table sentence, the `coverage` props of the three front-door
  footers (`index`, `ccaa`, `comparar`), and three route meta
  descriptions in `scripts/fix_build_meta.py`. `make verify` derives the
  national span from `mart_ccaa_anual` and fails if any of them
  disagrees (`verify_data.front_door_span`); `tests/test_build_meta.py`
  fails if the copies disagree with each other, which needs no built
  data. A new year therefore needs those strings edited in the same
  commit that lands the data. Narrower windows are checked the same way:
  every meta description that states a year range either states the
  national span or names its source table in
  `fix_build_meta.DESCRIPTION_WINDOWS`, and `make verify` compares the
  stated window to that table's span (`verify_data.description_windows`).
  `tests/test_build_meta.py` fails when a new year-bearing description
  declares no table, so this cannot be skipped by omission, and when
  the stated window disagrees with that page's own footer, so a
  partial edit cannot pass either.
- Footer targets are checked, not just present: `tests/test_evidence_sources.py`
  requires each page's footer `doc` to be a real file that the page body
  cites, with `docs/methods.md` the only generic default.
  `scripts/smoke_dashboard.sh` compares each built footer's date with
  `provenance.generated.json` and resolves every `docs/…` link in the
  build, so a stale prerender or a renamed doc fails the health check.
- Latest deploy **2026-10-27**: source commit `ab7c653` published the chart
  evidence panels and `/comparar-municipios/` to the existing Worker.
  Cloudflare version `eac9ecbe-1dfb-4796-b784-f69af212b47a` supersedes
  `9d318efa-65d4-46d4-8cd6-4f88fb1fc70f`. The isolated strict build matched
  current frontend inputs exactly, and its WASM blobs matched the pinned CDN
  before staging/deployment using cached Wrangler 4.149.0. Fresh local
  `make lint test verify audit` passed (775 tests; all claim/freshness checks),
  and GitHub CI for the feature commit passed. Live checks on the custom
  domain passed all eight municipal-comparison scenarios, including current
  CSV/JSON downloads, null masks, same-code and no-overlap cases. All 27
  evidence-panel query/download comparisons and independent CSV round-trips
  passed, with keyboard and mobile checks. Whole-site browser smoke passed
  all tested routes/maps. HTTP checks matched the root, reportaje, profile,
  deficit and comparator HTML against the build on Workers.dev and the custom
  domain, allowing only the unchanged custom-domain analytics injection.
  This release did not refresh/re-pin data, refit estimators, rewrite marts
  or existing sidecars, install packages, change Worker configuration or
  restart the active dev service; it is not a full-pipeline reproduction.
- Deploy record **2026-10-27**: source commit `a630cc1` published the
  reportaje, municipal profile with standalone ADRH income, and deficit
  explainer, including the reportaje's December/January timing correction.
  Cloudflare version `9d318efa-65d4-46d4-8cd6-4f88fb1fc70f` serves the
  existing `vivienda-explorer` Worker. Deployment used the verified isolated
  strict build (current frontend inputs compared exactly), with per-route
  Spanish metadata and cached Wrangler 4.149.0; no package update or
  dev-service restart was needed. The exact artifact passed `wasm-verify`
  against the pinned CDN before upload. GitHub CI for `a630cc1` passed, as did
  the fresh local `make lint test verify audit` run (737 tests, all claim
  and model-freshness checks). Live whole-site browser smoke and interactive
  profile/deficit checks passed on `vivienda.juanbenjumea.me`, including
  source-specific nulls, selector updates and mobile width. The Workers.dev
  root and three new routes matched build HTML byte-for-byte; the custom
  domain differed only by its existing Cloudflare analytics beacon injection
  (all other HTML equal), which this release did not configure or change.
  This was a frontend release of the existing pinned data snapshot, not a
  new fetch/build/analysis reproduction; raw inputs, central marts, existing
  sidecars, source artifacts and manifest pins were unchanged.
- Deploy record: rebuilt + redeployed 2026-10-09 carrying the ECV 2025
  housing-access module sections on /acceso/ (moves, blocked search incl.
  CCAA table, youth with parents; sidecar-only, no estimator change).
  Version `5f54ae4d-9b5e-40c2-96be-28b38752f4d6` (previous:
  `808eea0b-a2ee-4722-ab03-2eeb2ef2d28e`, dashboard footer additions).
  Live verified on the workers.dev URL and the custom domain (module section present in served HTML).
- Custom domain `vivienda.juanbenjumea.me` is attached and serving
  byte-identical content to the workers.dev URL (verified 2026-10-09) —
  the dashboard attach happened outside this repo.
- Domain migration (observed 2026-10-09 evening): the `eubenjumea.com`
  domains no longer resolve; `vivienda.juanbenjumea.me` is the canonical
  custom domain and serves the latest build including the /acceso/ module
  sections. Older notes above naming "both domains" refer to the
  workers.dev URL plus whichever custom domain served at the time.

Open `http://localhost:3000/` (or the URL printed if the port is occupied).
Dev and build automatically run strict source extraction first. The five SQL
files in `evidence/sources/housing/` export the existing tables from
`data/processed/marts.duckdb` to Parquet; page SQL queries them as
`housing.mart_ccaa_anual`, `housing.mart_provincia_anual`,
`housing.muni_madrid`, `housing.muni_bcn`, and `housing.ipc_anual`.
The connection filename is relative to `evidence/sources/housing/`, not the
project root. If the database is missing, run `make gates` first.

After `make build` (marts), restart the service
(`systemctl --user restart housing-evidence`) or run
`cd evidence-dev && npm run sources` to refresh the dashboard data.
Page edits hot-reload without a restart, but **new files under
`evidence/static/` do not** — Evidence snapshots static assets at
startup, so `make geo` (or any new static file) needs a service
restart before the dev server serves it.
`make evidence-dev` refuses while port 3000 is busy or the service is active,
because a second dev server would collide on the port; stop the service first
or override with `ALLOW=1`. `make evidence-build` does not need the service
stopped — the build owns `evidence/.evidence/template/` and the served app owns
`evidence-dev/.evidence/template/` — but it takes its own lock, so two
concurrent builds still cannot run.
To preview the static build: `cd evidence && npm run preview`.
For remote access, explicitly opt in with
`make evidence-dev-scaffold && cd evidence-dev && npm run dev -- --host 0.0.0.0`
(no authentication; trusted networks only).

### Tailnet-only access

Keep dev bound to localhost and forward a dedicated Tailscale TCP port:

```bash
make evidence-dev-scaffold && cd evidence-dev && npm run dev -- --host 127.0.0.1
# in another terminal:
tailscale serve --bg --tcp=3000 tcp://127.0.0.1:3000
# open http://<tailscale-ip>:3000/ from a device in the tailnet
```

On the current machine: `http://100.116.127.30:3000/`.
This leaves existing Tailscale HTTPS routes untouched and does not enable
Funnel/public access. Tailnet ACLs still apply. The Tailscale proxy stays
configured across reboots, and the user service below starts the dev server
at boot, so the tailnet address keeps working unattended.
Remove just this proxy with `tailscale serve --tcp=3000 off` (do not reset
all Serve configuration).

Verify everything with `make evidence-smoke`: dev liveness on every route it
lists, locally and via Tailscale, content markers in the static build,
the Tailscale proxy, and the extracted source manifest.
`make evidence-smoke-browser` goes further in a real (headless) browser via
the global `playwright-cli`: it waits for chart hydration on the pages it
covers and asserts canvas counts, key content, and zero page errors.

The dev server runs as the user service `housing-evidence.service`
(`~/.config/systemd/user/`), enabled for boot via linger. It binds only to
localhost; Tailscale forwards tailnet port 3000 to it. Useful commands:
`systemctl --user status housing-evidence`,
`journalctl --user -u housing-evidence -f`,
`systemctl --user restart housing-evidence` (e.g. after rebuilding marts).
Disable with `systemctl --user disable --now housing-evidence`.

It serves `evidence-dev/`, not `evidence/`: Evidence hardcodes
`.evidence/template` relative to the app directory
(`node_modules/@evidence-dev/evidence/cli.js:33`) with no override, so a dev
server and a build in one directory overwrite each other's template. The
scaffold is a symlink farm over `evidence/{pages,components,sources,static}`
at the same depth (so `sources/*/connection.yaml` still resolves
`../../../data/...`) with its own `.evidence/`; `make evidence-dev-scaffold`
rebuilds it and the unit runs that as `ExecStartPre`. Because the two
directories are now separate, `make evidence-build` no longer needs the
dashboard stopped — each side only locks against a second copy of itself.

### Resolved startup blocker

Evidence 40.1.8 is pinned, with explicit core-components, tailwind, and DuckDB
plugins. The previous ESM-only config-loading failure was caused by the app's
missing `"type": "module"` in `evidence/package.json`; adding it lets Vite
load the generated config as ESM without modifying dependencies or generated
files. The datasource also needs a `name`, registered plugin, and export SQL.
Both source extraction and the static build run in strict mode to surface
errors. Source extraction (342 regional / 1,071 provincial rows), strict build,
and dev HTTP checks were verified on Node 24.21.0.

The pinned upstream dependency tree has npm audit advisories (40 remaining,
reviewed 2026-10-06). All except one have no compatible fix; the rest resolve
only via a breaking Evidence downgrade (40.1.8 → 29.x) that would break the
app, so they are accepted. The single fixable item, `cookie` <0.7.0, is
pinned to 0.7.2 via `overrides` (SvelteKit uses only its stable
`parse`/`serialize` API); strict build and smoke tests pass with it.
Do not run `npm audit fix --force`. Containment instead of patching: dev
binds to localhost only, Tailscale serves tailnet-only TCP with no Funnel,
and the service manager restarts it on failure.

## Adding a source (see queue in the project plan)

1. Locate the table with `uv run python scripts/ine_discover.py "<keyword>"`.
2. Write `scripts/fetch_<x>.py`: staged download, raw + Parquet mirror,
   `manifest.record(...)`.
3. Extend `scripts/build_marts.py` (+ guards, never silent imputation),
   `docs/sources.md`, `docs/data_dictionary.md`, `docs/methods.md` if the
   number needs interpretation guidance.
4. `make gates`, review the diff to `coverage.json`.
