---
title: Vivienda en Europa
---

<script>
  import { onMount as onEuropeMount } from 'svelte';
  import { ajusteGrafico } from '../../components/chartOptions.js';

  onEuropeMount(() => {
    const id = 'cuántas-viviendas-se-autorizan-mientras-cambia-el-número-de-hogares';
    if (location.hash !== '#' + encodeURIComponent(id)) return;
    const heading = document.getElementById(id);
    if (!heading) return;

    // Charts and tables above Construir grow after the browser follows the fragment.
    const observer = new ResizeObserver(() => {
      const { top, bottom } = heading.getBoundingClientRect();
      if (top < 0 || bottom > window.innerHeight) heading.scrollIntoView({ behavior: 'instant' });
    });
    const listeners = new AbortController();
    const stop = () => {
      observer.disconnect();
      listeners.abort();
    };
    for (const event of ['pointerdown', 'wheel', 'keydown', 'hashchange']) {
      window.addEventListener(event, stop, { passive: true, signal: listeners.signal });
    }
    observer.observe(heading.parentElement);
    return stop;
  });
</script>

# Vivienda en Europa: ¿en qué se distingue España?

En unos países suben más los precios de compra; en otros, más personas viven con
costes de vivienda excesivos. Son preguntas distintas. Compara los países de la
UE con las mismas definiciones de Eurostat y vuelve al <a href="/nacional/#el-precio-cae-el-stock-por-habitante-no" data-sveltekit-reload>detalle de España</a>
para ver qué oculta la media nacional.

<nav aria-label="Temas de vivienda en Europa">
  <p>
    <a href="#precios-reales">Comprar</a> ·
    <a href="#alquileres-pagados">Alquilar</a> ·
    <a href="#cuántas-viviendas-se-autorizan-mientras-cambia-el-número-de-hogares">Construir</a> ·
    <a href="#espana-en-el-tiempo">Evolución de España</a> ·
    <a href="#viviendas-terminadas">Viviendas terminadas</a>
  </p>
</nav>

<h2 id="comparacion-por-ano">Comparación por año</h2>

