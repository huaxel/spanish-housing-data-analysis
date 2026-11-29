---
title: Registro de afirmaciones públicas
---

# Registro de afirmaciones sobre vivienda en España

El debate público sobre vivienda gira en torno a unas pocas cifras que se
repiten sin su definición. Este registro contrasta las ocho afirmaciones más
habituales directamente contra las series oficiales fijadas en el repositorio y
muestra **qué definición cambia la respuesta**.

Cada fila enlaza a su página de análisis completo y expone sus fuentes exactas
en el panel de evidencia.

```sql ledger_resumen
select (select count(*) from claim_ledger.claims) as n_afirmaciones,
       (select count(*) from claim_ledger.claim_bridges) as n_puentes,
       (select count(distinct deep_dive_path) from claim_ledger.claims) as n_paginas
```

<BigValue data={ledger_resumen} value=n_afirmaciones title="Afirmaciones auditadas" fmt="num0" />
<BigValue data={ledger_resumen} value=n_puentes title="Puentes metodológicos" fmt="num0" />
<BigValue data={ledger_resumen} value=n_paginas title="Páginas de análisis enlazadas" fmt="num0" />

```sql ledger_temas
select 'Todos' as tema, 0 as orden
union all
select distinct topic as tema, 1 as orden
from claim_ledger.claims
order by orden, tema
```

<Dropdown data={ledger_temas} name=tema_afirmaciones value=tema title="Filtrar por tema" defaultValue="Todos" />

## 1. Veredicto por afirmación

```sql ledger_claims
select topic as "Tema",
       public_claim as "Afirmación habitual",
       verdict as "Veredicto",
       pinned_finding as "Dato fijado en el repositorio",
       what_breaks_claim as "Dónde falla o se matiza",
       deep_dive_path as "Análisis"
from claim_ledger.claims
where '${inputs.tema_afirmaciones.value}' = 'Todos'
   or topic = '${inputs.tema_afirmaciones.value}'
order by claim_id
```

<DataTable data={ledger_claims} rows=10 search=true wrapTitles=true>
  <Column id="Tema" />
  <Column id="Afirmación habitual" />
  <Column id="Veredicto" />
  <Column id="Dato fijado en el repositorio" />
  <Column id="Dónde falla o se matiza" />
  <Column id="Análisis" contentType=link />
</DataTable>

<EvidencePanel data={ledger_claims} chart="afirmaciones-veredictos"
  columns={["Tema", "Afirmación habitual", "Veredicto", "Dato fijado en el repositorio", "Dónde falla o se matiza"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/ipv_ccaa_anual.json", "data/raw/censo2021_intensidad.csv", "data/raw/cat_incasol_municipis_trimestral_lloguer.xlsx", "data/raw/cat_incasol_municipis_trimestral_contractes.xlsx", "data/raw/parquet/serpavi_municipal.parquet", "data/raw/cat_incasol_saldos_municipis.xlsx"]}
  definition="Contrastación directa de ocho afirmaciones del debate público contra marts DuckDB y artefactos fijados por SHA-256."
  coverage="Datos oficiales INE, MIVAU e INCASÒL (2001–2026T2 según serie). Ninguna cifra se extrapola fuera de su ámbito territorial o temporal." />

## 2. Puentes metodológicos: por qué cambian las cifras según la definición

Cuando dos informes oficiales o dos titulares citan números distintos sobre el
mismo problema, la diferencia casi siempre está en la ventana temporal, el
denominador o la definición del concepto (neto vs bruto, nominal vs real, media
nacional vs territorio).

```sql ledger_bridges
select c.topic as "Tema",
       b.definition as "Definición / especificación",
       b.value_num as "Valor",
       b.unit as "Unidad",
       b.why_it_differs as "Por qué cambia la lectura"
from claim_ledger.claim_bridges b
join claim_ledger.claims c on c.claim_id = b.claim_id
where '${inputs.tema_afirmaciones.value}' = 'Todos'
   or c.topic = '${inputs.tema_afirmaciones.value}'
order by b.claim_id, b.definition
```

<DataTable data={ledger_bridges} rows=20 search=true wrapTitles=true>
  <Column id="Tema" />
  <Column id="Definición / especificación" />
  <Column id="Valor" fmt="num2" />
  <Column id="Unidad" />
  <Column id="Por qué cambia la lectura" />
</DataTable>

<EvidencePanel data={ledger_bridges} chart="afirmaciones-puentes"
  columns={["Tema", "Definición / especificación", "Valor", "Unidad", "Por qué cambia la lectura"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/censo2021_intensidad.csv", "data/raw/cat_incasol_municipis_trimestral_lloguer.xlsx", "data/raw/cat_incasol_temporada_mun.xlsx"]}
  definition="Tabla de conciliación que compara definiciones alternativas de déficit, vacancia, asequibilidad y control de alquileres."
  coverage="Todos los valores proceden de los marts locales verificados por scripts/build_claim_ledger.py --check." />

## Cómo citar o auditar este registro

Todas las cifras de esta página se regeneran de forma determinista con
`uv run python scripts/build_claim_ledger.py` y se verifican contra los marts
con `scripts/build_claim_ledger.py --check`. El procedimiento de regeneración y
las huellas que lo respaldan están en `docs/reproducibility.md`. Ver también:
[Déficit](/deficit/) · [Vacancia 2021](/vacancia/) · [El registro del alquiler](/alquiler/) · [Prensa auditada](/prensa/) · [Zonas tensionadas en Cataluña](/politica/) · [Microsimulación ECV](/microsimulacion/).

<SnapshotFooter coverage="cifras regeneradas desde los marts y verificadas por SHA-256" doc="docs/reproducibility.md" />
