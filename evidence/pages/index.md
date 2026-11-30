---
title: Vivienda en España y Europa
---

<script>
  import { ajusteGrafico } from '../components/chartOptions.js';
</script>

# Vivienda en España y Europa

¿Sube más el precio de compra en España que en otros países? ¿Dónde pesa más
el coste del alquiler? ¿Coincide el crecimiento de los hogares con el del parque?
Empieza por la pregunta. Europa permite comparar países con la misma definición;
España permite bajar a comunidades y municipios con fuentes más detalladas.

## Por dónde empezar

| Si quieres saber… | Empieza aquí |
| --- | --- |
| **¿En qué se distingue España?** | [Compara vivienda en la UE](/europa/): precios de compra, autorizaciones, hogares y sobrecarga. |
| **¿Crece el parque al ritmo de los hogares?** | [Qué significa déficit](/deficit/) · [La historia de España](/reportaje/). |
| **¿A quién le cuesta más acceder a una vivienda?** | [Acceso y sobrecarga](/acceso/) · [Escenarios de compra](/compra/). |
| **¿Qué pasa en mi municipio?** | [Busca tu municipio](/perfil/) · [Compara dos municipios](/comparar-municipios/). |
| **¿Cuadran las cifras del debate?** | [Registro de afirmaciones públicas](/afirmaciones/) · [Prensa auditada](/prensa/). |

## España: precios, stock y población (2007–2025)

```sql nacional_ultimo
select anyo,
       ipv_general,
       viv_por_hogar,
       viv_por_1000_hab,
       eur_m2_libre
from housing.mart_ccaa_anual
where ccaa = 'Nacional' and ipv_general is not null
order by anyo desc
limit 1
```

<BigValue data={nacional_ultimo} value=ipv_general title="IPV general (2025 = 100)" fmt="num1" />
<BigValue data={nacional_ultimo} value=viv_por_hogar title="Viviendas por hogar" fmt="num2" />
<BigValue data={nacional_ultimo} value=viv_por_1000_hab title="Viviendas / 1.000 hab." fmt="num1" />
<BigValue data={nacional_ultimo} value=eur_m2_libre title="Valor tasado (€/m²)" fmt="num0" />

Último año publicado en la serie nacional: <Value data={nacional_ultimo} column=anyo fmt="0"/>. Las
tres tarjetas sin año usan ese mismo año; el rango completo y la fuente de cada
indicador están en la tabla de abajo.

## Mapa del explorador

