---
title: Comunidades autónomas
---

<script>
  import { ajusteGrafico } from '../../components/chartOptions.js';
</script>

# Comunidades autónomas

Explora una comunidad y sus provincias. [Panorama nacional](/) ·
[Comparar dos territorios](/comparar/) ·
[Municipios](/municipios/).
El IPV es un índice (2025 = 100), no un precio en euros.

```sql lista_ccaa
select distinct ccaa
from housing.mart_ccaa_anual
where ccaa != 'Nacional'
order by 1
```

<Dropdown
  data={lista_ccaa}
  name=ccaa
  value=ccaa
  title="Comunidad autónoma"
  order="ccaa asc"
  defaultValue="Madrid, Comunidad de"
/>

```sql ficha
select anyo, viviendas_total, poblacion, pop_source, viv_por_1000_hab,
       hogares, viv_por_hogar, eur_m2_libre, renta_hogar_neta,
       afford_90m2_years, pob_20_34, share_20_34,
       ipv_general, ipv_nueva, ipv_segunda_mano
from housing.mart_ccaa_anual
where ccaa = '${inputs.ccaa.value}'
order by anyo
```

```sql provincias
select anyo, provincia, viv_por_1000_hab, share_no_principal
from housing.mart_provincia_anual
where ccaa = '${inputs.ccaa.value}'
order by anyo, provincia
```

## Precios

<p class="text-sm font-bold mt-4 mb-1">IPV general ({inputs.ccaa.value})</p>

<LineChart echartsOptions={ajusteGrafico()}
  data={ficha}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=ipv_general
  yFmt="num1" />

## Stock y hogares

<p class="text-sm font-bold mt-4 mb-1">Viviendas por 1.000 habitantes ({inputs.ccaa.value})</p>

<LineChart echartsOptions={ajusteGrafico()}
  data={ficha}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=viv_por_1000_hab
  yFmt="num1" />

Hogares: Censo 2011, ECH en 2014–2020 y ECP desde 2021. Sin dato en 2012 y
2013. El tramo 2020–2021 cambia de fuente y de definición: no leas ese salto
como un cambio solo real.

<p class="text-sm font-bold mt-4 mb-1">Viviendas por hogar ({inputs.ccaa.value}; Censo 2011, ECH y ECP)</p>

<LineChart echartsOptions={ajusteGrafico()}
  data={ficha}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=viv_por_hogar
  markers=true
  yFmt="num2" />

Desde 2021 el cociente empareja el parque al 31 de diciembre del año anterior
con los hogares ECP al 1 de enero del año indicado; 2011 y 2014–2020 conservan
sus propias fechas de referencia.

<p class="text-sm font-bold mt-4 mb-1">Hogares proyectados: dónde crece la presión (INE, 2026–2040)</p>

La proyección oficial de hogares del INE (**no un pronóstico de este proyecto**)
añade **2.107.868 hogares** entre 2026 y 2040 (**+10,7%**), y concentra el
**67,75%** de ese crecimiento en Madrid, Cataluña, Andalucía y Comunitat
Valenciana. Emparejada con el stock que ya existe, la proyección reproduce la
división que muestra el resto de la página: las comunidades con menos viviendas
por hogar crecen a una mediana de **+11,9%**, frente a **+7,7%** en las que
tienen más (correlación entre viviendas por hogar y crecimiento proyectado
**−0,32**, n=17: direccional, no una ley). Los niveles no son intercambiables con
la ECP observada —la base de la proyección es anterior a su última publicación—
y no se deriva de aquí ninguna cifra de «viviendas necesarias». Detalle en
[la nota metodológica](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/explorations/proh_households.md).

## Valor tasado y esfuerzo de renta

El valor tasado no es un precio de compraventa. El esfuerzo expresa años de
renta neta del hogar para 90 m², sin intereses ni otros costes de adquisición.

<p class="text-sm font-bold mt-4 mb-1">Valor tasado vivienda libre, €/m² ({inputs.ccaa.value})</p>

<LineChart echartsOptions={ajusteGrafico()}
  data={ficha}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=eur_m2_libre
  yFmt="num0" />

<p class="text-sm font-bold mt-4 mb-1">Años de renta neta para 90 m² ({inputs.ccaa.value})</p>

<LineChart echartsOptions={ajusteGrafico()}
  data={ficha}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=afford_90m2_years
  yFmt="num1" />

## Población joven

<p class="text-sm font-bold mt-4 mb-1">Cuota de 20–34 años ({inputs.ccaa.value})</p>

<LineChart echartsOptions={ajusteGrafico()}
  data={ficha}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=share_20_34
  yFmt="pct1" />

## Provincias

La comparación provincial muestra stock por habitante, no precios: el IPV
no está disponible a ese nivel territorial.

<LineChart echartsOptions={ajusteGrafico()}
  data={provincias}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=viv_por_1000_hab
  series=provincia
  yFmt="num1"
  title="Provincias: viviendas por 1.000 habitantes"
/>

## Datos y cobertura

Cada guion indica un dato no disponible; no se imputa ni se interpreta como cero.
La población cambia de fuente entre Padrón y ECP; consulta la columna de origen.
Puedes ordenar las columnas y descargar la tabla.

<DataTable data={ficha} rows=20>
  <Column id=anyo title="Año" fmt="0"/>
  <Column id=viviendas_total title="Viviendas" fmt="num0"/>
  <Column id=poblacion title="Población" fmt="num0"/>
  <Column id=pop_source title="Fuente de población"/>
  <Column id=viv_por_1000_hab title="Viviendas / 1.000 hab." fmt="num1"/>
  <Column id=hogares title="Hogares" fmt="num0"/>
  <Column id=viv_por_hogar title="Viviendas / hogar" fmt="num2"/>
  <Column id=eur_m2_libre title="Valor tasado (€/m²)" fmt="num0"/>
  <Column id=renta_hogar_neta title="Renta neta del hogar (€)" fmt="num0"/>
  <Column id=afford_90m2_years title="Renta para 90 m² (años)" fmt="num1"/>
  <Column id=pob_20_34 title="Población de 20–34 años" fmt="num0"/>
  <Column id=share_20_34 title="Cuota de 20–34 años" fmt="pct1"/>
  <Column id=ipv_general title="IPV general (2025 = 100)" fmt="num1"/>
  <Column id=ipv_nueva title="IPV nueva (2025 = 100)" fmt="num1"/>
  <Column id=ipv_segunda_mano title="IPV usada (2025 = 100)" fmt="num1"/>
</DataTable>

<SnapshotFooter coverage="cobertura por comunidad 2007–2025" doc="docs/methods.md" />
