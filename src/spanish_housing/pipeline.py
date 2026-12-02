"""The pipeline's steps, declared once: what each script runs as, reads and writes.

The Makefile runner, analysis runner, and freshness audit use this registry.

Pure data — no I/O at import — so tests and the audit can import it without
the marts.

A step is one command in one phase. A script that runs in several phases,
such as `build_ecv_joint.py` (fetch, build --offline, verify --check), has
one step per phase. `STEPS` is in execution order; `target` selects steps for
a narrower Makefile recipe without changing that order.

`inputs` and `outputs` are direct, repo-relative file dependencies, and so
far only those an existing contract states: the freshness inputs, the
analysis artifact edges, and the build-order edges the Makefile comments
explain. Most fetch and verify steps declare none yet. A step's `freshness` lists
the `(label, output)` pairs the audit's freshness gate checks; each such
output must pin exactly the step's `inputs`.
"""

from __future__ import annotations

from dataclasses import dataclass

from .mart_inputs import REQUIRED_RAW

PHASES = ("fetch", "replay-inputs", "build", "analysis", "sidecar", "verify")

_EUROSTAT_NUTS2 = "data/raw/parquet/eurostat_nuts2.parquet"
_RENTAL_REGISTER_INPUTS = (
    "artifacts/occupancy_catalonia.json",
    "artifacts/serpavi_deposit_contrast.json",
    "artifacts/vut_seasonal_deposits.json",
)
_PROH_INPUTS = ("artifacts/proh_households.json", "data/raw/parquet/proh_hogares.parquet")


@dataclass(frozen=True)
class Step:
    phase: str
    script: str
    args: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    freshness: tuple[tuple[str, str], ...] = ()
    # Analysis only: most jobs run in the batch after the instrument (stage 0).
    analysis_stage: int = 1
    target: str | None = None

    @property
    def command(self) -> str:
        return " ".join((self.script, *self.args))


