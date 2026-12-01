.PHONY: sync test lint fetch register-export geo build analysis analysis-serial inference deficit profile-income rental-registers europe europe-refresh external-claims proh-households chart-provenance stock-rent verify audit audit-docs gates backup restore dashboard evidence-install evidence-dev-scaffold _evidence-dev _evidence-build evidence-dev evidence-build evidence-smoke evidence-smoke-browser evidence-smoke-profile evidence-smoke-deficit evidence-smoke-provenance evidence-smoke-municipal-comparison evidence-smoke-purchase evidence-smoke-uncertainty evidence-smoke-stock wasm-verify wasm-paths-check evidence-build-current clean

sync:
	uv sync --group dev

test:
	uv run python -m pytest -v

lint:
	uv run python scripts/export_chart_provenance.py --check
	uv run python -m ruff check --no-cache
	uv run python -m ruff format --check --no-cache

fetch:
	uv run python scripts/fetch_parque.py
	uv run python scripts/fetch_ipv.py
	uv run python scripts/fetch_padron.py
	uv run python scripts/fetch_censo_viviendas.py
	uv run python scripts/fetch_ecp.py
	uv run python scripts/fetch_ecp_family_population.py
	uv run python scripts/fetch_catalonia_occupancy.py
	uv run python scripts/fetch_censo_anual.py
	uv run python scripts/fetch_valor_tasado.py
	uv run python scripts/fetch_renta.py
	uv run python scripts/parse_edad.py
	uv run python scripts/fetch_hipotecas.py
	uv run python scripts/fetch_ipc.py
	uv run python scripts/fetch_ech.py
	uv run python scripts/fetch_censo2021.py
	uv run python scripts/fetch_intensidad.py
	uv run python scripts/fetch_serpavi.py
	uv run python scripts/fetch_migracion.py
	uv run python scripts/fetch_padron_extranjeros.py
	uv run python scripts/fetch_turisticas.py
	uv run python scripts/fetch_municipios_mad.py
	uv run python scripts/fetch_padron_municipios_mad.py
	uv run python scripts/fetch_censo2011_municipios.py
	uv run python scripts/fetch_transmisiones.py
	uv run python scripts/fetch_censo2011_vintage.py
	uv run python scripts/fetch_censo2011_tenencia.py
	uv run python scripts/fetch_diba.py
	uv run python scripts/fetch_padron_municipios_bcn.py
	uv run python scripts/fetch_padron_municipios_vlc.py
	uv run python scripts/fetch_padron_municipios_sev.py
	uv run python scripts/fetch_padron_municipios_all.py
	uv run python scripts/fetch_barrios_mad.py
	uv run python scripts/fetch_barrios_sev.py
	uv run python scripts/fetch_sevilla_oferta.py
	uv run python scripts/fetch_sevilla_context.py
	uv run python scripts/fetch_barrios_bcn.py
	uv run python scripts/fetch_barrios_bcn_compra.py
	uv run python scripts/fetch_desahucios.py
	uv run python scripts/fetch_housing_overburden.py
	uv run python scripts/fetch_housing_conditions.py
	uv run python scripts/fetch_ecv_access.py
	uv run python scripts/fetch_cadastre_stock.py
	uv run python scripts/fetch_cadastre_capitals.py
	uv run python scripts/fetch_aeat_viviendas.py
	uv run python scripts/fetch_censo_secciones.py
	uv run python scripts/fetch_rmdvp.py
	uv run python scripts/fetch_mivau_terminadas.py
	uv run python scripts/build_europe.py --refresh
	uv run python scripts/fetch_adrh.py
	uv run python scripts/fetch_sevilla_income.py
	uv run python scripts/build_sevilla_2021.py
	uv run python scripts/fetch_cadastre_province.py
	uv run python scripts/inventory_province.py
	uv run python scripts/build_ecv_joint.py
	# Catalonia rent-control evaluation inputs (INCASÒL deposits + BOE ZMRT lists).
	uv run python scripts/fetch_catalonia_rent_control.py
	# ZMRT estimator snapshot: pinned Catalonia waves only.
	uv run python scripts/fetch_zmrt_national.py
	# Eurostat NUTS-2 comparison series (ES/PT/IE/GR): HPI, permits, population.
	uv run python scripts/fetch_eurostat_nuts2.py
	# All 52 provincial capitals: INSPIRE cadastral buildings.
	uv run python scripts/fetch_cadastre_all_capitals.py
	# INE statutory rent-update reference index (IRAV, operation 481).
	uv run python scripts/fetch_irav.py
	# INE rent price index at municipal grain (IPVA, table 59060).
	uv run python scripts/fetch_ipva.py
	# INE household projection 2026-2040 (PROH, table 54562).
	uv run python scripts/fetch_proh.py
	# INE municipal tourist-dwelling register (VTE, tables 39363/39366).
	uv run python scripts/fetch_vut_municipal.py

