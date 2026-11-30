---
title: Prensa auditada
---

# La prensa del alquiler, auditada contra los datos fijados

Este registro toma afirmaciones **publicadas por terceros** —agencias,
periódicos, portales, el propio Govern— y las recalcula contra las series
oficiales fijadas en el repositorio. Cada afirmación se cita literalmente, se
reformula como una proposición con todos sus números, y se comprueba número a
número: un veredicto `SUPPORTED` dice que la aritmética reproduce; `REFUTED`,
que el registro dice otra cosa; `PARTIAL`, que parte sí y parte no; y
`UNVERIFIABLE` que ningún dato fijado puede decidirlo — con el dato que falta
nombrado, no excusado.

La regla que lo hace un servicio: **que un tercero se equivoque nunca rompe
el build**. Un `REFUTED` no es un error del pipeline; es un hallazgo. Lo que
sí rompe el build es que una medida propia del repositorio deje de coincidir
consigo misma.

[Nacional](/) · [El registro del alquiler](/alquiler/) · [Registro de afirmaciones](/afirmaciones/) · [Política de alquiler](/politica/).

```sql resumen
select count(*) as n_afirmaciones,
       count(distinct url) as n_piezas,
       count(*) filter (where verdict = 'SUPPORTED') as n_supported,
       count(*) filter (where verdict = 'PARTIAL') as n_partial,
       count(*) filter (where verdict = 'REFUTED') as n_refuted,
       count(*) filter (where verdict = 'UNVERIFIABLE') as n_unverifiable
from external_claims.claims
```

<BigValue data={resumen} value=n_afirmaciones title="Afirmaciones auditadas" fmt="num0" />
<BigValue data={resumen} value=n_piezas title="Piezas de prensa" fmt="num0" />
<BigValue data={resumen} value=n_supported title="SUPPORTED" fmt="num0" />
<BigValue data={resumen} value=n_refuted title="REFUTED" fmt="num0" />
<BigValue data={resumen} value=n_unverifiable title="UNVERIFIABLE" fmt="num0" />

```sql veredictos_filtro
select 'Todos' as veredicto, 0 as orden
union all
select distinct verdict as veredicto, 1 as orden
from external_claims.claims
order by orden, veredicto
```

<Dropdown data={veredictos_filtro} name=veredicto_prensa value=veredicto title="Filtrar por veredicto" defaultValue="Todos" />

## 1. Veredicto por afirmación

```sql afirmaciones
select outlet as "Medio",
       quote as "Afirmación publicada",
       verdict as "Veredicto",
       checks_passed as "Números que reproducen",
       proposition as "Lo que dice, reformulado",
       accessed as "Consultada",
       url as "Fuente"
from external_claims.claims
where '${inputs.veredicto_prensa.value}' = 'Todos'
   or verdict = '${inputs.veredicto_prensa.value}'
order by outlet, id
```

<DataTable data={afirmaciones} rows=15 search=true wrapTitles=true>
  <Column id="Medio" />
  <Column id="Afirmación publicada" wrap=true />
  <Column id="Veredicto" />
  <Column id="Números que reproducen" />
  <Column id="Lo que dice, reformulado" wrap=true />
  <Column id="Consultada" />
  <Column id="Fuente" link=true />
</DataTable>

## 2. Los números, uno a uno

Cada comprobación recorre un número de la afirmación: el valor **citado**, el
valor **fijado** en el repositorio, y si coinciden a la precisión con la que
se imprimió. Las de tipo `verificacion` deciden el veredicto; las de tipo
`contraste` son medidas propias del repositorio que se publican al lado —
el DiD del tope junto a un «ha provocado», la serie real junto a la nominal —
sin moverlo; las de tipo `contexto` blindan el dato fijado.

```sql comprobaciones
select c.claim_id as "Afirmación",
       a.outlet as "Medio",
       c.kind as "Tipo",
       c.label as "Comprobación",
       c.claimed as "Citado",
       c.pinned as "Fijado",
       c.ok as "Coincide"
from external_claims.checks c
join external_claims.claims a on a.id = c.claim_id
where c.ok is not null
  and ('${inputs.veredicto_prensa.value}' = 'Todos'
       or a.verdict = '${inputs.veredicto_prensa.value}')
order by c.claim_id, c.kind, c.label
```

<DataTable data={comprobaciones} rows=15 search=true wrapTitles=true>
  <Column id="Afirmación" />
  <Column id="Medio" />
  <Column id="Tipo" />
  <Column id="Comprobación" wrap=true />
  <Column id="Citado" />
  <Column id="Fijado" />
  <Column id="Coincide" />
</DataTable>

## 3. Lo que el servicio se niega a decidir

Cada serie fijada declara de antemano qué settlea y qué se niega a settlear.
La columna de la derecha es la mitad que hace esto un servicio: la lista de
frases sobre las que no habrá veredicto, elegidas antes de que lleguen.

```sql cobertura
select series as "Serie",
       n_claims as "Afirmaciones que la usan",
       settles as "Settlea",
       cannot as "Se niega a",
       source as "Dato fijado"
from external_claims.coverage
order by n_claims desc, series
```

<DataTable data={cobertura} rows=10 search=true wrapTitles=true>
  <Column id="Serie" />
  <Column id="Afirmaciones que la usan" />
  <Column id="Settlea" wrap=true />
  <Column id="Se niega a" wrap=true />
  <Column id="Dato fijado" wrap=true />
</DataTable>

## 4. El libro de lo que falta

Cada afirmación `UNVERIFIABLE` nombra **un** dato que la decidiría, y la lista
es finita: diecinueve entradas, contadas una vez por afirmación. Es la
superficie de la negativa, y es también una agenda: cada fila es un fichero
que alguien —la Generalitat, el CGPJ, el INE, un portal— puede publicar, y el
día que lo publique el veredicto pasa de la negativa a la aritmética.

```sql faltantes
select label as "Dato que falta",
       n_claims as "Afirmaciones",
       claims as "Cuáles"
from external_claims.missing_inputs
order by n_claims desc, input
```

<DataTable data={faltantes} rows=15 search=true wrapTitles=true>
  <Column id="Dato que falta" wrap=true />
  <Column id="Afirmaciones" />
  <Column id="Cuáles" wrap=true />
</DataTable>

Protocolo, límites y el patrón transversal —qué falla y por qué, una revisión
por pieza auditada— en `docs/claim_audits.md`.

<SnapshotFooter coverage="veredictos recalculados por scripts/audit_external_claims.py dentro de make audit; el sidecar se niega a exportar un veredicto que contradiga sus propias cuentas" doc="docs/claim_audits.md" />
