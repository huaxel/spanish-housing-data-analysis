---
title: Más viviendas; más hogares todavía
hide_title: true
---

<script>
  import { ajusteGrafico, nombreCortoCcaa } from '../../components/chartOptions.js';
  import HouseholdStockBalance from '../../components/HouseholdStockBalance.svelte';
  import IncomeBurden from '../../components/IncomeBurden.svelte';
  const formatoCociente = new Intl.NumberFormat('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
</script>

# Más viviendas; más hogares todavía

Entre 2021 y 2024, el número de hogares en España creció más que el de viviendas. En la encuesta de 2025, más de una de cada cuatro personas del quinto con menor renta vivía en un hogar que dedicaba más del 40% de su renta disponible a la vivienda.

**Allí donde crecían los hogares, ¿aumentaba también la oferta de viviendas que podían pagar?** El saldo nacional no lo dice: cuenta todas las viviendas, estén o no en el mercado.

## 1. Tras la burbuja, el parque crecía y los precios se hundieron

Entre 2007 y 2013, el índice de precios de vivienda (IPV) cayó alrededor de un 36%. A la vez, el parque modelado por habitante pasó de 532 a 544 viviendas por cada mil personas. No es una paradoja: contar viviendas no dice dónde están, si se pueden ocupar o quién puede pagarlas.

```sql ciclo_nacional
with niveles as (
  select anyo, ipv_general, viv_por_1000_hab
  from housing.mart_ccaa_anual
  where ccaa = 'Nacional' and anyo between 2007 and 2013
)
select anyo, ipv_general, viv_por_1000_hab,
       ipv_general / nullif(max(ipv_general) filter (where anyo = 2007) over (), 0) - 1 as "Precio de compra (IPV)",
       viv_por_1000_hab / nullif(max(viv_por_1000_hab) filter (where anyo = 2007) over (), 0) - 1 as "Viviendas por habitante"
from niveles order by anyo
```

<p id="ciclo-precio-parque" class="text-sm font-bold mt-4 mb-1">España · Variación acumulada desde 2007</p>

<LineChart echartsOptions={ajusteGrafico({ legend: { type: 'plain' }, grid: { top: 45 } })}
  data={ciclo_nacional} x=anyo xType=category legend=true
  y={['Precio de compra (IPV)', 'Viviendas por habitante']}
  xFmt="0" yFmt="pct0" markers=true handleMissing="gap" />

<EvidencePanel data={ciclo_nacional} chart="reportaje-precio-parque"
  columns={["anyo", "ipv_general", "viv_por_1000_hab", "Precio de compra (IPV)", "Viviendas por habitante"]}
  files={["data/raw/ipv_ccaa_anual.json", "data/raw/parque_viviendas.csv", "data/raw/padron_provincia.json", "data/raw/padron_ccaa.json"]}
  definition="Cada serie se divide por su propio nivel de 2007 y se resta uno. El gráfico muestra porcentajes; la descarga conserva las fracciones y ambos niveles originales: IPV y viviendas por mil habitantes."
  coverage="España, 2007–2013. IPV medio anual de compraventa; parque modelado al cierre de diciembre y población del Padrón al inicio de enero del año indicado. El parque no mide oferta disponible." />

Las dos líneas parten de cero porque cada una se compara consigo misma en 2007. [Ver las series nacionales completas en sus unidades originales](/nacional/).

El crédito también se desplomó: las hipotecas constituidas sobre viviendas pasaron de 1,238,890 en 2007 a 199,703 en 2013. Ese movimiento coincide con el cambio de precios, pero el recuento no mide las condiciones del préstamo ni demuestra cuánto causó el crédito. La fotografía censal de 2011 registró 768k viviendas construidas entre 2002 y 2011 que estaban vacías entonces. El excedente localizado puede coexistir con falta de vivienda en otros lugares. Fuentes: IPV, INE; parque modelado, MIVAU; hipotecas constituidas, INE; vacancia por antigüedad, Censo de Viviendas 2011.

> **Lo que sí sabemos:** el stock nacional por habitante no cayó durante el desplome. **Lo que no sabemos con esta comparación:** cuánto pesó el crédito frente a la localización, la calidad, el empleo o la demanda.

<span id="2-la-media-nacional-esconde-dos-mapas-distintos"></span>

## 2. Madrid y Galicia ganaron viviendas; solo Madrid ganó población

En la Comunidad de Madrid crecieron tanto el parque como la población. Como la población creció más deprisa, **hubo menos viviendas por habitante en 2025 que en 2007**. En Galicia ocurrió lo contrario: aumentó el parque y disminuyó la población. En España crecieron ambos, con el parque por delante.

```sql stock_geo
select case a.ccaa when 'Nacional' then 'España' when 'Madrid, Comunidad de' then 'Madrid' else a.ccaa end as territorio,
       a.viviendas_total as parque_2007, b.viviendas_total as parque_2025,
       a.poblacion as poblacion_2007, b.poblacion as poblacion_2025,
       b.viviendas_total / nullif(a.viviendas_total, 0) - 1 as "Viviendas",
       b.poblacion / nullif(a.poblacion, 0) - 1 as "Población"
from housing.mart_ccaa_anual a
join housing.mart_ccaa_anual b on a.ccaa = b.ccaa
where a.anyo = 2007 and b.anyo = 2025
  and a.ccaa in ('Madrid, Comunidad de', 'Galicia', 'Nacional')
order by case a.ccaa when 'Madrid, Comunidad de' then 1 when 'Galicia' then 2 else 3 end
```

<p id="crecimiento-territorial" class="text-sm font-bold mt-4 mb-1">Variación del parque de viviendas y de la población · 2007–2025</p>

<BarChart echartsOptions={ajusteGrafico()} data={stock_geo} x=territorio y={['Viviendas', 'Población']}
  type="grouped" sort=false labels=true yFmt="pct1" height=255 />

<EvidencePanel data={stock_geo} chart="reportaje-stock-territorios"
  columns={["territorio", "parque_2007", "parque_2025", "poblacion_2007", "poblacion_2025", "Viviendas", "Población"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/padron_provincia.json", "data/raw/padron_ccaa.json", "data/raw/ecp_pob_ccaa.json"]}
  definition="Cada barra compara el nivel de 2025 con el de 2007 de la misma serie y territorio. La descarga incluye ambos niveles y los cambios como fracciones. España se calcula con los totales nacionales."
  coverage="Dos comunidades como contraste, no como clasificación de las demás. Parque modelado al cierre de diciembre; población al inicio de enero, del Padrón en 2007 y de la ECP en 2025." />

[Compara el cambio por habitante en las 17 comunidades](/). El parque cuenta viviendas, no las que se ofrecen para vivir. El [mapa municipal del Censo 2021](/vacancia/) responde a otra pregunta: qué proporción se clasificó como vacía por su consumo eléctrico.

## 3. Desde 2021, los hogares crecen más deprisa que el parque

```sql balance_nacional
select
  max(viviendas_total) filter (where anyo = 2024)
    - max(viviendas_total) filter (where anyo = 2020) as parque_neto,
  max(hogares) filter (where anyo = 2025)
    - max(hogares) filter (where anyo = 2021) as hogares_netos
from housing.mart_ccaa_anual
where ccaa = 'Nacional' and anyo between 2020 and 2025
```

<HouseholdStockBalance data={balance_nacional} />

<EvidencePanel data={balance_nacional} chart="reportaje-balance-nacional"
  columns={["hogares_netos", "parque_neto"]}
  files={["data/raw/ecp_hog_ccaa.json", "data/raw/parque_viviendas.csv"]}
  definition="Diferencia entre el nivel final y el inicial de cada serie nacional, no la suma de altas brutas."
  coverage="Actividad 2021–2024: hogares ECP entre los eneros de 2021 y 2025; parque modelado entre los cierres de 2020 y 2024. Si falta un extremo, no se calcula la variación." />

Son **variaciones netas**, no recuentos de viviendas construidas ni de hogares recién formados. Para comparar el mismo año de actividad, el parque se mide al 31 de diciembre y los hogares al 1 de enero siguiente. Toda la comparación usa hogares ECP, sin restar hogares ECH de 2020.

```sql aportes_anuales
with niveles as (
  select anyo, viviendas_total, hogares
  from housing.mart_ccaa_anual
  where ccaa = 'Nacional' and anyo between 2020 and 2025
), cambios as (
  select a.anyo,
         s1.viviendas_total - s0.viviendas_total as parque_neto,
         h1.hogares - h0.hogares as hogares_netos
  from range(2021, 2025) a(anyo)
  left join niveles s0 on s0.anyo = a.anyo - 1
  left join niveles s1 on s1.anyo = a.anyo
  left join niveles h0 on h0.anyo = a.anyo
  left join niveles h1 on h1.anyo = a.anyo + 1
)
select anyo, 'Parque modelado (neto)' as serie, parque_neto as unidades from cambios
union all
select anyo, 'Hogares ECP (neto)' as serie, hogares_netos as unidades from cambios
order by anyo, serie
```

<p id="balance-por-ano" class="text-sm font-bold mt-4 mb-1">El número de hogares creció más que el parque en cada uno de los cuatro años</p>

<BarChart echartsOptions={ajusteGrafico()} data={aportes_anuales} x=anyo y=unidades series=serie
  type="grouped" sort=false xType="category" xFmt="0" xAxisTitle="Año de actividad" yFmt="num0" />

<EvidencePanel data={aportes_anuales} chart="reportaje-cambios-anuales"
  columns={["anyo", "serie", "unidades"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/ecp_hog_ccaa.json"]}
  definition="Cambios netos por año de actividad: parque entre diciembres y hogares entre los eneros que delimitan ese año."
  coverage="Solo hogares ECP. Cada extremo ausente mantiene el cambio nulo; no se cruza el empalme con ECH ni se confunden cambios netos y formaciones brutas." />

En 2024 el aumento neto de hogares fue menor que en 2021 y el del parque fue mayor. Aun así, el primero seguía duplicando al segundo. ¿Se observa también esa diferencia al mirar cada comunidad?

```sql cobertura_ccaa
with extremos as (
  select ccaa,
         max(viviendas_total) filter (where anyo = 2020) as parque_inicial,
         max(viviendas_total) filter (where anyo = 2024) as parque_final,
         max(hogares) filter (where anyo = 2021) as hogares_iniciales,
         max(hogares) filter (where anyo = 2025) as hogares_finales
  from housing.mart_ccaa_anual
  where anyo in (2020, 2021, 2024, 2025)
  group by ccaa
), cambios as (
  select ccaa, parque_final - parque_inicial as parque_neto,
         hogares_finales - hogares_iniciales as hogares_netos
  from extremos
  where parque_inicial > 0 and parque_final > 0
    and hogares_iniciales > 0 and hogares_finales > 0
)
select ccaa, parque_neto, hogares_netos,
       round(parque_neto / nullif(hogares_netos, 0), 2) as viv_por_hogar_neto
from cambios
where ccaa != 'Nacional' and hogares_netos > 0
order by viv_por_hogar_neto
```

<p id="ranking-hogares-ccaa" class="text-sm mt-4 mb-1">
  <strong class="block">Parque neto por aumento neto de hogares · actividad 2021–2024</strong>
  Línea discontinua (1,00): el parque y los hogares aumentan en la misma cantidad.
</p>

<BarChart data={cobertura_ccaa} x=ccaa y=viv_por_hogar_neto swapXY
  yFmt="num2"
  echartsOptions={ajusteGrafico({
    xAxis: { max: ({ max }) => Math.max(1, max), axisLabel: { formatter: formatoCociente.format } },
    yAxis: { axisLabel: { formatter: nombreCortoCcaa } }
  })}
  seriesOptions={{ markLine: {
    data: [{ xAxis: 1 }], silent: true, symbol: 'none', label: { show: false },
    lineStyle: { type: 'dashed', color: '#af6836', width: 2 }
  } }} />

<EvidencePanel data={cobertura_ccaa} chart="reportaje-parque-por-hogar"
  columns={["ccaa", "parque_neto", "hogares_netos", "viv_por_hogar_neto"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/ecp_hog_ccaa.json"]}
  definition="Cambio neto de parque dividido por cambio neto de hogares, usando límites de año correspondientes."
  coverage="Solo extremos completos y positivos, con crecimiento de hogares positivo. El CSV incluye los cambios que forman el cociente; no representa hogares sin casa." />

Solo se muestran comunidades con ambos extremos completos y positivos y crecimiento neto de hogares positivo; no se interpolan datos ausentes. Con estos límites de año, en cada comunidad el cociente queda por debajo de una vivienda neta por hogar neto. No es una cuota de hogares sin casa: combina dos cambios agregados, y el parque incluye unidades no principales. El [comparador territorial](/comparar/) permite revisar y descargar las series; la cifra no identifica el efecto de construir más.

```sql cierre
select h.anyo, s.anyo as anyo_parque, s.viviendas_total, h.hogares,
       s.viviendas_total * 1.0 / nullif(h.hogares, 0) as viv_por_hogar
from housing.mart_ccaa_anual h
left join housing.mart_ccaa_anual s
  on s.ccaa = h.ccaa and s.anyo = h.anyo - 1
where h.ccaa = 'Nacional' and h.anyo between 2021 and 2025
order by h.anyo
```

<p class="text-sm font-bold mt-4 mb-1">Parque al cierre del año anterior / hogares ECP al inicio del año</p>

<LineChart data={cierre} x=anyo xType="category" y=viv_por_hogar
  xFmt="0" xAxisTitle="Año de los hogares (1 de enero)" yFmt="num2" markers=true handleMissing="gap"
  echartsOptions={ajusteGrafico({ grid: { top: 26 }, yAxis: { axisLabel: { formatter: formatoCociente.format } } })}
  seriesOptions={{ label: {
    show: true, fontSize: 13,
    formatter: ({ dataIndex, value }) =>
      (dataIndex === 0 || dataIndex === $cierre.length - 1) && value[1] != null ? formatoCociente.format(value[1]) : ''
  } }} />

<EvidencePanel data={cierre} chart="reportaje-parque-hogares"
  columns={["anyo", "anyo_parque", "viviendas_total", "hogares", "viv_por_hogar"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/ecp_hog_ccaa.json"]}
  definition="Parque al cierre del año anterior dividido por hogares ECP al inicio del año indicado."
  coverage="El CSV conserva ambos años y ambos niveles. Todo el parque incluye vivienda no principal; la razón no mide vivienda utilizable por hogar." />

Desde 2021 bajó el número de viviendas por hogar. El cociente incluye todo el parque: no dice qué viviendas son habitables ni quién puede pagarlas. Cada punto compara el parque de diciembre con los hogares del enero siguiente, sin mezclar fuentes de hogares. En la <a href="/nacional/#stock-y-hogares" data-sveltekit-reload>serie histórica de viviendas por hogar</a>, el cambio de fuente impide leer 2020–2021 como una variación anual comparable.

**[¿Por qué hay distintas cifras de déficit?](/deficit/)** Compara las restas, sus fechas y la cobertura de viviendas terminadas.

<span id="lo-que-el-registro-fiscal-aclara-y-lo-que-no"></span>

## «A disposición del titular» no significa «en el mercado»

En el IRPF de 2024, más de una cuarta parte de la vivienda declarada por personas físicas quedó «a disposición del titular». Puede ser una segunda residencia o una vivienda vacía: esa categoría fiscal **no equivale a oferta disponible**.

```sql aeat_usos
with base as (
  select sum(n_total) as total,
         sum(n_habitual) as habitual,
         sum(n_arrendadas) as arrendadas,
         sum(n_disposicion) as disposicion
  from housing.aeat_viviendas_uso
  where anyo = 2024 and grano in ('provincia', 'ccaa_uniprovincial')
)
select 'Habitual' as uso, 100.0 * habitual / total as porcentaje from base
union all
select 'Arrendada en algún momento del año', 100.0 * arrendadas / total from base
union all
select 'A disposición del titular', 100.0 * disposicion / total from base
```

<p id="uso-fiscal" class="text-sm font-bold mt-4 mb-1">Uso declarado en el IRPF · Territorio fiscal común, 2024</p>

<DataTable data={aeat_usos} rows=3>
  <Column id=uso title="Uso declarado" wrap=true />
  <Column id=porcentaje title="% del total" fmt="num1" />
</DataTable>

<EvidencePanel data={aeat_usos} chart="reportaje-uso-fiscal" isTable={true}
  columns={["uso", "porcentaje"]}
  files={["data/raw/aeat_viviendas_uso_2024.html"]}
  definition="La unidad es una vivienda equivalente, ponderada por titularidad y días. Arrendada incluye alquileres de temporada o turísticos; a disposición no distingue segunda residencia de vivienda vacía."
  coverage="AEAT, IRPF 2024: solo personas físicas. Se suman provincias y comunidades uniprovinciales sin duplicar. No se incluyen País Vasco, Navarra, Ceuta ni Melilla." />

La [AEAT](https://sede.agenciatributaria.gob.es/Sede/estadisticas/estadisticas-impuesto/estadistica-viviendas-declaradas-irpf/metodologia/preguntas-frecuentes.html) mide usos, no cuánto cuesta vivir en esas viviendas. Para saber a quién le pesa más ese coste, hay que cambiar de unidad: de las viviendas declaradas a las personas, agrupadas según la renta de su hogar.

## ¿Quién soporta el coste?

En la encuesta de 2025, **más de una de cada cuatro personas del grupo de menor renta** vivía en un hogar con sobrecarga de vivienda. Eurostat llama así a los hogares cuyos costes de vivienda superan el 40% de su renta disponible, una vez descontadas las ayudas de ambos importes. El porcentaje del gráfico cuenta personas dentro de cada grupo: no es la parte de la renta que gastan.

```sql carga_por_renta
select group_code, group_label, survey_year, rate_pct, status
from access.overburden
where breakdown = 'income'
  and survey_year = (
    select max(survey_year) from access.overburden
    where breakdown = 'income' and rate_pct is not null
  )
order by group_code
```

<IncomeBurden data={carga_por_renta} />

<EvidencePanel data={carga_por_renta} chart="reportaje-sobrecarga"
  columns={["group_code", "group_label", "survey_year", "rate_pct", "status"]}
  files={["data/raw/eurostat_ilc_lvho07b_ES.json"]}
  definition="Personas en hogares con costes de vivienda por encima del umbral de sobrecarga, por grupo de ingresos."
  coverage="Último año publicado del desglose de ingresos; nulos y banderas se conservan. Nacional, por personas, no hogares ni tasas municipales. El total no es un quintil." />

La tasa se calcula por personas, no por hogares. Los grupos se forman con la renta disponible ajustada al tamaño y composición del hogar. La encuesta no mide la carga municipal ni la de quienes no pudieron formar un hogar. La descarga conserva las banderas de calidad: un dato ausente no es cero. [Qué costes se incluyen y cómo varía la carga por edad o tenencia](/acceso/).

## El parque creció. El acceso no se reparte por igual.

Durante los años de actividad 2021–2024, España ganó viviendas, pero ganó más hogares. En la encuesta de 2025, la sobrecarga era más frecuente entre las personas de menor renta. **Restar los dos aumentos no nos dice cuántas viviendas necesitan esas personas ni qué precio pueden pagar.**

<span id="qué-evidencia-cambiaría-esta-lectura"></span>

**La pregunta pendiente es local:** allí donde crece el número de hogares, ¿aumenta al mismo ritmo la oferta de viviendas habitables que pueden pagar? Si así fuera incluso donde la sobrecarga es alta, la explicación basada en la escasez perdería fuerza. Las series nacionales no resuelven esa comparación.

**[Busca tu municipio](/perfil/)** para ver qué datos de parque, alquiler e ingresos existen allí y de qué año son. Para contrastar la evolución entre comunidades, [compara dos territorios](/comparar/).

<p id="cómo-leer-esta-investigación" class="text-sm">Estas comparaciones describen cambios; no identifican efectos causales. <a href="https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/sources.md">Fuentes y cobertura</a> · <a href="https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/methods.md">Métodos y límites de las series</a>.</p>

<SnapshotFooter coverage="series nacionales y autonómicas; cada cifra conserva su año y su fuente" doc="docs/sources.md" />