# Frontend geography (vendored evidence/static asset, not an analysis input):
# Eurostat GISCO LAU polygons simplified to municipal CODIGOINE join keys.
# Re-run after evidence/static/geo/municipios.geojson is deleted; restart
# the dev service afterwards (Evidence snapshots static/ at startup).
geo:
	uv run python scripts/fetch_muni_geo.py

build:
	uv run python scripts/build_marts.py
	uv run python scripts/build_rent_income.py
	uv run python scripts/export_profile_income.py
	# build_rent_income rewrites housing_access.duckdb, whose bytes the ECV
	# joint proof pins, so the proof is rebuilt afterwards.
	uv run python scripts/build_ecv_joint.py --offline
	# A fetch re-pins raw bytes and the duckdb builds are not byte-stable, so
	# the chart provenance manifest has to be regenerated here; otherwise a
	# full `make gates` ends red in test_chart_provenance (measured 2026-11-28).
	uv run python scripts/export_chart_provenance.py

verify:
	uv run python scripts/build_europe.py --check
	uv run python scripts/verify_data.py
	uv run python scripts/verify_housing_overburden.py
	uv run python scripts/verify_housing_conditions.py
	uv run python scripts/verify_ecv_access.py
	uv run python scripts/build_ecv_joint.py --check
	uv run python scripts/fetch_cadastre_stock.py --check
	uv run python scripts/fetch_cadastre_capitals.py --check
	uv run python scripts/fetch_cadastre_province.py --check
	uv run python scripts/fetch_mivau_terminadas.py --check
	uv run python scripts/fetch_adrh.py --check
	uv run python scripts/export_profile_income.py --check
	uv run python scripts/build_rent_income.py --check
	uv run python scripts/build_sevilla_2021.py --check
	uv run python scripts/analyze_stock_rent.py --check
	uv run python scripts/export_inference.py --check
	uv run python scripts/export_deficit.py --check
	uv run python scripts/invert_tourist.py --check
	uv run python scripts/fetch_catalonia_rent_control.py --check
	uv run python explorations/catalonia_rent_control.py --check
	uv run python scripts/build_ecv_microsim.py --check
	uv run python scripts/fetch_irav.py --check
	uv run python scripts/build_irav_index.py --check
	uv run python scripts/fetch_ipva.py --check
	uv run python explorations/ipva_rent_index.py --check
	uv run python scripts/fetch_proh.py --check
	uv run python explorations/proh_households.py --check
	uv run python explorations/ecp_households.py --check
	uv run python explorations/occupancy_catalonia.py --check
	uv run python explorations/serpavi_deposit_contrast.py --check
	uv run python explorations/vut_seasonal_deposits.py --check
	uv run python scripts/fetch_vut_municipal.py --check
	uv run python explorations/vut_stock.py --check
	uv run python explorations/vut_rent_overlap.py --check
	uv run python scripts/fetch_catalonia_occupancy.py --check
	uv run python scripts/export_rental_registers.py --check
	uv run python scripts/export_external_claims.py --check
	uv run python scripts/export_proh_households.py --check
	uv run python scripts/build_claim_ledger.py --check
	uv run python scripts/export_chart_provenance.py --check

