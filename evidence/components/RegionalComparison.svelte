<script context="module">
  export const evidenceInclude = true;
</script>

<script>
  import { nombreCortoCcaa as label } from './chartOptions.js';
  export let data;
  const fmt = new Intl.NumberFormat('es-ES', {signDisplay: 'exceptZero', minimumFractionDigits: 1, maximumFractionDigits: 1});
  $: regions = Array.from($data).filter(d => d.ccaa !== 'Nacional');
  $: spain = Array.from($data).find(d => d.ccaa === 'Nacional');
  $: min = Math.min(0, ...regions.map(d => d.cambio), spain?.cambio ?? 0) - 5;
  $: max = Math.max(0, ...regions.map(d => d.cambio), spain?.cambio ?? 0) + 5;
  $: pos = n => `${100 * (n - min) / (max - min)}%`;
</script>

<figure>
  <figcaption><strong>Cambio en viviendas por cada 1.000 habitantes</strong><span>2007–2025 · Cuenta viviendas, no viviendas disponibles.</span></figcaption>
  {#if spain}
    <div class="key"><span><i></i> Sin cambio</span><span><i class="national"></i> España: {fmt.format(spain.cambio)}</span></div>
  {/if}
  {#each regions as d}
    <div class="row" class:highlight={['Asturias', 'Madrid', 'Cataluña', 'Comunitat Valenciana'].includes(label(d.ccaa))}>
      <span>{label(d.ccaa)}</span>
      <span class="track" aria-hidden="true"><i style:left={pos(0)}></i>{#if spain}<i class="national" style:left={pos(spain.cambio)}></i>{/if}<b style:left={pos(d.cambio)}></b></span>
      <span class="value">{fmt.format(d.cambio)}</span>
    </div>
  {/each}
  <small>Fuente: parque modelado del MIVAU y población del INE.</small>
</figure>

<style>
  figure {margin:1.5rem 0 .5rem; border-top:2px solid currentColor; padding-top:1rem}
  figcaption strong, figcaption span {display:block}
  figcaption strong {font-size:1.15rem; line-height:1.3}
  figcaption span, small {font-size:.85rem}
  .key {display:flex; gap:1.5rem; font-size:.8rem; margin:.85rem 0 .45rem}
  .key i {display:inline-block; height:.85rem; vertical-align:middle; margin-right:.25rem}
  i {border-left:1px solid currentColor}
  i.national {border-left:2px dashed #af6836}
  .row {display:grid; grid-template-columns:minmax(6.5rem, 27%) 1fr 3.5rem; align-items:center; font-size:.85rem; line-height:1.1; min-height:1.5rem; column-gap:.45rem}
  .track {position:relative; align-self:stretch; background:linear-gradient(to bottom,transparent 49%,color-mix(in srgb,currentColor 16%,transparent) 50%,transparent 54%)}
  .track i {position:absolute; inset-block:0}
  .track b {position:absolute; top:50%; transform:translate(-50%,-50%); border-radius:50%; width:.55rem; height:.55rem; background:#64748b}
  .highlight {font-weight:700}
  .highlight b {background:#187b77; width:.7rem; height:.7rem}
  .value {text-align:right; font-variant-numeric:tabular-nums}
  small {display:block; margin-top:.7rem}
  @media (max-width:600px) {
    .row {grid-template-columns:minmax(7.2rem, 34%) 1fr 3rem; min-height:1.85rem}
  }
</style>
