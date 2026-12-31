---
title: Qué significa déficit
---

# ¿Cuántas viviendas «faltan»? Depende de qué restes

Restar viviendas terminadas del aumento de hogares no da el mismo resultado
que restar el aumento neto del parque. **Ninguna de las dos restas cuenta
viviendas disponibles ni hogares sin casa.** Este explorador compara las
operaciones, sus fechas y sus huecos; no calcula cuánto habría que construir
ni cuánto bajarían los precios.

[Reportaje](/reportaje/) · [Tu municipio](/perfil/) · [Stock y acceso](/acceso/) ·
[Panorama nacional](/)

## Qué cambió en 2025

- **Se amplió la brecha.** El aumento de hogares superó al del parque en
  **146.141**, frente a **103.992** en 2024.
- **El cambio de tamaño de los hogares fue el mayor componente del repunte.**
  En el desglose contable, aportó **+49.878** a una subida de **42.149**
  del saldo. No es una estimación causal.
- **El repunte también se ve al restar las terminadas.** Con esa medida, la
  brecha aumentó en **41.948**. El parque incorpora las terminadas, según el
  Ministerio, así que no son comprobaciones independientes.

[Desglose, fuentes y comprobaciones](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/deficit_2025_methods.md).

**Corrección (26 de noviembre de 2026).** Antes se usaban unas cifras de
vivienda protegida terminada muy inferiores a las del boletín del propio
Ministerio (2024: 1.134 frente a 14.371). Con las calificaciones definitivas,
el saldo nacional de hogares menos terminadas pasa de 646.035 a 606.955
(2021–2024) y de 804.905 a 754.237 (2021–2025).

<script>
  import { ajusteGrafico } from '../../components/chartOptions.js';
  // Wrapping and short axis numbers keep these readable on narrow screens.
  const opcionesBarras = {
    grid: { right: 36 },
    xAxis: {
      splitNumber: 2,
      axisLabel: {
        formatter: (v) => Math.abs(v) >= 1000
          ? `${(v / 1000).toLocaleString('es-ES', { maximumFractionDigits: 2 })} mil`
          : String(v)
      }
    },
    yAxis: { axisLabel: { width: 150, overflow: 'break' } }
  };
</script>

```sql ventanas_deficit
select distinct window_key, flow_start, flow_end,
       replace(window_key, '-', '–') || ' (años completos)' as etiqueta
from deficit.comparisons
order by window_key
```

<Dropdown data={ventanas_deficit} name=ventana_deficit value=window_key label=etiqueta
  title="Años de actividad" defaultValue="2021-2024" />

```sql territorios_deficit
select distinct cpro, provincia
from deficit.comparisons
order by case when cpro = 'NACIONAL' then 0 else 1 end, provincia
```

<Dropdown data={territorios_deficit} name=territorio_deficit value=cpro label=provincia
  title="España o provincia (no municipio)" defaultValue="NACIONAL" />

```sql seleccion_deficit
select *
from deficit.comparisons
where window_key = '${inputs.ventana_deficit.value}'
  and cpro = '${inputs.territorio_deficit.value}'
```

## Primero, los relojes

<DataTable data={seleccion_deficit} rows=1>
  <Column id=provincia title="Territorio" />
  <Column id=flow_start title="Primer año de actividad" fmt="0" />
  <Column id=flow_end title="Último año de actividad" fmt="0" />
  <Column id=household_start_year title="Hogares: 1 enero inicial" fmt="0" />
  <Column id=household_end_year title="Hogares: 1 enero final" fmt="0" />
  <Column id=stock_start_year title="Parque: 31 diciembre inicial" fmt="0" />
  <Column id=stock_end_year title="Parque: 31 diciembre final" fmt="0" />
</DataTable>