europe:
	uv run python scripts/build_europe.py

europe-refresh:
	uv run python scripts/build_europe.py --refresh
	uv run python scripts/export_chart_provenance.py

audit: audit-docs
	uv run python scripts/build_europe.py --check
	uv run python scripts/audit_claims.py
	uv run python scripts/audit_external_claims.py
	uv run python scripts/export_external_claims.py

# Doc-number cross-check: every result-like number in the narrative docs
# must match an audited claim or an explicit allowlist entry (closes the
# audit's blind spot — it pins artifacts, not docs).
audit-docs:
	uv run python scripts/audit_doc_numbers.py

# Deterministic estimators whose outputs audit requires (git-ignored
# artifacts/ JSONs + committed explorations/*.json freshness copies).
# scripts/run_analysis.py runs them in stages: the instrument first, then
# every marts-reading estimator concurrently, then the artifact consumers,
# then the ledger (which hashes the producers). Parallelism is a wall-clock
# change only — the estimators write byte-identical output. Measured
# 2026-11-28: ~3 min with the default 8 lanes, ~6 min serially (wild_ar_bust
# ~2.5 min and iv_migration ~2 min dominate). ANALYSIS_JOBS=N overrides lanes.
analysis:
	uv run python scripts/run_analysis.py

# Serial fallback for bisecting an order-sensitive estimator (~30 min).
analysis-serial:
	uv run python scripts/run_analysis.py --serial

stock-rent:
	uv run python scripts/analyze_stock_rent.py
	uv run python explorations/cadastre_eras.py
	uv run python explorations/cadastre_age_rent.py
	uv run python explorations/cadastre_era_rehab.py
	uv run python explorations/cadastre_era_quality.py
	uv run python explorations/cadastre_era_surface.py
	uv run python explorations/cadastre_vacancy_alignment.py
	uv run python explorations/cadastre_household_alignment.py
	uv run python explorations/cadastre_capitals.py
	uv run python explorations/cadastre_province.py
	uv run python explorations/cadastre_malaga_barrios.py
	uv run python explorations/cadastre_granada_distritos.py
	uv run python explorations/deficit_vivienda.py

chart-provenance:
	uv run python scripts/export_chart_provenance.py

profile-income:
	uv run python scripts/export_profile_income.py

rental-registers:
	uv run python scripts/export_rental_registers.py

external-claims:
	uv run python scripts/export_external_claims.py

proh-households:
	uv run python scripts/export_proh_households.py

deficit:
	uv run python scripts/export_deficit.py

inference:
	uv run python scripts/invert_tourist.py
	uv run python scripts/export_inference.py

# Full local gate: lint -> fetch -> build -> analysis -> verify -> audit -> test
# rental-registers and proh-households regenerate DuckDB sidecars derived from
# the marts. `build` rebuilds those marts and they are not byte-stable, so
# verify's --check fails on a clean run unless they are regenerated in between
# (measured 2026-11-29: build then verify went red on both).
# One $(MAKE) invocation per stage: under -j (or an inherited MAKEFLAGS) the
# sibling prerequisites above could interleave, so each stage runs sequentially
# and the first failure stops the gate. Standalone `make <stage>` is unchanged.
gates:
	$(MAKE) lint
	$(MAKE) fetch
	$(MAKE) build
	$(MAKE) analysis
	$(MAKE) rental-registers
	$(MAKE) proh-households
	$(MAKE) verify
	$(MAKE) audit
	$(MAKE) test

dashboard:
	uv run python scripts/render_preview.py
	python3 -m http.server -d artifacts/preview 8091 --bind 0.0.0.0

evidence-install:
	cd evidence && npm ci

