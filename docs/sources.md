# Sources

All fetches stage to a temp file and atomically replace the pinned copy;
`data/input_manifest.json` records URL/API + access date + SHA-256.
Verification (`make verify`) fails on changed bytes — re-fetch, don't edit.

| Source | Access | Grain / window | Notes |
| --- | --- | --- | --- |
| MIVAU Estimación del Parque de Viviendas (VDP002_01 CSV) | `cdn.mivau.gob.es/portal-web-mivau/Datos_MIVAU/CSV/VDP002_01.csv` | provincia × año × tipo, 2001–2025 | `;`-separated, BOM; Ceuta+Melilla one aggregate |
| INE IPV, operation IPV (Id 15), table 80271 | `servicios.ine.es/wstempus/js/es/DATOS_TABLA/80271` | CCAA × año × tipo, 2007–2025 | medias anuales; base 2025 (identity-checked) |
| INE Padrón Revisión, operation DPOP (Id 22), tables 2852/2853 | `.../DATOS_TABLA/2852`, `.../2853` | provincia/CCAA × año, 1996–2021 | ends 2021; provincial 2022+ via Censo Anual (see row below) |
| INE Censo 2021 viviendas por intensidad de uso (tpx=59531) | `jaxi/files/tpx/csv_bd/59531.csv` | municipio × 18 medidas, 2021 only | static CSV; objective vacancy from electricity consumption (3,139 named + Resto); total 26,623,708, vacías 3,828,307 |
| INE Censo viviendas 2021 (viewer tpx=59521) | browser-exported CSV via playwright-cli (no static file) | provincia × tipo × banda, 2021 only | cp1252 → UTF-8 at pin; anchor = Total × Total |
| INE Censo viviendas 2001/2011 (CENSOPV) | `ine.es/jaxi/files/_px/csv_bd/t20/e244/viviendas/p07/nal02.csv` | CCAA/provincia × censo | tab-separated, BOM; anchor use |
| INE ECP población (operation ECP Id 450), table 56940 | `.../DATOS_TABLA/56940` | CCAA × 1-ene, 1971–2025 | FK_Periodo 19 = 1 Jan (date-checked at fetch) |
| INE Censo Anual de Población, table 68521 | `jaxiT3/files/t/es/csv_bd/68521.csv` | provincia × 1-ene, 2021–2025 | static CSV (no API); margin Total×Todas las edades×Total; 2025 national = ECP exact; 2021 prov-vs-padrón mean 0.17% |
| INE ECP hogares (ECP), tables 60131/60133 | `.../DATOS_TABLA/60131`, `.../60133` | CCAA/provincia × 1-ene, 2021– | household totals (tamaño detail skipped) |
| INE Censo 2011 tenure × size por CCAA/provincia (jaxi p01/02015) | direct CSV URL in `fetch_censo2011_tenencia.py` | 2011 only | '.', '..' missing; dot thousands; mortgaged anchor 5,940,928 |
| INE Censo 2011 vintage por provincia (jaxi p01/01011a) | direct CSV URL in `fetch_censo2011_vintage.py` | provincia × tipo × construction band | dot thousands; '..' suppressed; ±10 additive tolerance |
| INE Censo 2011 tipos de vivienda por municipio (CENSOPV 3456) | `.../DATOS_TABLA/3456` | 2,308 municipios >2.000 hab., 2011 only | principal/secundaria/vacía; 2021 census dropped the split; joined to the 28 valor municipios |
| Diputació de Barcelona municipal housing (DIBA opendata.zip) | media.diba.cat ZIP | 311 municipios: sale €/m² M19 (2013–), rents M23 (2005–), vacant H9a (2018–), tourist H18a (2015–), burdens M11d/M11e (2015–2022) | cp1252, Catalan decimals; province row '08' mapped; muni_key() canonicalizes article order |
| Madrid municipios valor tasado (datos.comunidad.madrid, MIVAU mirror) | direct CSV URL in `fetch_municipios_mad.py` | 28 municipios × año, 2005– | UTF-8 (cp1252 before 2026-11); '-' unpublished dropped; third-party mirror, provincial mean cross-checked |
| Madrid barrios precio registral (Ayto. Banco de datos, Registradores) | session-built CSV export in `fetch_barrios_mad.py` (serie 0504020100060) | 153 barrios × año × tipo, 2007– | declared transaction values ~96-98% coverage; <15-case cells suppressed (null); catalog parsed dynamically; feeds `barrios_madrid` |
| Barcelona city/district/barrio rents (Generalitat, INCASÒL deposits) | 8 XLSX (`anual/trimestral_bcn_{contractes,lloguer,lloguer_m2,sup}`), `fetch_barrios_bcn.py` | city + 10 districts 2000–2025, 73 barris (annual 2013–, quarterly 2014–; 2026 partial) | filed contracts (counts, mean rent, €/m², area); <6-contract cells unpublished (null); not asking prices; feeds `barrios_bcn_lloguer_anual` (2,184 rows) and `barrios_bcn_lloguer_trimestral` (4,984 rows) |
| CGPJ launches + foreclosure filings by province (efecto de la crisis series) | consolidated provincial workbook through 2026Q1, `fetch_desahucios.py` | 50 provinces; launches 2013Q1–2026Q1 (mortgage/LAU/other), filings 2007Q1– | exhaustive juzgados series (service-common excluded); launches count properties, not tenant evictions; annual totals skipped; feeds `desahucios_provincia` (3,850 rows) |
| Barcelona registered sales (Generalitat, Registradores) | quarterly `BCN_trimestral_YYYY` / `Trimestrals_Barcelona_YYYY`, `fetch_barrios_bcn_compra.py` | city + 10 districts + 73 barris, 2018–2019 + 2021–2026 (no 2017/2020 files) | transactions (new-free/protected/used), mean area/price/€-per-m²; zero prices → null (<3 contracts); city total non-additive; 2026 adds max/min; feeds `barrios_bcn_compraventes` (84 areas × published quarters; 2,520 rows through 2026Q2, 2,604 through 2026Q3) |
| Sevilla barrios housing indicators (EMVISESA/Ayuntamiento SIM; IPRA from AVRA fianzas) | public ArcGIS layers 179 (`X`) and 171 (`VHS`), `fetch_barrios_sev.py` | 108 barrios × 2016–2022 IPRA windows (756 rows), plus one undated purchase-price snapshot | IPRA in €/m² built/month, rolling 3-year windows, 37 missing cells; purchase €/m² built by housing type, unifamiliar missing in 31 barrios, reference period/method unspecified; both layers last edited 2023-02-12; feeds `barrios_sevilla` and `barrios_sevilla_compra` |
| Sevilla SIM barrio context (EMVISESA/Ayuntamiento) | ArcGIS population 26, households 30, typology `ñññ`/2, housing join `TTT`/4, rehabilitation `rrr`/101, use/vacancy `VIVVAC`/133; `fetch_sevilla_context.py` | 108 barrios; population + households 2015–2021; housing/rehab/use undated snapshots; tourism portal counts 2008, 2021-02, 2021-08, 2022-02 | IDG-joined, source nulls preserved; the physical/use snapshots do not publish reference years; tourism registration totals are undated. Accessibility service 109 is district-level only and is not allocated to barrios; feeds `sevilla_sim_poblacion_hogares`, `sevilla_sim_vivienda`, `sevilla_sim_turismo` |
| Sevilla second-hand offer prices (Ayuntamiento Anuario 2025, table 7.3.9; FEMAS mirror) | `7-3-9.xls`, `fetch_sevilla_oferta.py` | Fotocasa 11 districts × 12 months and Idealista 17 zones × 12 months, 2024 | €/m² offer prices, not transactions; source geographies kept separate; feeds `sevilla_oferta_zona` |
| INE Padrón municipal Valencia, operation DPOP, table 2903 | `.../DATOS_TABLA/2903` | 266 municipios × año, 1996–2025 | province aggregate 'Valencia/València' dropped with pinned-total guard; city is 'València'; feeds `muni_vlc` (rents + 2011 vacancy only — no municipal sale-price source exists) |
| INE Padrón municipal Sevilla, operation DPOP, table 2895 | `.../DATOS_TABLA/2895` | 106 municipios × año, 1996–2025 | 'Sevilla' province/city collision resolved against pinned 2021 total (province dropped, city 'Sevilla (ciudad)'); feeds `muni_sev` (same rents + vacancy design) |
| INE Padrón municipal nacional, operation DPOP, all 52 municipal tables | `.../DATOS_TABLA/<id>` (52×, per-table JSON mirrors) | 8,136 municipios × año, 1996–2025 | generic fetcher with retry; one aggregate dropped per table with pinned-total guard (same-name → anchor match, distinct-name → drop); feeds `muni_all` |
| INE Transmisiones (jaxiT3 6155, registradores) | MIVAU-style direct CSV URL in `fetch_transmisiones.py` | CCAA/provincia × año, 2007– | Total/nueva/usada/libre/protegida; dots are thousands; nueva+usada==total asserted |
| INE Turísticas (Tempus3 39364/46141) | `.../DATOS_TABLA/39364`, `.../46141` | CCAA/provincia × mes, 2020– | December snapshot; duplicate uniprovincial series asserted identical |
| INE Hipotecas CCAA/prov/rates (Tempus3 76316/76317/76315) | `.../DATOS_TABLA/76316` etc. | CCAA/provincia × mes (2003–), rates nacional | Viviendas only; territory↔measure positions swap between tables; importe in thousands of EUR |
| Padrón extranjeros por provincia (jaxi e245/p08/03005) | static CSV URL in `fetch_padron_extranjeros.py` | provincia × año, 1998–2022 | TOTAL EXTRANJEROS × Ambos sexos |
| INE EM flujos inmigración (Tempus3 24322) | `.../DATOS_TABLA/24322` | provincia × año × nacionalidad, 2008–2021 | Ambos sexos, Total edad; annual (FK_Periodo 28); Nacional + 51+52 aggregated |
| INE ECH hogares por provincia (jaxi p274/serie/def/p03/l0/03003) | static CSV URL in `fetch_ech.py` | provincia × año, 2014–2020 | Total × Total margin; thousands → units; mixed `.`/`,` decimals |
| INE ECV renta por hogar (Tempus3 9949) | `servicios.ine.es/wstempus/js/es/DATOS_TABLA/9949` | CCAA × encuesta, 2008– | renta_anyo = encuesta − 1; neta + con-alquiler-imputado (marts use neta); Base 2013 |
| INE IPC general (Tempus3 76136) | `.../DATOS_TABLA/76136` | CCAA/Nacional × mes, 2002– | general index levels only (variations recomputed); base 2021; `ipc_anual` annual means |
| MIVAU Valor Tasado (VDP006_01 CSV) | `cdn.mivau.gob.es/portal-web-mivau/Datos_MIVAU/CSV/VDP006_01.csv` | provincia/CCAA × trimestre, 1995– | **Frozen release**: the pinned copy is the last supported layout (`Año;Trimestre;Valor;Régimen;CPRO;Provincia;Comunidad_Autónoma;CODAUTO`), `;`-separated, BOM, Régimen Libre/Protegida; quirks: CPRO literal `'null'` on aggregates, aggregate rows keyed by `Provincia='Total CCAA'`, Murcia aggregate with empty CODAUTO (`Murcia, Region de`, unaccented), no provincial rows for 28/30/31/33, no CCAA aggregate for Balears/Cantabria/Rioja (single-province fallback), 844 unpublished quarter-cells, one junk `Total CCAA`/empty row (skipped: empty Valor). The live VDP006_01 now has columns `NIVEL_TERRITORIAL;COD_CCAA;NOM_CCAA;COD_PROV;NOM_PROV;ANIO;TRIMESTRE;VALOR_TASADO_EUR_M2`: it has lost the Régimen Libre/Protegida split, has no national rows needed by `scripts/build_marts.py` and `explorations/panel_quarterly.py`, and uses 0 where there appears to be no data. `fetch_valor_tasado.py` validates the header before writing and keeps the pinned CSV/parquet untouched when the live layout is unsupported and both match their pins; if either is missing or changed it fails closed and asks for a restore from backup. |

