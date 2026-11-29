---
title: Vacancia
---

<script>
  import { ajusteGrafico } from '../../components/chartOptions.js';
</script>

# Vivienda vacía (Censo 2021, consumo eléctrico)

El Censo 2021 estimó la vivienda vacía con un indicador basado en el
consumo eléctrico: viviendas por debajo del umbral de ocupación. Es una
clasificación operacional, no una inspección de habitabilidad ni de oferta
actual. Grano municipal (3,139 municipios nombrados + agregados "Resto").
Total nacional publicado: 3.83M (14.4%).

La proporción de vivienda vacía **no es** la proporción de vivienda no
principal del mismo censo (30.4%): son dos clasificaciones distintas y la
segunda mezcla al menos dos poblaciones con geografías opuestas. La sección
final las separa.
[Panorama nacional](/) · [Comparar territorios](/comparar/) · [Renta](/renta/) · [Municipios](/municipios/).

## Mapa de vacancia por municipio

```sql vac_munis
select codigo, municipio, vac_pct, vac_pct as "Vacía (%)"
from housing.vacancy_municipal
order by vac_pct desc
```

<AreaMap
  data={vac_munis}
  geoJsonUrl='/geo/municipios.geojson'
  geoId='CODIGOINE'
  areaCol=codigo
  value={'Vacía (%)'}
  valueFmt=num1
  basemap={'https://tile.openstreetmap.org/{z}/{x}/{y}.png'}
  attribution='© OpenStreetMap'
  title="Vivienda vacía por municipio, Censo 2021 (%)"
  height=560
  startingLat=40.2
  startingLong=-3.7
  startingZoom=6
/>

<DataTable data={vac_munis} rows=20>
  <Column id=municipio title="Municipio"/>
  <Column id=vac_pct title="% vacía" fmt="num1"/>
</DataTable>

## Mayor proporción clasificada como vacía (2021)

```sql top_vac
select municipio, vac_pct
from housing.vacancy_municipal
where vac_pct > 60
order by vac_pct desc
limit 15
```

<BarChart data={top_vac} x=municipio y=vac_pct swapXY
  yFmt="num1" title="Municipios con >60% clasificada como vacía"
  echartsOptions={ajusteGrafico()} />

## El 30% no principal no es todo vivienda vacía

El censo publica a la vez 14.4% de viviendas vacías y 30.4% de viviendas no
principales. Son etiquetas distintas: la segunda incluye la primera y no mide
oferta. Dentro de ella conviven dos poblaciones con geografías opuestas, la
vivienda registrada como turística y el resto no principal. Las dos series de
abajo son porcentajes del parque **total** —la turística multiplica no
principal × turística sobre no principal—, así que suman el 30.4%; comparar
las dos ratios publicadas directamente haría parecer que la vivienda turística
excede a la no principal, y no es así.

```sql vac_prov_uso
select provincia, uso, pct, price
from housing.vacancia_uso_provincia
```

<ScatterPlot data={vac_prov_uso} x=price y=pct series=uso
  pointSize=6 tooltipTitle=provincia
  xFmt="num0" yFmt="num1"
  xAxisTitle="Precio de tasación 2025 (€/m²)"
  yAxisTitle="% del parque total"
  title="Vivienda turística registrada frente al resto no principal, por provincia"
  echartsOptions={ajusteGrafico()} />

En las 50 provincias con precio disponible, el porcentaje turístico se asocia
positivamente al precio de 2025 (+0.397) y el resto no principal, en cambio,
se concentra donde el precio es más bajo (−0.700). Conviene leer las dos cifras
con su ponderación delante, porque no son igual de robustas: la asociación
turística se apoya sobre todo en provincias pequeñas y cae al ponderar —+0.454
de rangos sin ponderar, +0.299 por parque y +0.212 por población—, mientras que
la del resto no principal se mantiene (−0.714 ponderada por población). Es
decir: que la vivienda turística esté donde el precio es alto describe la
geografía provincial media, no tanto el lugar donde vive la mayoría; la
vivienda no principal barata sí es robusta a la ponderación.