| Bloque | Páginas |
| --- | --- |
| **Panorama y debate** | [Reportaje](/reportaje/) · [Afirmaciones públicas](/afirmaciones/) · [Qué significa déficit](/deficit/) · [Series nacionales](#el-precio-cae-el-stock-por-habitante-no) |
| **Territorio** | [Comunidades autónomas](/ccaa/) · [Comparar territorios](/comparar/) · [Tu municipio](/perfil/) · [Comparar municipios](/comparar-municipios/) · [Municipios (detalle)](/municipios/) |
| **Alquiler, compra y acceso** | [Registro del alquiler](/alquiler/) · [Alquiler e ingresos](/renta-ingresos/) · [Renta municipal](/renta/) · [Escenarios de compra](/compra/) · [Acceso y sobrecarga](/acceso/) · [Vivienda vacía (Censo 2021)](/vacancia/) |
| **Política, método y apéndices** | [Zonas tensionadas en Cataluña](/politica/) · [Microsimulación ECV 2025](/microsimulacion/) · [Incertidumbre de los modelos](/incertidumbre/) · [Stock físico (Andalucía)](/stock/) · [Sevilla · Censo 2021](/stock-2021/) |

Este recorrido empieza por las tendencias nacionales, baja a las diferencias
territoriales y termina con lo que los indicadores de stock sí —y no— dicen
sobre acceso. Las series describen co-movimientos; por sí solas no identifican
causas ni miden viviendas disponibles para cada hogar.

**Sigue la historia:** [1. Nacional](#el-precio-cae-el-stock-por-habitante-no) →
[2. Comunidades autónomas](/ccaa/) y [comparación](/comparar/) →
[3. Municipios](/municipios/) → [4. Acceso: stock no es disponibilidad](/acceso/).

```sql nacional
select anyo, viviendas_total, poblacion, pop_source, viv_por_1000_hab,
       hogares, viv_por_hogar, eur_m2_libre, afford_90m2_years,
       pob_20_34, share_20_34, hip_viv_num, ipv_general, ipv_nueva, ipv_segunda_mano
from housing.mart_ccaa_anual
where ccaa = 'Nacional'
order by anyo
```

```sql maximos
select max(ipv_general) as ipv_general,
       max(viv_por_1000_hab) as viv_por_1000_hab
from housing.mart_ccaa_anual
where ccaa = 'Nacional'
```

Máximos de la serie: IPV <Value data={maximos} column=ipv_general fmt="num1"/>;
viviendas por 1.000 habitantes <Value data={maximos} column=viv_por_1000_hab fmt="num1"/>.

| Tramo | Qué muestran las series | Qué no permiten concluir |
| --- | --- | --- |
| 2007–2013 · caída | El IPV baja mientras el stock por habitante sube. | La trayectoria nacional no identifica el peso relativo de crédito, oferta ni desajuste local. |
| 2013–2021 · recuperación | Los precios remontan; el indicador de viviendas por hogar pasa de 1.41 (2014) a 1.42 (2020). | El dato de 2021 cambia a ECP; la serie no es homogénea en esa transición y el cociente no mide disponibilidad. |
| 2021–2025 · tensión | Los hogares crecen más que el stock modelado neto y el stock por hogar baja. | Adiciones netas no miden construcción bruta, formación bruta ni oferta utilizable. |

Los tramos resumen cambios descriptivos, no una descomposición de causas. El
cambio de fuente de hogares en 2021 limita la lectura del quiebre 2020–2021.

## El precio cae, el stock por habitante no

Entre 2007 y 2013 el IPV nacional cayó ~36% mientras las viviendas por cada
1.000 habitantes siguieron subiendo. A partir de 2014 los precios se
recuperaron con el stock per cápita relativamente estable. Son trayectorias
agregadas: no indican si el stock estaba disponible, ni permiten separar el
papel del crédito, la oferta o la localización. Ver [métodos](https://github.com/huaxel/spanish-housing-data-analysis/blob/main/docs/methods.md).

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=ipv_general
  yFmt="num1"
  title="IPV general (índice, base 2025)"
/>

```sql nueva_segunda
select anyo, ipv_nueva as "Nueva", ipv_segunda_mano as "Segunda mano"
from housing.mart_ccaa_anual
where ccaa = 'Nacional'
order by anyo
```

<LineChart echartsOptions={ajusteGrafico()}
  data={nueva_segunda}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y={['Nueva', 'Segunda mano']}
  yFmt="num1"
  title="IPV nueva vs segunda mano"
/>

## Stock y hogares

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=viv_por_1000_hab
  yFmt="num1"
  title="Viviendas por 1.000 habitantes"
/>

El tramo anterior a 2021 combina anclas censales y ECH; desde 2021 se usa
ECP. La transición 2020–2021 no debe leerse como un cambio anual homogéneo.

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=viv_por_hogar
  yFmt="num2"
  title="Viviendas por hogar (censo 2011, ECH, ECP)"
/>

## Valor tasado y esfuerzo de renta

El valor tasado no es un precio de compraventa. El esfuerzo expresa años de
renta neta del hogar para 90 m², sin intereses ni otros costes de adquisición.

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=eur_m2_libre
  yFmt="num0"
  title="Valor tasado vivienda libre (€/m²)"
/>

```sql nacional_real
select m.anyo, round(m.eur_m2_libre * i100.ipc / i.ipc, 0) as eur_m2_2025
from housing.mart_ccaa_anual m
join housing.ipc_anual i on i.territorio = 'Nacional' and i.anyo = m.anyo
join housing.ipc_anual i100 on i100.territorio = 'Nacional' and i100.anyo = 2025
where m.ccaa = 'Nacional' and m.eur_m2_libre is not null
order by m.anyo
```

En euros de 2025 (IPC base 2021) la recuperación es menor de lo que el
nominal sugiere: el nivel nacional sigue un 27% por debajo de 2007 —
y en Madrid ni siquiera existe recuperación (capital −7,5% real).

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional_real}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=eur_m2_2025
  yFmt="num0"
  title="Valor tasado en euros de 2025 (€/m²)"
/>

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=afford_90m2_years
  yFmt="num1"
  title="Años de renta neta para 90 m²"
/>

## Población joven

La cohorte de 20–34 años se contrajo durante la recuperación posterior a
2013, incluso mientras los precios remontaban. Es contexto demográfico, no
un recuento de hogares que buscan vivienda: edad, emancipación y formación
de hogares no son equivalentes.

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=share_20_34
  yFmt="pct1"
  title="Cuota de 20–34 años en la población"
/>

## Crédito hipotecario

El número de hipotecas cayó con fuerza durante el bust y después se recuperó;
ese paralelismo temporal es compatible con un cambio del ciclo crediticio,
pero estos conteos no miden condiciones de préstamo ni aíslan el efecto del
crédito sobre los precios.

<LineChart echartsOptions={ajusteGrafico()}
  data={nacional}
  x=anyo
  xFmt="0"
  xAxisTitle="Año"
  y=hip_viv_num
  yFmt="num0"
  title="Hipotecas sobre viviendas constituidas"
/>

## Desahucios y ejecuciones hipotecarias

Lanzamientos practicados por los juzgados (CGPJ, 50 provincias, 2013–):
cada lanzamiento es un inmueble cuya entrega se acuerda, sea o no vivienda
— indicador de tensión, no recuento de desahucios de inquilinos. El colapso
de 2020 es la moratoria pandémica, no una mejora del mercado. Las
ejecuciones hipotecarias presentadas arrancan en 2007.

```sql desahucios_anual
select anyo, 'Hipoteca' as causa, sum(lanz_hipoteca) as lanzamientos
from housing.desahucios_provincia group by anyo
union all
select anyo, 'Alquiler (LAU)' as causa, sum(lanz_lau) as lanzamientos
from housing.desahucios_provincia group by anyo
union all
select anyo, 'Otras' as causa, sum(lanz_otros) as lanzamientos
from housing.desahucios_provincia group by anyo
order by anyo, causa
```

<LineChart echartsOptions={ajusteGrafico()} data={desahucios_anual} x=anyo y=lanzamientos series=causa
  xFmt="0" xAxisTitle="Año" yFmt="num0" handleMissing="gap" markers=true
  title="Lanzamientos por causa (nacional)"/>

```sql ejecuciones_anual
select anyo, sum(ej_hipotecarias) as ejecuciones
from housing.desahucios_provincia
group by anyo order by anyo
```

<p class="text-sm font-bold mt-4 mb-1">Ejecuciones hipotecarias presentadas (nacional, desde 2007)</p>

<LineChart echartsOptions={ajusteGrafico()} data={ejecuciones_anual} x=anyo y=ejecuciones
  xFmt="0" xAxisTitle="Año" yFmt="num0" handleMissing="gap" markers=true/>

```sql lanzamientos_pc_2024
select d.provincia as provincia,
       100000.0 * sum(d.lanz_lau) / max(p.poblacion) as por_100k
from housing.desahucios_provincia d
join housing.mart_provincia_anual p
  on p.provincia = d.provincia and p.anyo = d.anyo
where d.anyo = 2024
group by d.provincia
order by por_100k desc
limit 12
```

<p class="text-sm font-bold mt-4 mb-1">Lanzamientos de alquiler por 100.000 hab. (2024, 12 provincias más altas)</p>

<BarChart data={lanzamientos_pc_2024} x=provincia y=por_100k swapXY
  yFmt="num0"
  echartsOptions={ajusteGrafico()} />

## Datos y cobertura

Cada guion indica un dato no disponible; no se imputa ni se interpreta como cero.
La población cambia de fuente entre Padrón y ECP; consulta la columna de origen.
Puedes ordenar las columnas y descargar la tabla.

<DataTable data={nacional} rows=20>
  <Column id=anyo title="Año" fmt="0"/>
  <Column id=viviendas_total title="Viviendas" fmt="num0"/>
  <Column id=poblacion title="Población" fmt="num0"/>
  <Column id=pop_source title="Fuente de población"/>
  <Column id=viv_por_1000_hab title="Viviendas / 1.000 hab." fmt="num1"/>
  <Column id=hogares title="Hogares" fmt="num0"/>
  <Column id=viv_por_hogar title="Viviendas / hogar" fmt="num2"/>
  <Column id=eur_m2_libre title="Valor tasado (€/m²)" fmt="num0"/>
  <Column id=afford_90m2_years title="Renta para 90 m² (años)" fmt="num1"/>
  <Column id=pob_20_34 title="Población de 20–34 años" fmt="num0"/>
  <Column id=share_20_34 title="Cuota de 20–34 años" fmt="pct1"/>
  <Column id=hip_viv_num title="Hipotecas sobre viviendas" fmt="num0"/>
  <Column id=ipv_general title="IPV general (2025 = 100)" fmt="num1"/>
  <Column id=ipv_nueva title="IPV nueva (2025 = 100)" fmt="num1"/>
  <Column id=ipv_segunda_mano title="IPV usada (2025 = 100)" fmt="num1"/>
</DataTable>

<SnapshotFooter coverage="cobertura nacional 2007–2025" doc="docs/methods.md" />