Unreachable (probed 2026-10-06, do not retry blindly): provincial ECP population
(table 56945) — `DATOS_TABLA` refuses every date window down to a single day
(`restricciones de volumen`), `SERIES_TABLA/56945` returns empty, and
`DATOS_METADATAOPERACION/ECP` filters (115:provincia + 18:Total + 356:Todas,
with and without `p=1`, raw and URL-encoded) all match nothing. Filter-variable
IDs resolved for the record: Provincias=115 (Araba/Álava=2 … Ourense=53),

**Workaround found 2026-10-06:** the Censo Anual de Población (the
register-based replacement for the decennial census) publishes provincial
population 2021–2025 as a **static CSV** (`jaxiT3/files/t/es/csv_bd/68521.csv`, 208 MB) —
no API call needed. Verified: 2025 national 49,128,297 = mart exact;
2021 province-vs-padrón mean Δ 0.17%. See
`docs/explorations/censo_anual_probe.md`; `fetch_censo_anual.py` built and wired (provincia mart population from 2022).
Sexo=18 (Total=451), Totales de edad=356 (Todas=15668). If INE lifts the block,
re-add 56945 to `scripts/fetch_ecp.py` and extend the provincia mart past 2021. |

| SERPAVI alquiler por distrito censal (MIVAU, fianzas tax exploitation) | same workbook Distritos sheet, `fetch_serpavi.py` | 9,680 districts × 2011–2024 (1,099,206 cells); codes only, no names; secciones skipped | same 20 measures; populated cells only; feeds `serpavi_distritos` |
| SERPAVI alquiler municipal (MIVAU, fianzas tax exploitation) | `cdn.mivau.gob.es/.../bd_SERPAVI_2011-2024.xlsx` | municipio × 20 medidas, 2011–2024 | 71 MB Excel wide matrix; €/m² mediana/P25/P75 (VC/VU), superficie, contratos; 2,555 municipios at 2024 (29%), all named; validated vs DIBA Barcelona (13.68 €/m² ≈ 1,147 €/mo); probe in docs/explorations/serpavi_probe.md |
| AEAT viviendas declaradas en IRPF por uso (habitual/arrendadas/a disposición) | sede AEAT irpfvivienda static HTML tables, `fetch_aeat_viviendas.py` | CCAA + provincia, tax years 2023–2024; 56 rows/year parsed to `aeat_viviendas_uso.parquet` | common fiscal territory only (no País Vasco, Navarra, Ceuta, Melilla — asserted, never filled); habitual-first use priority differs from SERPAVI rental-first; both years' Total rows exceed CCAA sums (pinned gaps) and are excluded from parsed output; hunt in docs/occupancy_availability.md |
| INE Censo 2021 section indicators (dwellings/persons/households) | `ine.es/censos2021/C2021_Indicadores.csv`, `fetch_censo_secciones.py` | 36,333 census sections, 34,970 usable (1,363 suppressed carry persons only) | t18-t22 housing + t1 persons + t21 households with occupancy ratios in `censo2021_secciones`; 2021-01-01 vintage quarantined, never joined to current series; CUSEC join keys verified against section cartography (not vendored, 64 MB); hunt in docs/occupancy_availability.md |
| Junta de Andalucía RMDVP table 01 (protected-housing demand stock) | monthly `*_rmdvp01.solicitudes...xls` twins in year archive pages, `fetch_rmdvp.py` (xlrd) | 69 months 2020-12..2026-08, municipio grain + province subtotals + Andalucía total, parsed to `rmdvp_inscripciones.parquet` | end-of-month stock of solicitudes/inscripciones (total/activas/canceladas-por-adjudicación/caducadas-y-otros) in `rmdvp_inscripciones`; only listed municipalities stored (518 growing to 543 of 785), absent never zero-filled; pre-2021 months PDF-only and out of scope; hunt in docs/occupancy_availability.md |
| Eurostat EU-SILC housing conditions (overcrowding/under-occupation/median burden) | dissemination API JSON-stat, `fetch_housing_conditions.py` (same pattern as overburden) | Spain annual person rates/medians, survey years 2003 onward; 9 datasets parsed to `housing_conditions.parquet` | overcrowding by age/tenure/urbanisation/quintile, under-occupation by age/tenure/urbanisation, median burden by age/urbanisation in the `housing_access.duckdb` sidecar (never a mart join); tenure/urbanisation cuts carry no published national total; break flags retained; see docs/housing_overburden.md |
| INE ADRH renta municipal (jaxiT3 30824, Indicadores de renta media y mediana) | `ine.es/jaxiT3/files/t/csv_bdsc/30824.csv`, `fetch_adrh.py` | 8,139 municipios × 6 indicadores × 2015–2024, parsed to `adrh_renta_municipal.parquet` | municipality rows only of the national municipios+distritos+secciones file (~336 MB); neta/bruta media por persona y hogar + media/mediana por unidad de consumo; suppressed ('.' secreto estadístico / umbrales, '' no publicado = 63,636 cells) kept null, never zero-filled; the release accessed 2026-11-27 added 2024 and withdrew 24 previously published 2023 municipal cells (all six indicators for Benasau 03022, Encinedo 24067, La Riba 43124 and El Frago 50109; reason not established), with no other 2015–2023 municipal change against the 2026-10-10 copy; from 2020 municipios under 100 residents can carry comarca/province small-municipio averages per INE methodology (not flagged per row in the CSV); administrative-register means over all households, NOT renters and NOT disposable survey income; standalone series, never a mart join; the reviewed rent-income proxy retains its separate intersection (see docs/housing_access.md) |
| MIVAU finished dwellings by province: free market (VDP005_01) + protected final approvals (VDP007_01) | two cdn.mivau.gob.es CSVs, `fetch_mivau_terminadas.py` | monthly by CPRO: Libre Iniciadas/Terminadas and Protegida Terminadas, parsed to `mivau_terminadas.parquet` | VDP005_01 also publishes Protegida rows; those are explicitly excluded so protected completions come only from VDP007_01 without double counting, and other regimen categories fail; VDP007_01 accepts both `TIPO_VIVIENDA` and `TIPOLOGIA_VIVIENDA` headers; national totals must equal bulletin 2024 table 1.2 for 2008–2024; blanks kept null (the used final-approval block has none, but its zeros may include non-reporting: see the Canarias 2022 note in the deficit exploration); protected starts unresolved and excluded; feeds the deficit exploration, never a mart join; see docs/explorations/deficit_vivienda.md |
| Generalitat INCASÒL municipal rental deposits (habitual contracts, mean rent, seasonal contracts) | 3 XLSX under `habitatge.gencat.cat/.../03_Mercat_de_lloguer`, `fetch_catalonia_rent_control.py` | 947 municipios × quarter: rents/contracts 2005–2026Q2, seasonal contracts 2023Q1–2026Q2 | filed-deposit counts and mean contractual rent (not asking prices); rent cells with 5 or fewer contracts are 0 in the source and coerced to null here; unpublished future quarters omitted; feeds `catalonia_rent_control.parquet` → `policy_eval.duckdb`; see docs/explorations/catalonia_rent_control.md |
| BOE ZMRT resolutions for Catalonia (Waves 1 and 2) | `boe.es/diario_boe/xml.php?id=BOE-A-2024-5214` and `BOE-A-2024-20576`, `fetch_catalonia_rent_control.py` | municipality lists only (no series) | municipality names matched to INE codes 140/140 (Wave 1) and 131/131 (Wave 2) by the fetch `--check`; publication and effective dates fix the treated-quarter windows (first full treated quarter 2024Q2 and 2024Q4) |
| INE Índice de Referencia de Arrendamientos de Vivienda (IRAV, operation 481, table 72975) | `servicios.ine.es/wstempus/js/ES/DATOS_TABLA/72975`, `fetch_irav.py` | national × month, rolling 24-month window of the annual variation (first published period 2024-M11) | the statutory reference that replaced the IPC for annual rent updates (Ley 12/2023); only the annual variation is published (no index level, no territorial breakdown); not an observed rent and not a price index of new lettings; feeds `irav.duckdb` and the /politica/ page; see docs/explorations/catalonia_rent_control.md |
| INE ECV 2025 microdata archive (`datos_2025.zip`) | `ine.es/ftp/microdatos/ecv/ecv_b2013/datos_2025.zip`, `build_ecv_joint.py`, `build_ecv_microsim.py` | household + person registers, 2025 survey | household weights and net income drive the overburden/effort arithmetic; the microsimulator releases only aggregated cells (no rows, no individual records); archive bytes pinned in the manifest |
| INE ECV 2025 housing-access module (moves/blocked-search/youth reasons) | JAXI tpx 79621-79645 CSV, `fetch_ecv_access.py` (same pattern as conditions) | 25 single-year tables, national grain plus one CCAA cut, parsed to `ecv_access.parquet` | `access_moves`/`access_blocked`/`access_youth` in the `housing_access.duckdb` sidecar (never a mart join); reason rows are shares of the affected group; suppressed cells kept null with their groups flagged checks_skipped; see docs/housing_access.md |
| INE Índice de Precios de Vivienda en Alquiler (Tempus3) | live in API | CCAA/prov | redundant with SERPAVI (see construction probe) |
| Eurostat GISCO LAU 2021 (municipal polygons, map asset only) | `gisco-services.ec.europa.eu/distribution/v2/lau/topojson/LAU_RG_01M_2021_4326.json` | 8,131 municipios, EPSG:4326 | 43 MB TopoJSON (whole Europe); LAU_ID = 5-digit INE code, no name join needed; `make geo` keeps ES features, simplifies to 7% (~3.8 MB `evidence/static/geo/municipios.geojson`); vacancy join 3,139/3,185 (46 `xx999` Resto aggregates have no polygon) |