Elige un año para actualizar los indicadores de compra, alquiler y construcción.
Puedes elegir un país para el resumen, su historial y el
[desglose de sobrecarga por tenencia](#componentes-sobrecarga). Las demás
comparaciones no cambian de país. La [evolución de España](#espana-en-el-tiempo) y el
[piloto de viviendas terminadas](#viviendas-terminadas) muestran sus series completas.

```sql anyos_europa
select distinct anyo, 'Año ' || cast(cast(anyo as integer) as varchar) as etiqueta
from europe.pais_anyo order by anyo desc
```

<Dropdown data={anyos_europa} name=referencia_ue value=anyo label=etiqueta
  title="Año de comparación" order="anyo desc" defaultValue={2025} />

<!-- Only a numeric year from the source-backed Dropdown enters these queries. -->
```sql corte_ue
select * from europe.pais_anyo
where anyo = cast('${inputs.referencia_ue.value}' as integer)
order by pais
```

<h3 id="espana-resumen-anual">Un país frente al resto de la UE</h3>

```sql paises_foco_ue
select distinct geo, pais from europe.pais_anyo order by pais
```

<Dropdown data={paises_foco_ue} name=pais_foco_ue value=geo label=pais
  title="País del resumen" order="pais asc" defaultValue="ES" />

```sql foco_ue
select geo, pais, anyo from ${corte_ue} where geo = '${inputs.pais_foco_ue.value}'
```

```sql indicadores_foco_ue
select f.geo, f.pais, f.anyo, indicador.orden, indicador.serie,
       max(indicador.valor) filter (where c.geo = f.geo) as dato_pais,
       median(indicador.valor) filter (where c.geo <> f.geo) as mediana_otros,
       count(indicador.valor) filter (where c.geo <> f.geo) as n_otros
from ${foco_ue} f cross join ${corte_ue} c
cross join lateral (values
    (1, 'Cambio del cociente precio/renta desde 2015 (%)', c.precio_sobre_renta_desde_base_pct),
    (2, 'Sobrecarga en alquiler de mercado (%)', c.sobrecarga_alquiler_mercado_pct),
    (3, 'Viviendas autorizadas por mil habitantes', c.autorizadas_por_mil)
) as indicador(orden, serie, valor)
group by f.geo, f.pais, f.anyo, indicador.orden, indicador.serie
order by indicador.orden
```

<p id="pais-foco-resumen" aria-live="polite">
<strong>País seleccionado: <Value data={foco_ue} column=pais/>.</strong>
Año: <Value data={foco_ue} column=anyo fmt="0"/>.
</p>

Cada mediana excluye al país seleccionado y da el mismo peso a cada uno de los
otros países con dato. La cobertura puede variar entre indicadores. Un guion
indica que falta un dato comparable; no equivale a cero.

<div id="pais-indicadores-anuales">
<DataTable data={indicadores_foco_ue} rows=3>
  <Column id=serie title="Indicador" />
  <Column id=dato_pais title="País seleccionado" fmt="num1" />
  <Column id=mediana_otros title="Mediana del resto" fmt="num1" />
  <Column id=n_otros title="Países en la mediana" fmt="0" />
</DataTable>
</div>

<EvidencePanel data={indicadores_foco_ue} chart="europa-resumen-pais" isTable={true}
  columns={["geo", "pais", "anyo", "serie", "dato_pais", "mediana_otros", "n_otros"]}
  files={["data/raw/europe/prc_hpi_a.json", "data/raw/europe/nasa_10_nf_tr.json", "data/raw/europe/nama_10_pe.json", "data/raw/europe/ilc_lvho07c.json", "data/raw/europe/sts_cobp_a.json", "data/raw/europe/demo_pjan.json"]}
  definition="Resumen del país y año seleccionados con una mediana sin ponderar de los demás países de la UE para cada indicador."
  coverage="Se muestran las tres filas aunque falte el dato del país. La mediana y el recuento solo usan observaciones disponibles; las definiciones completas están en las secciones enlazadas." />

[Ver precio frente a renta](#precio-y-renta) · [Ver sobrecarga](#dónde-pesa-más-el-coste-de-la-vivienda) · [Ver autorizaciones](#cuántas-viviendas-se-autorizan-mientras-cambia-el-número-de-hogares)

<details id="historial-pais-ue">
<summary>Ver la evolución del país seleccionado</summary>

Este historial muestra todos los años del país seleccionado, con independencia
del año elegido arriba. Las tasas de sobrecarga y autorizaciones son datos de
cada año: si hay una ruptura de serie, no compares directamente el año marcado
con el anterior. El cambio acumulado de precio/renta no se calcula si la
comparación con el año base cruza una ruptura.

```sql historial_pais_ue
select geo, pais, anyo, precio_sobre_renta_desde_base_pct,
       sobrecarga_alquiler_mercado_pct, autorizadas_por_mil,
       nullif(concat_ws(' · ',
           case when contains(coalesce(ipv_eurostat_flag, ''), 'b')
                  or contains(coalesce(renta_hogares_millones_moneda_flag, ''), 'b')
                  or contains(coalesce(poblacion_media_miles_flag, ''), 'b') then 'Precio/renta' end,
           case when contains(coalesce(sobrecarga_alquiler_mercado_pct_flag, ''), 'b') then 'Sobrecarga' end,
           case when contains(coalesce(viviendas_autorizadas_miles_flag, ''), 'b')
                  or contains(coalesce(poblacion_enero_flag, ''), 'b') then 'Autorizaciones' end
       ), '') as rupturas_anyo,
       ipv_eurostat_flag, renta_hogares_millones_moneda_flag, poblacion_media_miles_flag,
       ipv_rupturas_desde_base, renta_hogares_rupturas_desde_base, poblacion_media_rupturas_desde_base,
       sobrecarga_alquiler_mercado_pct_flag, viviendas_autorizadas_miles_flag, poblacion_enero_flag
from europe.pais_anyo where geo = '${inputs.pais_foco_ue.value}' order by anyo
```

<DataTable data={historial_pais_ue} rows=12>
  <Column id=anyo title="Año" fmt="0" />
  <Column id=precio_sobre_renta_desde_base_pct title="Precio/renta desde 2015 (%)" fmt="num1" />
  <Column id=sobrecarga_alquiler_mercado_pct title="Sobrecarga en alquiler de mercado (%)" fmt="num1" />
  <Column id=autorizadas_por_mil title="Autorizaciones por mil" fmt="num1" />
  <Column id=rupturas_anyo title="Rupturas señaladas" />
</DataTable>

<EvidencePanel data={historial_pais_ue} chart="europa-historial-pais" isTable={true}
  columns={["geo", "pais", "anyo", "precio_sobre_renta_desde_base_pct", "sobrecarga_alquiler_mercado_pct", "autorizadas_por_mil", "rupturas_anyo", "ipv_eurostat_flag", "renta_hogares_millones_moneda_flag", "poblacion_media_miles_flag", "ipv_rupturas_desde_base", "renta_hogares_rupturas_desde_base", "poblacion_media_rupturas_desde_base", "sobrecarga_alquiler_mercado_pct_flag", "viviendas_autorizadas_miles_flag", "poblacion_enero_flag"]}
  files={["data/raw/europe/prc_hpi_a.json", "data/raw/europe/nasa_10_nf_tr.json", "data/raw/europe/nama_10_pe.json", "data/raw/europe/ilc_lvho07c.json", "data/raw/europe/sts_cobp_a.json", "data/raw/europe/demo_pjan.json"]}
  definition="Historial de los tres indicadores del resumen para el país seleccionado, con sus marcas de origen. No incluye la mediana anual de países, que puede cambiar de composición."
  coverage="No se imputan observaciones ausentes. Las rupturas se indican en el año marcado; para el cambio acumulado de precio/renta, la descarga también conserva las rupturas desde el año base." />

</details>

<h3 id="precios-reales">¿Dónde ha subido más el precio de compra, descontando la inflación?</h3>

El índice mide **cambios de precios de transacción**, no euros por metro cuadrado
ni cuántos salarios hacen falta para comprar. Cada país se compara con su propio
nivel de 2015. Para obtener la variación real, expresamos ambos índices con
2015 como base y dividimos el de precios de compra por el índice armonizado de
precios de consumo (IPCA) del mismo país. Así medimos cuánto se encareció la
vivienda en relación con la cesta de consumo,
no con los salarios ni con el coste de financiar la compra. Para otra referencia,
consulta [los precios frente a la renta de los hogares](#precio-y-renta).

Si faltan los datos necesarios o hay una ruptura después del año base, no se
calcula la variación afectada. Grecia tiene IPCA, pero no tiene observaciones en
esta serie de precios de compra de Eurostat.

```sql precios_ue
select geo, pais, anyo, precio_desde_base_pct, precio_real_desde_base_pct, inflacion_desde_base_pct,
       ipv_eurostat, ipv_eurostat_flag, ipv_base, ipv_base_flag, ipv_rupturas_desde_base,
       ipca_eurostat, ipca_eurostat_flag, ipca_base, ipca_base_flag, ipca_rupturas_desde_base
from ${corte_ue} order by precio_real_desde_base_pct desc nulls last, precio_desde_base_pct desc nulls last, pais
```

```sql referencia_precios_reales
select max(precio_desde_base_pct) filter (where geo = 'ES') as espana_nominal_pct,
       max(precio_real_desde_base_pct) filter (where geo = 'ES') as espana_real_pct,
       median(precio_real_desde_base_pct) filter (where geo <> 'ES') as mediana_real_pct,
       count(precio_real_desde_base_pct) filter (where geo <> 'ES') as n_pares
from ${precios_ue}
```

<p id="referencia-precios-reales">
<strong>España, desde 2015 hasta el año seleccionado:</strong>
<Value data={referencia_precios_reales} column=espana_nominal_pct fmt="num1"/> % nominal y
<Value data={referencia_precios_reales} column=espana_real_pct fmt="num1"/> % real.
<strong>Mediana real de los otros países con dato comparable:</strong>
<Value data={referencia_precios_reales} column=mediana_real_pct fmt="num1"/> %
(<Value data={referencia_precios_reales} column=n_pares fmt="0"/> países sin ponderar).
</p>

<BarChart echartsOptions={ajusteGrafico()} data={precios_ue} x=pais
  y={['precio_desde_base_pct', 'precio_real_desde_base_pct']}
  seriesLabels={['Nominal', 'Descontando la inflación']}
  type="grouped" sort=false swapXY=true height=620 yFmt="num1" title="Precios de compra: variación desde 2015 (%)" />

<EvidencePanel data={precios_ue} chart="europa-precios"
  columns={["geo", "pais", "anyo", "precio_desde_base_pct", "precio_real_desde_base_pct", "inflacion_desde_base_pct", "ipv_eurostat", "ipv_eurostat_flag", "ipv_base", "ipv_base_flag", "ipv_rupturas_desde_base", "ipca_eurostat", "ipca_eurostat_flag", "ipca_base", "ipca_base_flag", "ipca_rupturas_desde_base"]}
  files={["data/raw/europe/prc_hpi_a.json", "data/raw/europe/prc_hicp_ainr.json"]}
  definition="Variación nominal de los precios de transacción y variación real con el IPCA nacional de todos los artículos. Para la variación real se dividen los dos cocientes de índices (año seleccionado respecto al año base), no se restan las tasas."
  coverage="Eurostat, vivienda nueva y usada. Sin sustitutos ni imputación; se omiten cambios que cruzan rupturas. No mide asequibilidad ni niveles de precios entre países." />

<details>
<summary>Ver los cambios de precio e inflación por país</summary>

<DataTable data={precios_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=precio_desde_base_pct title="Precio nominal (%)" fmt="num1" />
  <Column id=inflacion_desde_base_pct title="Inflación (%)" fmt="num1" />
  <Column id=precio_real_desde_base_pct title="Precio real (%)" fmt="num1" />
</DataTable>

</details>

<h3 id="precio-y-renta">¿Han subido los precios de compra más que la renta de los hogares?</h3>

Comparamos el índice de precios de compra con la **renta disponible bruta de los
hogares por habitante**. Es un promedio nacional: dividimos la renta agregada de
los hogares entre la población media del año. Ambos indicadores se comparan
con su valor de 2015 y se expresan en términos nominales del mismo país.
Un cociente al alza significa que los precios crecen más que esa renta. No
mide cuántos años de sueldo cuesta una casa, ni el acceso a una hipoteca o
la renta de quienes buscan comprar por primera vez. Para comparar los mismos
países en todos los años, consulta [la evolución del cociente](#trayectoria-precio-renta).
El [escenario hipotecario](#escenario-hipotecario) añade el efecto del tipo de interés.

```sql precios_renta_ue
select geo, pais, anyo, precio_desde_base_pct, renta_por_persona_desde_base_pct, precio_sobre_renta_desde_base_pct,
       ipv_eurostat, ipv_eurostat_flag, ipv_base, ipv_base_flag, ipv_rupturas_desde_base,
       renta_hogares_millones_moneda, renta_hogares_millones_moneda_flag,
       renta_hogares_base, renta_hogares_base_flag, renta_hogares_rupturas_desde_base,
       poblacion_media_miles, poblacion_media_miles_flag, poblacion_media_base,
       poblacion_media_base_flag, poblacion_media_rupturas_desde_base
from ${corte_ue} order by precio_sobre_renta_desde_base_pct desc nulls last, pais
```

```sql referencia_precios_renta
select max(renta_por_persona_desde_base_pct) filter (where geo = 'ES') as renta_espana_pct,
       max(precio_sobre_renta_desde_base_pct) filter (where geo = 'ES') as cociente_espana_pct,
       median(precio_sobre_renta_desde_base_pct) filter (where geo <> 'ES') as mediana_pct,
       count(precio_sobre_renta_desde_base_pct) filter (where geo <> 'ES') as n_pares
from ${precios_renta_ue}
```

<p id="referencia-precios-renta">
<strong>España, desde 2015 hasta el año seleccionado:</strong>
la renta por habitante varió un <Value data={referencia_precios_renta} column=renta_espana_pct fmt="num1"/> %;
el cociente entre precios y renta varió un <Value data={referencia_precios_renta} column=cociente_espana_pct fmt="num1"/> %.
La mediana de esa variación entre los demás países de la UE con datos comparables fue del
<Value data={referencia_precios_renta} column=mediana_pct fmt="num1"/> %
(<Value data={referencia_precios_renta} column=n_pares fmt="0"/> países con el mismo peso).
</p>

<DataTable data={precios_renta_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=precio_desde_base_pct title="Precio de compra (%)" fmt="num1" />
  <Column id=renta_por_persona_desde_base_pct title="Renta por habitante (%)" fmt="num1" />
  <Column id=precio_sobre_renta_desde_base_pct title="Variación precio/renta (%)" fmt="num1" />
</DataTable>

<EvidencePanel data={precios_renta_ue} chart="europa-precios-renta" isTable={true}
  columns={["geo", "pais", "anyo", "precio_desde_base_pct", "renta_por_persona_desde_base_pct", "precio_sobre_renta_desde_base_pct", "ipv_eurostat", "ipv_eurostat_flag", "ipv_base", "ipv_base_flag", "ipv_rupturas_desde_base", "renta_hogares_millones_moneda", "renta_hogares_millones_moneda_flag", "renta_hogares_base", "renta_hogares_base_flag", "renta_hogares_rupturas_desde_base", "poblacion_media_miles", "poblacion_media_miles_flag", "poblacion_media_base", "poblacion_media_base_flag", "poblacion_media_rupturas_desde_base"]}
  files={["data/raw/europe/prc_hpi_a.json", "data/raw/europe/nasa_10_nf_tr.json", "data/raw/europe/nama_10_pe.json"]}
  definition="Variación del cociente entre el índice de precios de compra y la renta disponible bruta de los hogares por habitante. Se dividen los factores de crecimiento del precio y la renta respecto a 2015; no se restan sus tasas."
  coverage="El cociente queda en blanco cuando falta un extremo o se cruza una ruptura en precios, renta agregada o población media. No mide niveles comparables de asequibilidad entre países." />

<h3 id="escenario-hipotecario">¿Qué cambia al incluir el tipo de interés?</h3>

Simulamos una **hipoteca nueva** con pagos mensuales y tipo constante
hasta el vencimiento. En cada año se financia la misma proporción del precio
indicativo de compra. Como la proporción no cambia, no hace falta fijar una
entrada en euros para comparar la evolución. El cálculo combina el índice de
precios, la renta por habitante y el tipo medio del año. Comparamos la cuota
simulada respecto a la renta con el valor del mismo país en 2015.

Usamos la media simple de los doce tipos mensuales del BCE para operaciones
nuevas de crédito para vivienda en los países que ya usaban el euro en 2015.
La estadística incluye renegociaciones y mezcla distintos plazos y periodos de
fijación. No es una oferta bancaria. El escenario excluye comisiones, seguros e
impuestos y no mide las cuotas que pagan los titulares de hipotecas vigentes.

```sql hipotecas_ue
select geo, pais, anyo, plazo_hipoteca_anyos, tipo_hipoteca_pct, meses_tipo_hipoteca, tipo_hipoteca_base_pct,
       meses_tipo_hipoteca_base, precio_sobre_renta_desde_base_pct, cuota_sobre_renta_desde_base_pct
from ${corte_ue} where meses_tipo_hipoteca is not null
order by cuota_sobre_renta_desde_base_pct desc nulls last, pais
```

```sql referencia_hipotecas_ue
select max(plazo_hipoteca_anyos) as plazo_anyos,
       max(precio_sobre_renta_desde_base_pct) filter (where geo = 'ES') as espana_sin_tipos_pct,
       max(cuota_sobre_renta_desde_base_pct) filter (where geo = 'ES') as espana_con_tipos_pct,
       median(cuota_sobre_renta_desde_base_pct) filter (where geo <> 'ES') as mediana_pct,
       count(cuota_sobre_renta_desde_base_pct) filter (where geo <> 'ES') as n_pares
from ${hipotecas_ue}
```

<p id="referencia-hipotecaria">
Plazo simulado: <Value data={referencia_hipotecas_ue} column=plazo_anyos fmt="0"/> años.
<strong>España, desde 2015 hasta el año seleccionado:</strong>
con tipos constantes en el nivel de 2015, el cociente cuota/renta habría cambiado un
<Value data={referencia_hipotecas_ue} column=espana_sin_tipos_pct fmt="num1"/> %.
Con los tipos de cada año, el cambio simulado es del
<Value data={referencia_hipotecas_ue} column=espana_con_tipos_pct fmt="num1"/> %.
La mediana del escenario con tipos de cada año es del
<Value data={referencia_hipotecas_ue} column=mediana_pct fmt="num1"/> % entre los otros
<Value data={referencia_hipotecas_ue} column=n_pares fmt="0"/> países comparables de la zona euro.
</p>

<DataTable data={hipotecas_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=tipo_hipoteca_pct title="Tipo medio del año (%)" fmt="num2" />
  <Column id=precio_sobre_renta_desde_base_pct title="Cambio con tipo de 2015 (%)" fmt="num1" />
  <Column id=cuota_sobre_renta_desde_base_pct title="Cambio con tipos de cada año (%)" fmt="num1" />
</DataTable>

<EvidencePanel data={hipotecas_ue} chart="europa-escenario-hipotecario" isTable={true}
  columns={["geo", "pais", "anyo", "plazo_hipoteca_anyos", "tipo_hipoteca_pct", "meses_tipo_hipoteca", "tipo_hipoteca_base_pct", "meses_tipo_hipoteca_base", "precio_sobre_renta_desde_base_pct", "cuota_sobre_renta_desde_base_pct"]}
  files={["data/raw/europe/ecb_mir_mortgages.csv", "data/raw/europe/prc_hpi_a.json", "data/raw/europe/nasa_10_nf_tr.json", "data/raw/europe/nama_10_pe.json"]}
  definition="Escenario a plazo fijo: multiplicar el factor de crecimiento de precio/renta por el cociente entre los factores de amortización mensual del año y del periodo base. No es un nivel de carga hipotecaria."
  coverage="Países de la zona euro en 2015. El cálculo requiere doce tipos mensuales en cada extremo y un cociente precio/renta comparable. Se excluye a España de la mediana sin ponderar." />

<details id="sensibilidad-plazo-hipotecario">
<summary>¿Cambia la comparación si la hipoteca dura más o menos años?</summary>

Para España, repetimos el cálculo con un plazo corto, el escenario principal y
un plazo largo. Comparamos dos años concretos, **2023 y 2025**, con la misma
base de 2015 para cada plazo. No interviene el selector de año. Cambia solo el
plazo: se usan los mismos tipos de interés, precios y rentas. Son escenarios,
no un intervalo estadístico ni una comparación del coste total del préstamo.

```sql sensibilidad_plazo_hipotecario
with escenarios as (
    select anyo, plazo_anyos, cambio_pct
    from europe.pais_anyo
    cross join lateral (values
        (15, cuota_sobre_renta_15a_pct),
        (plazo_hipoteca_anyos, cuota_sobre_renta_desde_base_pct),
        (35, cuota_sobre_renta_35a_pct)
    ) as s(plazo_anyos, cambio_pct)
    where geo = 'ES' and anyo in (2023, 2025)
)
select plazo_anyos, cast(cast(plazo_anyos as integer) as varchar) || ' años' as serie,
       max(cambio_pct) filter (where anyo = 2023) as cambio_2023_pct,
       max(cambio_pct) filter (where anyo = 2025) as cambio_2025_pct,
       max(cambio_pct) filter (where anyo = 2025) -
           max(cambio_pct) filter (where anyo = 2023) as diferencia_pp
from escenarios group by plazo_anyos order by plazo_anyos
```

<DataTable data={sensibilidad_plazo_hipotecario} rows=3>
  <Column id=serie title="Plazo del préstamo" />
  <Column id=cambio_2023_pct title="2023 · Cambio desde 2015 (%)" fmt="num1" />
  <Column id=cambio_2025_pct title="2025 · Cambio desde 2015 (%)" fmt="num1" />
  <Column id=diferencia_pp title="2025 menos 2023 (p.p.)" fmt="num1" />
</DataTable>

<EvidencePanel data={sensibilidad_plazo_hipotecario} chart="europa-plazo-hipotecario" isTable={true}
  columns={["plazo_anyos", "serie", "cambio_2023_pct", "cambio_2025_pct", "diferencia_pp"]}
  files={["data/raw/europe/ecb_mir_mortgages.csv", "data/raw/europe/prc_hpi_a.json", "data/raw/europe/nasa_10_nf_tr.json", "data/raw/europe/nama_10_pe.json"]}
  definition="Cambio acumulado de la cuota simulada respecto a la renta de España. Cada plazo usa la misma duración en ambos años y en el año base."
  coverage="Solo España. El signo de la diferencia entre los dos años describe el escenario, no demuestra un cambio en los pagos observados." />

</details>

<h3 id="alquileres-pagados">¿Cuánto han cambiado los alquileres que se pagan?</h3>

Este índice sigue los alquileres pagados por la **vivienda principal**. Incluye
contratos vigentes y nuevos: no aísla el precio al que se firma un contrato ni
lo que piden los anuncios. Tampoco mide la parte de la renta familiar que se
destina a vivienda. Para los contratos registrados en España, consulta el
[análisis de alquiler](/alquiler/).

```sql alquileres_pagados_ue
select geo, pais, anyo, alquiler_desde_base_pct, alquiler_real_desde_base_pct, inflacion_desde_base_pct,
       ipca_alquiler, ipca_alquiler_flag, alquiler_ipca_base, alquiler_ipca_base_flag,
       alquiler_ipca_rupturas_desde_base, ipca_eurostat, ipca_eurostat_flag,
       ipca_base, ipca_base_flag, ipca_rupturas_desde_base
from ${corte_ue} order by alquiler_desde_base_pct desc nulls last, pais
```

```sql referencia_alquileres_pagados
select max(alquiler_desde_base_pct) filter (where geo = 'ES') as espana_nominal_pct,
       max(alquiler_real_desde_base_pct) filter (where geo = 'ES') as espana_real_pct,
       median(alquiler_desde_base_pct) filter (where geo <> 'ES') as mediana_nominal_pct,
       median(alquiler_real_desde_base_pct) filter (where geo <> 'ES') as mediana_real_pct,
       count(alquiler_desde_base_pct) filter (where geo <> 'ES') as n_nominal,
       count(alquiler_real_desde_base_pct) filter (where geo <> 'ES') as n_real
from ${alquileres_pagados_ue}
```

<p id="referencia-alquileres-pagados">
<strong>España, desde 2015 hasta el año seleccionado:</strong>
<Value data={referencia_alquileres_pagados} column=espana_nominal_pct fmt="num1"/> % nominal y
<Value data={referencia_alquileres_pagados} column=espana_real_pct fmt="num1"/> % al descontar la inflación.
Las medianas de los demás países de la UE son
<Value data={referencia_alquileres_pagados} column=mediana_nominal_pct fmt="num1"/> % nominal
(<Value data={referencia_alquileres_pagados} column=n_nominal fmt="0"/> países) y
<Value data={referencia_alquileres_pagados} column=mediana_real_pct fmt="num1"/> % real
(<Value data={referencia_alquileres_pagados} column=n_real fmt="0"/> países).
</p>

Un cambio real negativo indica que el índice de alquiler creció menos que los
precios de consumo; no implica que hayan bajado los importes en euros.
Cada país con dato cuenta por igual en su mediana.

<DataTable data={alquileres_pagados_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=alquiler_desde_base_pct title="Alquiler nominal (%)" fmt="num1" />
  <Column id=inflacion_desde_base_pct title="Inflación (%)" fmt="num1" />
  <Column id=alquiler_real_desde_base_pct title="Alquiler real (%)" fmt="num1" />
</DataTable>

<EvidencePanel data={alquileres_pagados_ue} chart="europa-alquileres-pagados" isTable={true}
  columns={["geo", "pais", "anyo", "alquiler_desde_base_pct", "alquiler_real_desde_base_pct", "inflacion_desde_base_pct", "ipca_alquiler", "ipca_alquiler_flag", "alquiler_ipca_base", "alquiler_ipca_base_flag", "alquiler_ipca_rupturas_desde_base", "ipca_eurostat", "ipca_eurostat_flag", "ipca_base", "ipca_base_flag", "ipca_rupturas_desde_base"]}
  files={["data/raw/europe/prc_hicp_ainr_cp0411.json", "data/raw/europe/prc_hicp_ainr.json"]}
  definition="Variación desde 2015 del IPCA anual de alquileres efectivamente pagados por la vivienda principal. En términos reales se divide el cociente del índice de alquiler por el cociente del IPCA general del mismo país."
  coverage="Contratos nuevos y vigentes cubiertos por el índice, no solo alquiler a precio de mercado. Sin imputación para datos ausentes; se omiten cambios que cruzan rupturas." />

<h3 id="regimen-tenencia">¿Cómo se reparte la población entre propiedad y alquiler?</h3>

La encuesta cuenta **personas**, no hogares ni viviendas. Distingue a quienes
viven en una vivienda en propiedad, en alquiler a precio de mercado y en
alquiler a precio reducido o sin pagar renta. Esa última categoría no mide
solo el alquiler social. El reparto ayuda a interpretar [la exposición a la
sobrecarga en alquiler de mercado](#exposicion-ue): la tasa entre inquilinos y
el peso de ese régimen en la población son dos cosas distintas.

```sql tenencia_ue
select geo, pais, anyo, poblacion_propiedad_pct, poblacion_propiedad_pct_flag,
       poblacion_alquiler_mercado_pct, poblacion_alquiler_mercado_pct_flag,
       poblacion_alquiler_reducido_pct, poblacion_alquiler_reducido_pct_flag
from ${corte_ue} order by poblacion_propiedad_pct desc nulls last, pais
```

```sql referencia_tenencia_ue
with elegibles as (
    select *, geo <> 'ES' and poblacion_propiedad_pct is not null
        and poblacion_alquiler_mercado_pct is not null
        and poblacion_alquiler_reducido_pct is not null as referencia
    from ${tenencia_ue}
)
select max(poblacion_propiedad_pct) filter (where geo = 'ES') as propiedad_espana_pct,
       max(poblacion_alquiler_mercado_pct) filter (where geo = 'ES') as mercado_espana_pct,
       max(poblacion_alquiler_reducido_pct) filter (where geo = 'ES') as reducido_espana_pct,
       median(poblacion_alquiler_mercado_pct) filter (where referencia) as mediana_mercado_pct,
       count(*) filter (where referencia) as n_pares
from elegibles
```

<p id="referencia-tenencia-ue">
<strong>España en el año seleccionado:</strong>
<Value data={referencia_tenencia_ue} column=propiedad_espana_pct fmt="num1"/> % en propiedad,
<Value data={referencia_tenencia_ue} column=mercado_espana_pct fmt="num1"/> % en alquiler de mercado y
<Value data={referencia_tenencia_ue} column=reducido_espana_pct fmt="num1"/> % en alquiler reducido o gratuito.
La mediana de la cuota en alquiler de mercado fue del
<Value data={referencia_tenencia_ue} column=mediana_mercado_pct fmt="num2"/> % entre los otros
<Value data={referencia_tenencia_ue} column=n_pares fmt="0"/> países con las tres cuotas disponibles.
</p>

<DataTable data={tenencia_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=poblacion_propiedad_pct title="En propiedad (%)" fmt="num1" />
  <Column id=poblacion_alquiler_mercado_pct title="Alquiler de mercado (%)" fmt="num1" />
  <Column id=poblacion_alquiler_reducido_pct title="Alquiler reducido o gratuito (%)" fmt="num1" />
</DataTable>

<EvidencePanel data={tenencia_ue} chart="europa-tenencia" isTable={true}
  columns={["geo", "pais", "anyo", "poblacion_propiedad_pct", "poblacion_propiedad_pct_flag", "poblacion_alquiler_mercado_pct", "poblacion_alquiler_mercado_pct_flag", "poblacion_alquiler_reducido_pct", "poblacion_alquiler_reducido_pct_flag"]}
  files={["data/raw/europe/ilc_lvho02.json"]}
  definition="Porcentaje de personas que vive en cada régimen de tenencia. Las tres categorías son excluyentes; el redondeo puede afectar a su suma."
  coverage="EU-SILC, un solo año. No se imputan celdas ausentes, se conservan las marcas y la mediana da el mismo peso a cada país comparable, sin España." />

### ¿Dónde pesa más el coste de la vivienda?

La sobrecarga cuenta a **personas** que viven en hogares cuyos costes de vivienda
superan el 40 % de la renta disponible del hogar (costes y renta netos de ayudas
a la vivienda). La barra de alquiler de mercado se refiere solo a personas que
viven en ese régimen; la total incluye a toda la población cubierta por EU-SILC.
No es la cuota media de renta ni mide el coste de un contrato nuevo. Para ver
qué parte de toda la población representa, consulta la
[comparación de exposición](#exposicion-ue). También puedes ver [cómo se reparte
la sobrecarga por renta](#sobrecarga-quintiles) o [cuántas personas viven con
espacio insuficiente](#hacinamiento).

```sql sobrecarga_ue
select geo, pais, anyo, sobrecarga_total_pct, sobrecarga_total_pct_flag,
       sobrecarga_alquiler_mercado_pct, sobrecarga_alquiler_mercado_pct_flag
from ${corte_ue} order by sobrecarga_alquiler_mercado_pct desc nulls last, pais
```

<BarChart echartsOptions={ajusteGrafico()} data={sobrecarga_ue} x=pais
  y={['sobrecarga_total_pct', 'sobrecarga_alquiler_mercado_pct']}
  seriesLabels={['Total', 'Alquiler de mercado']}
  type="grouped" sort=false swapXY=true height=620 yFmt="num1" title="Personas con sobrecarga de costes de vivienda (%)" />

<EvidencePanel data={sobrecarga_ue} chart="europa-sobrecarga"
  columns={["geo", "pais", "anyo", "sobrecarga_total_pct", "sobrecarga_total_pct_flag", "sobrecarga_alquiler_mercado_pct", "sobrecarga_alquiler_mercado_pct_flag"]}
  files={["data/raw/europe/ilc_lvho07c.json"]}
  definition="Porcentaje de personas con sobrecarga de vivienda (EU-SILC), en el total y en el alquiler a precio de mercado."
  coverage="El denominador del segundo porcentaje son las personas en alquiler de mercado, no todos los habitantes. No mide contratos nuevos ni precios de oferta." />

<h3 id="sobrecarga-quintiles">¿En qué grupos de renta se concentra la sobrecarga?</h3>

Los quintiles ordenan a las personas por **renta disponible equivalente**, que
ajusta por el tamaño y la composición del hogar. Cada grupo representa una
quinta parte de la población de su país: no se compara a personas con los
mismos ingresos en euros. La tasa de cada fila incluye todos los regímenes de
vivienda; no es una tasa exclusiva de quienes alquilan.

```sql quintiles_ue
select geo, pais, anyo,
       sobrecarga_q1_pct, sobrecarga_q1_pct_flag, sobrecarga_q2_pct, sobrecarga_q2_pct_flag,
       sobrecarga_q3_pct, sobrecarga_q3_pct_flag, sobrecarga_q4_pct, sobrecarga_q4_pct_flag,
       sobrecarga_q5_pct, sobrecarga_q5_pct_flag,
       case when geo = 'ES' then 'España'
            when sobrecarga_q1_pct is not null and sobrecarga_q2_pct is not null
             and sobrecarga_q3_pct is not null and sobrecarga_q4_pct is not null
             and sobrecarga_q5_pct is not null then 'Referencia'
            else 'Incompleto' end as grupo
from ${corte_ue} order by pais
```

```sql perfil_quintiles_ue
select orden, quintil,
       max(tasa) filter (where grupo = 'España') as espana_pct,
       median(tasa) filter (where grupo = 'Referencia') as mediana_pct,
       count(*) filter (where grupo = 'Referencia') as n_pares
from ${quintiles_ue}
cross join lateral (values
    (1, 'Menor renta', sobrecarga_q1_pct),
    (2, 'Segundo quintil', sobrecarga_q2_pct),
    (3, 'Quintil central', sobrecarga_q3_pct),
    (4, 'Cuarto quintil', sobrecarga_q4_pct),
    (5, 'Mayor renta', sobrecarga_q5_pct)
) as q(orden, quintil, tasa)
group by orden, quintil order by orden
```

```sql menor_renta_ue
select * from ${perfil_quintiles_ue} where orden = 1
```

<p id="resumen-sobrecarga-quintiles">
En el grupo de menor renta, la sobrecarga en España es del
<Value data={menor_renta_ue} column=espana_pct fmt="num1"/> %, frente a una mediana del
<Value data={menor_renta_ue} column=mediana_pct fmt="num1"/> % entre
<Value data={menor_renta_ue} column=n_pares fmt="0"/> otros países de la UE con datos para los cinco grupos.
Cada país tiene el mismo peso en la mediana y se usa el mismo grupo en las cinco filas del año seleccionado.
</p>

<DataTable data={perfil_quintiles_ue} rows=5>
  <Column id=quintil title="Quintil dentro de cada país" />
  <Column id=espana_pct title="España · Sobrecarga (%)" fmt="num1" />
  <Column id=mediana_pct title="Mediana de otros países (%)" fmt="num1" />
</DataTable>

<EvidencePanel data={quintiles_ue} chart="europa-sobrecarga-quintiles" isTable={true}
  columns={["geo", "pais", "anyo", "sobrecarga_q1_pct", "sobrecarga_q1_pct_flag", "sobrecarga_q2_pct", "sobrecarga_q2_pct_flag", "sobrecarga_q3_pct", "sobrecarga_q3_pct_flag", "sobrecarga_q4_pct", "sobrecarga_q4_pct_flag", "sobrecarga_q5_pct", "sobrecarga_q5_pct_flag", "grupo"]}
  files={["data/raw/europe/ilc_lvho07b.json"]}
  definition="Porcentaje de personas con sobrecarga en cada quintil nacional de renta disponible equivalente. La descarga incluye las tasas y marcas por país que permiten reproducir la mediana."
  coverage="Un solo año. España y los países sin los cinco datos quedan fuera de la mediana. Se conservan las observaciones con marca de ruptura para esta comparación transversal, no para comparar años." />

<h3 id="exposicion-ue">¿Qué parte de toda la población vive de alquiler de mercado y con sobrecarga?</h3>

Un país puede tener menos sobrecarga **entre quienes alquilan** y, aun así, más
sobrecarga **asociada al alquiler de mercado en el conjunto de la población** si
allí es más común vivir en ese régimen. La última columna estima la proporción
que cumple ambas condiciones: multiplica los dos porcentajes anteriores y
divide por cien. No incluye la sobrecarga en otros regímenes de tenencia. Para
ver cómo cambia esa proporción con el tiempo, consulta el
[caso de España](#exposicion-alquiler).

```sql exposicion_ue
select geo, pais, anyo, poblacion_alquiler_mercado_pct, poblacion_alquiler_mercado_pct_flag,
       sobrecarga_alquiler_mercado_pct, sobrecarga_alquiler_mercado_pct_flag,
       exposicion_alquiler_mercado_pct
from ${corte_ue} order by exposicion_alquiler_mercado_pct desc nulls last, pais
```

```sql referencia_exposicion_ue
select max(exposicion_alquiler_mercado_pct) filter (where geo = 'ES') as espana_pct,
       median(exposicion_alquiler_mercado_pct) filter (where geo <> 'ES') as mediana_pct,
       count(exposicion_alquiler_mercado_pct) filter (where geo <> 'ES') as n_pares
from ${exposicion_ue}
```

En el año seleccionado: **España**, <Value data={referencia_exposicion_ue} column=espana_pct fmt="num2"/> %;
**mediana de los otros países de la UE con dato**, <Value data={referencia_exposicion_ue} column=mediana_pct fmt="num2"/> %
(<Value data={referencia_exposicion_ue} column=n_pares fmt="0"/> países).
Cada país cuenta por igual. No es un promedio de la población europea ni una
comparación con un grupo fijo de países a lo largo del tiempo.

<DataTable data={exposicion_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=poblacion_alquiler_mercado_pct title="Alquiler de mercado (% del total)" fmt="num1" />
  <Column id=sobrecarga_alquiler_mercado_pct title="Sobrecarga (% en alquiler de mercado)" fmt="num1" />
  <Column id=exposicion_alquiler_mercado_pct title="Ambas condiciones (% del total)" fmt="num2" />
</DataTable>

<EvidencePanel data={exposicion_ue} chart="europa-exposicion-paises" isTable={true}
  columns={["geo", "pais", "anyo", "poblacion_alquiler_mercado_pct", "poblacion_alquiler_mercado_pct_flag", "sobrecarga_alquiler_mercado_pct", "sobrecarga_alquiler_mercado_pct_flag", "exposicion_alquiler_mercado_pct"]}
  files={["data/raw/europe/ilc_lvho02.json", "data/raw/europe/ilc_lvho07c.json"]}
  definition="Porcentaje estimado del total EU-SILC que vive de alquiler de mercado y tiene sobrecarga de vivienda. Producto de los porcentajes publicados para ambos componentes, dividido por cien."
  coverage="Corte anual. Se conservan los países y las marcas de Eurostat; si falta un componente, no se calcula el producto. Una ruptura afecta a la comparación temporal, no elimina el dato de ese año." />

<h3 id="componentes-sobrecarga">¿Cuánto aporta cada régimen a la sobrecarga total?</h3>

Para el país y el año seleccionados, multiplicamos la cuota de población de
cada régimen por su tasa de sobrecarga y dividimos por cien. El resultado estima
qué parte de **toda la población** vive en ese régimen y sufre sobrecarga. No
indica cuánto cambiaría la sobrecarga si las personas cambiaran de régimen.

```sql componentes_sobrecarga_ue
select t.* from europe.tenencia_sobrecarga t
join ${foco_ue} f using(geo, anyo)
order by t.orden
```

```sql suma_sobrecarga_ue
select sum(aporte_pp) as suma_pct, max(sobrecarga_total_pct) as publicado_pct,
       sum(aporte_pp) - max(sobrecarga_total_pct) as diferencia_pp
from ${componentes_sobrecarga_ue}
having count(aporte_pp) = 4 and max(sobrecarga_total_pct) is not null
```

<p id="componentes-sobrecarga-pais">
<strong>País: <Value data={foco_ue} column=pais/>.</strong>
Año: <Value data={foco_ue} column=anyo fmt="0"/>.
</p>

{#if suma_sobrecarga_ue.length > 0}

<p id="suma-componentes-sobrecarga">
La suma estimada es del <Value data={suma_sobrecarga_ue} column=suma_pct fmt="num2"/> %,
frente al <Value data={suma_sobrecarga_ue} column=publicado_pct fmt="num2"/> % publicado por Eurostat.
La diferencia (estimación menos dato oficial) es de
<Value data={suma_sobrecarga_ue} column=diferencia_pp fmt="num2"/> puntos porcentuales.
No se ajustan las cifras para que coincidan.
</p>

{:else}

No se compara la suma con el total oficial si falta alguno de los cuatro aportes
estimados o no hay un total publicado.

{/if}

<DataTable data={componentes_sobrecarga_ue} rows=4>
  <Column id=serie title="Régimen de tenencia" />
  <Column id=cuota_pct title="Cuota de población (%)" fmt="num1" />
  <Column id=sobrecarga_pct title="Sobrecarga dentro del régimen (%)" fmt="num1" />
  <Column id=aporte_pp title="Aporte a la sobrecarga total (p.p.)" fmt="num2" />
</DataTable>

<EvidencePanel data={componentes_sobrecarga_ue} chart="europa-componentes-sobrecarga" isTable={true}
  columns={["geo", "pais", "anyo", "serie", "cuota_pct", "cuota_flag", "sobrecarga_pct", "sobrecarga_flag", "aporte_pp", "sobrecarga_total_pct", "sobrecarga_total_pct_flag"]}
  files={["data/raw/europe/ilc_lvho02.json", "data/raw/europe/ilc_lvho07c.json"]}
  definition="Aporte estimado en puntos porcentuales al total EU-SILC: cuota de población por tasa de sobrecarga dentro del régimen dividida por cien."
  coverage="País y año seleccionados. Se conservan las marcas. El total oficial procede directamente de Eurostat y puede diferir de la suma de aportes." />

[Ver cómo cambió la sobrecarga por tenencia en España](#cambio-sobrecarga-tenencia).

<h3 id="hacinamiento">¿Tiene el hogar suficientes habitaciones?</h3>

El [hacinamiento de Eurostat](https://ec.europa.eu/eurostat/statistics-explained/index.php?title=Glossary%3AOvercrowding_rate)
mide qué porcentaje de personas vive en un hogar con menos habitaciones de las
que exige una regla común, según el tamaño y la composición del hogar. No mide
metros cuadrados ni el coste de la vivienda. La segunda tasa se calcula solo
entre quienes viven de alquiler a precio de mercado, no entre todos los
residentes. Las dos tasas no indican cuántas personas sufren a la vez
hacinamiento y sobrecarga económica.

```sql hacinamiento_ue
select geo, pais, anyo, hacinamiento_total_pct, hacinamiento_total_pct_flag,
       hacinamiento_alquiler_mercado_pct, hacinamiento_alquiler_mercado_pct_flag
from ${corte_ue} order by hacinamiento_alquiler_mercado_pct desc nulls last, pais
```

```sql referencia_hacinamiento_ue
with comparables as (
    select *, geo <> 'ES' and hacinamiento_total_pct is not null
        and hacinamiento_alquiler_mercado_pct is not null as referencia
    from ${hacinamiento_ue}
)
select max(hacinamiento_total_pct) filter (where geo = 'ES') as espana_total_pct,
       max(hacinamiento_alquiler_mercado_pct) filter (where geo = 'ES') as espana_mercado_pct,
       median(hacinamiento_total_pct) filter (where referencia) as mediana_total_pct,
       median(hacinamiento_alquiler_mercado_pct) filter (where referencia) as mediana_mercado_pct,
       count(*) filter (where referencia) as n_pares
from comparables
```

<p id="referencia-hacinamiento-ue">
<strong>España en el año seleccionado:</strong>
<Value data={referencia_hacinamiento_ue} column=espana_total_pct fmt="num1"/> % en el total de la población y
<Value data={referencia_hacinamiento_ue} column=espana_mercado_pct fmt="num1"/> % entre quienes viven de alquiler de mercado.
Las medianas de los otros <Value data={referencia_hacinamiento_ue} column=n_pares fmt="0"/> países con ambos datos son
<Value data={referencia_hacinamiento_ue} column=mediana_total_pct fmt="num1"/> % y
<Value data={referencia_hacinamiento_ue} column=mediana_mercado_pct fmt="num1"/> %, respectivamente.
Cada país cuenta por igual en la mediana.
</p>

<DataTable data={hacinamiento_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=hacinamiento_total_pct title="Hacinamiento · Total (%)" fmt="num1" />
  <Column id=hacinamiento_alquiler_mercado_pct title="Hacinamiento · Alquiler de mercado (%)" fmt="num1" />
</DataTable>

<EvidencePanel data={hacinamiento_ue} chart="europa-hacinamiento" isTable={true}
  columns={["geo", "pais", "anyo", "hacinamiento_total_pct", "hacinamiento_total_pct_flag", "hacinamiento_alquiler_mercado_pct", "hacinamiento_alquiler_mercado_pct_flag"]}
  files={["data/raw/europe/ilc_lvho05a.json", "data/raw/europe/ilc_lvho05c.json"]}
  definition="Personas en hogares con menos habitaciones que el mínimo de Eurostat, como porcentaje del total EU-SILC y de las personas en alquiler de mercado por separado."
  coverage="Un solo año. Las dos medianas excluyen a España y usan los mismos países: solo los que tienen ambas tasas. Se conservan las marcas de Eurostat y no se rellenan los datos ausentes." />

<h3 id="salida-hogar-parental">¿A qué edad se deja el hogar parental?</h3>

Eurostat estima la edad de salida del hogar parental a partir de la convivencia
con los progenitores por edad en la Encuesta de Población Activa europea. No
sigue a las mismas personas ni registra la fecha en que se mudaron. Salir no
implica comprar o alquilar sin ayuda. El indicador no permite atribuir las
diferencias entre países al coste de la vivienda.

```sql salida_hogar_ue
select geo, pais, anyo, salida_hogar_edad, salida_hogar_edad_flag,
       salida_hogar_mujeres_edad, salida_hogar_mujeres_edad_flag,
       salida_hogar_hombres_edad, salida_hogar_hombres_edad_flag
from ${corte_ue} order by salida_hogar_edad desc nulls last, pais
```

```sql referencia_salida_hogar_ue
select max(salida_hogar_edad) filter (where geo = 'ES') as espana_edad,
       median(salida_hogar_edad) filter (where geo <> 'ES') as mediana_edad,
       count(salida_hogar_edad) filter (where geo <> 'ES') as n_pares
from ${salida_hogar_ue}
```

<p id="referencia-salida-hogar-ue">
En el año seleccionado, la estimación para España es de
<Value data={referencia_salida_hogar_ue} column=espana_edad fmt="num1"/> años,
frente a una mediana de <Value data={referencia_salida_hogar_ue} column=mediana_edad fmt="num1"/> años entre los otros
<Value data={referencia_salida_hogar_ue} column=n_pares fmt="0"/> países de la UE con dato total.
Cada país cuenta por igual. El total de cada país es la estimación publicada, no una media de las columnas por sexo.
</p>

<DataTable data={salida_hogar_ue} rows=10>
  <Column id=pais title="País" />
  <Column id=salida_hogar_edad title="Total (años)" fmt="num1" />
  <Column id=salida_hogar_mujeres_edad title="Mujeres (años)" fmt="num1" />
  <Column id=salida_hogar_hombres_edad title="Hombres (años)" fmt="num1" />
</DataTable>

<EvidencePanel data={salida_hogar_ue} chart="europa-salida-hogar" isTable={true}
  columns={["geo", "pais", "anyo", "salida_hogar_edad", "salida_hogar_edad_flag", "salida_hogar_mujeres_edad", "salida_hogar_mujeres_edad_flag", "salida_hogar_hombres_edad", "salida_hogar_hombres_edad_flag"]}
  files={["data/raw/europe/yth_demo_030.json"]}
  definition="Edad estimada de salida del hogar parental según Eurostat, en años. El total y el desglose por sexo se toman de la fuente."
  coverage="Comparación de un solo año. Se conservan las marcas de rupturas o celdas ausentes; no se calculan cambios entre años." />

### ¿Cuántas viviendas se autorizan mientras cambia el número de hogares?

Las dos barras usan la población a 1 de enero como denominador. Una mide
**viviendas autorizadas** en edificios residenciales, excluidas las residencias
colectivas; la otra, el **cambio neto estimado de hogares privados** respecto al año
anterior. La diferencia entre ellas **no mide déficit**: una autorización no
implica que se termine la vivienda, y el cambio neto no cuenta todos los hogares
que se forman. No mostramos el cambio de hogares si Eurostat marca una ruptura
en el año seleccionado o falta el año anterior. El primer año de la serie no
tiene una observación previa dentro de esta edición. Para ver lo que sí se
terminó, consulta el [piloto de viviendas terminadas](#viviendas-terminadas).

```sql permisos_ue
select geo, pais, anyo, autorizadas_por_mil, cambio_hogares_por_mil, cambio_hogares_estado,
       viviendas_autorizadas_miles, viviendas_autorizadas_miles_flag, poblacion_enero, poblacion_enero_flag,
       hogares_miles, hogares_miles_flag, hogares_prev_miles, hogares_prev_flag
from ${corte_ue} order by autorizadas_por_mil desc nulls last, pais
```

<BarChart echartsOptions={ajusteGrafico()} data={permisos_ue} x=pais
  y={['autorizadas_por_mil', 'cambio_hogares_por_mil']}
  seriesLabels={['Viviendas autorizadas', 'Cambio neto de hogares']}
  type="grouped" sort=false swapXY=true height=620 yFmt="num1" title="Autorizaciones y cambio neto de hogares por mil habitantes" />

<EvidencePanel data={permisos_ue} chart="europa-permisos-hogares"
  columns={["geo", "pais", "anyo", "autorizadas_por_mil", "cambio_hogares_por_mil", "cambio_hogares_estado", "viviendas_autorizadas_miles", "viviendas_autorizadas_miles_flag", "poblacion_enero", "poblacion_enero_flag", "hogares_miles", "hogares_miles_flag", "hogares_prev_miles", "hogares_prev_flag"]}
  files={["data/raw/europe/sts_cobp_a.json", "data/raw/europe/demo_pjan.json", "data/raw/europe/lfst_hhnhtych.json"]}
  definition="Autorizaciones del año y cambio de hogares privados de la Encuesta de Población Activa europea, escalados por mil habitantes a 1 de enero. No se restan entre sí."
  coverage="Países miembros de la UE. El cambio de hogares es neto y omite rupturas y pares incompletos; las autorizaciones no son viviendas terminadas." />

**[¿Qué pasó antes de 2015?](/europa/autorizaciones/)** Cómo cayeron y se recuperaron las autorizaciones de vivienda en España, Portugal, Irlanda y Grecia.

### Los datos del año, país por país

Un guion indica que no hay un valor comparable; un cero sí es un dato.
Los paneles de cada indicador permiten descargar las observaciones y sus marcas
originales de Eurostat (por ejemplo, `b` indica ruptura de serie y `p`, provisional).

<DataTable data={corte_ue} rows=15>
  <Column id=pais title="País" />
  <Column id=precio_desde_base_pct title="Precio desde 2015 (%)" fmt="num1" />
  <Column id=autorizadas_por_mil title="Autorizadas por mil" fmt="num1" />
  <Column id=cambio_hogares_por_mil title="Cambio hogares por mil" fmt="num1" />
  <Column id=sobrecarga_total_pct title="Sobrecarga total (%)" fmt="num1" />
  <Column id=sobrecarga_alquiler_mercado_pct title="En alquiler de mercado (%)" fmt="num1" />
</DataTable>

<h2 id="espana-en-el-tiempo">España en el tiempo</h2>

Para saber si España se acerca a otros países, comparamos **los mismos países en
todos los años**. Los dos primeros gráficos comparten un grupo; el
[cociente entre precios y renta](#trayectoria-precio-renta) usa otro. La referencia es la mediana sin ponderar de los países de la UE
que tienen datos de compra y de sobrecarga en alquiler de mercado para todo el
periodo, sin rupturas entre los años comparados. España queda fuera de la mediana.
Este grupo no representa a toda la UE: la [comparación por año](#comparacion-por-ano)
incluye países que no tienen series completas. Tampoco se eligió por tamaño: lo
que deja fuera a un país es una celda ausente o una ruptura de Eurostat, y en la
descarga fijada eso excluye a Alemania, Francia y los Países Bajos. Al no ponderar por
población, una economía pequeña pesa en la mediana lo mismo que una grande.

```sql trayectoria_ue
select * from europe.trayectoria order by anyo
```

```sql extremos_ue
select first(anyo order by anyo) as desde,
       last(anyo order by anyo) as hasta,
       first(carga_espana_pct order by anyo) as carga_inicio,
       last(carga_espana_pct order by anyo) as carga_fin,
       first(brecha_carga_pp order by anyo) as brecha_inicio,
       last(brecha_carga_pp order by anyo) as brecha_fin,
       last(precio_espana_pct order by anyo) as precio_espana_fin,
       last(precio_referencia_pct order by anyo) as precio_referencia_fin,
       last(n_referencia order by anyo) as n_referencia,
       last(paises_referencia order by anyo) as paises_referencia
from ${trayectoria_ue}
```

Entre <Value data={extremos_ue} column=desde fmt="0"/> y <Value data={extremos_ue} column=hasta fmt="0"/>,
la sobrecarga en el alquiler de mercado en España pasó del
<Value data={extremos_ue} column=carga_inicio fmt="num1"/> % al <Value data={extremos_ue} column=carga_fin fmt="num1"/> %.
La distancia respecto a la mediana del grupo (España menos referencia) pasó de
<Value data={extremos_ue} column=brecha_inicio fmt="num1"/> a <Value data={extremos_ue} column=brecha_fin fmt="num1"/> puntos porcentuales.
En ese mismo periodo, la variación nominal del precio de compra fue del
<Value data={extremos_ue} column=precio_espana_fin fmt="num1"/> % en España y del
<Value data={extremos_ue} column=precio_referencia_fin fmt="num1"/> % en el grupo.
Son dos indicadores distintos: no muestran que un cambio explique el otro.

**Países de referencia (<Value data={extremos_ue} column=n_referencia fmt="0"/>):**
<Value data={extremos_ue} column=paises_referencia/>.

```sql trayectoria_carga_plot
select anyo, 'España' as serie, carga_espana_pct as valor,
       brecha_carga_pp, n_referencia, codigos_referencia from ${trayectoria_ue}
union all
select anyo, 'Mediana del grupo' as serie, carga_referencia_pct as valor,
       brecha_carga_pp, n_referencia, codigos_referencia from ${trayectoria_ue}
order by anyo, serie
```

<LineChart echartsOptions={ajusteGrafico()} data={trayectoria_carga_plot} x=anyo y=valor series=serie
  xFmt="0" yFmt="num1" handleMissing="gap"
  title="Sobrecarga en alquiler de mercado (% de personas en ese régimen)" />

<EvidencePanel data={trayectoria_carga_plot} chart="europa-trayectoria-carga"
  columns={["anyo", "serie", "valor", "brecha_carga_pp", "n_referencia", "codigos_referencia"]}
  files={["data/raw/europe/ilc_lvho07c.json", "data/raw/europe/prc_hpi_a.json"]}
  definition="Sobrecarga en alquiler de mercado en España y mediana sin ponderar del grupo fijo. La brecha es la tasa española menos la mediana."
  coverage="Solo países con ambas series completas, sin rupturas después del primer año. Las celdas ausentes y las rupturas de Eurostat excluyen a Alemania, Francia y los Países Bajos en la descarga fijada, así que la mediana sin ponderar la dominan economías más pequeñas. España no entra en la mediana. No es un promedio europeo por persona." />

```sql trayectoria_precio_plot
select anyo, 'España' as serie, precio_espana_pct as valor,
       n_referencia, codigos_referencia from ${trayectoria_ue}
union all
select anyo, 'Mediana del grupo' as serie, precio_referencia_pct as valor,
       n_referencia, codigos_referencia from ${trayectoria_ue}
order by anyo, serie
```

<LineChart echartsOptions={ajusteGrafico()} data={trayectoria_precio_plot} x=anyo y=valor series=serie
  xFmt="0" yFmt="num1" handleMissing="gap"
  title="Precio de compra: variación nominal desde 2015 (%)" />

<EvidencePanel data={trayectoria_precio_plot} chart="europa-trayectoria-precio"
  columns={["anyo", "serie", "valor", "n_referencia", "codigos_referencia"]}
  files={["data/raw/europe/prc_hpi_a.json", "data/raw/europe/ilc_lvho07c.json"]}
  definition="Variación nominal del precio de compra respecto a 2015, en España y como mediana sin ponderar del mismo grupo fijo que en el gráfico de sobrecarga."
  coverage="Solo países con ambas series completas, sin rupturas después del primer año. Las celdas ausentes y las rupturas de Eurostat excluyen a Alemania, Francia y los Países Bajos en la descarga fijada, así que la mediana sin ponderar la dominan economías más pequeñas. España no entra en la mediana. No mide asequibilidad." />

<details>
<summary>Ver los datos anuales de ambos gráficos</summary>

<DataTable data={trayectoria_ue} rows=12>
  <Column id=anyo title="Año" fmt="0" />
  <Column id=carga_espana_pct title="Sobrecarga · España (%)" fmt="num1" />
  <Column id=carga_referencia_pct title="Sobrecarga · grupo (%)" fmt="num1" />
  <Column id=brecha_carga_pp title="España menos grupo (p.p.)" fmt="num1" />
  <Column id=precio_espana_pct title="Precio · España (%)" fmt="num1" />
  <Column id=precio_referencia_pct title="Precio · grupo (%)" fmt="num1" />
</DataTable>

</details>

<h3 id="trayectoria-precio-renta">¿Cuándo se amplió la brecha entre precios de compra y renta?</h3>

Aquí mantenemos fijos los países con un [cociente precio/renta comparable](#precio-y-renta)
desde el año base hasta el final de la serie. No es el mismo grupo que el de
los dos gráficos anteriores: aquí hacen falta datos de renta y población, no
de sobrecarga. El selector de año no cambia este gráfico.

```sql trayectoria_precio_renta_ue
select * from europe.trayectoria_precio_renta order by anyo
```

```sql ultima_brecha_precio_renta
select anyo, espana_pct, referencia_pct, brecha_pp, n_referencia, paises_referencia,
       lag(anyo) over (order by anyo) as anyo_previo,
       lag(brecha_pp) over (order by anyo) as brecha_previa_pp
from ${trayectoria_precio_renta_ue}
order by anyo desc limit 1
```

<p id="resumen-trayectoria-precio-renta">
La diferencia entre España y la mediana del grupo pasó de
<Value data={ultima_brecha_precio_renta} column=brecha_previa_pp fmt="num1"/> puntos porcentuales en
<Value data={ultima_brecha_precio_renta} column=anyo_previo fmt="0"/> a
<Value data={ultima_brecha_precio_renta} column=brecha_pp fmt="num1"/> puntos en
<Value data={ultima_brecha_precio_renta} column=anyo fmt="0"/>.
La brecha compara cambios acumulados desde el mismo año base, no niveles de precios ni de renta.
</p>

<p>
<strong>Países de referencia (<Value data={ultima_brecha_precio_renta} column=n_referencia fmt="0"/>):</strong>
<Value data={ultima_brecha_precio_renta} column=paises_referencia/>.
</p>

```sql trayectoria_precio_renta_plot
select anyo, 'España' as serie, espana_pct as valor,
       brecha_pp, n_referencia, codigos_referencia from ${trayectoria_precio_renta_ue}
union all
select anyo, 'Mediana del grupo' as serie, referencia_pct as valor,
       brecha_pp, n_referencia, codigos_referencia from ${trayectoria_precio_renta_ue}
order by anyo, serie
```

<LineChart echartsOptions={ajusteGrafico()} data={trayectoria_precio_renta_plot} x=anyo y=valor series=serie
  xFmt="0" yFmt="num1" handleMissing="gap"
  title="Cambio acumulado del cociente entre precios de compra y renta (%)" />

<EvidencePanel data={trayectoria_precio_renta_plot} chart="europa-trayectoria-precio-renta"
  columns={["anyo", "serie", "valor", "brecha_pp", "n_referencia", "codigos_referencia"]}
  files={["data/raw/europe/prc_hpi_a.json", "data/raw/europe/nasa_10_nf_tr.json", "data/raw/europe/nama_10_pe.json"]}
  definition="Cambio del cociente entre el precio de compra y la renta disponible bruta de los hogares por habitante respecto al año base. La brecha es España menos la mediana sin ponderar de los otros países."
  coverage="Grupo fijo: solo países con observaciones comparables en todos los años. España está sujeta al mismo criterio, pero queda fuera de la mediana." />

<details>
<summary>Ver los datos anuales de precio frente a renta</summary>

<DataTable data={trayectoria_precio_renta_ue} rows=12>
  <Column id=anyo title="Año" fmt="0" />
  <Column id=espana_pct title="Precio/renta · España (%)" fmt="num1" />
  <Column id=referencia_pct title="Precio/renta · grupo (%)" fmt="num1" />
  <Column id=brecha_pp title="España menos grupo (p.p.)" fmt="num1" />
</DataTable>

</details>

<h2 id="exposicion-alquiler">España: la sobrecarga entre quienes alquilan y en el conjunto de la población</h2>

La [tasa de sobrecarga por régimen](#dónde-pesa-más-el-coste-de-la-vivienda) toma
como denominador, en su serie de alquiler de mercado, a quienes viven de alquiler a precio de
mercado. Aquí preguntamos qué parte de **todas las personas cubiertas por EU-SILC**
se encuentra en ambas situaciones: vive de alquiler a precio de mercado y sufre
sobrecarga de vivienda. Lo estimamos multiplicando la cuota de población que
vive en ese régimen por la tasa de sobrecarga dentro del régimen. Es una
estimación a partir de porcentajes publicados y redondeados, no un recuento de
personas ni la tasa de sobrecarga de toda la población. El gráfico usa toda la
serie española, no el año seleccionado arriba.

```sql exposicion_cambio_es
select * from europe.alquiler_exposicion_cambio where geo = 'ES'
```

{#if exposicion_cambio_es.length > 0}

Entre <Value data={exposicion_cambio_es} column=desde fmt="0"/> y <Value data={exposicion_cambio_es} column=hasta fmt="0"/>,
la proporción de personas que vivían en alquiler de mercado pasó del
<Value data={exposicion_cambio_es} column=cuota_inicio fmt="num1"/> % al
<Value data={exposicion_cambio_es} column=cuota_fin fmt="num1"/> %.
La proporción en alquiler de mercado **y** con sobrecarga pasó del
<Value data={exposicion_cambio_es} column=exposicion_inicio fmt="num2"/> % al
<Value data={exposicion_cambio_es} column=exposicion_fin fmt="num2"/> % de la población encuestada.

Al separar aritméticamente ambos cambios, la cuota en alquiler de mercado
aportó <Value data={exposicion_cambio_es} column=componente_cuota_pp fmt="num2"/> puntos porcentuales y la tasa de sobrecarga dentro de ese régimen aportó
<Value data={exposicion_cambio_es} column=componente_tasa_pp fmt="num2"/> puntos.
Cada cambio se pondera por el promedio de los valores inicial y final del otro
factor. Esto separa dos componentes de un producto; no explica sus causas ni
sigue a las mismas personas.

{:else}

No se comparan los extremos si falta alguno de los datos o si Eurostat señala
una ruptura entre ellos.

{/if}

```sql exposicion_es
select anyo, poblacion_alquiler_mercado_pct, poblacion_alquiler_mercado_pct_flag,
       sobrecarga_alquiler_mercado_pct, sobrecarga_alquiler_mercado_pct_flag,
       exposicion_alquiler_mercado_pct,
       case when not contains(coalesce(poblacion_alquiler_mercado_pct_flag, ''), 'b')
                  and not contains(coalesce(sobrecarga_alquiler_mercado_pct_flag, ''), 'b')
            then exposicion_alquiler_mercado_pct end as exposicion_grafico_pct
from europe.pais_anyo where geo = 'ES' order by anyo
```

<LineChart echartsOptions={ajusteGrafico()} data={exposicion_es} x=anyo y=exposicion_grafico_pct
  xFmt="0" yFmt="num2" handleMissing="gap"
  title="España: personas en alquiler de mercado y con sobrecarga (% de toda la población EU-SILC)" />

<EvidencePanel data={exposicion_es} chart="europa-exposicion-alquiler"
  columns={["anyo", "poblacion_alquiler_mercado_pct", "poblacion_alquiler_mercado_pct_flag", "sobrecarga_alquiler_mercado_pct", "sobrecarga_alquiler_mercado_pct_flag", "exposicion_alquiler_mercado_pct", "exposicion_grafico_pct"]}
  files={["data/raw/europe/ilc_lvho02.json", "data/raw/europe/ilc_lvho07c.json"]}
  definition="Cuota de población en alquiler de mercado multiplicada por la tasa de sobrecarga dentro de ese régimen. El resultado se expresa en porcentaje del total de personas cubiertas por EU-SILC."
  coverage="España. No se imputan celdas ausentes. Un año marcado como ruptura queda en blanco en el gráfico, pero conserva sus datos originales en la descarga." />

<details>
<summary>Ver los datos de sobrecarga y exposición en España</summary>

<DataTable data={exposicion_es} rows=12>
  <Column id=anyo title="Año" fmt="0" />
  <Column id=poblacion_alquiler_mercado_pct title="En alquiler de mercado (% del total)" fmt="num1" />
  <Column id=sobrecarga_alquiler_mercado_pct title="Sobrecarga (% de quienes alquilan a precio de mercado)" fmt="num1" />
  <Column id=exposicion_grafico_pct title="Ambas (% del total)" fmt="num2" />
</DataTable>

</details>

<h3 id="cambio-sobrecarga-tenencia">¿Cómo cambió la sobrecarga en España al tener en cuenta todos los regímenes?</h3>

La estimación suma los [aportes de cada régimen](#componentes-sobrecarga).
Descomponemos su cambio desde el primer año hasta el último en dos partes:
la variación de la **cuota de población** en cada régimen y la de la
**tasa de sobrecarga dentro del régimen**. Cada cambio se multiplica por el
promedio del otro factor en los dos extremos. No se estiman causas ni se sigue
a las mismas personas. Este análisis no depende de los selectores de arriba.

```sql cambio_sobrecarga_tenencia_es
with historia as (
    select * from europe.tenencia_sobrecarga where geo = 'ES'
), ventana as (
    select min(anyo) as desde, max(anyo) as hasta, max(anyo) - min(anyo) + 1 as n_anyos from historia
), extremos as (
    select orden, serie, desde, hasta,
           first(cuota_pct order by anyo) as cuota_inicio,
           last(cuota_pct order by anyo) as cuota_fin,
           first(sobrecarga_pct order by anyo) as tasa_inicio,
           last(sobrecarga_pct order by anyo) as tasa_fin,
           first(aporte_pp order by anyo) as aporte_inicio,
           last(aporte_pp order by anyo) as aporte_fin
    from historia cross join ventana
    group by orden, serie, desde, hasta, n_anyos
    having desde < hasta and count(*) = n_anyos and count(distinct anyo) = n_anyos
       and count(aporte_pp) = n_anyos
       and count(*) filter (where anyo > desde and (
            contains(coalesce(cuota_flag, ''), 'b') or contains(coalesce(sobrecarga_flag, ''), 'b')
       )) = 0
)
select orden, serie, desde, hasta, cuota_inicio, cuota_fin, tasa_inicio, tasa_fin,
       aporte_inicio, aporte_fin,
       (cuota_fin - cuota_inicio) * (tasa_inicio + tasa_fin) / 200 as cambio_cuota_pp,
       (tasa_fin - tasa_inicio) * (cuota_inicio + cuota_fin) / 200 as cambio_tasa_pp,
       aporte_fin - aporte_inicio as cambio_aporte_pp
from extremos where (select count(*) from extremos) = 4
order by orden
```

```sql resumen_cambio_sobrecarga_es
select min(desde) as desde, max(hasta) as hasta, sum(cambio_cuota_pp) as cuota_pp,
       sum(cambio_tasa_pp) as tasa_pp, sum(cambio_aporte_pp) as total_pp
from ${cambio_sobrecarga_tenencia_es} having count(*) = 4
```

{#if resumen_cambio_sobrecarga_es.length > 0}

<p id="resumen-cambio-sobrecarga-es">
Entre <Value data={resumen_cambio_sobrecarga_es} column=desde fmt="0"/> y
<Value data={resumen_cambio_sobrecarga_es} column=hasta fmt="0"/>,
la sobrecarga estimada cambió <Value data={resumen_cambio_sobrecarga_es} column=total_pp fmt="num2"/> puntos porcentuales.
El cambio en el reparto entre regímenes aportó <Value data={resumen_cambio_sobrecarga_es} column=cuota_pp fmt="num2"/> puntos y
el cambio de las tasas dentro de los regímenes aportó <Value data={resumen_cambio_sobrecarga_es} column=tasa_pp fmt="num2"/> puntos.
El resultado parte de los aportes estimados, no del total oficial, y los valores mostrados están redondeados.
</p>

<DataTable data={cambio_sobrecarga_tenencia_es} rows=4>
  <Column id=serie title="Régimen de tenencia" />
  <Column id=cambio_cuota_pp title="Cambio de cuotas (p.p.)" fmt="num2" />
  <Column id=cambio_tasa_pp title="Cambio de tasas (p.p.)" fmt="num2" />
  <Column id=cambio_aporte_pp title="Cambio del aporte (p.p.)" fmt="num2" />
</DataTable>

<EvidencePanel data={cambio_sobrecarga_tenencia_es} chart="europa-cambio-sobrecarga-tenencia" isTable={true}
  columns={["serie", "desde", "hasta", "cuota_inicio", "cuota_fin", "tasa_inicio", "tasa_fin", "aporte_inicio", "aporte_fin", "cambio_cuota_pp", "cambio_tasa_pp", "cambio_aporte_pp"]}
  files={["data/raw/europe/ilc_lvho02.json", "data/raw/europe/ilc_lvho07c.json"]}
  definition="Descomposición simétrica del cambio de la sobrecarga estimada por tenencia, en puntos porcentuales. Cada término es el cambio de un factor multiplicado por la media del otro en los dos extremos, dividido por cien."
  coverage="Solo España. Los cuatro regímenes necesitan datos en todos los años y ninguna ruptura después del año base. Sin explicación causal ni ajuste al total oficial." />

{:else}

No se calcula el cambio si hay un dato ausente o una ruptura de serie que impide
comparar el periodo completo.

{/if}

<h2 id="viviendas-terminadas">Viviendas terminadas: piloto con fuentes nacionales</h2>

¿Cuántas viviendas se terminaron, en vez de solo autorizarse? El piloto usa
series oficiales de Alemania, España, Irlanda y Portugal para 2021–2025. No es
un ranking armonizado de la UE. Las definiciones nacionales se acercan, pero
no son idénticas:

- **Alemania:** viviendas de nueva construcción; excluye obras en edificios existentes.
- **España:** viviendas libres terminadas más calificaciones definitivas de vivienda protegida.
- **Irlanda:** viviendas nuevas estimadas por el CSO a partir de conexiones eléctricas, con ajustes propios.
- **Portugal:** viviendas familiares terminadas en construcciones nuevas, de la estadística anual del INE.

El gráfico usa la población de Eurostat a 1 de enero de cada año. No empareja
obras con sus permisos ni mide una tasa de conversión, adiciones netas al parque
ni un déficit de vivienda. La serie no cambia con el selector de año anterior.

```sql terminadas_piloto
select geo, pais, anyo, terminadas, alcance, poblacion_enero, poblacion_enero_flag, terminadas_por_mil
from europe.terminadas order by anyo, pais
```

<LineChart echartsOptions={ajusteGrafico()} data={terminadas_piloto} x=anyo y=terminadas_por_mil series=pais
  xFmt="0" yFmt="num2" handleMissing="gap" title="Viviendas terminadas por mil habitantes · fuentes nacionales" />

<EvidencePanel data={terminadas_piloto} chart="europa-terminadas"
  columns={["geo", "pais", "anyo", "terminadas", "alcance", "poblacion_enero", "poblacion_enero_flag", "terminadas_por_mil"]}
  files={["data/raw/europe/completions_de.html", "data/raw/mivau_iniciadas_terminadas.csv", "data/raw/mivau_calificaciones.csv", "data/raw/europe/completions_ie.json", "data/raw/europe/completions_pt.json", "data/raw/europe/demo_pjan.json"]}
  definition="Viviendas terminadas según cada fuente nacional, divididas por la población del país a 1 de enero y expresadas por mil habitantes."
  coverage="Piloto de Alemania, España, Irlanda y Portugal. No equivale a una estadística armonizada, a un saldo del parque ni a una cohorte de permisos." />

```sql terminadas_ultimo
select pais, anyo, terminadas, terminadas_por_mil
from ${terminadas_piloto} where anyo = (select max(anyo) from ${terminadas_piloto})
order by pais
```

**Último año del piloto**

<DataTable data={terminadas_ultimo} rows=4>
  <Column id=pais title="País" />
  <Column id=anyo title="Año" fmt="0" />
  <Column id=terminadas title="Terminadas" fmt="num0" />
  <Column id=terminadas_por_mil title="Por mil hab." fmt="num2" />
</DataTable>

Las comparaciones son nacionales y descriptivas. No identifican causas ni
miden vivienda vacía disponible. El [explorador de España](/) conserva sus
propias series y definiciones, sin empalmarlas con las europeas.

[Fuentes y método de la comparación](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/sources.md#european-country-comparisons-eurostat).

<SnapshotFooter coverage="países de la UE, 2015–2025; los paneles indican la cobertura por indicador" doc="docs/sources.md#european-country-comparisons-eurostat" />