STEPS: tuple[Step, ...] = (
    # make fetch
    Step("fetch", "scripts/fetch_parque.py"),
    Step("fetch", "scripts/fetch_ipv.py"),
    Step("fetch", "scripts/fetch_padron.py"),
    Step("fetch", "scripts/fetch_censo_viviendas.py"),
    Step("fetch", "scripts/fetch_ecp.py"),
    Step("fetch", "scripts/fetch_ecp_family_population.py"),
    Step("fetch", "scripts/fetch_catalonia_occupancy.py"),
    Step("fetch", "scripts/fetch_censo_anual.py"),
    Step("fetch", "scripts/fetch_valor_tasado.py"),
    Step("fetch", "scripts/fetch_renta.py"),
    Step("fetch", "scripts/parse_edad.py"),
    Step("fetch", "scripts/fetch_hipotecas.py"),
    Step("fetch", "scripts/fetch_ipc.py"),
    Step("fetch", "scripts/fetch_ech.py"),
    Step("fetch", "scripts/fetch_censo2021.py"),
    Step("fetch", "scripts/fetch_intensidad.py"),
    Step("fetch", "scripts/fetch_serpavi.py"),
    Step("fetch", "scripts/fetch_migracion.py"),
    Step("fetch", "scripts/fetch_padron_extranjeros.py"),
    Step("fetch", "scripts/fetch_turisticas.py"),
    Step("fetch", "scripts/fetch_municipios_mad.py"),
    Step("fetch", "scripts/fetch_padron_municipios_mad.py"),
    Step("fetch", "scripts/fetch_censo2011_municipios.py"),
    Step("fetch", "scripts/fetch_transmisiones.py"),
    Step("fetch", "scripts/fetch_censo2011_vintage.py"),
    Step("fetch", "scripts/fetch_censo2011_tenencia.py"),
    Step("fetch", "scripts/fetch_diba.py"),
    Step("fetch", "scripts/fetch_padron_municipios_bcn.py"),
    Step("fetch", "scripts/fetch_padron_municipios_vlc.py"),
    Step("fetch", "scripts/fetch_padron_municipios_sev.py"),
    Step("fetch", "scripts/fetch_padron_municipios_all.py"),
    Step("fetch", "scripts/fetch_barrios_mad.py"),
    Step("fetch", "scripts/fetch_barrios_sev.py"),
    Step("fetch", "scripts/fetch_sevilla_oferta.py"),
    Step("fetch", "scripts/fetch_sevilla_context.py"),
    Step("fetch", "scripts/fetch_barrios_bcn.py"),
    Step("fetch", "scripts/fetch_barrios_bcn_compra.py"),
    Step("fetch", "scripts/fetch_desahucios.py"),
    Step("fetch", "scripts/fetch_housing_overburden.py"),
    Step("fetch", "scripts/fetch_housing_conditions.py"),
    Step("fetch", "scripts/fetch_ecv_access.py"),
    Step(
        "fetch", "scripts/fetch_cadastre_stock.py", outputs=("data/raw/cadastre_sevilla_feed.xml",)
    ),
    Step("fetch", "scripts/fetch_cadastre_capitals.py"),
    Step("fetch", "scripts/fetch_aeat_viviendas.py"),
    Step("fetch", "scripts/fetch_censo_secciones.py"),
    Step("fetch", "scripts/fetch_rmdvp.py"),
    Step("fetch", "scripts/fetch_mivau_terminadas.py"),
    Step("fetch", "scripts/build_europe.py", args=("--refresh",)),
    Step("fetch", "scripts/fetch_adrh.py"),
    Step("fetch", "scripts/fetch_sevilla_income.py"),
    Step("fetch", "scripts/build_sevilla_2021.py", outputs=("data/processed/sevilla_2021.duckdb",)),
    Step(
        "fetch",
        "scripts/fetch_cadastre_province.py",
        inputs=("data/raw/cadastre_sevilla_feed.xml", "data/processed/sevilla_2021.duckdb"),
    ),
    Step(
        "fetch",
        "scripts/inventory_province.py",
        inputs=("data/raw/cadastre_sevilla_feed.xml",),
    ),
    Step("fetch", "scripts/build_ecv_joint.py"),
    Step("fetch", "scripts/fetch_catalonia_rent_control.py"),
    Step("fetch", "scripts/fetch_zmrt_national.py"),
    Step("fetch", "scripts/fetch_eurostat_nuts2.py"),
    Step("fetch", "scripts/fetch_cadastre_all_capitals.py"),
    Step("fetch", "scripts/fetch_irav.py"),
    Step("fetch", "scripts/fetch_ipva.py"),
    Step("fetch", "scripts/fetch_proh.py"),
    Step("fetch", "scripts/fetch_vut_municipal.py"),
    Step(
        "fetch",
        "scripts/fetch_muni_geo.py",
        args=("--raw-only",),
        outputs=("data/raw/geo/lau_2021.json",),
    ),
    # Replay owns the output contracts shared with the live refresh commands.
    Step(
        "replay-inputs",
        "scripts/fetch_eurostat_nuts2.py",
        args=("--offline",),
        inputs=(
            "data/raw/eurostat/prc_hpi_a.json",
            "data/raw/eurostat/sts_cobp_a.json",
            "data/raw/eurostat/demo_r_d2jan.json",
        ),
        outputs=(_EUROSTAT_NUTS2,),
    ),
    Step(
        "replay-inputs",
        "scripts/inventory_province.py",
        args=("--offline",),
        inputs=(
            "data/raw/cadastre_sevilla_feed.xml",
            "data/raw/cadastre_sevilla_archive_sizes.json",
        ),
        outputs=("artifacts/province_inventory.json",),
        freshness=(("province_inventory", "artifacts/province_inventory.json"),),
    ),
    # make build
    Step(
        "build",
        "scripts/build_marts.py",
        inputs=tuple(REQUIRED_RAW),
        outputs=("data/processed/marts.duckdb",),
    ),
    Step(
        "build",
        "scripts/build_rent_income.py",
        inputs=(
            "data/processed/marts.duckdb",
            "data/raw/parquet/adrh_renta_municipal.parquet",
            "data/processed/housing_access.duckdb",  # updates only one table in the seed
        ),
        outputs=("data/processed/housing_access.duckdb",),
    ),
    Step(
        "build",
        "scripts/export_profile_income.py",
        inputs=("data/raw/parquet/adrh_renta_municipal.parquet",),
        outputs=("data/processed/profile_income.duckdb",),
    ),
    Step(
        "build",
        "scripts/build_ecv_joint.py",
        args=("--offline",),
        inputs=("data/raw/ine_ecv_2025.zip", "data/processed/housing_access.duckdb"),
        outputs=(
            "data/raw/parquet/ecv_joint_burden.parquet",
            "data/processed/ecv_joint_burden.duckdb",
        ),
    ),
    # Regenerate chart provenance after fetch re-pins inputs and build rewrites marts.
    Step(
        "build",
        "scripts/export_chart_provenance.py",
        outputs=("evidence/components/provenance.generated.json",),
    ),
    # make analysis (scripts/run_analysis.py), in stage order
    Step(
        "analysis",
        "explorations/bartik_predict.py",
        outputs=("artifacts/bartik_predicted.json",),
        analysis_stage=0,
    ),
    Step(
        "analysis",
        "explorations/iv_migration.py",
        inputs=("data/processed/marts.duckdb", "artifacts/bartik_predicted.json"),
        outputs=("explorations/iv_results.json",),
        freshness=(("iv_migration", "explorations/iv_results.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_saiz.py",
        inputs=(
            "data/processed/marts.duckdb",
            "artifacts/bartik_predicted.json",
            "explorations/saiz_probe_results.json",
        ),
        outputs=("explorations/panel_saiz_results.json",),
        freshness=(("panel_saiz", "explorations/panel_saiz_results.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_provincial.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/panel_provincial.json",),
        freshness=(("panel_provincial", "artifacts/panel_provincial.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_adjusted.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/panel_adjusted.json",),
        freshness=(("panel_adjusted", "artifacts/panel_adjusted.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_tourist.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/panel_tourist.json",),
        freshness=(("panel_tourist", "artifacts/panel_tourist.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_quarterly.py",
        inputs=(
            "data/raw/hipotecas_ccaa.json",
            "data/raw/hipotecas_rates.json",
            "data/raw/valor_tasado.csv",
        ),
        outputs=("artifacts/panel_quarterly.json",),
        freshness=(("panel_quarterly", "artifacts/panel_quarterly.json"),),
    ),
    Step(
        "analysis",
        "explorations/ratio_ccaa.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/ratio_ccaa.json",),
        freshness=(("ratio_ccaa", "artifacts/ratio_ccaa.json"),),
    ),
    Step(
        "analysis",
        "explorations/serpavi_analysis.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/serpavi_analysis.json",),
        freshness=(("serpavi_analysis", "artifacts/serpavi_analysis.json"),),
    ),
    Step(
        "analysis",
        "explorations/tourist_rents.py",
        inputs=("data/processed/marts.duckdb", "data/raw/parquet/turisticas_counts.parquet"),
        outputs=("artifacts/tourist_rents.json",),
        freshness=(("tourist_rents", "artifacts/tourist_rents.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_saiz_municipal.py",
        inputs=("data/processed/marts.duckdb", "explorations/saiz_municipal_bcn.json"),
        outputs=("explorations/panel_saiz_municipal_results.json",),
        freshness=(("panel_saiz_municipal", "explorations/panel_saiz_municipal_results.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_saiz_madrid.py",
        inputs=("data/processed/marts.duckdb", "explorations/saiz_municipal_mad.json"),
        outputs=("explorations/panel_saiz_madrid_results.json",),
        freshness=(("panel_saiz_madrid", "explorations/panel_saiz_madrid_results.json"),),
    ),
    Step(
        "analysis",
        "explorations/wild_ar_bust.py",
        inputs=(
            "data/processed/marts.duckdb",
            "artifacts/bartik_predicted.json",
            "explorations/iv_migration.py",
        ),
        outputs=("artifacts/wild_ar_bust.json",),
        freshness=(("wild_ar_bust", "artifacts/wild_ar_bust.json"),),
    ),
    Step(
        "analysis",
        "explorations/test_absorption_hypothesis.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/hypothesis_01.json",),
        freshness=(("hypothesis_01", "artifacts/hypothesis_01.json"),),
    ),
    Step(
        "analysis",
        "explorations/municipios_nacional.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/municipios_nacional.json",),
        freshness=(("municipios_nacional", "artifacts/municipios_nacional.json"),),
    ),
    Step(
        "analysis",
        "explorations/barrios_bcn_yield.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/barrios_bcn_yield.json",),
        freshness=(("barrios_bcn_yield", "artifacts/barrios_bcn_yield.json"),),
    ),
    Step(
        "analysis",
        "explorations/desahucios_renta.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/desahucios_renta.json",),
        freshness=(("desahucios_renta", "artifacts/desahucios_renta.json"),),
    ),
    Step("analysis", "scripts/analyze_stock_rent.py", target="stock-rent"),
    Step(
        "analysis",
        "explorations/cadastre_eras.py",
        inputs=("data/processed/stock.duckdb",),
        outputs=("artifacts/cadastre_eras.json",),
        freshness=(("cadastre_eras", "artifacts/cadastre_eras.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_age_rent.py",
        inputs=("data/processed/stock.duckdb", "data/processed/marts.duckdb"),
        outputs=("artifacts/cadastre_age_rent.json",),
        freshness=(("cadastre_age_rent", "artifacts/cadastre_age_rent.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_era_rehab.py",
        inputs=("data/processed/stock.duckdb", "data/processed/marts.duckdb"),
        outputs=("artifacts/cadastre_era_rehab.json",),
        freshness=(("cadastre_era_rehab", "artifacts/cadastre_era_rehab.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_era_quality.py",
        inputs=("data/processed/stock.duckdb", "data/processed/marts.duckdb"),
        outputs=("artifacts/cadastre_era_quality.json",),
        freshness=(("cadastre_era_quality", "artifacts/cadastre_era_quality.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_era_surface.py",
        inputs=("data/processed/stock.duckdb",),
        outputs=("artifacts/cadastre_era_surface.json",),
        freshness=(("cadastre_era_surface", "artifacts/cadastre_era_surface.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_vacancy_alignment.py",
        inputs=("data/processed/stock.duckdb", "data/processed/marts.duckdb"),
        outputs=("artifacts/cadastre_vacancy_alignment.json",),
        freshness=(("cadastre_vacancy_alignment", "artifacts/cadastre_vacancy_alignment.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_household_alignment.py",
        inputs=(
            "data/processed/stock.duckdb",
            "data/processed/marts.duckdb",
            "data/processed/sevilla_2021.duckdb",
        ),
        outputs=("artifacts/cadastre_household_alignment.json",),
        freshness=(
            ("cadastre_household_alignment", "artifacts/cadastre_household_alignment.json"),
        ),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_capitals.py",
        inputs=("data/processed/stock_capitals.duckdb", "data/processed/stock.duckdb"),
        outputs=("artifacts/cadastre_capitals.json",),
        freshness=(("cadastre_capitals", "artifacts/cadastre_capitals.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_province.py",
        inputs=("data/processed/stock_province.duckdb", "data/processed/sevilla_2021.duckdb"),
        outputs=("artifacts/cadastre_province.json",),
        freshness=(("cadastre_province", "artifacts/cadastre_province.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_malaga_barrios.py",
        inputs=("data/processed/stock_capitals.duckdb",),
        outputs=("artifacts/cadastre_malaga_barrios.json",),
        freshness=(("malaga_barrios", "artifacts/cadastre_malaga_barrios.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/cadastre_granada_distritos.py",
        inputs=("data/processed/stock_capitals.duckdb",),
        outputs=("artifacts/cadastre_granada_distritos.json",),
        freshness=(("granada_distritos", "artifacts/cadastre_granada_distritos.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/censo_vintage.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/censo_vintage.json",),
        freshness=(("censo_vintage", "artifacts/censo_vintage.json"),),
    ),
    Step(
        "analysis",
        "explorations/deficit_vivienda.py",
        inputs=(
            "data/processed/marts.duckdb",
            "data/raw/parquet/mivau_terminadas.parquet",
            "data/raw/parquet/ecp_hog_prov.parquet",
        ),
        outputs=("artifacts/deficit_vivienda.json",),
        freshness=(("deficit_vivienda", "artifacts/deficit_vivienda.json"),),
        target="stock-rent",
    ),
    Step(
        "analysis",
        "explorations/catalonia_rent_control.py",
        inputs=("data/processed/catalonia_rent_control.parquet",),
        outputs=("artifacts/catalonia_rent_control.json",),
        freshness=(("catalonia_rent_control", "artifacts/catalonia_rent_control.json"),),
    ),
    Step(
        "analysis",
        "scripts/build_ecv_microsim.py",
        inputs=("data/raw/ine_ecv_2025.zip",),
        outputs=("artifacts/ecv_microsim.json",),
        freshness=(("ecv_microsim", "artifacts/ecv_microsim.json"),),
    ),
    Step(
        "analysis",
        "scripts/build_irav_index.py",
        inputs=("data/raw/parquet/irav.parquet",),
        outputs=("artifacts/irav.json", "data/processed/irav.duckdb"),
        freshness=(("irav_index", "artifacts/irav.json"),),
    ),
    Step(
        "analysis",
        "explorations/ipva_rent_index.py",
        inputs=(
            "data/raw/parquet/ipva_municipal.parquet",
            "data/processed/marts.duckdb",
            "src/spanish_housing/rank_stats.py",
        ),
        outputs=("artifacts/ipva_rent_index.json",),
        freshness=(("ipva_rent_index", "artifacts/ipva_rent_index.json"),),
    ),
    Step(
        "analysis",
        "explorations/proh_households.py",
        inputs=(
            "data/raw/parquet/proh_hogares.parquet",
            "data/raw/parquet/ecp_hog_ccaa.parquet",
            "data/processed/marts.duckdb",
        ),
        outputs=("artifacts/proh_households.json",),
        freshness=(("proh_households", "artifacts/proh_households.json"),),
    ),
    Step(
        "analysis",
        "explorations/ecp_households.py",
        inputs=(
            "data/raw/ecp_hog_ccaa.json",
            "data/raw/ecp_hog_prov.json",
            "data/raw/ecp_family_population.json",
            "data/raw/parquet/parque_viviendas.parquet",
            "data/raw/parquet/mivau_terminadas.parquet",
            "src/spanish_housing/ecp.py",
        ),
        outputs=("artifacts/ecp_households.json",),
        freshness=(("ecp_households", "artifacts/ecp_households.json"),),
    ),
    Step(
        "analysis",
        "explorations/occupancy_catalonia.py",
        inputs=(
            "data/raw/cat_incasol_mediacio_municipis.xlsx",
            "data/raw/cat_incasol_mediacio_catalunya.xlsx",
            "data/raw/cat_incasol_mediacio_vigents_municipis.xlsx",
            "data/raw/cat_incasol_mediacio_vigents_catalunya.xlsx",
            "data/raw/cat_incasol_temporada_mun.xlsx",
            "data/raw/cat_incasol_temporada_catalunya.xlsx",
            "data/raw/cat_incasol_saldos_municipis.xlsx",
            "data/raw/cat_incasol_saldos_habitual_temporada.xlsx",
            "data/raw/idescat_lloguers_registre_2017.ssv",
            "data/raw/idescat_lloguers_registre_2024.ssv",
            "data/raw/idescat_lloguers_registre_2025.ssv",
        ),
        outputs=("artifacts/occupancy_catalonia.json",),
        freshness=(("occupancy_catalonia", "artifacts/occupancy_catalonia.json"),),
    ),
    Step(
        "analysis",
        "explorations/vut_stock.py",
        inputs=("data/raw/parquet/vut_municipal.parquet", "evidence/static/geo/municipios.geojson"),
        outputs=("artifacts/vut_stock.json",),
        freshness=(("vut_stock", "artifacts/vut_stock.json"),),
    ),
    Step(
        "analysis",
        "explorations/vut_rent_overlap.py",
        inputs=(
            "data/raw/parquet/vut_municipal.parquet",
            "data/raw/parquet/ipva_municipal.parquet",
            "data/processed/marts.duckdb",
            "src/spanish_housing/rank_stats.py",
        ),
        outputs=("artifacts/vut_rent_overlap.json",),
        freshness=(("vut_rent_overlap", "artifacts/vut_rent_overlap.json"),),
    ),
    Step(
        "analysis",
        "explorations/availability_split.py",
        inputs=("data/processed/marts.duckdb",),
        outputs=("artifacts/availability_split.json",),
        freshness=(("availability_split", "artifacts/availability_split.json"),),
    ),
    Step(
        "analysis",
        "explorations/zmrt_national.py",
        inputs=(
            "data/raw/parquet/serpavi_municipal.parquet",
            "data/processed/zmrt_municipios.parquet",
            "data/processed/catalonia_rent_control.parquet",
        ),
        outputs=("artifacts/zmrt_national.json",),
        freshness=(("zmrt_national", "artifacts/zmrt_national.json"),),
    ),
    Step("analysis", "explorations/eurostat_comparison.py", inputs=(_EUROSTAT_NUTS2,)),
    Step("analysis", "explorations/cadastre_all_capitals.py"),
    Step(
        "analysis",
        "explorations/zmrt_calibration.py",
        outputs=("artifacts/zmrt_calibration.json",),
        freshness=(("zmrt_calibration", "artifacts/zmrt_calibration.json"),),
    ),
    Step(
        "analysis",
        "explorations/panel_saiz_madrid_vacancy.py",
        inputs=("data/processed/marts.duckdb", "explorations/saiz_municipal_mad.json"),
        outputs=("artifacts/madrid_vacancy_terrain.json",),
        freshness=(("madrid_vacancy", "artifacts/madrid_vacancy_terrain.json"),),
        analysis_stage=2,
    ),
    Step(
        "analysis",
        "scripts/export_deficit.py",
        inputs=("artifacts/deficit_vivienda.json",),
        outputs=("data/processed/deficit.duckdb",),
        analysis_stage=2,
    ),
    Step(
        "analysis",
        "scripts/invert_tourist.py",
        inputs=("data/processed/marts.duckdb", "artifacts/panel_tourist.json"),
        outputs=("artifacts/tourist_inversion.json",),
        freshness=(("tourist_inversion", "artifacts/tourist_inversion.json"),),
        analysis_stage=2,
    ),
    Step(
        "analysis",
        "explorations/serpavi_deposit_contrast.py",
        inputs=("data/processed/marts.duckdb", "artifacts/occupancy_catalonia.json"),
        outputs=("artifacts/serpavi_deposit_contrast.json",),
        freshness=(("serpavi_deposit_contrast", "artifacts/serpavi_deposit_contrast.json"),),
        analysis_stage=2,
    ),
    Step(
        "analysis",
        "explorations/vut_seasonal_deposits.py",
        inputs=("data/raw/parquet/vut_municipal.parquet", "artifacts/occupancy_catalonia.json"),
        outputs=("artifacts/vut_seasonal_deposits.json",),
        freshness=(("vut_seasonal_deposits", "artifacts/vut_seasonal_deposits.json"),),
        analysis_stage=2,
    ),
    Step(
        "analysis",
        "scripts/export_inference.py",
        inputs=("artifacts/panel_tourist.json", "artifacts/tourist_inversion.json"),
        analysis_stage=3,
    ),
    Step(
        "analysis",
        "scripts/build_claim_ledger.py",
        inputs=(
            "data/processed/marts.duckdb",
            "data/processed/deficit.duckdb",
            "artifacts/catalonia_rent_control.json",
            "artifacts/panel_tourist.json",
            "artifacts/tourist_rents.json",
            "artifacts/serpavi_deposit_contrast.json",
            "artifacts/zmrt_national.json",
        ),
        outputs=("artifacts/claim_ledger.json",),
        freshness=(("claim_ledger", "artifacts/claim_ledger.json"),),
        analysis_stage=4,
    ),
    # make rental-registers, make proh-households (between analysis and verify in gates)
    Step(
        "sidecar",
        "scripts/export_rental_registers.py",
        inputs=_RENTAL_REGISTER_INPUTS,
        outputs=("data/processed/rental_registers.duckdb",),
        target="rental-registers",
    ),
    Step(
        "sidecar",
        "scripts/export_proh_households.py",
        inputs=_PROH_INPUTS,
        outputs=("data/processed/proh_households.duckdb",),
        target="proh-households",
    ),
    # make verify
    Step(
        "verify",
        "scripts/build_europe.py",
        args=("--check",),
        inputs=("data/processed/europe.duckdb",),
    ),
    Step("verify", "scripts/verify_data.py"),
    Step("verify", "scripts/verify_housing_overburden.py"),
    Step("verify", "scripts/verify_housing_conditions.py"),
    Step("verify", "scripts/verify_ecv_access.py"),
    Step("verify", "scripts/build_ecv_joint.py", args=("--check",)),
    Step("verify", "scripts/fetch_cadastre_stock.py", args=("--check",)),
    Step("verify", "scripts/fetch_cadastre_capitals.py", args=("--check",)),
    Step("verify", "scripts/fetch_cadastre_province.py", args=("--check",)),
    Step("verify", "scripts/fetch_mivau_terminadas.py", args=("--check",)),
    Step("verify", "scripts/fetch_adrh.py", args=("--check",)),
    Step("verify", "scripts/export_profile_income.py", args=("--check",)),
    Step("verify", "scripts/build_rent_income.py", args=("--check",)),
    Step("verify", "scripts/build_sevilla_2021.py", args=("--check",)),
    Step("verify", "scripts/analyze_stock_rent.py", args=("--check",)),
    Step("verify", "scripts/export_inference.py", args=("--check",)),
    Step("verify", "scripts/export_deficit.py", args=("--check",)),
    Step("verify", "scripts/invert_tourist.py", args=("--check",)),
    Step("verify", "scripts/fetch_catalonia_rent_control.py", args=("--check",)),
    Step("verify", "explorations/catalonia_rent_control.py", args=("--check",)),
    Step("verify", "scripts/build_ecv_microsim.py", args=("--check",)),
    Step("verify", "scripts/fetch_irav.py", args=("--check",)),
    Step(
        "verify",
        "scripts/build_irav_index.py",
        args=("--check",),
        inputs=("artifacts/irav.json", "data/processed/irav.duckdb"),
    ),
    Step("verify", "scripts/fetch_ipva.py", args=("--check",)),
    Step("verify", "explorations/ipva_rent_index.py", args=("--check",)),
    Step("verify", "scripts/fetch_proh.py", args=("--check",)),
    Step("verify", "explorations/proh_households.py", args=("--check",)),
    Step("verify", "explorations/ecp_households.py", args=("--check",)),
    Step("verify", "explorations/occupancy_catalonia.py", args=("--check",)),
    Step("verify", "explorations/serpavi_deposit_contrast.py", args=("--check",)),
    Step("verify", "explorations/vut_seasonal_deposits.py", args=("--check",)),
    Step("verify", "scripts/fetch_vut_municipal.py", args=("--check",)),
    Step("verify", "explorations/vut_stock.py", args=("--check",)),
    Step("verify", "explorations/vut_rent_overlap.py", args=("--check",)),
    Step("verify", "scripts/fetch_catalonia_occupancy.py", args=("--check",)),
    Step(
        "verify",
        "scripts/export_rental_registers.py",
        args=("--check",),
        inputs=(*_RENTAL_REGISTER_INPUTS, "data/processed/rental_registers.duckdb"),
    ),
    Step(
        "verify",
        "scripts/export_external_claims.py",
        args=("--check",),
        inputs=("artifacts/external_claims.json", "data/processed/external_claims.duckdb"),
    ),
    Step(
        "verify",
        "scripts/export_proh_households.py",
        args=("--check",),
        inputs=(*_PROH_INPUTS, "data/processed/proh_households.duckdb"),
    ),
    Step("verify", "scripts/build_claim_ledger.py", args=("--check",)),
    Step("verify", "scripts/export_chart_provenance.py", args=("--check",)),
)


def steps(phase: str) -> list[Step]:
    return [step for step in STEPS if step.phase == phase]


def producers() -> dict[str, Step]:
    """Map each declared output path to the one step that writes it."""
    owner: dict[str, Step] = {}
    for step in STEPS:
        for path in step.outputs:
            if path in owner:
                raise ValueError(f"{path} is written by {owner[path].command} and {step.command}")
            owner[path] = step
    return owner


def analysis_stages() -> list[list[str]]:
    batches: dict[int, list[str]] = {}
    for step in steps("analysis"):
        batches.setdefault(step.analysis_stage, []).append(step.script)
    return [batches[stage] for stage in sorted(batches)]


def analysis_dependencies() -> list[tuple[str, str, list[str]]]:
    """Group analysis consumers by the artifact and analysis step they depend on."""
    owner = producers()
    edges: dict[tuple[str, str], list[str]] = {}
    for step in steps("analysis"):
        for path in step.inputs:
            if path in owner and owner[path].phase == "analysis":
                edges.setdefault((path, owner[path].script), []).append(step.script)
    return [(path, producer, consumers) for (path, producer), consumers in edges.items()]


def expected_inputs() -> dict[str, tuple[str, ...]]:
    """The freshness contract: each pinned output's required `data_sha` keys."""
    return {output: step.inputs for step in STEPS for _, output in step.freshness}


def freshness_entries() -> list[tuple[str, str, str]]:
    """`(label, output, producer script)`, the shape of `MODEL_FRESHNESS`."""
    return [(label, output, step.script) for step in STEPS for label, output in step.freshness]