Methodology references: INE IPV metodología Base 2025
(`ine.es/daco/daco42/ipv/metodologia2025.pdf`); MIVAU parque metodología
(`mivau.gob.es/.../2025-02_metodologia_estimacion_del_parque_de_viviendas.pdf`;
open-data readme `cdn.mivau.gob.es/.../Readme_VDP002_01.pdf`).

Table IDs were resolved via `OPERACIONES_DISPONIBLES` + `TABLAS_OPERACION`
(see `scripts/ine_discover.py`), not copied from search snippets — two
snippet-suggested IDs (67202/67232) turned out to be unrelated tables.

## European country comparisons (Eurostat)

`/europa/` compares current EU members during 2015–2025. `make europe-refresh`
records the exact requests and input hashes; `make europe` builds the sidecar
offline. The annual snapshot uses indicator-specific, unweighted medians of other
countries with data. The selected country's history ignores the year picker and
labels source breaks rather than interpreting differences across them.

- `prc_hpi_a`: nominal changes in transaction prices relative to each country's 2015 index. Real growth divides the purchase-price growth factor by annual all-items HICP (`prc_hicp_ainr`, `TOTAL`, `INX_A_AVG`). This does not compare price levels or purchasing affordability.
- Price-to-income divides the nominal price growth factor by growth in household gross disposable income per resident: `nasa_10_nf_tr` (`B6G`, `RECV`, `S14`, `CP_MNAC`) over `nama_10_pe` (`POP_NC`, `THS_PER`). The denominator is annual-average national-accounts population, not January population.
- `prc_hicp_ainr` (`CP0411`): main-residence rents actually paid, including existing tenancies, not asking rents or new leases alone. Real rent growth divides by the national all-items HICP growth factor.
- `ilc_lvho07c`: EU-SILC overburden for all residents and market renters separately. `ilc_lvho07b` compares national income quintiles with a common set of complete peers within each year. Multiplying market-renter overburden by the market-renter population share (`ilc_lvho02`) and dividing by 100 estimates joint exposure. The endpoint decomposition weights each component change by the mean of the other component, not a causal effect.
- `ilc_lvho02` also provides the full person-level tenure mix (`OWN`, `RENT_MKT`, `RENT_FR`, all income groups and household types). `RENT_FR` includes reduced-rent and rent-free households, not just social rentals. Complete shares must sum to 100 within rounding tolerance; incomplete observations are kept blank. The reference for the market share uses other countries with all three shares available.
- `ilc_lvho05a` and `ilc_lvho05c`: shares living below Eurostat's room standard for the whole population and among market renters. These are not joint estimates of cost and space problems. `yth_demo_030` estimates leaving-home age from EU-LFS co-residence profiles, not observed individual departures; the total is published separately from the sex breakdown.
- `sts_cobp_a`: authorised dwellings in residential buildings excluding residences for communities. Permits and net household additions (`lfst_hhnhtych`) are scaled by January 1 population (`demo_pjan`). Neither approvals nor their difference from net household additions measure a housing deficit.