**Ejemplo de alineación:** la actividad de 2021–2024 se compara con hogares
entre el 1 de enero de 2021 y el 1 de enero de 2025, y con parque entre el
31 de diciembre de 2020 y el 31 de diciembre de 2024. Los límites de año
corresponden, pero no son la misma fecha exacta. Comparar niveles etiquetados
2021 y 2025 en ambas fuentes sería otra ventana, no la suma de terminadas de
2021–2024. [La operación oficial del parque](https://www.ine.es/dyngs/IOE/fichaProg.htm?cid=1259946014126)
define la referencia a fin de diciembre.

**Qué aporta el dato de enero de 2026.** La [ECP del INE](https://www.ine.es/jaxiT3/Tabla.htm?t=60131)
registra **19.761.683 hogares en viviendas familiares** en España a 1 de enero de
2026, **240.932 más** que a 1 de enero de 2025. Es el cambio entre los dos
extremos del año natural 2025: por eso la ventana 2021–2025 usa ese dato de
enero junto al parque de diciembre de 2025. Es un aumento neto observado,
no una proyección ni un recuento de hogares que buscan vivienda.

Los datos trimestrales de octubre describen cambios en el tamaño y la
composición de los hogares, pero no se combinan con el parque de diciembre.
[Ver la comprobación demográfica](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/deficit_2025_methods.md#octubre-composición-de-los-hogares-no-un-nuevo-saldo-de-parque).

Fuentes: hogares ECP (INE), a principios de año; parque modelado (MIVAU), a
fin de año; terminadas mensuales MIVAU, sumadas por año natural: vivienda
libre más calificaciones definitivas de vivienda protegida, el criterio del
[boletín anual 2024 del Ministerio](https://www.lamoncloa.gob.es/serviciosdeprensa/notasprensa/vivienda-agenda-urbana/Documents/2025/040725-ObservatoriodeviviendaysueloBoletnanual24.pdf)
(tabla 1.2). Los totales nacionales coinciden con esa tabla de 2008 a 2024;
2025 no está contrastado con ella. El [método del MIVAU](https://cdn.mivau.gob.es/portal-web-mivau/Datos_MIVAU/Info/Readme_VDP002_01.pdf)
confirma que el parque incorpora las terminadas y las viviendas creadas por
rehabilitación, y descuenta las bajas. Usa las estadísticas de vivienda libre
y protegida, entre otras fuentes. El documento no detalla cómo se trasladan
las celdas mensuales al parque provincial. La coincidencia entre las restas no es una
confirmación independiente. Las cifras pueden revisarse.

## Tres cantidades distintas

```sql cantidades_deficit
select 'Hogares: cambio neto' as concepto, household_change as unidades
from ${seleccion_deficit}
union all
select 'Parque: cambio neto', stock_change from ${seleccion_deficit}
union all
select 'Terminadas: suma publicada', completions_observed from ${seleccion_deficit}
```

<BarChart data={cantidades_deficit} x=concepto y=unidades swapXY
  yFmt="num0" title="Hogares, parque y terminadas, en unidades"
  echartsOptions={ajusteGrafico(opcionesBarras)} />

<EvidencePanel data={cantidades_deficit} chart="deficit-cantidades"
  columns={["concepto", "unidades"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/ecp_hog_prov.json", "data/raw/mivau_iniciadas_terminadas.csv", "data/raw/mivau_calificaciones.csv"]}
  definition="Cambio neto de hogares, cambio neto de parque y suma publicada de viviendas terminadas para la ventana y provincia seleccionadas."
  coverage="Fechas y celdas faltantes se muestran en la ficha. Con huecos, terminadas es subtotal y no total; los cambios netos no equivalen a hogares formados ni a obra nueva." />

<DataTable data={cantidades_deficit} rows=3>
  <Column id=concepto title="Qué se cuenta" />
  <Column id=unidades title="Unidades (vacío = no calculable)" fmt="num0" />
</DataTable>

El cambio de hogares es **neto**, no el número bruto de hogares recién
formados ni de personas que buscan vivienda. El cambio de parque también
es neto e incluye vivienda principal y no principal. Las terminadas son
un flujo de viviendas finalizadas; no dicen si se han vendido, alquilado,
ocupado o puesto a un precio accesible. No son visados ni viviendas iniciadas.

## La cobertura cambia lo que se puede afirmar

```sql cobertura_deficit
select completion_cells_expected, completion_cells_observed, completion_cells_missing,
       case when completion_cells_missing = 0 then 'Completa en la ventana'
            when completion_cells_observed = 0 then 'Sin observaciones de terminadas'
            else 'Incompleta: suma publicada, no total' end as estado
from ${seleccion_deficit}
```

<DataTable data={cobertura_deficit} rows=1>
  <Column id=completion_cells_expected title="Celdas provincia × mes × régimen esperadas" fmt="num0" />
  <Column id=completion_cells_observed title="Celdas con valor (incluye ceros)" fmt="num0" />
  <Column id=completion_cells_missing title="Celdas ausentes o nulas" fmt="num0" />
  <Column id=estado title="Estado de la suma de terminadas" />
</DataTable>

**Una celda ausente no es cero.** El calendario exige cada provincia, mes y
régimen; también se detectan registros enteramente ausentes. Con huecos, la
suma publicada de terminadas es solo un mínimo de ese flujo, porque sus
recuentos son no negativos. Por eso la resta de hogares menos esa suma es una
**cota superior del saldo**, no un saldo exacto ni una cota del número de
casas que faltan. Si no hay ninguna observación, incluso la suma publicada
queda vacía. Un cero publicado sí se conserva. En las calificaciones
definitivas de vivienda protegida no hay celdas vacías, pero un cero puede ser
falta de información: en Canarias, de julio a diciembre de 2022, figuran como
cero mientras otros apartados del mismo fichero están vacíos para esos meses.
Se conserva el valor publicado; así que «cobertura completa» significa que
todas las celdas traen un valor, no que todas las regiones hayan informado.

## Dos restas, no dos estimaciones de casas necesarias

```sql saldos_deficit
select 'Hogares − cambio neto de parque' as definicion, gap_stock as saldo
from ${seleccion_deficit}
union all
select 'Hogares − terminadas (solo con cobertura completa)', gap_completions
from ${seleccion_deficit}
```

<BarChart data={saldos_deficit} x=definicion y=saldo swapXY
  yFmt="num0" title="Dos saldos; no son casas necesarias"
  echartsOptions={ajusteGrafico(opcionesBarras)} />

<EvidencePanel data={saldos_deficit} chart="deficit-saldos"
  columns={["definicion", "saldo"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/ecp_hog_prov.json", "data/raw/mivau_iniciadas_terminadas.csv", "data/raw/mivau_calificaciones.csv"]}
  definition="Dos restas descriptivas: hogares menos cambio neto de parque y hogares menos terminadas."
  coverage="El saldo de terminadas es nulo si hay celdas faltantes; la cota superior se muestra aparte. Se conservan saldos negativos. Ninguna resta cuenta viviendas necesarias ni estima efectos de precios." />

<DataTable data={seleccion_deficit} rows=1>
  <Column id=gap_stock title="Hogares − cambio de parque" fmt="num0" />
  <Column id=gap_completions title="Hogares − terminadas: exacto si completo" fmt="num0" />
  <Column id=gap_completions_upper title="Hogares − suma publicada: cota superior si incompleto" fmt="num0" />
</DataTable>

Cuando faltan terminadas, el saldo exacto queda vacío y no se dibuja una barra
como si estuviese completo. La cota se muestra aparte. Un saldo negativo es
válido: tampoco demuestra que sobre vivienda utilizable o asequible.
El total de España suma provincias, sin sumar de nuevo el total nacional;
Ceuta y Melilla se combinan en una sola fila, conservando todas sus celdas
mensuales. Un total nacional que requiere un dato provincial ausente se
mantiene nulo; no se oculta cambiando la muestra de provincias.

## Cambia la ventana, no solo la definición

```sql ventanas_comparadas_deficit
select window_key, household_change, stock_change, completions_observed,
       gap_stock, gap_completions, gap_completions_upper, completion_cells_missing
from deficit.comparisons
where cpro = '${inputs.territorio_deficit.value}'
order by window_key
```

<DataTable data={ventanas_comparadas_deficit} rows=2>
  <Column id=window_key title="Años de actividad" />
  <Column id=household_change title="Cambio de hogares" fmt="num0" />
  <Column id=stock_change title="Cambio de parque" fmt="num0" />
  <Column id=completions_observed title="Terminadas: suma publicada" fmt="num0" />
  <Column id=gap_stock title="Saldo vs parque" fmt="num0" />
  <Column id=gap_completions title="Saldo exacto vs terminadas" fmt="num0" />
  <Column id=gap_completions_upper title="Saldo/cota vs terminadas" fmt="num0" />
  <Column id=completion_cells_missing title="Celdas faltantes" fmt="num0" />
</DataTable>

Son acumulados de distinta duración, **no tasas anuales ni una previsión**.
Ampliar la ventana añade actividad y puede incorporar datos más provisionales.
No se ajustan los resultados para que coincidan con una cifra externa.
La [exploración original](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/explorations/deficit_vivienda.md)
compara estas cifras con las de CaixaBank
Research y señala lo que no coincide; las diferencias restantes no se han
descompuesto. Aquí se conserva su aritmética de hogares menos terminadas como
subtotal/cota cuando hay huecos, sin presentarla como una reproducción exacta
de sus estimaciones ni como hogares sin vivienda.

## La geografía detrás de la suma

```sql provincias_deficit
select cpro, provincia, household_change, stock_change, completions_observed,
       gap_stock, gap_completions, gap_completions_upper, completion_cells_missing
from deficit.comparisons
where window_key = '${inputs.ventana_deficit.value}' and cpro != 'NACIONAL'
order by provincia
```

<DataTable data={provincias_deficit} rows=10>
  <Column id=provincia title="Provincia (Ceuta y Melilla combinadas)" />
  <Column id=household_change title="Cambio de hogares" fmt="num0" />
  <Column id=stock_change title="Cambio de parque" fmt="num0" />
  <Column id=completions_observed title="Terminadas publicadas" fmt="num0" />
  <Column id=gap_stock title="Saldo vs parque" fmt="num0" />
  <Column id=gap_completions title="Saldo exacto vs terminadas" fmt="num0" />
  <Column id=gap_completions_upper title="Saldo/cota vs terminadas" fmt="num0" />
  <Column id=completion_cells_missing title="Celdas faltantes" fmt="num0" />
</DataTable>

La tabla conserva las provincias con saldo negativo y las de cobertura
incompleta. No mezcla municipios con provincias ni convierte un saldo
provincial en un problema de cada localidad. Puedes ordenar y descargar
las tablas para revisar el reparto sin elegir solo los casos extremos.

## Horizonte demográfico (PROH, INE)

Las comparaciones anteriores miran hacia atrás. Para ver qué proyecta la
demografía hacia delante, el INE publica la **Proyección de Hogares (PROH)**
hasta 2040. No es una previsión de este proyecto ni un cálculo de viviendas
necesarias: muestra cuántos hogares resultarían si se mantuvieran las hipótesis
demográficas del INE.

```sql proh_nacional
select anyo, hogares, tamano_medio
from proh.proh_nacional_serie
order by anyo
```

<LineChart echartsOptions={ajusteGrafico()}
  data={proh_nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=hogares
  yFmt="num0"
  yScale=true
  title="Hogares proyectados en España (PROH, INE)"
/>

<EvidencePanel data={proh_nacional} chart="deficit-proh-nacional"
  columns={["anyo", "hogares", "tamano_medio"]}
  files={["data/raw/proh_54562.json"]}
  definition="Serie anual de hogares proyectados y tamaño medio del hogar según la Proyección de Hogares (PROH) del INE."
  coverage="Total nacional, proyección demográfica oficial del INE (2026–2040). No es una previsión de mercado ni un objetivo de construcción." />

```sql proh_ccaa
select ccaa, hogares_2026, hogares_2040, cambio, cambio_pct, viv_por_hogar_2025
from proh.proh_ccaa_resumen
order by cambio desc, ccaa
```

<BarChart echartsOptions={ajusteGrafico()}
  data={proh_ccaa}
  x=ccaa
  y=cambio
  yFmt="num0"
  swapXY=true
  title="Aumento proyectado de hogares por comunidad autónoma (PROH, 2026–2040)"
/>

<EvidencePanel data={proh_ccaa} chart="deficit-proh-ccaa"
  columns={["ccaa", "hogares_2026", "hogares_2040", "cambio", "cambio_pct", "viv_por_hogar_2025"]}
  files={["data/raw/proh_54562.json"]}
  definition="Cambio acumulado de hogares proyectados por comunidad autónoma (PROH) junto a la ratio observada de viviendas por hogar (parque al 31 de diciembre de 2024 / hogares al 1 de enero de 2025)."
  coverage="Diecisiete comunidades autónomas (2026–2040, INE PROH) emparejadas con el stock residencial observado al 31 de diciembre de 2024 y los hogares ECP al 1 de enero de 2025." />

## Lo que ninguna resta resuelve

- Los hogares que no llegan a formarse no aparecen en el aumento de hogares.
- Las viviendas contadas pueden no estar donde crece la demanda ni ser
  habitables, accesibles legalmente o asequibles.
- No restamos automáticamente turismo o segundas residencias como si los
  usos fueran disjuntos; tampoco se observa aquí el ajuste por compradores
  extranjeros no residentes.
- Ninguna comparación identifica el efecto de construir sobre precios,
  una cantidad óptima de obra nueva ni un pronóstico.

[Método y reproducción](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/deficit_explainer.md) ·
[Fuentes](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/sources.md) ·
[Qué falta para medir acceso](/acceso/)

---
*Las fechas de descarga y versiones fijadas se detallan en los paneles de evidencia. Se conserva la versión fijada de las fuentes; este explorador no actualiza ni pronostica el mercado.*

<SnapshotFooter coverage="hogares, parque y viviendas terminadas; la PROH del INE es escenario, no objetivo" doc="docs/deficit_explainer.md" />
