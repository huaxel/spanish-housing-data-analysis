<script>
  export let data;

  const count = new Intl.NumberFormat('es-ES');
  $: balance = $data[0];
  $: rows = [
    { label: 'Aumento neto de hogares', dates: '1 ene 2021 → 1 ene 2025', value: balance?.hogares_netos },
    { label: 'Aumento neto del parque', dates: '31 dic 2020 → 31 dic 2024', value: balance?.parque_neto }
  ];
  $: limit = Math.max(1, Math.ceil(Math.max(...rows.map(row => row.value ?? 0)) / 500000)) * 500000;
</script>

<figure aria-labelledby="balance-title">
  <figcaption>
    <span class="kicker">España · Actividad 2021–2024</span>
    <strong id="balance-title">Cuánto crecieron los hogares y el parque de viviendas</strong>
  </figcaption>
  {#each rows as row}
    <div class="reading">
      <div class="label"><strong>{row.label}</strong><small>{row.dates}</small></div>
      <b class="value">{row.value != null ? count.format(row.value) : 'Sin dato'}</b>
    </div>
    <div class="track" aria-hidden="true">
      {#if row.value != null}<div class="bar" style:width={`${100 * row.value / limit}%`}></div>{/if}
    </div>
  {/each}
  <div class="scale" aria-hidden="true"><span>0</span><span>{count.format(limit / 2)}</span><span>{count.format(limit)}</span></div>
  <p>La diferencia no cuenta cuántas casas faltan. El parque incluye segundas residencias y viviendas vacías.</p>
  <small>Fuentes: hogares de la ECP (INE) y parque modelado de viviendas (MIVAU).</small>
</figure>

<style>
  figure { margin: 1.5rem 0 .75rem; border-top: 2px solid currentColor; padding-top: .85rem; }
  .kicker { display: block; font-size: .75rem; font-weight: 650; letter-spacing: .06em; text-transform: uppercase; }
  figcaption strong { display: block; font-size: 1.25rem; line-height: 1.3; margin-top: .3rem; }
  .reading { display: flex; justify-content: space-between; align-items: baseline; gap: .5rem; margin: 1.2rem 0 .35rem; }
  .label strong, .label small { display: block; }
  .value { font-size: 1.15rem; font-variant-numeric: tabular-nums; }
  .track { border-inline-start: 1px solid currentColor; background: color-mix(in srgb, currentColor 8%, transparent); }
  .bar { height: 1rem; background: #187b77; }
  .track { min-height: 1rem; }
  .scale { display: grid; grid-template-columns: 1fr auto 1fr; font-size: .75rem; margin-top: .25rem; }
  .scale span:last-child { text-align: right; }
  figure p { margin: 1rem 0 .25rem; }
  small { font-size: .82rem; }
</style>