La ordenación provincial de la vacancia es además persistente: 2011 y 2021
ordenan las provincias casi igual (+0.697), aunque cada año usa un instrumento
distinto (declaración censal frente a consumo eléctrico), así que la geografía
no es un artefacto de 2021.

La geografía tiene además un correlato demográfico que no usa el precio: 31 de
las 50 provincias perdieron población entre 2011 y 2021, y el resto no
principal se concentra donde cae (−0.713; −0.688 ponderada por población),
mientras la vivienda turística se sitúa donde crece (+0.446, que baja a +0.178
al ponderar). La lectura de despoblación no es una metáfora: es la misma
dicotomía medida con otra variable.

## A ras de municipio, las dos etiquetas del censo van en el mismo sentido

Con 2,274 municipios que tienen renta de firma en 2024, una proporción mayor
clasificada como vacía va con una renta mediana más baja (−0.442; y −0.527 si
se pondera por viviendas, así que aquí la ponderación refuerza la relación en
lugar de debilitarla). El uso esporádico apunta en el mismo sentido y con menos
fuerza (−0.165). La vivienda
registrada como turística no es ninguna de estas dos categorías: su asociación
municipal con la renta es positiva (+0.206, 2,555 municipios), y no depende del
mes de la foto —+0.214 en febrero, +0.198 en noviembre— así que no es un
efecto del pico de agosto.

```sql vac_deciles
with d as (
  select uso, rent_eur_m2, pct,
         ntile(10) over (partition by uso order by rent_eur_m2) as decil
  from housing.vacancia_uso_municipal
)
select uso, decil, avg(pct) as pct_medio, avg(rent_eur_m2) as renta_media
from d group by uso, decil order by uso, decil
```

<BarChart data={vac_deciles} x=decil y=pct_medio series=uso
  yFmt="num1" xAxisTitle="Decil de renta de firma 2024 (1 = más barata)"
  yAxisTitle="% medio del parque"
  title="Vacancia y uso esporádico por decil de renta municipal"
  echartsOptions={ajusteGrafico()} />

Ninguna de estas cifras identifica oferta disponible a un precio: miden dónde
se clasifica cada vivienda, no si alguien podría vivir en ella mañana. La
vacancia es la categoría más pequeña de las tres (3.83M, 14.4%) y el 30.4% no
principal no es una cartera movilizable ni un stock ofertado.

Tampoco hay una dirección temporal detectable. Si la vivienda turística
encareciera la renta de firma, el cambio anterior debería anticipar el
posterior; no lo hace. Entre 2020–22 y 2023–24, los municipios donde la
vivienda turística **disminuyó** crecieron en renta de firma (+5.21% mediano)
casi igual que aquellos donde **aumentó** (+5.43%), con una correlación neta de
−0.023. La asociación de nivel es real y consistente; la causalidad, en esta
ventana, no aparece. El detalle del registro turístico está en
[el registro del alquiler](/alquiler/), y por qué la asociación no identifica un
efecto sobre precios, en [qué no está identificado](/incertidumbre/).

Nota: los municipios pequeños sin suficientes viviendas se agregan en
"Resto de la provincia". La proporción clasificada como vacía es alta en
Galicia (28.8% de media) y Castilla y León (19.4%), frente a Madrid (6.3%).
Es evidencia de baja ocupación según este indicador, no una medida de
viviendas habitables, disponibles o movilizables. Interprétala junto a los
límites del [stock y acceso](/acceso/), no como oferta inmediata. Fuentes:
`docs/explorations/availability_split.md` y `docs/explorations/ratio_ccaa.md`.
<SnapshotFooter coverage="Censo 2021 (vacancia por consumo eléctrico y stock no principal), INE VTE 2024, valor tasado 2025, SERPAVI 2024 y población 2011–2021" doc="docs/explorations/availability_split.md" />