The tenure contribution table splits ownership into with and without a loan
and pairs each of the four shares with its matching conditional overburden
rate. Their product divided by 100 estimates the contribution in percentage
points. The sum is shown only when all four terms and the published total are
present. The difference is shown, not allocated or assumed to be rounding.
This is not a causal or counterfactual decomposition.

Spain’s all-tenure change accounting requires all four groups in every year,
with no post-baseline break in any share or rate. For each group, the components
are the share change times the endpoint-average overburden rate and the rate
change times the endpoint-average share, both divided by 100. Their sum equals
the change in the reconstructed total, not necessarily the official total.

Missing endpoints and post-base breaks suppress cumulative changes. Rate snapshots
retain source observations and flags. The fixed historical buy-price/renter-burden
and price-to-income cohorts have separate eligibility rules, requiring all years,
applying the same rules to Spain and excluding it from their peer medians.

### Standardized mortgage scenario

`ecb_mir_mortgages.csv` pins monthly ECB MIR new-business housing-loan AAR/NDER
(`B.A2C.A.R.A.2250.EUR.N`, including renegotiations) for euro-area members in 2015.
Use the mean of all twelve monthly rates. Convert annual percent `r` to monthly
`i = (1 + r/100)^(1/12) − 1`; the payment factor over `n` months is
`i / (1 − (1+i)^(-n))`, or `1/n` at zero. Multiply the price-to-income growth
factor by the current-to-base payment-factor ratio and subtract one. The financed
share is constant. The primary term is 25 years; Spain's 15/25/35-year sensitivity
compares 2023 and 2025 against the corresponding 2015 baseline. This is not observed
burden, a loan offer, or total interest. Taxes, fees, insurance and credit constraints
are excluded.