# The served app and the built app do not share a directory any more.
# Evidence hardcodes `.evidence/template` relative to the app directory
# (node_modules/@evidence-dev/evidence/cli.js:33) with no override, so a dev
# server and a build in one directory rewrite each other's template — on
# 2026-11-28 that killed one build with ENOENT .../manifest-full.js. The dev
# server therefore runs from $(EVIDENCE_DEV_DIR): a symlink farm at the same
# depth as evidence/ (so sources/*/connection.yaml still resolves
# ../../../data/... to the repo's data/) with its own .evidence/.
#
# That leaves one real conflict per directory, so each keeps a lock for its
# whole recipe. The socket/unit probe stays on `evidence-dev` only, where it
# reports the port 3000 collision it can actually see; `evidence-build` no
# longer needs the dashboard stopped.
EVIDENCE_DEV_DIR ?= evidence-dev
BUILD_LOCK = evidence/.evidence/template.lock
DEV_LOCK = $(EVIDENCE_DEV_DIR)/.evidence/template.lock

evidence-dev-scaffold:
	@mkdir -p $(EVIDENCE_DEV_DIR)
	@for d in pages components sources static; do ln -sfn ../evidence/$$d $(EVIDENCE_DEV_DIR)/$$d; done
	@ln -sfn ../evidence/node_modules $(EVIDENCE_DEV_DIR)/node_modules
	@cp -f evidence/package.json evidence/package-lock.json evidence/evidence.config.yaml $(EVIDENCE_DEV_DIR)/

evidence-dev:
	@if [ -z "$(ALLOW)" ] && { ss -ltn 2>/dev/null | grep -q '127.0.0.1:3000 ' || systemctl --user is-active -q housing-evidence.service; }; then echo "Local dev server running? Stop it first: systemctl --user stop housing-evidence (or make evidence-dev ALLOW=1)."; exit 1; fi
	@mkdir -p $(dir $(DEV_LOCK))
	@flock -w 30 -E 75 $(DEV_LOCK) $(MAKE) --no-print-directory _evidence-dev; \
	  rc=$$?; \
	  if [ $$rc -eq 75 ]; then \
	    echo "Refusing: another dev session holds $(DEV_LOCK)."; \
	    exit 1; \
	  fi; \
	  exit $$rc

_evidence-dev: evidence-dev-scaffold europe
	uv run python scripts/export_deficit.py
	uv run python scripts/export_profile_income.py
	uv run python scripts/export_rental_registers.py
	uv run python scripts/export_external_claims.py
	uv run python scripts/export_proh_households.py
	uv run python scripts/export_chart_provenance.py
	cd $(EVIDENCE_DEV_DIR) && npm run dev

# fix_build_meta repairs <html lang> (Evidence template hardcodes en) and
# injects per-route descriptions. Always runs post-build so deploys inherit it.
# evidence-build writes a content receipt (scripts/evidence_build_receipt.py)
# binding evidence/build to the exact inputs npm consumed. The locked wrapper
# invalidates any previous receipt before any build work (including the
# europe prerequisite) can fail, so a failed rebuild never leaves the old
# build authorized.
evidence-build:
	@mkdir -p $(dir $(BUILD_LOCK))
	@flock -w 30 -E 75 $(BUILD_LOCK) sh -c 'uv run python scripts/evidence_build_receipt.py invalidate && exec $(MAKE) --no-print-directory _evidence-build'; \
	  rc=$$?; \
	  if [ $$rc -eq 75 ]; then \
	    echo "Refusing: another evidence build holds $(BUILD_LOCK)."; \
	    exit 1; \
	  fi; \
	  exit $$rc

_evidence-build: europe
	uv run python scripts/invert_tourist.py --check
	uv run python scripts/export_inference.py
	uv run python scripts/fetch_cadastre_stock.py --check
	uv run python scripts/fetch_cadastre_capitals.py --check
	uv run python scripts/fetch_cadastre_province.py --check
	uv run python scripts/build_sevilla_2021.py --check
	uv run python scripts/analyze_stock_rent.py
	uv run python scripts/export_deficit.py
	uv run python scripts/export_profile_income.py
	uv run python scripts/export_rental_registers.py
	uv run python scripts/export_external_claims.py
	uv run python scripts/export_proh_households.py
	uv run python scripts/export_chart_provenance.py
	uv run python explorations/catalonia_rent_control.py
	uv run python scripts/build_ecv_microsim.py
	uv run python scripts/build_irav_index.py
	uv run python scripts/build_claim_ledger.py
	uv run python scripts/evidence_build_receipt.py snapshot
	cd evidence && npm run build
	uv run python scripts/fix_build_meta.py
	uv run python scripts/wasm_release.py generate
	uv run python scripts/evidence_build_receipt.py finish

