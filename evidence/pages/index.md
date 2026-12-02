---
title: Vivienda en España y Europa
hide_title: true
---

<script>
  import { onMount as onHomeMount } from 'svelte';
  onHomeMount(() => {
    const national = ['españa-precios-stock-y-población-20072025', 'el-precio-cae-el-stock-por-habitante-no', 'stock-y-hogares', 'valor-tasado-y-esfuerzo-de-renta', 'población-joven', 'crédito-hipotecario', 'desahucios-y-ejecuciones-hipotecarias', 'datos-y-cobertura'];
    function followBookmark() {
      if (national.some(id => '#' + encodeURI(id) === location.hash)) location.replace('/nacional/' + location.hash);
    }
    followBookmark();
    window.addEventListener('hashchange', followBookmark);
    return () => window.removeEventListener('hashchange', followBookmark);
  });
</script>

<p id="vivienda-en-españa-y-europa" class="text-sm uppercase tracking-widest font-semibold">Vivienda en España y Europa</p>

# Más viviendas por habitante en España; menos en Madrid y Cataluña

Entre 2007 y 2025, el parque de viviendas creció más deprisa que la población en el conjunto del país. En Asturias el aumento por habitante fue mucho mayor; en la Comunitat Valenciana, el indicador apenas cambió.

**[Leer el reportaje →](/reportaje/)** ¿Qué pasa cuando los hogares crecen más deprisa que el parque?

```sql cambio_regional
select a.ccaa, a.viv_por_1000_hab as viviendas_por_mil_2007,
       b.viv_por_1000_hab as viviendas_por_mil_2025,
       b.viv_por_1000_hab - a.viv_por_1000_hab as cambio
from housing.mart_ccaa_anual a
join housing.mart_ccaa_anual b on a.ccaa = b.ccaa
where a.anyo = 2007 and b.anyo = 2025
  and a.viv_por_1000_hab is not null and b.viv_por_1000_hab is not null
order by cambio desc, a.ccaa
```

<RegionalComparison data={cambio_regional} />

<EvidencePanel data={cambio_regional} chart="index-parque-por-habitante"
  columns={["ccaa", "viviendas_por_mil_2007", "viviendas_por_mil_2025", "cambio"]}
  files={["data/raw/parque_viviendas.csv", "data/raw/padron_provincia.json", "data/raw/padron_ccaa.json", "data/raw/ecp_pob_ccaa.json"]}
  definition="Diferencia entre dos cocientes: viviendas del parque modelado por cada mil habitantes en 2025 menos el mismo indicador en 2007. España usa el cociente nacional, no la media simple de las comunidades."
  coverage="Las 17 comunidades y la referencia nacional. El parque se mide al cierre de diciembre y la población al inicio de enero del año indicado; cambia la fuente de población entre extremos." />

<span id="por-dónde-empezar"></span>

## Sigue explorando

**[Buscar mi municipio →](/perfil/)** Consulta el alquiler, la renta y el parque local con la fecha de cada dato.

**[Comparar España con Europa →](/europa/)** Contrasta precios y costes de vivienda con las mismas definiciones de Eurostat.

[Comprobar una afirmación](/afirmaciones/) · [Consultar las series nacionales](/nacional/)

<details id="mapa-del-explorador">
<summary>Índice completo del explorador</summary>

**Panorama y debate:** [Reportaje](/reportaje/) · [Series nacionales](/nacional/) · [Europa](/europa/) · [Qué significa déficit](/deficit/) · [Afirmaciones públicas](/afirmaciones/) · [Prensa auditada](/prensa/).

**Territorio:** [Comunidades autónomas](/ccaa/) · [Comparar territorios](/comparar/) · [Tu municipio](/perfil/) · [Comparar municipios](/comparar-municipios/) · [Municipios en detalle](/municipios/).

**Alquiler, compra y acceso:** [Registro del alquiler](/alquiler/) · [Alquiler e ingresos](/renta-ingresos/) · [Renta municipal](/renta/) · [Escenarios de compra](/compra/) · [Acceso y sobrecarga](/acceso/) · [Vivienda vacía](/vacancia/).

**Política y método:** [Zonas tensionadas](/politica/) · [Microsimulación](/microsimulacion/) · [Incertidumbre](/incertidumbre/) · [Stock físico](/stock/) · [Sevilla · Censo 2021](/stock-2021/).

</details>

<SnapshotFooter coverage="comparación autonómica 2007–2025" doc="docs/methods.md" />