### National completions pilot

The 2021–2025 pilot is separate from permits and is not a harmonized ranking.
Germany uses Destatis completions in new buildings; Spain uses MIVAU free-market
completions and protected final approvals with complete province-months; Ireland
uses CSO NDQ01 all-types unadjusted totals for four complete quarters; Portugal
uses INE 0000076 annual family dwellings in new buildings. All are scaled by
Eurostat January 1 population. These sources cannot identify permit conversion.

### Reuse and attribution

Every publisher keeps its own terms; none of them licenses the rest of this
repository. Eurostat data are reused with the source acknowledged under the
Commission reuse decision (2011/833/EU). ECB statistical data are reused with
the source quoted; the twelve-month mean of the MIR series is a modification,
as the price-to-income ratios and population scaling are, and the pages state
the calculation instead of presenting the published series. Destatis
completions fall under Datenlizenz Deutschland – Namensnennung 2.0
(`dl-de/by-2-0`). The CSO permits reuse of its statistics with acknowledgement,
and datasets it publishes on data.gov.ie carry the Irish CC BY 4.0 open-data
licence. INE Portugal publishes under CC BY 4.0 with the credit line
"Fonte: Instituto Nacional de Estatística, IP – Portugal". Derived figures here
should be credited to the publisher of the underlying series; re-check each
licence before redistributing the pinned raw payloads.

