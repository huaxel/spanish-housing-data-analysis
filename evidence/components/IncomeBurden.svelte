<script>
  export let data;
  const labels = { QU1: 'Menor renta', QU2: 'Segundo quintil', QU3: 'Tercer quintil', QU4: 'Cuarto quintil', QU5: 'Mayor renta' };
  const percent = new Intl.NumberFormat('es-ES', {style: 'percent', minimumFractionDigits: 1});
  $: groups = Array.from($data).filter(row => row.group_code in labels);
  $: national = Array.from($data).find(row => row.group_code === 'TOTAL');
  $: max = Math.max(5, Math.ceil(Math.max(...Array.from($data, row => row.rate_pct ?? 0)) / 5) * 5);
</script>

<figure aria-labelledby="sobrecarga-titulo">
  <figcaption>
    <small>España · Encuesta {groups[0]?.survey_year ?? '—'}</small>
    <strong id="sobrecarga-titulo">Personas en hogares con sobrecarga de vivienda</strong>
    <span>Porcentaje dentro de cada quinto de población, de menor a mayor renta.</span>
  </figcaption>
  {#if national?.rate_pct != null}
    <p class="key"><i aria-hidden="true"></i> Total nacional: <b>{percent.format(national.rate_pct / 100)}</b> {national.status || ''}</p>
  {/if}
  {#each groups as row}
    <div class="row">
      <span>{labels[row.group_code]}</span>
      <div class="track" aria-hidden="true">
        {#if row.rate_pct != null}<div class="bar" style:width={`${100 * row.rate_pct / max}%`}></div>{/if}
        {#if national?.rate_pct != null}<i style:left={`${100 * national.rate_pct / max}%`}></i>{/if}
      </div>
      <b>{row.rate_pct == null ? 'Sin dato' : percent.format(row.rate_pct / 100)} {row.status || ''}</b>
    </div>
  {/each}
  <small>Fuente: Eurostat, encuesta de condiciones de vida (EU-SILC).</small>
</figure>

<style>
  figure { margin: 1.5rem 0 .5rem; padding: .8rem .4rem 0; border-top: 2px solid currentColor; }
  figcaption strong { display: block; font-size: 1.2rem; line-height: 1.3; margin: .2rem 0; }
  figcaption span, .key { font-size: .9rem; }
  small { font-size: .8rem; }
  .key { margin: .8rem 0 .35rem; }
  i { border-left: 2px dashed #ae6632; }
  .key i { display: inline-block; height: .85rem; margin-right: .25rem; vertical-align: middle; }
  .row { display: grid; grid-template-columns: minmax(6.6rem, 21%) 1fr auto; align-items: center; gap: .5rem; font-size: .85rem; }
  .row b { min-width: 4rem; text-align: right; font-variant-numeric: tabular-nums; }
  .track { position: relative; display: flex; align-items: center; height: 2rem; }
  .track i { position: absolute; inset-block: 0; }
  .bar { background: #187b77; height: .8rem; }
  figure > small { display: block; margin-top: .5rem; }
</style>