# Cloudflare deploy: DuckDB WASM blobs exceed the 25 MiB Workers asset
# limit, so worker.js proxies them from the pinned npm CDN (byte-identical
# to the build blobs — see worker.js); build-cf is build/ minus *.wasm.
# Re-run after every evidence-build (hashed filenames change). Custom domain
# vivienda.juanbenjumea.me attaches via workers.dev dashboard/API once.
# worker.js binds each WASM request path to the exact hashed release asset
# recorded in the generated, git-ignored evidence/.evidence/wasm-paths.generated.mjs
# (scripts/wasm_release.py generate runs inside evidence-build, before the
# receipt is finalized). The sole @duckdb/duckdb-wasm version is derived from
# evidence/package-lock.json. wasm-verify is the deploy-time CDN gate: it
# rederives the map from the authorized build, requires exact agreement with
# the generated module, and enforces SHA-256 byte identity against the CDN
# provisioned dist files (duckdb-<kind>.wasm) with curl (a nonzero curl exit
# is never accepted, even if it produced
# output bytes). Runs before every deploy, before staging or Wrangler.
wasm-verify:
	uv run python scripts/wasm_release.py verify

# Local, network-free consistency check: the generated module must match a
# freshly derived map from evidence/build. Distinct from the wasm-verify CDN
# gate above.
wasm-paths-check:
	uv run python scripts/wasm_release.py check

# Wrangler prefers CLOUDFLARE_API_TOKEN over the OAuth login. An account
# token without `workers_scripts` fails only after the whole asset upload
# ("No access to the specified service"), so check the scope wrangler will
# actually use before touching build-cf. Added 2026-11-27 after that
# failure mode cost a full re-upload.
# A build that predates its own inputs is the failure this refuses: wasm-verify
# proves a build *exists*, so a skipped or failed build used to publish the
# previous site silently. The old mtime scan compared whole source directories
# and missed content-only dataset changes; scripts/evidence_build_receipt.py
# check instead compares the streamed SHA-256 receipt of the direct build
# inputs and built outputs recorded by the last successful evidence-build.
# Read-only; exits nonzero with the differing relative paths on mismatch.
# Runs before wasm-verify so a stale tree is refused without a CDN round trip.
evidence-build-current:
	uv run python scripts/evidence_build_receipt.py check

# One locked, strictly sequential deploy pipeline (a single shell recipe, so
# `make -j` cannot reorder it): receipt freshness -> wasm CDN identity ->
# credential preflight -> staging copy -> upload. BUILD_LOCK is held through
# the final wrangler deploy (no recursive lock: the steps invoked here are
# the lock-free targets/commands themselves), so a concurrent evidence-build
# cannot swap evidence/build between wasm-verify and the staging copy, and a
# concurrent evidence-deploy cannot overwrite the shared build-cf mid-upload.
# The auth preflight runs before staging so a refused credential leaves any
# previous build-cf untouched.
evidence-deploy:
	@mkdir -p $(dir $(BUILD_LOCK))
	@flock -w 30 -E 75 $(BUILD_LOCK) sh -c \
	  '$(MAKE) --no-print-directory evidence-build-current && \
	   $(MAKE) --no-print-directory wasm-verify && \
	   cd evidence && { npx wrangler whoami 2>/dev/null | grep -q "workers_scripts" \
	     || { echo "Refusing: the credentials wrangler will use lack workers_scripts."; \
	          echo "CLOUDFLARE_API_TOKEN overrides the OAuth login; either unset it"; \
	          echo "(env -u CLOUDFLARE_API_TOKEN make evidence-deploy) or grant the token"; \
	          echo "the Workers Scripts:Edit permission."; exit 1; }; } && \
	   cd .. && rm -rf evidence/build-cf && cp -r evidence/build evidence/build-cf && \
	   rm -f evidence/build-cf/_app/immutable/assets/*.wasm && \
	   cd evidence && npx wrangler deploy'; \
	  rc=$$?; \
	  if [ $$rc -eq 75 ]; then \
	    echo "Refusing: another evidence build/deploy holds $(BUILD_LOCK)."; \
	    exit 1; \
	  fi; \
	  exit $$rc