## EU-SILC housing-cost overburden (Eurostat, national Spain)

Added 2026-10-08. `ilc_lvho07a` (age, total sex/poverty status),
`ilc_lvho07b` (income quintile) and `ilc_lvho07c` (tenure) are retrieved
through the official JSON-stat dissemination API, with raw responses and
derived sidecar pinned in the input manifest. These are percentages of
persons living in households with excessive housing costs, not shares of
households or local estimates. Survey-year timing, flags, overlapping age
groups and separate marginal populations are documented in
[housing_overburden.md](housing_overburden.md).

The Evidence `access` source reads `data/processed/housing_access.duckdb`;
the central housing marts and existing estimator inputs are unchanged.
Fetch with `scripts/fetch_housing_overburden.py`, rebuild from verified pins
with `--offline`, and verify exact derivation with
`scripts/verify_housing_overburden.py` (included in `make verify`).

## Cadastral physical stock (DGC INSPIRE BU, Sevilla pilot)

The official municipal BU archive provides parcel-grouped construction
footprints, earliest/latest construction dates, gross floor area and counts
of cadastral properties destined to housing. SIM barrio geometry uses the
same keyed geography as existing household context; labels and IDs are
validated across pinned inputs. Cadastral and INE municipality codes differ.

The stock sidecar, `data/processed/stock.duckdb`, leaves central marts and
estimator inputs unchanged. `scripts/fetch_cadastre_stock.py` downloads and
pins inputs, supports offline rebuild, and verifies pins/code freshness with
`--check` (included in `make verify`). See [cadastre_stock.md](cadastre_stock.md)
for the official specification and allocation/measurement limitations.


## Standalone ADRH income in municipal profiles

The `/perfil/` income level/history now projects the already-pinned municipal
ADRH net-household-income indicator independently of SERPAVI. It adds no
source fetch. The separate `profile_income.duckdb` presentation sidecar
retains suppressed/null cells and all retained municipal codes, including
municipalities without rental data. Full ADRH coverage does not extend the
reviewed rent-income proxy: that remains the separate `access.rent_income`
intersection. Mean all-household administrative income is not renter income,
a median, per-person income or an ECV burden rate. Original small-municipality
source-diffusion substitutions remain possible and unflagged by row; no new
substitution is made. See [profile scope and verification](municipal_profile.md).
