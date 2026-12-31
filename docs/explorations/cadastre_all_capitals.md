# All-provincial-capitals cadastral stock (roadmap 4a)

Status: **46 of the 48 in-scope capitals fetched and parsed live
(2026-12-31, 1,053,617 records); inputs not yet pinned.** This note covers the
coverage/validation layer; the Sevilla pilot's record semantics
(`docs/cadastre_stock.md`) apply unchanged.

Scope is 48 of the 52 provincial capitals: provinces 01 (Álava), 20
(Gipuzkoa), 31 (Navarra) and 48 (Bizkaia) are **not covered** because the
Basque foral diputaciones and Navarra run their own cadastres outside the
Directorate General for Cadastre's INSPIRE Buildings service (the DGC states
its competence covers the national territory "excepto el País Vasco y
Navarra", and its INSPIRE Buildings metadata excludes both). The fetch
reports these four separately from failures and excludes them from the
kill-criterion denominator; it does not silently drop them.

Ceuta (51) and Melilla (52) are the two failures, not not-covered: their feeds
contain no capital entry (51 lists Cartagena, Fuente Álamo de Murcia and La
Unión; 52 lists Carreño, Colunga, Gijón, Gozón and Villaviciosa).

The figures below are pinned to `artifacts/cadastre_all_capitals.json` by
`tests/test_cadastre_all_capitals_doc.py` — the record total, each pilot
capital's dwelling count at the thousands the prose quotes, and the coverage
range. The note stays outside `make audit-docs` while the layer is a pilot, so
that check is what stands between this prose and a stale artifact.

## What this layer is

Every covered provincial capital's Catastro INSPIRE Buildings archive, parsed
with the Sevilla pilot's record parser and summarised per capital:
`scripts/fetch_cadastre_all_capitals.py` → `cadastre_all_capitals.parquet`,
`explorations/cadastre_all_capitals.py` → `artifacts/cadastre_all_capitals.json`.

Per capital the summary reports building records, dwelling properties, gross
floor area, footprint area, construction-year coverage and era distribution,
residential share, condition mix, and the snapshot date.

## Identification and validation rules

- **Capital lookup.** Catastro assigns provincial capitals `xx900`, with
  verified overrides for Palma (07040), Girona (17085), Huesca (22901),
  Murcia (30030) and Las Palmas (35017), and `xx001` for the
  single-municipality cities (Ceuta 51001, Melilla 52001). The archive URL is
  taken from the feed entry's own enclosure link, never constructed from a
  name.
- **Map zones.** Each archive must be in the UTM zone listed for its capital in
  `CAPITAL_EPSG`: 25830 for most, 25829 for eight western capitals, 25831 for
  Barcelona, Girona, Lleida, Tarragona and Palma, and 32628 for the two Canary
  capitals. Footprint areas are measured in that zone and are comparable.
  Centroids are kept only for 25830, because coordinates from different zones
  cannot share a column.
- **Malformed references.** Catastro publishes a few references that are not 14
  characters (1 of 124,396 in Madrid, 28 of 9,516 in Salamanca). They stay in
  the totals exactly as published; a capital with more than 1% fails.
- **Hard guard.** After parsing, every record's INE municipality must equal
  the expected capital; a mismatch raises rather than publishing. This exists
  because an earlier draft accepted either `xx900` or `xx001` and silently
  matched the first alphabetical municipality (14001 Adamuz instead of 14900
  Córdoba) — a wrong-municipality layer is worse than a missing one.
- **Offline smoke test.** The four pinned Andalusian feeds (Sevilla 41900,
  Málaga 29900, Granada 18900, Córdoba 14900) parse to 168,305 records; the
  per-capital dwelling counts (Sevilla 327k, Málaga 261k, Córdoba 159k,
  Granada 141k) are the right order of magnitude against census expectations,
  and construction-year coverage is 99.6–99.8%.

## What it is not

Counts are cadastral BU records and property units, not households and not
occupied homes; no availability, vacancy, or price inference is made from this
layer. Municipal grain only: `barrio_id` is NULL and `match_status` is
`municipal_only`, so no intra-city allocation is claimed. Gross floor area
includes all uses within a housing-bearing record; it is not residential-only
floor area, and no mean dwelling size is inferred.

## Kill criterion

The roadmap's 4a criterion: if more than ~30% of attempted capitals fail feed
retrieval or validation, the per-municipality approach is too brittle and a
bulk national download should be investigated instead. The four foral
provinces are reported separately and excluded from this denominator; the
threshold is not relaxed for the 48 covered provinces. The fetch script prints
the measured failure rate and states explicitly when the criterion is met.