evidence-smoke:
	bash scripts/smoke_dashboard.sh

evidence-smoke-browser:
	bash scripts/smoke_browser.sh

evidence-smoke-municipal-comparison:
	bash scripts/smoke_municipal_comparison.sh

evidence-smoke-provenance:
	bash scripts/smoke_provenance.sh

evidence-smoke-deficit:
	bash scripts/smoke_deficit.sh

evidence-smoke-profile:
	bash scripts/smoke_profile.sh

evidence-smoke-purchase:
	bash scripts/smoke_purchase.sh

evidence-smoke-uncertainty:
	bash scripts/smoke_uncertainty.sh

evidence-smoke-stock:
	bash scripts/smoke_stock.sh

# Local-only copy of data/ (git-ignored, publisher data). Override the
# destination with BACKUP_DIR=/path/to/dir (or BACKUP_FILE=<full path>).
# Restore with:
#   make restore FILE=<tarball>
# backup writes a private temp archive beside the destination and atomically
# replaces the previous one only after validating it end to end; restore
# validates the archive, stages into a private directory, re-verifies the
# candidate (verify_data.py --data-dir) and only then swaps it in, keeping
# the old tree in a named recovery dir under the git-ignored
# artifacts/data-archive/ state directory.
# A variable the user did not set gets a trusted default, expanded by Make
# itself at parse time (the `origin ... undefined` branches). The previous
# `?=` default left the unexpanded text `$(HOME)/...` in the variable, so
# `$(value BACKUP_DIR)` exported the literal `$(HOME)` instead of the real
# home. A variable the user did set — command line or environment — is kept
# verbatim: `$(value ...)` copies the raw override text without Make
# expanding any expression in it, the exports are scoped to the
# backup/restore targets only (no other recipe sees archive paths), and the
# recipes read the values back as environment data ($$VAR), never as
# interpolated shell source — spaces, quotes and literal $ in
# BACKUP_DIR/BACKUP_FILE/FILE/DATA_DIR are safe.
ifeq ($(origin BACKUP_DIR),undefined)
BACKUP_DIR := $(HOME)/backups/spanish-housing
endif
ifeq ($(origin DATA_DIR),undefined)
DATA_DIR := data
endif
backup: export DATA_DIR_ENV := $(value DATA_DIR)
backup: export BACKUP_DIR_ENV := $(value BACKUP_DIR)
backup: export BACKUP_FILE_ENV := $(value BACKUP_FILE)
restore: export DATA_DIR_ENV := $(value DATA_DIR)
restore: export ARCHIVE_FILE_ENV := $(value FILE)

backup:
	@dest=$${BACKUP_FILE_ENV:-"$$BACKUP_DIR_ENV/spanish-housing-data-$$(date +%F).tar.gz"}; \
	  uv run python scripts/data_archive.py backup --data-dir "$$DATA_DIR_ENV" --dest "$$dest"

restore:
	@if [ -z "$$ARCHIVE_FILE_ENV" ]; then echo "usage: make restore FILE=<tarball>"; exit 1; fi
	@uv run python scripts/data_archive.py restore --archive "$$ARCHIVE_FILE_ENV" --data-dir "$$DATA_DIR_ENV"

# Opt-in public release of the ZMRT treatment register. Deliberately NOT part
# of any default target: --license is required, because the repo's license is
# still undecided and publication must be a decision, not a default.
register-export:
	uv run python scripts/export_register.py --license "$(LICENSE)"

clean:
	rm -rf .pytest_cache src/spanish_housing/__pycache__ tests/__pycache__
