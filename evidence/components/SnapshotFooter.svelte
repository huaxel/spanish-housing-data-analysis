<script context="module">
  export const evidenceInclude = true;
</script>

<script>
  import provenance from './provenance.generated.json';

  export let coverage = '';
  export let doc = 'docs/methods.md';

  const repo = 'https://github.com/huaxel/spanish-housing-data-analysis/blob/main/';
  const snapshot = provenance.snapshot_date;
</script>

<hr class="snapshot-sep" />
<p class="snapshot-footer">
  <em>
    Instantánea de datos: {snapshot}{#if coverage} · {coverage}{/if} ·
    <a href="{repo}{doc}" target="_blank" rel="noopener">fuentes y métodos</a>.
  </em>
</p>

<style>
  .snapshot-sep {
    margin: 1.5rem 0 0.75rem;
    border: 0;
    border-top: 1px solid #e5e7eb;
  }
  .snapshot-footer {
    font-size: 0.85rem;
    color: #4b5563;
  }
</style>
